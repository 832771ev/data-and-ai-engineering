"""
Measures for the Streamlit dashboard: the same definitions as the DAX measures in
sql/reporting/README.md, so Streamlit and Power BI show the same numbers.

Pure pandas without Streamlit: the page files only display the results.
"""
import pandas as pd


def ratio(numerator: float, denominator: float) -> float | None:
    """
    Divide like DAX DIVIDE(): None instead of an error when the denominator is 0.

    Args:
        numerator: Value above the line.
        denominator: Value below the line.

    Returns:
        numerator / denominator, or None when the denominator is 0.
    """
    return numerator / denominator if denominator else None


def events(duplicates: pd.DataFrame) -> int:
    """
    Number of loaded rows (DAX: Events = SUM(fact_duplicates[total_rows])).

    Args:
        duplicates: Rows from reporting.fact_duplicates.

    Returns:
        Total number of rows in the period.
    """
    return int(duplicates["total_rows"].sum())


def duplicate_pct(duplicates: pd.DataFrame) -> float | None:
    """
    Share of rows that are a copy of another row (DAX: Duplicate %).

    Args:
        duplicates: Rows from reporting.fact_duplicates.

    Returns:
        duplicate_rows / total_rows, or None without data.
    """
    return ratio(duplicates["duplicate_rows"].sum(), duplicates["total_rows"].sum())


def missing_pct(completeness: pd.DataFrame) -> float | None:
    """
    Share of expected values that were empty (DAX: Missing %).

    Args:
        completeness: Rows from reporting.fact_completeness.

    Returns:
        missing / expected_values, or None without data.
    """
    return ratio(completeness["missing"].sum(), completeness["expected_values"].sum())


def missing_pct_per_hour(completeness: pd.DataFrame) -> pd.DataFrame:
    """
    Missing % per hour, for the trend on the overview page.

    Args:
        completeness: Rows from reporting.fact_completeness.

    Returns:
        One row per event_hour_utc with event_hour_local, missing, expected_values and missing_pct.
    """
    per_hour = (completeness
                .groupby(["event_hour_utc", "event_hour_local"], as_index=False)[["missing", "expected_values"]]
                .sum())
    per_hour["missing_pct"] = per_hour["missing"] / per_hour["expected_values"].where(per_hour["expected_values"] > 0)
    return per_hour


def completeness_matrix(completeness: pd.DataFrame, only_failing: bool = True) -> pd.DataFrame:
    """
    Missing % per event and parameter over the whole period, for the heatmap.

    Args:
        completeness: Rows from reporting.fact_completeness.
        only_failing: Keep only combinations with at least one empty value.

    Returns:
        One row per event_name x parameter with severity, requirement, missing,
        expected_values and missing_pct, sorted from worst to best.
    """
    matrix = (completeness
              .groupby(["event_name", "parameter", "severity", "requirement"], as_index=False)
              [["missing", "expected_values"]]
              .sum())
    matrix["missing_pct"] = matrix["missing"] / matrix["expected_values"].where(matrix["expected_values"] > 0)
    if only_failing:
        matrix = matrix[matrix["missing"] > 0]
    return matrix.sort_values(["missing_pct", "missing"], ascending=False).reset_index(drop=True)


def duplicates_long(duplicates: pd.DataFrame) -> pd.DataFrame:
    """
    Split the rows per hour into unique, exact copies and conflicting copies (for a stacked bar).

    total_rows = unique_events + exact_duplicate_rows + conflicting_duplicate_rows.

    Args:
        duplicates: Rows from reporting.fact_duplicates.

    Returns:
        Long table with event_hour_local, kind (Dutch label), rows and order.
    """
    kinds = {"unique_events": "Uniek",
             "exact_duplicate_rows": "Exacte kopie",
             "conflicting_duplicate_rows": "Conflicterende kopie"}
    long = duplicates.melt(id_vars=["event_hour_local"], value_vars=list(kinds), var_name="column", value_name="rows")
    long["order"] = long["column"].map({column: position for position, column in enumerate(kinds)})
    long["kind"] = long["column"].map(kinds)
    return long.drop(columns="column")
