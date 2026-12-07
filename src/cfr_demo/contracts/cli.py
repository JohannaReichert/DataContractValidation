"""Run and compare the two validation engines against the same ODCS contracts.

    uv run cfr-validate-contracts --engine both --layer all

- ``native``: our own engine (``native_engine.py``), reading the contract
  YAML directly and checking it against the SQLite tables.
- ``datacontract``: shells out to ``datacontract-cli``, which also reads
  the contract YAML directly (no translation code of ours involved) and
  tests it against the raw CSVs (bronze) / an on-demand CSV export (gold).
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from cfr_demo.contracts import native_engine
from cfr_demo.db import get_connection
from cfr_demo.gold import export_gold_to_csv


def _run_native(layer: str, conn) -> list[native_engine.Violation]:
    violations: list[native_engine.Violation] = []
    if layer in ("bronze", "all"):
        violations += native_engine.validate_bronze(conn)
    if layer in ("gold", "all"):
        violations += native_engine.validate_gold(conn)
    return violations


def _run_datacontract(layer: str, conn) -> int:
    paths = []
    if layer in ("bronze", "all"):
        paths.append(native_engine.BRONZE_CONTRACT_PATH)
    if layer in ("gold", "all"):
        export_gold_to_csv(conn)
        paths.append(native_engine.GOLD_CONTRACT_PATH)

    exit_code = 0
    for path in paths:
        for subcommand in ("lint", "test"):
            print(f"\n=== datacontract {subcommand} {path.name} ===")
            result = subprocess.run(["datacontract", subcommand, str(path)])
            exit_code = exit_code or result.returncode
    return exit_code


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layer", choices=["bronze", "gold", "all"], default="all")
    parser.add_argument("--engine", choices=["native", "datacontract", "both"], default="both")
    args = parser.parse_args()

    conn = get_connection()
    exit_code = 0
    try:
        if args.engine in ("native", "both"):
            print("=== native engine ===")
            violations = _run_native(args.layer, conn)
            try:
                native_engine.report(violations)
            except native_engine.DataContractViolation as exc:
                print(f"native engine: {exc}")
                exit_code = 1

        if args.engine in ("datacontract", "both"):
            exit_code = _run_datacontract(args.layer, conn) or exit_code
    finally:
        conn.close()

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
