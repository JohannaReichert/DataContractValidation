"""Our own, hand-rolled ODCS validation engine.

Reads the exact same ``.odcs.yaml`` files that ``datacontract-cli`` reads,
and directly interprets a deliberately small subset of ODCS against a
pandas DataFrame: ``required`` / ``unique`` / ``enum`` /
``logicalTypeOptions`` on each property, plus the ``quality`` arrays at
both the property and table level.

The one thing this engine can do that a generic ODCS-reading tool can't:
execute ``type: custom`` quality rules, via the ``CUSTOM_RULES`` registry
below. ODCS only *declares* a custom rule's name/engine - something has to
supply the matching implementation, and here, that's us.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd
import yaml

CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"
BRONZE_CONTRACT_PATH = CONTRACTS_DIR / "bronze_data_contract.odcs.yaml"
GOLD_CONTRACT_PATH = CONTRACTS_DIR / "gold_data_contract.odcs.yaml"

# The bronze contract's schema objects are named after the physical CSVs
# (so datacontract-cli's `{model}` path substitution resolves); the SQLite
# tables they land in keep the `bronze_` prefix (see src/cfr_demo/bronze.py).
BRONZE_TABLE_BY_SCHEMA_NAME = {
    "pull_requests": "bronze_pull_requests",
    "releases": "bronze_releases",
    "tickets": "bronze_tickets",
}


@dataclass
class Violation:
    table: str
    property: str | None
    rule: str
    severity: str
    message: str


class DataContractViolation(Exception):
    """Raised when one or more severity=error violations are found."""


def load_contract(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _is_missing(series: pd.Series) -> pd.Series:
    # Bronze stores "missing" as an empty string (see bronze.py's
    # dtype=str, keep_default_na=False), not a real NULL. Treating both as
    # "missing" here lets the same check work for bronze and gold.
    return series.isna() | (series.astype(str).str.strip() == "")


def _compare(value, quality_entry: dict) -> bool:
    ok = True
    if "mustBe" in quality_entry:
        ok = ok and value == quality_entry["mustBe"]
    if "mustNotBe" in quality_entry:
        ok = ok and value != quality_entry["mustNotBe"]
    if "mustBeGreaterThan" in quality_entry:
        ok = ok and value > quality_entry["mustBeGreaterThan"]
    if "mustBeGreaterOrEqualTo" in quality_entry:
        ok = ok and value >= quality_entry["mustBeGreaterOrEqualTo"]
    if "mustBeLessThan" in quality_entry:
        ok = ok and value < quality_entry["mustBeLessThan"]
    if "mustBeLessOrEqualTo" in quality_entry:
        ok = ok and value <= quality_entry["mustBeLessOrEqualTo"]
    if "mustBeBetween" in quality_entry:
        lo, hi = quality_entry["mustBeBetween"]
        ok = ok and lo <= value <= hi
    return ok


def _failed_le_total(df: pd.DataFrame) -> tuple[bool, str]:
    bad = df[df["failed_deployments"] > df["total_deployments"]]
    if len(bad):
        return False, f"{len(bad)} row(s) where failed_deployments > total_deployments"
    return True, ""


def _loc_churn_consistency(df: pd.DataFrame) -> tuple[bool, str]:
    mismatch = df[df["loc_churn"] != (df["lines_added"] + df["lines_deleted"])]
    if len(mismatch):
        return False, f"{len(mismatch)} row(s) where loc_churn != lines_added + lines_deleted"
    return True, ""


# Registry of `type: custom` quality rules this engine knows how to run,
# keyed by the rule's `id` in the contract YAML.
CUSTOM_RULES: dict[str, Callable[[pd.DataFrame], tuple[bool, str]]] = {
    "failed_le_total": _failed_le_total,
    "loc_churn_consistency": _loc_churn_consistency,
}


def _run_quality_rule(df: pd.DataFrame, table: str, prop_name: str | None, q: dict) -> list[Violation]:
    severity = q.get("severity", "error")
    rule_id = q.get("id") or q.get("metric") or "quality_rule"
    description = q.get("description", "")

    if q.get("type") == "custom":
        # Dispatched by rule id only, regardless of the contract's declared
        # `engine:` - so this still runs rules declared for another engine
        # (e.g. engine: datacontract-cli), independently of whether that
        # other engine's own implementation also runs them.
        fn = CUSTOM_RULES.get(rule_id)
        if fn is None:
            return [
                Violation(table, prop_name, rule_id, "info", f"custom rule '{rule_id}' has no native implementation - skipped")
            ]
        ok, detail = fn(df)
        return [] if ok else [Violation(table, prop_name, rule_id, severity, detail or description)]

    metric = q.get("metric")
    if metric == "rowCount":
        value = len(df)
    elif metric == "nullValues":
        value = int(_is_missing(df[prop_name]).sum())
    elif metric == "invalidValues":
        valid = set(q.get("arguments", {}).get("validValues", []))
        non_missing = df[prop_name][~_is_missing(df[prop_name])]
        value = int((~non_missing.isin(valid)).sum())
    else:
        return [Violation(table, prop_name, rule_id, "info", f"metric '{metric}' not implemented in the native engine - skipped")]

    if _compare(value, q):
        return []
    return [Violation(table, prop_name, rule_id, severity, description or f"{metric} = {value} violates declared threshold")]


def _check_logical_type_options(series: pd.Series, options: dict) -> list[str]:
    problems = []
    present = series[~_is_missing(series)]
    if "minimum" in options or "maximum" in options:
        numeric = pd.to_numeric(present, errors="coerce")
        if "minimum" in options:
            bad = (numeric < options["minimum"]).sum()
            if bad:
                problems.append(f"{bad} value(s) below minimum {options['minimum']}")
        if "maximum" in options:
            bad = (numeric > options["maximum"]).sum()
            if bad:
                problems.append(f"{bad} value(s) above maximum {options['maximum']}")
    if "pattern" in options:
        bad = (~present.astype(str).str.match(options["pattern"])).sum()
        if bad:
            problems.append(f"{bad} value(s) not matching pattern {options['pattern']!r}")
    return problems


def validate_table(df: pd.DataFrame, schema_obj: dict, table_label: str | None = None) -> list[Violation]:
    table_label = table_label or schema_obj.get("name")
    violations: list[Violation] = []

    for prop in schema_obj.get("properties", []):
        name = prop["name"]
        if name not in df.columns:
            violations.append(Violation(table_label, name, "required_column", "error", "column is missing from the data"))
            continue

        series = df[name]
        missing = _is_missing(series)

        if prop.get("required") and missing.any():
            violations.append(Violation(table_label, name, "required", "error", f"{int(missing.sum())} null/missing value(s) in a required column"))

        if prop.get("unique"):
            present = series[~missing]
            n_dupes = int(present.duplicated().sum())
            if n_dupes:
                violations.append(Violation(table_label, name, "unique", "error", f"{n_dupes} duplicate value(s) in a unique column"))

        if "enum" in prop:
            allowed = {e["value"] for e in prop["enum"]}
            present = series[~missing]
            bad = (~present.isin(allowed)).sum()
            if bad:
                violations.append(Violation(table_label, name, "enum", "error", f"{bad} value(s) outside allowed set {sorted(allowed)}"))

        if "logicalTypeOptions" in prop:
            for problem in _check_logical_type_options(series, prop["logicalTypeOptions"]):
                violations.append(Violation(table_label, name, "logicalTypeOptions", "error", problem))

        for q in prop.get("quality", []):
            violations.extend(_run_quality_rule(df, table_label, name, q))

    for q in schema_obj.get("quality", []):
        violations.extend(_run_quality_rule(df, table_label, None, q))

    return violations


def validate_bronze(conn) -> list[Violation]:
    contract = load_contract(BRONZE_CONTRACT_PATH)
    violations: list[Violation] = []
    for schema_obj in contract["schema"]:
        table_name = BRONZE_TABLE_BY_SCHEMA_NAME[schema_obj["name"]]
        df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
        violations.extend(validate_table(df, schema_obj, table_label=table_name))
    return violations


def validate_gold(conn) -> list[Violation]:
    contract = load_contract(GOLD_CONTRACT_PATH)
    violations: list[Violation] = []
    for schema_obj in contract["schema"]:
        table_name = schema_obj["name"]
        df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
        violations.extend(validate_table(df, schema_obj, table_label=table_name))
    return violations


def report(violations: list[Violation]) -> None:
    if not violations:
        print("native engine: no violations found")
        return
    for v in violations:
        label = f"{v.table}.{v.property}" if v.property else v.table
        print(f"native engine [{v.severity:7}] {label}: {v.rule} - {v.message}")
    errors = [v for v in violations if v.severity == "error"]
    if errors:
        raise DataContractViolation(f"{len(errors)} contract violation(s) with severity=error (see above)")
