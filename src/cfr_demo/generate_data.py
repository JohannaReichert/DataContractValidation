"""Generate mock sample data for a change-failure-rate (CFR) demo.

Produces two independent CSV "source systems", on purpose shaped like two
different exports you'd actually get from real tools:

  devops_export/      (like a GitHub + CI/CD export)
    pull_requests.csv   - one row per PR, with lines added/removed
    releases.csv        - one row per production release/deployment

  ticketing_export/   (like a Jira / ServiceNow export)
    tickets.csv         - defects, incidents, tasks & stories, some of
                          them linked back to a release via related_release_id

A release counts as a "change failure" downstream (in the gold layer) if it
has at least one linked defect/incident ticket with severity high/critical.
Each team is given a different underlying failure rate and release cadence
so the dashboard shows real-looking variation across teams and over time.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from cfr_demo.config import DEVOPS_SOURCE_DIR, RANDOM_SEED, TEAMS, TICKETING_SOURCE_DIR

START_DATE = dt.date(2025, 6, 1)
END_DATE = dt.date(2026, 12, 1)

# Per-team behavioural profile. cfr_target is the underlying probability
# that any given release turns into a tracked failure.
TEAM_PROFILES = {
    "Payments": dict(cfr_target=0.32, release_every_days=10, prs_per_week=8.0, avg_pr_size=180),
    "Checkout": dict(cfr_target=0.18, release_every_days=14, prs_per_week=6.0, avg_pr_size=140),
    "Search": dict(cfr_target=0.22, release_every_days=12, prs_per_week=7.0, avg_pr_size=160),
    "Identity": dict(cfr_target=0.10, release_every_days=21, prs_per_week=4.0, avg_pr_size=90),
    "Platform": dict(cfr_target=0.08, release_every_days=18, prs_per_week=5.0, avg_pr_size=200),
    "Mobile": dict(cfr_target=0.26, release_every_days=9, prs_per_week=9.0, avg_pr_size=120),
}

# A couple of teams get a deliberate trend so "over time" charts tell a story:
#   Payments invests in test coverage after month 10 -> CFR roughly halves.
#   Mobile has a regression in its last 3 months -> CFR roughly doubles.
def _effective_cfr_target(team: str, release_date: dt.date) -> float:
    base = TEAM_PROFILES[team]["cfr_target"]
    months_in = (release_date.year - START_DATE.year) * 12 + (release_date.month - START_DATE.month)
    if team == "Payments" and months_in >= 10:
        return base * 0.45
    if team == "Mobile" and release_date >= END_DATE - dt.timedelta(days=90):
        return min(base * 1.8, 0.65)
    return base


FIRST_NAMES = ["Alex", "Jordan", "Sam", "Priya", "Noah", "Mia", "Leo", "Zoe", "Omar", "Elena"]
LAST_NAMES = ["Kim", "Garcia", "Chen", "Patel", "Novak", "Rossi", "Haddad", "Mueller", "Diaz", "Ivanov"]


def _team_prefix(team: str) -> str:
    return team[:3].upper()


def generate_releases(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for team in TEAMS:
        profile = TEAM_PROFILES[team]
        prefix = _team_prefix(team)
        current = START_DATE + dt.timedelta(days=int(rng.integers(0, profile["release_every_days"])))
        counter = 1
        major, minor, patch = 1, 0, 0
        while current <= END_DATE:
            release_type = rng.choice(["patch", "minor", "major"], p=[0.55, 0.35, 0.10])
            if release_type == "major":
                major, minor, patch = major + 1, 0, 0
            elif release_type == "minor":
                minor, patch = minor + 1, 0
            else:
                patch += 1
            version = f"{major}.{minor}.{patch}"

            rows.append(
                {
                    "release_id": f"{prefix}-REL-{counter:04d}",
                    "team": team,
                    "release_date": current.isoformat(),
                    "version": version,
                    "release_type": release_type,
                    "environment": "production",
                }
            )
            counter += 1
            jitter = int(rng.integers(-3, 4))
            step = max(2, profile["release_every_days"] + jitter)
            current = current + dt.timedelta(days=step)
    return pd.DataFrame(rows)


def generate_pull_requests(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for team in TEAMS:
        profile = TEAM_PROFILES[team]
        prefix = _team_prefix(team)
        authors = [
            f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            for _ in range(int(rng.integers(5, 9)))
        ]
        counter = 1
        week_start = START_DATE
        while week_start <= END_DATE:
            n_prs = rng.poisson(profile["prs_per_week"])
            for _ in range(n_prs):
                opened = week_start + dt.timedelta(days=int(rng.integers(0, 7)))
                is_merged = rng.random() < 0.92
                lines_added = max(1, int(rng.exponential(profile["avg_pr_size"])))
                lines_deleted = max(0, int(lines_added * rng.uniform(0.1, 0.6)))
                merged_at = ""
                if is_merged:
                    merged = opened + dt.timedelta(days=int(rng.integers(0, 5)), hours=int(rng.integers(0, 23)))
                    merged_at = merged.isoformat()
                rows.append(
                    {
                        "pr_id": f"{prefix}-PR-{counter:05d}",
                        "team": team,
                        "author": rng.choice(authors),
                        "opened_at": opened.isoformat(),
                        "merged_at": merged_at,
                        "is_merged": is_merged,
                        "lines_added": lines_added,
                        "lines_deleted": lines_deleted,
                        "files_changed": max(1, int(rng.poisson(lines_added / 40 + 1))),
                    }
                )
                counter += 1
            week_start += dt.timedelta(days=7)
    return pd.DataFrame(rows)


def generate_tickets(rng: np.random.Generator, releases: pd.DataFrame) -> pd.DataFrame:
    rows = []
    counter = 1

    def new_ticket(team, ticket_type, severity, created_at, related_release_id):
        nonlocal counter
        resolved_at = ""
        if rng.random() < 0.85:
            resolved = created_at + dt.timedelta(days=int(rng.integers(1, 20)))
            resolved_at = resolved.isoformat()
        rows.append(
            {
                "ticket_id": f"TCK-{counter:05d}",
                "team": team,
                "ticket_type": ticket_type,
                "severity": severity,
                "created_at": created_at.isoformat(),
                "resolved_at": resolved_at,
                "related_release_id": related_release_id or "",
            }
        )
        counter += 1

    # Tickets caused by (or at least linked to) a specific release.
    for _, rel in releases.iterrows():
        team = rel["team"]
        release_date = dt.date.fromisoformat(rel["release_date"])
        target = _effective_cfr_target(team, release_date)
        failed = rng.random() < target
        if failed:
            n_tickets = int(rng.integers(1, 3))
            for _ in range(n_tickets):
                ticket_type = rng.choice(["defect", "incident"], p=[0.7, 0.3])
                severity = rng.choice(["high", "critical"], p=[0.65, 0.35])
                created_at = release_date + dt.timedelta(days=int(rng.integers(0, 10)))
                new_ticket(team, ticket_type, severity, created_at, rel["release_id"])
        elif rng.random() < 0.12:
            # Minor, non-failure-grade bug still traced back to the release.
            created_at = release_date + dt.timedelta(days=int(rng.integers(0, 10)))
            severity = rng.choice(["low", "medium"], p=[0.6, 0.4])
            new_ticket(team, "defect", severity, created_at, rel["release_id"])

    # Background noise: tickets with no release link at all (general backlog).
    for team in TEAMS:
        n_orphans = int(rng.integers(30, 60))
        for _ in range(n_orphans):
            days_span = (END_DATE - START_DATE).days
            created_at = START_DATE + dt.timedelta(days=int(rng.integers(0, days_span)))
            ticket_type = rng.choice(["defect", "task", "story", "incident"], p=[0.35, 0.35, 0.2, 0.1])
            if ticket_type in ("defect", "incident"):
                severity = rng.choice(["low", "medium", "high", "critical"], p=[0.4, 0.35, 0.18, 0.07])
            else:
                severity = rng.choice(["low", "medium"], p=[0.6, 0.4])
            new_ticket(team, ticket_type, severity, created_at, None)

    df = pd.DataFrame(rows)
    return df.sort_values("created_at").reset_index(drop=True)


def main() -> None:
    rng = np.random.default_rng(RANDOM_SEED)

    DEVOPS_SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    TICKETING_SOURCE_DIR.mkdir(parents=True, exist_ok=True)

    releases = generate_releases(rng)
    pull_requests = generate_pull_requests(rng)
    tickets = generate_tickets(rng, releases)

    releases.to_csv(DEVOPS_SOURCE_DIR / "releases.csv", index=False)
    pull_requests.to_csv(DEVOPS_SOURCE_DIR / "pull_requests.csv", index=False)
    tickets.to_csv(TICKETING_SOURCE_DIR / "tickets.csv", index=False)

    print(f"releases:       {len(releases):>5} rows -> {DEVOPS_SOURCE_DIR / 'releases.csv'}")
    print(f"pull_requests:  {len(pull_requests):>5} rows -> {DEVOPS_SOURCE_DIR / 'pull_requests.csv'}")
    print(f"tickets:        {len(tickets):>5} rows -> {TICKETING_SOURCE_DIR / 'tickets.csv'}")


if __name__ == "__main__":
    main()
