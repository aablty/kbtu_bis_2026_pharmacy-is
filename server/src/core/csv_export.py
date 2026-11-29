"""Shared CSV-export helpers used by MedicineService and OrderService.

shortcut: builds the whole CSV in memory rather than streaming row-by-row -
fine at the row caps each exporter applies for a student project; true
chunked streaming would be the next step at a much larger scale.
"""

import csv
import io

# A cell starting with one of these is treated as a formula by Excel/Sheets
# when the CSV is opened there later - prefixing it with a literal quote
# keeps it as plain text instead.
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def csv_safe(value: str) -> str:
    if value and value[0] in _FORMULA_PREFIXES:
        return f"'{value}"
    return value


def build_csv(header: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()
