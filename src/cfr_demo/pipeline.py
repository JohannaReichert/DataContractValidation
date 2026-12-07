"""Run the full bronze -> silver -> gold pipeline end to end."""

from __future__ import annotations

from cfr_demo import bronze, generate_data, gold, silver


def run_all(regenerate: bool = False) -> None:
    if regenerate:
        print("== generating sample source data ==")
        generate_data.main()
    print("== bronze: ingesting raw CSVs ==")
    bronze.run()
    print("== silver: cleaning & conforming ==")
    silver.run()
    print("== gold: aggregating business metrics ==")
    gold.run()


def main() -> None:
    import sys

    regenerate = "--regenerate" in sys.argv
    run_all(regenerate=regenerate)


if __name__ == "__main__":
    main()
