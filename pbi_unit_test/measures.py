from __future__ import annotations

import re

import pandas as pd

from .connection import run_dax_query

# Only allow safe characters in measure names to prevent DAX injection.
_SAFE_NAME_RE = re.compile(r"^[\w\s\(\)\[\]\-]+$")


def _validate_measure_name(name: str) -> None:
    if not _SAFE_NAME_RE.match(name):
        raise ValueError(
            f"Measure name contains invalid characters: {name!r}. "
            "Only alphanumeric characters, spaces, hyphens, parentheses, "
            "and brackets are allowed."
        )


def list_dax_measures(measure_name: str | None = None) -> pd.DataFrame:
    """Return a DataFrame of measures, optionally filtered by *measure_name*."""
    if measure_name is not None:
       
        return run_dax_query(
            "SELECT MEASUREGROUP_NAME,MEASURE_NAME,EXPRESSION "
            "FROM $SYSTEM.MDSCHEMA_MEASURES "
            f"WHERE MEASURE_NAME = '{measure_name}'"
        )
    return run_dax_query(
        "SELECT MEASUREGROUP_NAME,MEASURE_NAME,EXPRESSION FROM $SYSTEM.MDSCHEMA_MEASURES"
    )


def get_dax_measure_expression(measure_name: str) -> str:
    """Return the DAX expression string for *measure_name*.

    Raises ValueError if the measure is not found in the model.
    """

    result = run_dax_query(
        "SELECT EXPRESSION FROM $SYSTEM.MDSCHEMA_MEASURES "
        f"WHERE MEASURE_NAME = '{measure_name}'"
    )
    if result.empty:
        raise ValueError(f"Measure '{measure_name}' not found in the model.")
    return result["EXPRESSION"].iloc[0]
