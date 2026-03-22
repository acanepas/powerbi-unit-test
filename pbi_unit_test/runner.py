from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List

from .connection import run_dax_query
from .measures import get_dax_measure_expression

# Terminal colours
_GREEN  = "\x1b[32m"
_RED    = "\x1b[31m"
_YELLOW = "\x1b[33m"
_RESET  = "\x1b[0m"
_CHECK  = "\u2714"  # ✓
_CROSS  = "\u2718"  # ✗

# Expected column names in the Power BI test table.
COL_ID = "[Id]"
COL_MEASURE = "[Measure]"
COL_FILTERS = "[Filters]"
COL_ROUNDING = "[WithRounding?]"
COL_EXPECTED = "[Expected Value]"


@dataclass
class TestResult:
    id: int
    measure: str
    filters: str
    expected: object
    actual: object
    passed: bool
    dax_query: str | None = None
    error: str | None = None

    def __str__(self) -> str:
        if self.error:
            return f"{_RED}[ERROR]{_RESET} {self.measure} | filters: {self.filters}"
        if self.passed:
            return f"{_GREEN}[PASS {_CHECK}]{_RESET} {self.measure} | filters: {self.filters}"
        return f"{_RED}[FAIL {_CROSS}]{_RESET} {self.measure} | filters: {self.filters}"


@dataclass
class TestSummary:
    results: List[TestResult] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    @property
    def total(self) -> int:
        return len(self.results)

    def print_report(self) -> None:
        for result in self.results:
            print(result)
        colour = _GREEN if self.failed == 0 else _RED
        print(f"\n{colour}{self.passed}/{self.total} tests passed.{_RESET}")
        if self.failed:
            print(f"\n{_RED}Failed tests:{_RESET}")
            for r in self.results:
                if r.error:
                    print(f"  {_YELLOW}{r.measure}{_RESET}: DAX error — {r.error}")
                elif not r.passed:
                    print(f"  {_YELLOW}{r.measure}{_RESET}: expected {r.expected!r}, got {r.actual!r}")


def generate_status_measure(table_name: str) -> str:
    """Generate a DAX measure that evaluates every test case live inside Power BI.

    The returned string can be pasted directly into the Power BI model as a new
    measure on any table.  Place it in a table visual alongside the test table
    columns to see live PASS ✓ / FAIL ✗ results without re-running Python.
    """
    tbl = run_dax_query(f"EVALUATE {table_name}")
    tbl.columns = [col.replace(table_name, "") for col in tbl.columns]

    branches: list[str] = []
    for _, row in tbl.iterrows():
        id: int = int(row[COL_ID])
        measure: str = row[COL_MEASURE]
        filters: str = row[COL_FILTERS]
        with_rounding: bool = row[COL_ROUNDING]

        dax_expression = get_dax_measure_expression(measure_name=measure)
        key = id
        calc = f"CALCULATE({dax_expression}, {filters})"
        if with_rounding:
            calc = f"ROUND({calc}, 0)"
        branches.append(f'        {key},\n            {calc}')

    branches_str = ",\n".join(branches)
    return (
        f"Test Status =\n"
        f"VAR _key =\n"
        f"    SELECTEDVALUE('{table_name}'[{COL_ID.strip('[]')}])\n"
        f"VAR _expected = SELECTEDVALUE('{table_name}'[Expected Value])\n"
        f"VAR _actual =\n"
        f"    SWITCH(\n"
        f"        _key,\n"
        f"{branches_str},\n"
        f"        BLANK()\n"
        f"    )\n"
        f"RETURN\n"
        f'    IF(_actual = _expected, "PASS ✓", "FAIL ✗")'
    )


_CSV_COLUMNS = ["table_name", "id", "measure", "filters", "expected", "actual", "passed", "error", "dax_query", "run_at"]


def load_csv_results(csv_path: str) -> set[str]:
    """Return the set of table_names already recorded in *csv_path*."""
    if not os.path.exists(csv_path):
        return set()
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return {row["table_name"] for row in reader}


def append_csv_results(summary: TestSummary, table_name: str, csv_path: str) -> None:
    """Append *summary* rows for *table_name* to *csv_path* (creates file if missing)."""
    write_header = not os.path.exists(csv_path)
    run_at = datetime.now(timezone.utc).isoformat()
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_CSV_COLUMNS)
        if write_header:
            writer.writeheader()
        for r in summary.results:
            writer.writerow({
                "table_name": table_name,
                "id": r.id,
                "measure": r.measure,
                "filters": r.filters,
                "expected": r.expected,
                "actual": r.actual if r.actual is not None else "",
                "passed": r.passed,
                "error": r.error or (f"expected {r.expected!r}, got {r.actual!r}" if not r.passed else ""),
                "dax_query": r.dax_query or "",
                "run_at": run_at,
            })


def remove_csv_table(table_name: str, csv_path: str) -> None:
    """Remove all rows for *table_name* from *csv_path* (used by --force)."""
    if not os.path.exists(csv_path):
        return
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    kept = [r for r in rows if r["table_name"] != table_name]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(kept)


def run_unit_tests(table_name: str) -> TestSummary:
    """Run all tests defined in *table_name* and return a TestSummary.

    The table must be a DAX table (or calculated table) in the open Power BI
    model with these columns:
        [Measure]        — name of the measure to test
        [Filters]        — DAX filter expression(s) passed to CALCULATE
        [WithRounding?]  — TRUE/FALSE; if TRUE, rounds actual value to 0 decimals
        [Expected Value] — the value the measure should produce
    """
    tbl = run_dax_query(f"EVALUATE {table_name}")
    tbl.columns = [col.replace(table_name, "") for col in tbl.columns]

    summary = TestSummary()

    for _, row in tbl.iterrows():
        id: int = row[COL_ID]
        measure: str = row[COL_MEASURE]
        filters: str = row[COL_FILTERS]
        with_rounding: bool = row[COL_ROUNDING]
        expected = row[COL_EXPECTED]

        dax_expression = get_dax_measure_expression(measure_name=measure)
        query = f'EVALUATE ROW("Result", CALCULATE({dax_expression},{filters}))'
        try:
            actual = run_dax_query(query)["[Result]"].iloc[0]
        except Exception as exc:
            summary.results.append(
                TestResult(
                    id=id,
                    measure=measure,
                    filters=filters,
                    expected=expected,
                    actual=None,
                    passed=False,
                    dax_query=query,
                    error=str(exc).splitlines()[0],
                )
            )
            continue

        if with_rounding:
            actual = round(actual, 0)

        summary.results.append(
            TestResult(
                id=id,
                measure=measure,
                filters=filters,
                expected=expected,
                actual=actual,
                passed=(actual == expected),
                dax_query=query,
            )
        )

    return summary
