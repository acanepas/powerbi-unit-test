import argparse
import fnmatch
import sys

try:
    from . import run_unit_tests  # module mode: python -m pbi_unit_test
    from .connection import list_tables, get_connected_file
    from .runner import (
        generate_status_measure,
        load_csv_results,
        append_csv_results,
        remove_csv_table,
    )
except ImportError:
    import os

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from pbi_unit_test import (
        run_unit_tests,
    )  # direct mode: python pbi_unit_test/__main__.py
    from pbi_unit_test.connection import list_tables, get_connected_file
    from pbi_unit_test.runner import (
        generate_status_measure,
        load_csv_results,
        append_csv_results,
        remove_csv_table,
    )


def resolve_tables(pattern: str) -> list[str]:
    """Return table names matching *pattern* (glob) or [pattern] for exact names."""
    if "*" in pattern or "?" in pattern:
        all_tables = list_tables()
        matched = fnmatch.filter(all_tables, pattern)
        if not matched:
            print(f"No tables found matching '{pattern}'.", file=sys.stderr)
        return matched
    return [pattern]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run DAX unit tests against a local Power BI model."
    )
    parser.add_argument(
        "table_pattern",
        help=(
            "Name of the DAX test table, or a glob pattern (e.g. 'unit_test_*') "
            "to run all matching tables."
        ),
    )
    parser.add_argument(
        "--output-measure",
        metavar="FILE",
        nargs="?",
        const="-",
        help=(
            "Generate a DAX measure that evaluates tests live in Power BI. "
            "Omit FILE to print to stdout, or provide a path to write to a file."
        ),
    )
    parser.add_argument(
        "--csv",
        metavar="FILE",
        default="test_results.csv",
        help="CSV file to append test results to (default: test_results.csv).",
    )
    parser.add_argument(
        "--no-csv",
        action="store_true",
        help="Skip writing results to a CSV file.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-run tables already recorded in the CSV, replacing their rows.",
    )
    args = parser.parse_args()

    print(f"Connected to: {get_connected_file()}")

    table_names = resolve_tables(args.table_pattern)
    if not table_names:
        sys.exit(1)

    already_recorded = set() if args.no_csv else load_csv_results(args.csv)
    any_failed = False

    for table_name in table_names:
        if table_name in already_recorded and not args.force:
            print(f"Skipping {table_name} (already in CSV). Use --force to re-run.")
            continue

        if args.output_measure is not None:
            measure_dax = generate_status_measure(table_name)
            if args.output_measure == "-":
                print("\n--- DAX Measure (paste into Power BI) ---\n")
                print(measure_dax)
                print()
            else:
                with open(args.output_measure, "w", encoding="utf-8") as f:
                    f.write(measure_dax)
                print(f"DAX measure written to {args.output_measure}")

        if not args.no_csv and args.force and table_name in already_recorded:
            remove_csv_table(table_name, args.csv)

        print(f"\n=== {table_name} ===")
        summary = run_unit_tests(table_name)
        summary.print_report()
        if not args.no_csv:
            append_csv_results(summary, table_name, args.csv)

        if summary.failed:
            any_failed = True

    sys.exit(0 if not any_failed else 1)


if __name__ == "__main__":
    main()
