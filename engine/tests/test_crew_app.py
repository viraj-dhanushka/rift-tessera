"""Kiro Crew app checks that need no Crew install (spec kiro-crew-app, design Properties 1 to 8).

Crew itself is not run here. Every Crew step stays "not checked in Crew" until the Owner runs it.
"""
import copy
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "crew-app"
PLUGIN = ROOT / "plugin"
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
BUILD_FILES = ("package.json", "pyproject.toml", "setup.py")
FORBIDDEN_FIELDS = ("setup", "crons", "backend", "ui", "agents")
URL = "https://github.com/viraj-dhanushka/Ghost-in-the-Macro/tree/main/crew-app"
REPO_URL = "https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App"
REPO_INSTALL = "kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro-Crew-App.git --ref main"
SECRET = re.compile(r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY"
                    r"|(?i:api[_-]?key|secret|token|password)\s*[:=]\s*[\"'][^\"']{8,}")
HOME_PATH = re.compile(r"/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\")


def load_manifest() -> dict:
    return json.loads((APP / "app.json").read_text(encoding="utf-8"))


def unsafe_path(p: object) -> bool:
    if not isinstance(p, str) or not p:
        return True
    return p.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:", p)) or ".." in re.split(r"[\\/]", p)


def manifest_problems(m: dict, root: Path) -> list[str]:
    """Problems found in a manifest, checked against the folder it sits in."""
    out = []
    for f in ("name", "version", "displayName", "description"):
        if not isinstance(m.get(f), str) or not m[f].strip():
            out.append(f"missing or empty: {f}")
    if isinstance(m.get("name"), str) and not KEBAB.match(m["name"]):
        out.append("name is not kebab-case")
    if isinstance(m.get("version"), str) and not SEMVER.match(m["version"]):
        out.append("version is not X.Y.Z")
    for field in ("agents", "skills", "sops"):
        for p in m.get(field, []):
            if unsafe_path(p):
                out.append(f"unsafe path in {field}: {p!r}")
                continue
            target = (root / p).resolve()
            if root.resolve() not in target.parents:
                out.append(f"path leaves the app root in {field}: {p!r}")
            elif field == "skills":
                skill = target / "SKILL.md"
                if not skill.is_file() or not skill.read_text(encoding="utf-8").startswith("---\n"):
                    out.append(f"skill without SKILL.md frontmatter: {p!r}")
            elif not target.exists():
                out.append(f"missing file in {field}: {p!r}")
    for f in FORBIDDEN_FIELDS:
        if f in m:
            out.append(f"forbidden field: {f}")
    return out


def app_files() -> list[Path]:
    return sorted(p for p in APP.rglob("*") if p.is_file() or p.is_symlink())


# Feature: kiro-crew-app, Property 1: Required fields (Requirements 1.2, 2.1, 2.2)
def test_manifest_has_the_required_fields():
    m = load_manifest()
    assert manifest_problems(m, APP) == []
    assert m["name"] == "ghost-in-the-macro"
    assert m["version"] == "0.1.0"
    assert m["license"] == "MIT" and m["author"] and m["tags"]
    assert m["minKiroCrewVersion"] == "0.13.0"


def test_each_missing_or_bad_required_field_is_reported():
    base = load_manifest()
    for field in ("name", "version", "displayName", "description"):
        for bad in (None, "", "  ", 3):
            m = copy.deepcopy(base)
            if bad is None:
                del m[field]
            else:
                m[field] = bad
            assert any(field in p for p in manifest_problems(m, APP)), (field, bad)
    for name in ("Ghost", "ghost_in", "-ghost", "ghost--x"):
        m = copy.deepcopy(base)
        m["name"] = name
        assert "name is not kebab-case" in manifest_problems(m, APP)
    for version in ("1", "1.0", "v1.0.0", "1.0.0-beta"):
        m = copy.deepcopy(base)
        m["version"] = version
        assert "version is not X.Y.Z" in manifest_problems(m, APP)


# Feature: kiro-crew-app, Property 2: Paths inside the root (Requirements 1.6, 2.3, 2.4)
def test_every_skill_path_stays_inside_the_app_and_has_frontmatter():
    m = load_manifest()
    assert len(m["skills"]) == 8
    for p in m["skills"]:
        assert not unsafe_path(p)
        assert (APP / p / "SKILL.md").read_text(encoding="utf-8").startswith("---\n")


UNSAFE_PATHS = ["../x", "../../etc/passwd", "/abs/path", "/", "skills/../../x", "skills/..", "..", "C:\\x", "\\x", "", "skills/a/../../../b"]


def test_unsafe_paths_are_always_reported():
    for path in UNSAFE_PATHS:
        m = load_manifest()
        m["skills"] = m["skills"] + [path]
        assert any("path" in p for p in manifest_problems(m, APP)), path


def test_a_skill_path_that_does_not_exist_is_reported():
    m = load_manifest()
    m["skills"] = m["skills"] + ["skills/nope"]
    assert any("SKILL.md" in p for p in manifest_problems(m, APP))


# Feature: kiro-crew-app, Property 3: No symlinks and no build files (Requirements 2.7, 2.8)
def test_app_folder_has_no_symlink_and_no_build_file():
    assert not [p for p in APP.rglob("*") if p.is_symlink()]
    assert not [p for p in APP.rglob("*") if p.name in BUILD_FILES]


# Feature: kiro-crew-app, Property 4: MCP command equality (Requirements 1.5, 2.5)
def test_mcp_command_matches_the_power():
    mine = load_manifest()["mcpServers"]["ghost"]
    theirs = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["ghost"]
    assert mine["command"] == theirs["command"] == "uvx"
    assert mine["args"] == theirs["args"]
    assert list(load_manifest()["mcpServers"]) == ["ghost"]


# Feature: kiro-crew-app, Property 5: Skill copies match (Requirements 1.6, 2.6)
def test_skill_copies_are_identical_to_the_power_skills():
    def tree(base: Path) -> dict[str, bytes]:
        return {str(p.relative_to(base)): p.read_bytes() for p in sorted(base.rglob("*"))
                if p.is_file() and p.name != ".gitkeep"}
    assert tree(APP / "skills") == tree(PLUGIN / "skills")
    mine = sorted(d.name for d in (APP / "skills").iterdir() if d.is_dir())
    theirs = sorted(d.name for d in (PLUGIN / "skills").iterdir() if d.is_dir())
    assert mine == theirs and len(mine) == 8
    assert sorted(Path(p).name for p in load_manifest()["skills"]) == mine


# Feature: kiro-crew-app, Property 6: Forbidden fields (Requirements 1.7, 1.8, 7.4, 7.5)
def test_manifest_declares_none_of_the_forbidden_fields():
    m = load_manifest()
    for f in FORBIDDEN_FIELDS:
        assert f not in m
    for f in ("platform", "openCommand", "permissions"):
        assert f not in m
    assert m["dependencies"] == {"commands": ["uv"]}
    for f in FORBIDDEN_FIELDS:
        bad = copy.deepcopy(m)
        bad[f] = {}
        assert f"forbidden field: {f}" in manifest_problems(bad, APP)


# Feature: kiro-crew-app, Property 7: No secrets or absolute paths (Requirements 1.10, 7.3, 7.6)
def test_app_files_hold_no_secret_and_no_home_folder_path():
    for p in app_files():
        text = p.read_text(encoding="utf-8")
        assert not SECRET.search(text), p
        assert not HOME_PATH.search(text), p


# Feature: kiro-crew-app, Property 8: Honest wording (Requirements 4.5, 4.7, 6.2 to 6.5)
def test_readme_says_what_was_not_checked():
    text = (APP / "README.md").read_text(encoding="utf-8")
    assert "is not in the Crew App Store" in text
    assert "not checked in Crew" in text
    assert "no UI page, no backend process, no cron job" in text
    for need in ("uv", "LibreOffice", "0.13.0"):
        assert need in text
    assert "approve a Ghost tool" in text and "10 minutes" in text
    assert "kirocrew app install https://github.com/viraj-dhanushka/Ghost-in-the-Macro.git --ref main --subdirectory crew-app" in text
    assert REPO_URL in text and REPO_INSTALL in text


def test_devpost_text_is_short_honest_and_starts_with_the_url():
    text = (APP / "DEVPOST.md").read_text(encoding="utf-8")
    assert text.startswith(REPO_URL + "\n")
    assert len(text.split()) <= 150
    assert "crew-app/" in text
    assert "not in the Crew App Store" in text
    assert "Kiro Crew 0.14.1" in text and "3 December 2026" in text and "F-001" in text
    assert "14 tools" in text and "eight skills" in text
    assert "Not checked in Crew" in text
    assert REPO_INSTALL in text


def test_main_readme_has_the_crew_app_section():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Kiro Crew app" in text
    section = text.split("## Kiro Crew app", 1)[1].split("\n## ", 1)[0]
    assert URL in section
    assert REPO_URL in section
    assert "--subdirectory crew-app" in section
    assert "not in the Crew App Store" in section
    assert "Not checked in Crew" in section


def test_the_app_folder_carries_the_repository_licence():
    assert (APP / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
