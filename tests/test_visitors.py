"""Public demo mode: visitors never see or change each other's work."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

SCRIPT = """
import app.main as web
from fastapi.testclient import TestClient
a, b = TestClient(web.app), TestClient(web.app)
assert web.state.data.seed is not None, "public mode must use sample data"
r = a.get("/")
c = r.headers["set-cookie"]
assert "HttpOnly" in c and "SameSite=Lax" in c and "Secure" not in c
assert "set-cookie" not in a.get("/api/series/demo").headers, "a known visitor keeps their cookie"
assert "Secure" in TestClient(web.app, base_url="https://x").get("/").headers["set-cookie"]
first = next(t["champion"] for t in b.get("/api/series/demo").json()["grid"] if t["can_place"])
before = b.get("/api/series/demo").json()
assert a.post("/api/series/demo/place", json={"champion": first}).status_code == 200
assert a.get("/api/series/demo").json() != before
assert b.get("/api/series/demo").json() == before, "one visitor changed another's draft"
team = web.state.data.demo_teams[0]
assert a.post("/api/pools/read?filename=x.csv", content=b"player,champion\\nA,Ahri").status_code == 200
made = [a.post("/api/series/demo/branch", json={"upto_game": 0}).status_code for _ in range(web.MAX_PUBLIC_SERIES)]
assert made.count(200) == web.MAX_PUBLIC_SERIES - 1 and made[-1] == 409
assert len(b.get("/api/series").json()) == 1
assert len(web.state.service.all()) == 1, "the starting copy must stay clean"
kept = len(web.state._states)
for _ in range(5):  # an uptime check: it never sends the cookie back, so nothing is kept for it
    assert TestClient(web.app).get("/api/meta").status_code == 200
assert len(web.state._states) == kept
assert b.get("/api/series/demo").json()["data_source"]["own_copy"] is True
b_place = b.post("/api/series/demo/place", json={"champion": first})
assert b_place.status_code == 200 and b_place.json() != before
assert b.post("/api/restart", json={}).status_code == 200
assert b.get("/api/series/demo").json() == before, "starting again gives the first draft back"
assert len(a.get("/api/series").json()) == web.MAX_PUBLIC_SERIES, "and leaves other visitors alone"
cold = TestClient(web.app)  # its first request already changes something, so that change must be kept
assert cold.post("/api/series/demo/place", json={"champion": first}).status_code == 200
assert cold.get("/api/series/demo").json() != before
bad = TestClient(web.app, cookies={"rt_visitor": "../../x"})
assert "set-cookie" in bad.get("/").headers
kept = list(web.state._states)
for _ in range(3):  # scanners post to addresses that don't exist: a failed request keeps nothing either
    assert TestClient(web.app).post("/wp-login.php", data={"log": "x"}).status_code in (404, 405)
assert list(web.state._states) == kept
odd = TestClient(web.app, headers={"cookie": 'a={"x":1}; rt_visitor=' + "C" * 22})  # another cookie must not hide ours
assert "set-cookie" not in odd.get("/").headers
assert a.post("/api/pools/import", content=b"[" + b" " * (5 * 1024 * 1024)).status_code == 413
r = a.post("/api/pools/import", json={"rows": "secret-text"})
assert r.status_code == 422 and "secret-text" not in r.text, "errors must not send the input back"
print("ok")
"""


def test_public_mode_keeps_visitors_apart():
    env = {**os.environ, "RIFT_PUBLIC": "1", "RIFT_DATA": "grid"}  # asking for GRID data must not win
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-1500:]


def test_the_app_is_not_public_by_default():
    import app.main as web
    from fastapi.testclient import TestClient
    c = TestClient(web.app)
    assert web.PUBLIC is False and c.post("/api/restart", json={}).status_code in (404, 405)
    r = c.get("/api/series/demo")
    assert "set-cookie" not in r.headers and "own_copy" not in r.json()["data_source"]


def test_the_longest_idle_visitor_is_dropped_first():
    from app.visitors import VisitorStates
    made = []
    states = VisitorStates("base", lambda: made.append(1) or object(), limit=2)
    a, _ = states.for_visitor("a"), states.for_visitor("b")
    assert states.for_visitor("a") is a
    states.for_visitor("c")  # drops b
    assert states.for_visitor("a") is a and len(made) == 3
    states.for_visitor("b")
    assert len(made) == 4


def test_a_copy_is_kept_only_when_asked():
    from app.visitors import VisitorStates
    states = VisitorStates("base", object, limit=2)
    a = states.for_visitor("a")
    for i in range(10):
        states.for_visitor(f"passer-by {i}", keep=False)
    assert states.for_visitor("a", keep=False) is a


def test_a_deploy_never_uploads_match_data():
    """The licensed GRID data must stay out of anything sent to a host."""
    root = Path(__file__).parent.parent
    docker = (root / ".dockerignore").read_text().split()
    assert "data" in docker and "**/*.duckdb" in docker
    gcloud = [x for x in (root / ".gcloudignore").read_text().splitlines() if x and not x.startswith("#")]
    assert gcloud[0] == "/*", "leave everything out first, then name what may go"
    assert not any("data" in x for x in gcloud if x.startswith("!"))
    copied = [w for line in (root / "Dockerfile").read_text().splitlines() if line.startswith("COPY") for w in line.split()[1:-1]]
    assert set(copied) == {"pyproject.toml", "README.md", "rifttessera", "app", "mcp_tools"}


def test_the_server_never_hangs_up_before_the_proxy_does():
    """CloudFront reuses a quiet connection for 5 seconds, Caddy for 120. If the app closes it first, a click can fail."""
    root = Path(__file__).parent.parent
    for file, proxy in (("deploy/lightsail.sh", 5), ("Dockerfile", 120)):
        start = [x for x in (root / file).read_text().splitlines() if "uvicorn app.main:app" in x]
        seconds = re.search(r"--timeout-keep-alive (\d+)", start[0])
        assert len(start) == 1 and seconds and int(seconds[1]) > proxy, file
