# /home/nitesane98/Documents/Sistadim-ERP/src/formatters/table_formatter.py

"""Table formatter for ChatBot-MPA report output."""

from typing import Any, Dict, Iterable


def format_table(
    rows: Iterable[Dict[str, Any]],
    columns: list[str],
) -> str:
    """
    Format list of dictionaries into a simple
    WhatsApp-friendly table.

    Empty rows return an empty string.
    """

    rows = list(rows)

    if not rows:
        return ""

    normalized_columns = [
        str(column).strip()
        for column in columns
        if str(column).strip()
    ]

    if not normalized_columns:
        return ""

    headers = [
        column.replace("_", " ").title()
        for column in normalized_columns
    ]

    lines = [
        " | ".join(headers),
        "-+-".join("-" * len(header) for header in headers),
    ]

    for row in rows:
        values = []

        for column in normalized_columns:
            value = row.get(column, "")

            if value is None:
                value = ""

            values.append(str(value).strip())

        lines.append(" | ".join(values))

    return "\n".join(lines)