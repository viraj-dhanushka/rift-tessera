"""The animated Halloween background: seven decorative layers at the end of web/static/style.css.

Plain checks on the stylesheet text (and, for one test, the templates). The block was appended after the existing
rules, so some selectors appear twice: the theme token blocks near the top (``--bg``, ``--text`` ...) and the new
blocks that hold the ``--haunt-*`` names. Each test says which one it reads. No browser and no LibreOffice.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
CSS = (WEB / "static" / "style.css").read_text(encoding="utf-8")
TEMPLATES = sorted((WEB / "templates").glob("*.html"))

LAYERS = ["html::before", "html::after", "body::before", "body::after", "main::before", "main::after",
          ".site-header::before"]
WIDE_ONLY = ["main::before", "main::after", ".site-header::before"]
REDUCED = "@media (prefers-reduced-motion: no-preference)"
WIDE = "@media (min-width: 80rem)"
PRINT = "@media print, (forced-colors: active)"
LIGHT_SCHEME = "@media (prefers-color-scheme: light)"


# ---------------------------------------------------------------------------------------------- a small CSS reader
def _strip_comments(text: str) -> str:
    """Remove /* ... */ comments, leaving quoted strings (which may hold '/*') alone."""
    out, i, quote = [], 0, None
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\":
                out.append(text[i + 1:i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            assert end != -1, "unclosed comment"
            i = end + 2
            continue
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class Node:
    def __init__(self, prelude: str, start: int, parent: "Node | None"):
        self.prelude = " ".join(prelude.split())
        self.start = start
        self.parent = parent
        self.own: list[str] = []  # this node's own text, without the text of nested rules
        self.children: list[Node] = []

    def ancestors(self):
        n = self.parent
        while n is not None:
            yield n
            n = n.parent

    def inside(self, prelude: str) -> bool:
        return any(a.prelude == prelude for a in self.ancestors())

    def selectors(self) -> list[str]:
        return [" ".join(s.split()) for s in self.prelude.split(",")]

    def decls(self) -> list[tuple[str, str]]:
        return [d for d in (_split_decl(x) for x in _split_top("".join(self.own), ";")) if d]


def _split_top(text: str, sep: str) -> list[str]:
    """Split on ``sep`` outside quotes and brackets."""
    parts, cur, depth, quote, i = [], [], 0, None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def _split_decl(text: str):
    if ":" not in text or not text.strip():
        return None
    name, value = text.split(":", 1)
    return name.strip(), " ".join(value.split())


def parse(css: str) -> Node:
    """A tree of rules. Braces inside quoted strings are not structure."""
    text = _strip_comments(css)
    root = Node("", 0, None)
    node, seg_start, quote = root, 0, None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "{":
            chunk = text[seg_start:i]
            cut = max(chunk.rfind(";"), -1)
            if cut >= 0:  # declarations before a nested rule belong to the parent
                node.own.append(chunk[:cut + 1])
            child = Node(chunk[cut + 1:], seg_start + cut + 1, node)
            node.children.append(child)
            node, seg_start = child, i + 1
        elif ch == "}":
            node.own.append(text[seg_start:i])
            assert node.parent is not None, "unbalanced }"
            node, seg_start = node.parent, i + 1
    assert node is root and quote is None, "unbalanced braces or quotes"
    return root


def walk(n: Node):
    for c in n.children:
        yield c
        yield from walk(c)


TREE = parse(CSS)
NODES = list(walk(TREE))
NEW_START = _strip_comments(CSS).index("--haunt-")  # the new block begins with the first --haunt- name


def haunt_vars(prelude: str, parent_prelude: str | None = None) -> dict[str, str]:
    """The --haunt-* names of the one new block with this selector (and this parent @media, if given)."""
    hits = [n for n in NODES if n.prelude == prelude and "--haunt-" in "".join(n.own)
            and (n.parent.prelude if n.parent else "") == (parent_prelude or "")]
    assert len(hits) == 1, (prelude, len(hits))
    return {k: v for k, v in hits[0].decls() if k.startswith("--haunt-")}


def token_vars(prelude: str) -> dict[str, str]:
    """The first block with this selector: the theme tokens, read as tests/test_web_accessibility.py reads them."""
    m = re.search(prelude + r"\s*\{(.*?)\}", CSS, re.S | re.M)
    assert m, prelude
    return dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})", m.group(1)))


# --------------------------------------------------------------------------------------------- colour and contrast
# Luminance and contrast as in tests/test_web_accessibility.py, here on 0-255 channels.
def _lum(rgb):
    ch = [c / 255 for c in rgb]
    ch = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def colour(value: str):
    """(r, g, b, alpha) from #rrggbb, rgba(r, g, b, a) or transparent; anything else fails."""
    v = value.strip()
    if v == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    m = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", v)
    if m:
        return tuple(float(int(g, 16)) for g in m.groups()) + (1.0,)
    m = re.fullmatch(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)", v)
    assert m, value
    return tuple(float(g) for g in m.groups()[:3]) + (float(m.group(4)),)


def over(base, layers):
    r, g, b = base
    for lr, lg, lb, a in layers:
        r, g, b = a * lr + (1 - a) * r, a * lg + (1 - a) * g, a * lb + (1 - a) * b
    return (r, g, b)


STACKS = {
    "moon": ["--haunt-moon-dim", "--haunt-halo"],
    "bats": ["--haunt-bat"],
    "bats in the halo": ["--haunt-moon-dim", "--haunt-halo", "--haunt-bat"],
    "middle": ["--haunt-horizon", "--haunt-fog"],
    "bottom": ["--haunt-horizon", "--haunt-ground", "--haunt-fog"],
}
TEXT = ("text", "muted", "accent", "link", "error")
SIX = ("--haunt-halo", "--haunt-moon-dim", "--haunt-bat", "--haunt-horizon", "--haunt-fog", "--haunt-ground")


def theme(name: str):
    if name == "dark":
        return token_vars(r"^:root"), haunt_vars(":root")
    return token_vars(r':root\[data-theme="light"\]'), haunt_vars(':root[data-theme="light"]')


def lowest(tokens: dict, haunt: dict):
    """((ratio, token, stack) for text, (ratio, stack) for --border) over every stack."""
    base = colour(tokens["bg"])[:3]
    text_low, border_low = None, None
    for stack, names in STACKS.items():
        bg = over(base, [colour(haunt[n]) for n in names])
        for t in TEXT:
            r = contrast(colour(tokens[t])[:3], bg)
            if text_low is None or r < text_low[0]:
                text_low = (r, t, stack)
        r = contrast(colour(tokens["border"])[:3], bg)
        if border_low is None or r < border_low[0]:
            border_low = (r, stack)
    return text_low, border_low


# ------------------------------------------------------------------------------------------------------- the tests
def test_1_the_seven_layers_are_fixed_empty_and_click_through_with_negative_z_index():
    group = [n for n in NODES if sorted(n.selectors()) == sorted(LAYERS) and n.start >= NEW_START
             and dict(n.decls()).get("content") == '""']
    assert len(group) == 1
    d = dict(group[0].decls())
    assert d["position"] == "fixed" and d["pointer-events"] == "none"
    for layer in LAYERS:  # new block only
        z = [v for n in NODES if n.start >= NEW_START and n.selectors() == [layer]
             for k, v in n.decls() if k == "z-index"]
        assert z, layer
        assert all(int(v) < 0 for v in z), (layer, z)


def test_2_no_template_names_a_haunt_class():
    assert TEMPLATES
    for t in TEMPLATES:
        assert "haunt-" not in t.read_text(encoding="utf-8"), t.name


def test_3_every_animation_and_keyframes_is_inside_the_reduced_motion_guard():
    animations = keyframes = 0
    for n in NODES:  # the whole stylesheet
        if n.prelude.startswith("@keyframes"):
            keyframes += 1
            assert n.inside(REDUCED), n.prelude
        for k, _ in n.decls():
            if k == "animation":
                animations += 1
                assert n.inside(REDUCED), n.prelude
    assert animations >= 10 and keyframes >= 10


def test_4_no_external_requests():
    flat = _strip_comments(CSS)
    urls = [m.start() for m in re.finditer(r"url\(", flat)]
    assert urls
    for i in urls:
        assert re.match(r"""url\(\s*["']?data:""", flat[i:]), flat[i:i + 40]
    for m in re.finditer(r"http", CSS):  # comments included
        assert CSS.startswith("http://www.w3.org/2000/svg", m.start()), CSS[m.start():m.start() + 40]
    blocks = {"dark": haunt_vars(":root"), "light": haunt_vars(':root[data-theme="light"]'),
              "light (scheme)": haunt_vars(":root:not([data-theme])", LIGHT_SCHEME)}
    for name, v in blocks.items():
        assert v["--haunt-web"].startswith('url("data:'), name
    assert blocks["dark"]["--haunt-stars"].startswith('url("data:')
    assert blocks["light"]["--haunt-stars"] == "none" and blocks["light (scheme)"]["--haunt-stars"] == "none"


def test_5_every_theme_defines_the_same_haunt_names_and_the_light_blocks_agree():
    dark = haunt_vars(":root")
    light = haunt_vars(':root[data-theme="light"]')
    scheme = haunt_vars(":root:not([data-theme])", LIGHT_SCHEME)
    assert set(dark) == set(light) == set(scheme) and len(dark) >= 10
    assert light == scheme


def test_6_text_and_border_contrast_over_every_decoration_stack():
    for name in ("dark", "light"):
        tokens, haunt = theme(name)
        for n in SIX:
            colour(haunt[n])  # each of the six is #rrggbb, rgba(...) or transparent
        (t_ratio, t_token, t_stack), (b_ratio, b_stack) = lowest(tokens, haunt)
        print(f"[haunt] {name}: lowest text {t_ratio:.2f} (--{t_token} over {t_stack}); "
              f"lowest border {b_ratio:.2f} (over {b_stack})")
        assert t_ratio >= 4.5, (name, t_ratio, t_token, t_stack)
        assert b_ratio >= 3.0, (name, b_ratio, b_stack)


def _fog_banks():
    rules = [n for n in NODES if n.start >= NEW_START and n.selectors() == ["body::before"]
             and "radial-gradient" in "".join(n.own)]
    assert len(rules) == 1
    banks = re.findall(r"radial-gradient\(ellipse ([0-9.]+)% ([0-9.]+)% at ([0-9.]+)% ([0-9.]+)%, var\(--haunt-fog\), "
                       r"transparent 70%\)", "".join(rules[0].own))
    assert len(banks) == 5
    return [tuple(float(x) for x in b) for b in banks]


def test_7_the_fog_banks_never_overlap():
    banks = _fog_banks()
    steps = [i * 0.25 for i in range(401)]
    for x in steps:
        for y in steps:
            inside = 0
            for rx, ry, cx, cy in banks:
                if math.hypot((x - cx) / rx, (y - cy) / ry) < 0.7:
                    inside += 1
                    if inside > 1:
                        raise AssertionError(f"two fog banks at {x}%, {y}%")


def test_8_the_contrast_check_can_fail():
    tokens, haunt = theme("dark")
    heavy = dict(haunt, **{"--haunt-fog": "rgba(185, 176, 201, .30)"})
    (t_ratio, *_), (b_ratio, _) = lowest(tokens, heavy)
    print(f"[haunt] dark with heavy fog: lowest text {t_ratio:.2f}; lowest border {b_ratio:.2f}")
    assert t_ratio < 4.5 and b_ratio < 3.0


def test_9_the_wide_screen_shapes_appear_only_at_80rem_and_wider():
    found = {"moon": 0, "web": 0, "block": 0}
    for n in NODES:  # whole stylesheet, each rule's own declarations only
        own = "".join(n.own)
        if re.search(r"var\(--haunt-moon\)", own):
            found["moon"] += 1
            assert n.inside(WIDE), n.prelude
        if "var(--haunt-web)" in own:
            found["web"] += 1
            assert n.inside(WIDE), n.prelude
        if any(s in WIDE_ONLY for s in n.selectors()) and ("display", "block") in n.decls():
            found["block"] += 1
            assert n.inside(WIDE), n.prelude
    assert found["moon"] and found["web"] and found["block"] == 3
    for layer in WIDE_ONLY:
        outside = [dict(n.decls()).get("display") for n in NODES
                   if layer in n.selectors() and not n.inside(WIDE) and not n.inside(PRINT)
                   and "display" in dict(n.decls())]
        assert outside == ["none"], (layer, outside)


def test_10_print_and_forced_colours_hide_all_seven_layers():
    media = [n for n in NODES if n.prelude == PRINT]
    assert len(media) == 1
    rules = [c for c in media[0].children if sorted(c.selectors()) == sorted(LAYERS)]
    assert len(rules) == 1 and dict(rules[0].decls()).get("display") == "none"
