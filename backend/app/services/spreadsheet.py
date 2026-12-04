"""Read and write simple one-sheet Excel files: a header row, then one record per row."""

import zipfile
from datetime import datetime, time
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils.exceptions import InvalidFileException

MAX_ROWS = 2000


class SpreadsheetError(Exception):
    """The file can't be used at all (not .xlsx, missing columns, too many rows...)."""


def _header(value) -> str:
    """'Sale Price ' -> 'sale_price', so headers are forgiving about case and spaces."""
    return str(value or "").strip().lower().replace(" ", "_")


def cell_text(value) -> str | None:
    """Turn any cell into trimmed text, or None if it's empty.

    Excel stores 70 as 70.0; we want "70", not "70.0", so whole floats become ints.
    """
    if value is None:
        return None
    """Turn any cell into trimmed text, or None if it's empty.

    Excel stores 70 as 70.0; we want "70", not "70.0", so whole floats become ints.
    A date cell arrives as a datetime at midnight; we want just "2026-11-30".
    """
    if value is None:
        return None
    if isinstance(value, datetime) and value.time() == time(0):
        value = value.date()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def read_rows(
    content: bytes, columns: tuple[str, ...], required: tuple[str, ...]
) -> list[tuple[int, dict[str, str]]]:
    """Return (excel_row_number, {column: text}) for every non-empty row of the first sheet.

    Columns not in `columns` are ignored. Empty cells are left out of the dict, so
    the schema's defaults apply.
    """
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError):
        raise SpreadsheetError(
            "Could not read this file. Save it as an Excel Workbook (.xlsx) and try again."
        ) from None

    try:
        rows = workbook.worksheets[0].iter_rows(values_only=True, max_col=30)
        headers = [_header(value) for value in next(rows, ())]
        missing = [name for name in required if name not in headers]
        if missing:
            raise SpreadsheetError(f"Missing column(s): {', '.join(missing)}.")

        positions = {name: headers.index(name) for name in columns if name in headers}
        records = []
        for row_number, row in enumerate(rows, start=2):  # row 1 is the header
            record = {}
            for name, position in positions.items():
                text = cell_text(row[position]) if position < len(row) else None
                if text is not None:
                    record[name] = text
            if not record:
                continue  # blank rows are common at the end of a sheet
            if len(records) == MAX_ROWS:
                raise SpreadsheetError(f"Too many rows. Import at most {MAX_ROWS} at a time.")
            records.append((row_number, record))
    finally:
        workbook.close()  # read-only workbooks keep the file open until closed

    if not records:
        raise SpreadsheetError("The sheet has no data rows.")
    return records


def build_template(columns: tuple[str, ...], example: tuple) -> bytes:
    """An .xlsx with a bold header row and one example row, ready to fill in."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(columns)
    sheet.append(example)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = max(14, len(str(cell.value)) + 4)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
