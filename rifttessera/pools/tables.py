"""F10: read an uploaded CSV or .xlsx file into plain rows of text.

Only cell values are read. Formulas are not calculated (the value Excel last saved is used), and
macros, links and other parts of a workbook are never opened, let alone run. Every limit is
checked before the data is used, and the message names the limit.
"""
from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from xml.parsers import expat

MAX_BYTES = 1024 * 1024            # of the uploaded file
MAX_UNZIPPED = 20 * 1024 * 1024    # of each workbook part that is read
MAX_ELEMENTS = 400_000             # XML elements in each part that is read
MAX_ROWS = 2000
MAX_COLS = 40
MAX_CELL = 500                     # characters
MAX_TEXT = 1_000_000               # characters in all cells; a .csv within MAX_BYTES cannot hold more

LIMITS = {"bytes": MAX_BYTES, "rows": MAX_ROWS, "columns": MAX_COLS, "cell": MAX_CELL}


class TableError(ValueError):
    """The file cannot be read; the message says why."""


class TooLarge(TableError):
    pass


@dataclass(frozen=True)
class Table:
    """`rows[i]` is row i + 1 of the file, blank rows included, so row numbers match the spreadsheet."""
    rows: tuple[tuple[str, ...], ...]
    sheets: tuple[str, ...] = ()
    sheet: str = ""
    notes: tuple[str, ...] = ()


def size_text(n: int) -> str:
    return f"{n // (1024 * 1024)} MB" if n >= 1024 * 1024 else f"{n // 1024} KB"


def check_size(n: int) -> None:
    if n > MAX_BYTES:
        raise TooLarge(f"The file is larger than the {size_text(MAX_BYTES)} limit.")


def read_table(filename: str, data: bytes, sheet: str | None = None) -> Table:
    check_size(len(data))
    ext = posixpath.splitext(filename.lower())[1]
    if ext in (".xlsm", ".xlsb", ".xls", ".xltx", ".xltm", ".ods", ".numbers"):
        raise TableError(f"{ext} files are not supported. Save it as .xlsx or .csv and try again.")
    if ext not in (".csv", ".tsv", ".txt", ".xlsx"):
        raise TableError("Choose a .csv or .xlsx file.")
    if not data.strip():
        raise TableError("The file is empty.")
    table = _read_xlsx(data, sheet) if ext == ".xlsx" else _read_csv(data)
    if not table.rows:
        raise TableError("There are no filled cells in " + (f"sheet {table.sheet!r}." if table.sheet else "the file."))
    return table


def _too_long(cell: str) -> bool:
    """Export may add one apostrophe in front, which does not count."""
    return len(cell) - cell.startswith("'") > MAX_CELL


def _finish(rows: list[list[str]]) -> tuple[tuple[str, ...], ...]:
    """Trim cells and the empty rows and columns at the end, then check the limits."""
    rows = [[c.strip() for c in r] for r in rows]
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((i + 1 for r in rows for i, c in enumerate(r) if c), default=0)
    if len(rows) > MAX_ROWS:
        raise TooLarge(f"The table has {len(rows)} rows; the limit is {MAX_ROWS}.")
    if width > MAX_COLS:
        raise TooLarge(f"The table has {width} columns; the limit is {MAX_COLS}.")
    for n, r in enumerate(rows, 1):
        if any(map(_too_long, r)):
            raise TooLarge(f"A cell in row {n} is longer than the {MAX_CELL} character limit.")
    if sum(len(c) for r in rows for c in r) > MAX_TEXT:  # a workbook can repeat one long text in every cell
        raise TooLarge(f"The table holds more than {MAX_TEXT:,} characters.")
    return tuple(tuple((r + [""] * width)[:width]) for r in rows)


# ---------- CSV ----------

def _read_csv(data: bytes) -> Table:
    notes = []
    if data[:4] == b"PK\x03\x04":
        raise TableError("This is a zip or Excel file, not CSV. Give it its .xlsx name and try again.")
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
        notes.append("The file is not UTF-8. It was read as Windows-1252, so check accented letters.")
    if "\0" in text:
        raise TableError("This does not look like a text file.")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text)))
    except csv.Error as e:
        raise TableError(f"The CSV could not be read: {e}.") from None
    return Table(_finish(rows), notes=tuple(notes))


def _delimiter(text: str) -> str:
    """The separator that gives the same number of cells on the most lines near the top, so a title
    line does not decide it. A comma on a tie."""
    lines = [line for line in text.splitlines() if line.strip()][:20]

    def score(d: str) -> tuple[int, int]:
        counts = Counter(len(r) for r in csv.reader(lines, delimiter=d) if len(r) > 1)
        return max(((lines_like_it, cells) for cells, lines_like_it in counts.items()), default=(0, 0))

    return max(",;\t|", key=score)


# ---------- .xlsx ----------

def _read_xlsx(data: bytes, want: str | None) -> Table:
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise TableError("The workbook is password-protected or in the old .xls format. Save an open copy as .xlsx or .csv.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            sheets = _sheets(z)
            if not sheets:
                raise TableError("The workbook has no worksheets.")
            name = want if want is not None else next(iter(sheets))
            if name not in sheets:
                raise TableError(f"There is no sheet called {name!r}.")
            rows = _sheet_rows(_part(z, sheets[name]), _shared_strings(z), _date_styles(z), _epoch(z))
            return Table(_finish(rows), tuple(sheets), name)
    except (zipfile.BadZipFile, LookupError, expat.ExpatError, NotImplementedError, RuntimeError, EOFError, UnicodeError):
        raise TableError("The file is not a readable .xlsx workbook.") from None
    except TableError:
        raise
    except (ValueError, OSError):
        raise TableError("The file is not a readable .xlsx workbook.") from None
    except Exception as e:
        if type(e).__module__ in ("zlib", "lzma", "_lzma"):  # damaged compressed data
            raise TableError("The file is not a readable .xlsx workbook.") from None
        raise


def _part(z: zipfile.ZipFile, name: str) -> bytes:
    info = z.getinfo(name)
    # Workbooks only use these two. Python unpacks the others whole, whatever the limit below says.
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise TableError("The file is not a readable .xlsx workbook.")
    if info.file_size > MAX_UNZIPPED:
        raise TooLarge(f"The workbook unpacks to more than the {size_text(MAX_UNZIPPED)} limit.")
    with z.open(name) as f:
        out = f.read(MAX_UNZIPPED + 1)
    if len(out) > MAX_UNZIPPED:
        raise TooLarge(f"The workbook unpacks to more than the {size_text(MAX_UNZIPPED)} limit.")
    return out


def _parse(xml: bytes, start=None, end=None, text=None) -> None:
    """Stream XML through callbacks that get names without their namespace. Document types are
    refused, because spreadsheets have none and they allow entity tricks."""
    p = expat.ParserCreate()

    def no_doctype(*_):
        raise TableError("The file is not a readable .xlsx workbook.")

    p.StartDoctypeDeclHandler = no_doctype
    p.buffer_text = True
    local = lambda n: n.rsplit(":", 1)[-1]  # noqa: E731
    count = 0

    def element(name, attrs):
        nonlocal count
        count += 1
        if count > MAX_ELEMENTS:
            raise TooLarge(f"The workbook has more than {MAX_ELEMENTS:,} cells and settings to read. Copy the pool table to a new file.")
        if start:
            start(local(name), {local(k): v for k, v in attrs.items()})

    p.StartElementHandler = element
    if end:
        p.EndElementHandler = lambda n: end(local(n))
    if text:
        p.CharacterDataHandler = text
    p.Parse(xml, True)


def _sheets(z: zipfile.ZipFile) -> dict[str, str]:
    """Worksheet name -> its part in the file, in tab order. Chart sheets are left out."""
    targets: dict[str, str] = {}

    def rel(tag, a):
        if tag == "Relationship" and a.get("Type", "").endswith("/worksheet") and a.get("TargetMode") != "External":
            t = a["Target"]
            targets[a["Id"]] = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join("xl", t))

    _parse(_part(z, "xl/_rels/workbook.xml.rels"), rel)
    out: dict[str, str] = {}

    def sheet(tag, a):
        if tag == "sheet" and a.get("id") in targets:
            out[a["name"]] = targets[a["id"]]

    _parse(_part(z, "xl/workbook.xml"), sheet)
    return out


def _epoch(z: zipfile.ZipFile) -> date:
    """Day 0 of the workbook's dates. Old Mac workbooks count from 1904."""
    old = []

    def start(tag, a):
        if tag == "workbookPr" and a.get("date1904") in ("1", "true"):
            old.append(True)

    _parse(_part(z, "xl/workbook.xml"), start)
    return date(1904, 1, 1) if old else date(1899, 12, 30)


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out: list[str] = []
    buf: list[str] = []
    at = {"t": False, "phonetic": False}

    def start(tag, _a):
        if tag == "si":
            buf.clear()
        elif tag == "rPh":
            at["phonetic"] = True
        elif tag == "t":
            at["t"] = not at["phonetic"]

    def end(tag):
        if tag == "si":
            out.append("".join(buf))
        elif tag == "rPh":
            at["phonetic"] = False
        elif tag == "t":
            at["t"] = False

    _parse(_part(z, "xl/sharedStrings.xml"), start, end, lambda s: buf.append(s) if at["t"] else None)
    return out


def _column(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _date_styles(z: zipfile.ZipFile) -> set[int]:
    """Cell styles that show a number as a date. The cell itself only holds a day count."""
    if "xl/styles.xml" not in z.namelist():
        return set()
    custom: dict[str, str] = {}
    formats: list[str] = []
    at = {"xfs": False}

    def start(tag, a):
        if tag == "numFmt":
            custom[a.get("numFmtId", "")] = a.get("formatCode", "")
        elif tag == "cellXfs":
            at["xfs"] = True
        elif tag == "xf" and at["xfs"]:
            formats.append(a.get("numFmtId", "0"))

    def end(tag):
        if tag == "cellXfs":
            at["xfs"] = False

    _parse(_part(z, "xl/styles.xml"), start, end)
    built_in = {str(n) for n in (*range(14, 18), 22)}
    # Look for a day or year outside quoted text, escapes and [colour] parts.
    dates = {k for k, code in custom.items() if re.search("[dy]", re.sub(r'"[^"]*"|\\.|\[[^]]*]', "", code.lower()))}
    return {i for i, f in enumerate(formats) if f in built_in | dates}


def _sheet_rows(xml: bytes, shared: list[str], date_styles: set[int], epoch: date) -> list[list[str]]:
    cells: dict[int, dict[int, str]] = {}
    merges: list[tuple[int, int, int]] = []  # column, first row, last row
    at: dict[str, Any] = {"row": 0, "col": -1, "type": "", "style": "", "read": False}
    buf: list[str] = []

    def start(tag, a):
        if tag == "row":
            at["row"] = int(a["r"]) if "r" in a else at["row"] + 1
            at["col"] = -1
        elif tag == "c":
            m = re.fullmatch(r"([A-Z]{1,3})\d+", a.get("r", ""))
            at["col"] = _column(m[1]) if m else at["col"] + 1
            at["type"], at["style"] = a.get("t", ""), a.get("s", "")
            buf.clear()
        elif tag in ("v", "t"):
            at["read"] = True
        elif tag == "mergeCell":
            m = re.fullmatch(r"([A-Z]{1,3})(\d{1,7}):[A-Z]{1,3}(\d{1,7})", a.get("ref", ""))
            if m and m[2] != m[3]:
                merges.append((_column(m[1]), int(m[2]), int(m[3])))

    def end(tag):
        if tag in ("v", "t"):
            at["read"] = False
        elif tag == "c":
            value = "".join(buf)
            if at["type"] == "s" and value:
                value = shared[int(value)]
            if _too_long(value):  # before anything copies it
                raise TooLarge(f"A cell in row {at['row']} is longer than the {MAX_CELL} character limit.")
            if at["type"] == "e":
                value = ""  # an error such as #REF!
            elif at["type"] in ("", "n") and value:
                value = (_date(value, epoch) if at["style"].isdecimal() and int(at["style"]) in date_styles else None) or _number(value)
            if value.strip():
                if at["row"] > MAX_ROWS:
                    raise TooLarge(f"The table has a filled cell in row {at['row']}; the limit is {MAX_ROWS} rows.")
                if at["col"] >= MAX_COLS:
                    raise TooLarge(f"The table has {at['col'] + 1} columns; the limit is {MAX_COLS}.")
                cells.setdefault(at["row"], {})[at["col"]] = value

    _parse(xml, start, end, lambda s: buf.append(s) if at["read"] else None)
    if not cells:
        return []
    # A name merged down over several rows belongs to each of them. Merged titles across columns stay one cell.
    for col, first, last in merges[:MAX_ROWS]:
        merged = cells.get(first, {}).get(col)
        if merged:
            for n in range(first + 1, last + 1):
                if n > MAX_ROWS:
                    break
                if n in cells:
                    cells[n].setdefault(col, merged)
    width = max(max(r) for r in cells.values()) + 1
    return [[cells.get(n, {}).get(c, "") for c in range(width)] for n in range(1, max(cells) + 1)]


def _number(value: str) -> str:
    """12.0 -> 12, and 0.56999999999999995 -> 0.57."""
    x = float(value)
    return str(int(x)) if x.is_integer() and abs(x) < 1e15 else f"{x:.15g}"


def _date(value: str, epoch: date) -> str | None:
    try:
        return (epoch + timedelta(days=int(float(value)))).isoformat()
    except (OverflowError, ValueError):
        return None
