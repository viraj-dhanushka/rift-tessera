"""F10 pool import and editor: files, unknown values, edits and export."""
from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

import app.main as web
from rifttessera.data.champions import load_champions
from rifttessera.pools import tables
from rifttessera.pools.importer import (SKIP, changes, export_csv, guess_header, guess_mapping, merge_entries, ordered,
                                        preview_import, suggest)
from rifttessera.series.models import ROLES, Player, PoolEntry, Team, Tier

CHAMPS = load_champions()
TEAM = Team("T", tuple(Player(n, r) for n, r in zip(("Ann", "Bo", "Cy", "Dee", "Eve"), ROLES)))
MAP = {"player": 0, "role": 1, "champion": 2, "tier": 3, "note": 4, "games": 5, "win_rate": 6}
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def xlsx(sheets: dict[str, str], shared: str = "", extra: dict[str, bytes] | None = None, after: str = "") -> bytes:
    """A workbook laid out the way Excel writes one. `sheets` maps a name to its <sheetData> content."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        tabs = "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1))
        z.writestr("xl/workbook.xml", f'<?xml version="1.0"?><workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>{tabs}</sheets></workbook>')
        rels = "".join(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{rels}</Relationships>")
        for i, data in enumerate(sheets.values(), 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", f'<worksheet xmlns="{NS}"><sheetData>{data}</sheetData>{after}</worksheet>')
        if shared:
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{NS}">{shared}</sst>')
        for name, content in (extra or {}).items():
            z.writestr(name, content)
    return buf.getvalue()


def inline(row: int, *cells: str) -> str:
    return f'<row r="{row}">' + "".join(
        f'<c r="{chr(65 + i)}{row}" t="inlineStr"><is><t>{escape(c)}</t></is></c>' for i, c in enumerate(cells) if c) + "</row>"


# ---------- reading files ----------

@pytest.mark.parametrize("text", [
    "player,champion,tier\nAnn,Aatrox,comfort\n", "player;champion;tier\r\nAnn;Aatrox;comfort\r\n",
    "player\tchampion\ttier\nAnn\tAatrox\tcomfort", "\ufeffplayer,champion,tier\nAnn,Aatrox,comfort,,\n\n,,\n"])
def test_csv_separators_and_blank_ends(text):
    t = tables.read_table("p.csv", text.encode())
    assert t.rows == (("player", "champion", "tier"), ("Ann", "Aatrox", "comfort"))


def test_csv_quoted_cells_blank_rows_and_encodings():
    t = tables.read_table("p.csv", b'a,b\n\n"x, y","two\nlines"\nlast,1\n')
    assert t.rows == (("a", "b"), ("", ""), ("x, y", "two\nlines"), ("last", "1"))  # row numbers as a spreadsheet shows them
    assert tables.read_table("p.csv", "Zoé,b".encode("utf-16")).rows == (("Zoé", "b"),)
    old = tables.read_table("p.csv", "Zoé,b".encode("cp1252"))
    assert old.rows == (("Zoé", "b"),) and "Windows-1252" in old.notes[0]


def test_xlsx_cell_kinds():
    shared = "<si><t>Ann</t></si><si><r><t>Aat</t></r><r><t>rox</t></r><rPh sb='0' eb='1'><t>phonetic</t></rPh></si>"
    data = ('<row r="2"><c r="A2" t="s"><v>0</v></c><c r="C2" t="s"><v>1</v></c>'
            '<c r="D2"><f>1+11</f><v>12.0</v></c><c r="E2"><v>0.56999999999999995</v></c>'
            '<c r="F2" t="str"><f>"com"&amp;"fort"</f><v>comfort</v></c><c r="G2" t="e"><v>#REF!</v></c></row>')
    t = tables.read_table("P.XLSX", xlsx({"Pool": data, "Other": inline(1, "x")}, shared))
    assert t.sheets == ("Pool", "Other") and t.sheet == "Pool"
    assert t.rows == (("",) * 6, ("Ann", "", "Aatrox", "12", "0.57", "comfort"))  # row 1 is blank but still counts
    assert tables.read_table("p.xlsx", xlsx({"Pool": data, "Other": inline(1, "x")}, shared), "Other").rows == (("x",),)


def test_macros_are_never_opened():
    book = xlsx({"S": inline(1, "Ann", "Aatrox")}, extra={"xl/vbaProject.bin": b"\xff not a real project"})
    assert tables.read_table("p.xlsx", book).rows == (("Ann", "Aatrox"),)
    with pytest.raises(tables.TableError, match="xlsm files are not supported"):
        tables.read_table("p.xlsm", book)


def test_limits_are_named():
    with pytest.raises(tables.TooLarge, match="1 MB limit"):
        tables.read_table("p.csv", b"x" * (tables.MAX_BYTES + 1))
    with pytest.raises(tables.TooLarge, match=f"limit is {tables.MAX_ROWS}"):
        tables.read_table("p.csv", b"x\n" * (tables.MAX_ROWS + 1))
    with pytest.raises(tables.TooLarge, match=f"limit is {tables.MAX_COLS}"):
        tables.read_table("p.csv", b"x," * tables.MAX_COLS + b"x")
    with pytest.raises(tables.TooLarge, match=f"{tables.MAX_TEXT:,} characters"):  # one long text repeated in every cell
        row = [f'<c t="s" r="{chr(65 + i)}{{r}}"><v>0</v></c>' for i in range(26)]
        tables.read_table("p.xlsx", xlsx({"S": "".join(f'<row r="{r}">{"".join(row).format(r=r)}</row>' for r in range(1, 100))},
                                         shared=f"<si><t>{'x' * tables.MAX_CELL}</t></si>"))
    with pytest.raises(tables.TooLarge, match=f"{tables.MAX_CELL} character"):
        tables.read_table("p.csv", b"x" * (tables.MAX_CELL + 1))
    with pytest.raises(tables.TooLarge, match="row 1048576"):
        tables.read_table("p.xlsx", xlsx({"S": inline(1048576, "x")}))
    bomb = xlsx({"S": inline(1, "x") + " " * (tables.MAX_UNZIPPED + 1)})
    assert len(bomb) < tables.MAX_BYTES
    with pytest.raises(tables.TooLarge, match="unpacks to more than the 20 MB limit"):
        tables.read_table("p.xlsx", bomb)


def test_unreadable_files_get_a_reason():
    good = xlsx({"S": inline(1, "x")})
    doctype = io.BytesIO(good)
    with zipfile.ZipFile(doctype, "a") as z:
        z.writestr("xl/sharedStrings.xml", '<!DOCTYPE s [<!ENTITY a "aaaa">]><sst><si><t>&a;</t></si></sst>')
    bad_index = xlsx({"S": '<row r="1"><c r="A1" t="s"><v>7</v></c></row>'})
    codec = xlsx({"S": ""}, extra={"xl/sharedStrings.xml": b'<?xml version="1.0" encoding="foo"?><sst/>'})
    for name, data in [("p.xlsx", codec), ("p.xlsx", b"PK\x03\x04 broken"), ("p.xlsx", good[:-30]), ("p.xlsx", b"hello"), ("p.xlsx", doctype.getvalue()),
                       ("p.xlsx", bad_index), ("p.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1 old"), ("p.csv", good), ("p.csv", b"\0\0"),
                       ("p.csv", b""), ("p.csv", b" \n ,,\n"), ("p.pdf", b"x"), ("p", b"x"), ("p.xlsx", xlsx({"S": ""}))]:
        with pytest.raises(tables.TableError):
            tables.read_table(name, data)


@settings(max_examples=150, deadline=None)
@given(st.binary(max_size=300), st.sampled_from(["p.csv", "p.xlsx"]))
def test_random_bytes_never_crash(data, name):
    try:
        tables.read_table(name, data)
    except tables.TableError:
        pass


@settings(max_examples=60, deadline=None)
@given(st.integers(0, 2000), st.integers(0, 255))
def test_damaged_workbooks_never_crash(at, byte):
    good = bytearray(xlsx({"S": inline(1, "Ann", "Aatrox")}, "<si><t>x</t></si>"))
    good[at % len(good)] = byte
    try:
        tables.read_table("p.xlsx", bytes(good))
    except tables.TableError:
        pass


@pytest.mark.parametrize("title", ["Spring pools", "Pools, winter 2026", "Pools;;"])
@pytest.mark.parametrize("sep", ";\t")
def test_title_line_does_not_decide_the_separator(title, sep):
    text = f"{title}\nplayer;champion;note\nAnn;Ashe;a, b\nBo;Vi;c, d\n".replace(";", sep)
    assert tables.read_table("p.csv", text.encode()).rows[2] == ("Ann", "Ashe", "a, b")


def test_merged_names_belong_to_every_row():
    data = "".join(inline(n, p, c) for n, p, c in ((1, "Title", ""), (2, "Ann", "Ashe"), (3, "", "Vi"), (4, "Bo", "Jax"), (5, "", "Zed")))
    book = xlsx({"S": data}, after='<mergeCells><mergeCell ref="A1:B1"/><mergeCell ref="A2:A3"/><mergeCell ref="A4:A1048576"/></mergeCells>')
    assert tables.read_table("p.xlsx", book).rows == (("Title", ""), ("Ann", "Ashe"), ("Ann", "Vi"), ("Bo", "Jax"), ("Bo", "Zed"))


def test_dates_and_long_numbers():
    styles = (f'<styleSheet xmlns="{NS}"><numFmts><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="0 &quot;days&quot;"/></numFmts>'
              '<cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>')
    data = '<row r="1">' + "".join(f'<c r="{c}1" s="{s}"><v>{v}</v></c>' for c, s, v in (
        ("A", 0, 46357), ("B", 1, 46357), ("C", 2, 46357.5), ("D", 3, 5), ("E", 0, 123456789012), ("F", 0, 1234567.8912))) + "</row>"
    rows = tables.read_table("p.xlsx", xlsx({"S": data}, extra={"xl/styles.xml": styles})).rows
    assert rows == (("46357", "2026-12-01", "2026-12-01", "5", "123456789012", "1234567.8912"),)


def test_small_files_cannot_use_up_memory_or_time():
    import tracemalloc
    many = "".join(f'<c r="A{n}" t="s"><v>0</v></c>' for n in range(1, 401))
    shared_bomb = xlsx({"S": f'<row r="1">{many}</row>'}, "<si><t> " + "a" * 1_000_000 + "</t></si>")
    buf = io.BytesIO(xlsx({}))
    with zipfile.ZipFile(buf, "a", zipfile.ZIP_BZIP2) as z:
        z.writestr("xl/sharedStrings.xml", b" " * 50_000_000)
    cells = xlsx({"S": '<row r="1">' + "<c/>" * (tables.MAX_ELEMENTS + 1) + "</row>"})
    bzip = buf.getvalue()
    for data in (shared_bomb, cells):
        assert len(data) < 50_000
        tracemalloc.start()
        with pytest.raises(tables.TooLarge):
            tables.read_table("p.xlsx", data)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert peak < 40_000_000
    with zipfile.ZipFile(io.BytesIO(bzip)) as z, pytest.raises(tables.TableError, match="not a readable"):
        tables._part(z, "xl/sharedStrings.xml")


# ---------- layout and values ----------

def test_header_and_columns_are_found():
    assert guess_mapping(["Lane", "Champ", "IGN", "Comments", "WR", "GP", "Champion"]) == {
        "role": 0, "champion": 1, "player": 2, "note": 3, "win_rate": 4, "games": 5}
    assert guess_header([["Spring pools"], [""], ["Player", "Champion"], ["Ann", "Ashe"]], CHAMPS) == 3
    assert guess_header([["Ann", "Ashe", "comfort"]], CHAMPS) == 0
    assert guess_header([["Champions", ""], ["Player", "Champion"]], CHAMPS) == 2
    assert guess_mapping(["Win", "Loss", "Wins"]) == {}  # counts, not rates
    assert [guess_mapping([x]) for x in ("Win %", "Wins%", "WR%", "Win rate")] == [{"win_rate": 0}] * 4


def _row(*cells):
    return list(cells) + [""] * (7 - len(cells))


def _preview(*rows, fixes=None, header=0):
    return preview_import([_row(*r) for r in rows], header, MAP, TEAM, CHAMPS, fixes)


def test_unmatched_champions_are_listed_with_row_numbers():
    p = _preview(("Player", "Role", "Champion", "Tier"), ("Ann", "top", "Aatrok", "comfort"), ("Bo", "", "Vi", "playable"),
                 ("Cy", "", "Aatrok", "comfort"), ("Dee", "", "Zzz", "comfort"), header=1)
    assert [(i.field, i.value, i.rows) for i in p.issues] == [("champion", "Aatrok", (2, 4)), ("champion", "Zzz", (5,))]
    assert p.issues[0].options[0] == "Aatrox" and p.issues[1].options == ()
    assert p.open_issues == 2 and [r.status for r in p.rows] == ["unresolved", "ok", "unresolved", "unresolved"]
    assert [e.champion for e in p.entries] == ["Vi"]
    fixed = _preview(("Ann", "", "Aatrok", "comfort"), ("Dee", "", "Zzz", "comfort"), fixes={"champion": {"Aatrok": "Aatrox", "Zzz": SKIP}})
    assert fixed.open_issues == 0 and [r.status for r in fixed.rows] == ["ok", "skipped"]
    assert _preview(("Ann", "", "Zzz", "comfort"), fixes={"champion": {"Zzz": "Nope"}}).open_issues == 1  # not an answer


def test_suggestions():
    assert suggest("Nunu", CHAMPS)[0] == "Nunu & Willump" and suggest("Mundo", CHAMPS)[0] == "Dr. Mundo"
    assert "Miss Fortune" in suggest("MF", CHAMPS) and suggest("", CHAMPS) == [] and suggest("qqqqqq", CHAMPS) == []


def test_players_by_name_or_role_and_unknown_ones_are_asked_about():
    p = _preview((" ANN ", "", "Aatrox", "comfort"), ("", "ADC", "Ashe", "Comfort"), ("Zed", "Mid", "Ahri", "comfort"), ("", "coach", "Vi", "comfort"))
    assert [e.player for e in p.entries] == ["Ann", "Dee"]
    assert [(i.field, i.options) for i in p.issues] == [("player", ("Cy",)), ("player", ())]  # suggested, not assumed
    p = _preview(("Zed", "Mid", "Ahri", "comfort"), fixes={"player": {"Zed": "Cy"}})
    assert p.entries == (PoolEntry("Cy", "Ahri", Tier.COMFORT, source="import"),)
    p = _preview(("Ann", "mid", "Aatrox", "comfort"))
    assert p.entries[0].player == "Ann" and "kept as top" in p.rows[0].messages[0]


def test_blank_players_are_asked_about_per_group():
    rows = [("Ann", "", "Aatrox", "comfort"), ("", "", "Gnar", "comfort"), ("Bo", "", ""), ("", "", "Vi", "comfort"), ("", "", "Lee Sin", "comfort")]
    p = _preview(*rows)
    assert [(i.rows, i.options) for i in p.issues] == [((2,), ("Ann",)), ((4, 5), ("Bo",))]
    p = _preview(*rows, fixes={"player": {i.value: i.options[0] for i in p.issues}})
    assert [(e.player, e.champion) for e in p.entries] == [("Ann", "Aatrox"), ("Ann", "Gnar"), ("Bo", "Vi"), ("Bo", "Lee Sin")]


def test_blank_players_below_a_role_belong_to_that_role():
    p = _preview(("Ann", "top", "Aatrox", "comfort"), ("", "", "Gnar", "comfort"), ("", "jungle", "Vi", "comfort"), ("", "", "Lee Sin", "comfort"),
                 ("", "Mid"), ("", "", "Ahri", "comfort"))
    assert [(i.rows, i.options) for i in p.issues] == [((2,), ("Ann",)), ((4,), ("Bo",)), ((6,), ("Cy",))]


def test_a_row_left_out_needs_no_more_answers():
    p = _preview(("Zed99", "", "Zzz", "comfort"), fixes={"champion": {"Zzz": SKIP}})
    assert p.open_issues == 0 and len(p.issues) == 2
    p = _preview(("Zed99", "", "Zzz", "comfort"), ("Zed99", "", "Vi", "comfort"), fixes={"champion": {"Zzz": SKIP}})
    assert p.open_issues == 1


def test_unknown_tiers_are_asked_about_once_per_value():
    p = _preview(("Ann", "", "Aatrox", "A"), ("Ann", "", "Gnar", "A"), ("Ann", "", "Jax", ""))
    assert [(i.value, i.rows) for i in p.issues] == [("A", (1, 2)), ("", (3,))]
    p = _preview(("Ann", "", "Aatrox", "A"), ("Ann", "", "Jax", ""), fixes={"tier": {"A": "comfort", "": "emergency"}})
    assert [e.tier for e in p.entries] == [Tier.COMFORT, Tier.EMERGENCY]


def test_no_row_disappears():
    p = _preview(("Ann", "", "Aatrox", "comfort"), ("ann", "", "aatrox", "playable"), ("Bo", ""), ("", ""))
    assert [(r.row, r.status) for r in p.rows] == [(1, "ok"), (2, "skipped"), (3, "skipped")]
    assert "already has Aatrox in row 1" in p.rows[1].messages[0] and "no champion" in p.rows[2].messages[0]


@pytest.mark.parametrize("games, rate, want, said", [
    ("20", "62%", (20, 0.62), ""), ("20", "0.62", (20, 0.62), ""), ("20", "62", (20, 0.62), ""), ("20", "62,5 %", (20, 0.625), ""),
    ("20", "0.5%", (20, 0.005), ""), ("", "62%", (None, None), "needs the number of games"), ("0", "62%", (0, None), "needs the number"),
    ("20", "good", (20, None), "not a percentage"), ("20", "nan", (20, None), "not a percentage"), ("20", "140%", (20, None), "not a percentage"),
    ("many", "62%", (None, None), "not a whole number"), ("2.5", "", (None, None), "not a whole number"), ("inf", "", (None, None), "not a whole")])
def test_win_rate_only_with_games(games, rate, want, said):
    r = _preview(("Ann", "", "Aatrox", "comfort", "", games, rate)).rows[0]
    assert (r.entry.games, r.entry.win_rate) == want
    assert said in " ".join(r.messages) and bool(r.messages) == bool(said)


def test_merge_and_replace():
    e = lambda p, c, t="comfort", **k: PoolEntry(p, c, Tier(t), **k)  # noqa: E731
    now = (e("Ann", "Aatrox", games=9, win_rate=0.5, note="old"), e("Ann", "Gnar"), e("Bo", "Vi"))
    new = (e("Ann", "Aatrox", "playable"), e("Ann", "Jax"))
    merged = merge_entries(now, new, "merge", TEAM)
    assert {(x.player, x.champion) for x in merged} == {("Ann", "Aatrox"), ("Ann", "Gnar"), ("Ann", "Jax"), ("Bo", "Vi")}
    assert e("Ann", "Aatrox", "playable", games=9, win_rate=0.5, note="old") in merged  # blanks do not erase
    assert changes(now, merged) == {"added": 1, "removed": 0, "updated": 1}
    derived = (e("Ann", "Aatrox", games=8, win_rate=0.5, note="8 of the last 60 games", source="derived"),)
    more = merge_entries(derived, (e("Ann", "Aatrox", games=200, win_rate=0.5, source="import"),), "merge", TEAM)
    assert (more[0].games, more[0].note) == (200, "")  # not a note that contradicts the count
    by_hand = (e("Ann", "Aatrox", "emergency", games=8, note="8 of the last 60 games", source="manual"),)
    assert merge_entries(by_hand, (e("Ann", "Aatrox", games=200),), "merge", TEAM)[0].note == ""
    assert merge_entries(derived, (e("Ann", "Aatrox", "playable", games=8),), "merge", TEAM)[0].win_rate == 0.5
    same = tuple(PoolEntry(**{**x.__dict__, "source": "import"}) for x in derived)
    assert merge_entries(derived, same, "merge", TEAM) == merge_entries(derived, same, "replace", TEAM) == derived
    assert merge_entries(now, new, "replace", TEAM) == ordered((*new, now[2]), TEAM)


notes = st.text(st.characters(codec="utf-8", exclude_categories=("Cc", "Cs", "Zl", "Zp")), max_size=30).map(str.strip) | st.sampled_from(
    ["=" + "x" * (tables.MAX_CELL - 1), "=1+1", "@me", "-x", "+x", "'=x", "''", "a,b;c", 'say "hi"'])


@settings(max_examples=150, deadline=None)
@given(st.dictionaries(st.tuples(st.sampled_from([p.name for p in TEAM.players]), st.sampled_from(sorted(CHAMPS.names))),
                       st.tuples(st.sampled_from(Tier), notes, st.none() | st.tuples(st.integers(1, 500), st.integers(0, 1000)))
                       , min_size=1, max_size=12))
def test_export_imports_back_unchanged(cells):
    pool = ordered((PoolEntry(p, c, t, g[0] if g else None, g[1] / 1000 if g else None, n, "import")
                    for (p, c), (t, n, g) in cells.items()), TEAM)
    text = export_csv(pool, TEAM)
    rows = tables.read_table("x.csv", ("\ufeff" + text).encode()).rows
    header = guess_header(rows, CHAMPS)
    p = preview_import(rows, header, guess_mapping(rows[0]), TEAM, CHAMPS)
    assert header == 1 and not p.issues and ordered(p.entries, TEAM) == pool
    assert not any(c.startswith(("=", "+", "-", "@")) for r in rows for c in r)  # nothing a spreadsheet would run


# ---------- the app ----------

US = web.DEMO_US


@pytest.fixture(scope="module")
def shared_state():
    return web.AppState(seed=7)


@pytest.fixture()
def state(monkeypatch, shared_state):
    s = shared_state
    s.pools, s.pool_undo = dict(s.data.pools), {}
    monkeypatch.setattr(web, "state", s)
    return s


@pytest.fixture()
def client(state):
    return TestClient(web.app)


def _ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def _pool(client, team=US):
    return _ok(client.get("/api/pools", params={"team": team}))


def test_import_through_the_api(client, state):
    v = _pool(client)
    mid = next(p for p in v["players"] if p["role"] == "mid")
    book = xlsx({"Pools": inline(1, "Champ", "Lane", "Tier") + inline(2, "Ahri", "mid", "comfort") + inline(3, "Asol", "mid", "main")})
    f = _ok(client.post("/api/pools/read", params={"filename": "pools.xlsx"}, content=book))
    assert f["header"] == 1 and f["mapping"] == {"champion": 0, "role": 1, "tier": 2}
    body = {"team": US, "rows": f["rows"], "header": 1, "mapping": f["mapping"], "mode": "replace"}
    p = _ok(client.post("/api/pools/import", json=body))
    assert p["open_issues"] == 2 and not p["applied"] and state.pools == state.data.pools
    refused = client.post("/api/pools/import", json={**body, "apply": True})
    assert refused.status_code == 409 and state.pools == state.data.pools
    body["fixes"] = {"champion": {"Asol": "Aurelion Sol"}, "tier": {"main": "comfort"}}
    p = _ok(client.post("/api/pools/import", json={**body, "apply": True}))
    after = next(x for x in p["pool"]["players"] if x["role"] == "mid")
    assert [(e["champion"], e["tier"], e["source"]) for e in after["entries"]] == [("Ahri", "comfort", "import"), ("Aurelion Sol", "comfort", "import")]
    assert [x for x in p["pool"]["players"] if x["role"] != "mid"] == [x for x in v["players"] if x["role"] != "mid"]
    # The Draft Room shows the new pool, and undo restores the old one.
    room = _ok(client.get("/api/series/demo"))
    row = next(x for t in room["pools"] if t["team"] == US for x in t["players"] if x["player"] == mid["player"])
    assert "Aurelion Sol" in str(row)
    assert _ok(client.post("/api/pools/undo", json={"team": US}))["players"] == v["players"]
    assert client.post("/api/pools/undo", json={"team": US}).status_code == 409


def test_oversized_upload_is_refused_with_the_limit(client):
    r = client.post("/api/pools/read", params={"filename": "p.csv"}, content=b"x" * (tables.MAX_BYTES + 1))
    assert r.status_code == 413 and "1 MB limit" in r.json()["detail"]
    r = client.post("/api/pools/read", params={"filename": "p.xlsm"}, content=b"x")
    assert r.status_code == 422 and ".xlsx" in r.json()["detail"]


def test_hand_edits(client):
    who = _pool(client)["players"][0]
    first = who["entries"][0]
    edit = {"team": US, "player": who["player"], "champion": first["champion"], "tier": "emergency", "note": " tilted "}
    e = next(x for x in _ok(client.post("/api/pools/entry", json=edit))["players"][0]["entries"] if x["champion"] == first["champion"])
    assert e == {**first, "tier": "emergency", "note": "tilted", "source": "manual"}
    # One field at a time leaves the other alone.
    part = {k: edit[k] for k in ("team", "player", "champion")}
    _ok(client.post("/api/pools/entry", json={**part, "tier": "playable"}))
    e = next(x for x in _ok(client.post("/api/pools/entry", json={**part, "note": "ok"}))["players"][0]["entries"] if x["champion"] == first["champion"])
    assert (e["tier"], e["note"]) == ("playable", "ok")
    assert client.post("/api/pools/entry", json={**part, "champion": "Yuumi", "note": "x"}).status_code == 404
    assert client.post("/api/pools/entry", json={**part, "champion": "Yuumi", "new": True}).status_code == 422
    r = client.post("/api/pools/entry", json={**edit, "new": True})
    assert r.status_code == 409 and "already has" in r.json()["detail"]
    r = client.post("/api/pools/entry", json={**edit, "champion": "Aatrok"})
    assert r.status_code == 409 and "Did you mean Aatrox" in r.json()["detail"]
    assert client.post("/api/pools/entry", json={**edit, "player": "Nobody"}).status_code == 404
    gone = {k: edit[k] for k in ("team", "player", "champion")}
    v = _ok(client.post("/api/pools/remove", json=gone))
    assert first["champion"] not in [x["champion"] for x in v["players"][0]["entries"]] and v["can_reset"]
    assert client.post("/api/pools/remove", json=gone).status_code == 404
    assert not _ok(client.post("/api/pools/reset", json={"team": US}))["can_reset"]


def test_adding_then_removing_leaves_nothing_to_reset(client):
    who = _pool(client)["players"][0]["player"]
    body = {"team": US, "player": who, "champion": "Yuumi"}
    assert _ok(client.post("/api/pools/entry", json={**body, "tier": "comfort", "new": True}))["can_reset"]
    assert not _ok(client.post("/api/pools/remove", json=body))["can_reset"]


def test_derived_pools_are_labelled(client):
    v = _ok(client.post("/api/pools/derive", json={"team": US, "window": 20}))
    assert v["sources"] == ["derived"] and v["no_games"] == [] and "last 20 games" in v["rule"]
    for p in v["players"]:
        assert sum(e["games"] for e in p["entries"]) == 20
        assert all(e["win_rate"] is not None and e["games"] for e in p["entries"])


def test_forecast_follows_the_pool(client):
    q = {"us": US, "them": web.DEMO_THEM, "runs": 100}
    before = _ok(client.get("/api/forecast", params=q))
    who = _pool(client)["players"][0]
    for e in who["entries"][:3]:
        _ok(client.post("/api/pools/remove", json={"team": US, "player": who["player"], "champion": e["champion"]}))
    assert _ok(client.get("/api/forecast", params=q)) != before


def test_a_team_typed_in_for_a_series_can_get_a_pool(client, state):
    _ok(client.post("/api/series", json={"id": "new", "format": "bo3", "ruleset": "hard_fearless", "team_a": "A/B Café", "team_b": US}))
    v = _pool(client, "A/B Café")
    assert v["entries"] == 0 and not v["in_data"]
    r = client.post("/api/pools/derive", json={"team": "A/B Café"})
    assert r.status_code == 409 and "No games" in r.json()["detail"]
    _ok(client.post("/api/pools/entry", json={"team": "A/B Café", "player": "A/B Café Top", "champion": "gnar", "tier": "comfort", "new": True}))
    assert next(t for t in _pool(client)["teams"] if t["name"] == "A/B Café")["has_pool"]
    r = client.get("/api/pools/export.csv", params={"team": "A/B Café"})
    assert r.status_code == 200 and r.text.startswith("\ufeffplayer,role,champion,tier,note,games,win_rate,source\r\nA/B Café Top,top,Gnar,comfort,")
    assert "/" not in r.headers["content-disposition"] and "%2F" in r.headers["content-disposition"]
    client.delete("/api/series/new")
    state.pools.pop("A/B Café")
    assert client.get("/api/pools", params={"team": "Nobody"}).status_code == 404


def test_every_page_links_to_pools(client):
    for path in ("/", "/budget", "/scout", "/prep", "/pools"):
        assert 'href="/pools"' in client.get(path).text
