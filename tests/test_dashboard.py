import json
import re
import threading
import time
import urllib.request

from conftest import scope

from scope_lib import dashboard
from scope_lib.model import Project


def data(run):
    return json.loads(run("dashboard", "--json"))


def node(d, nid):
    return next(n for n in d["nodes"] if n["id"] == nid)


def test_snapshot_graph_and_status(planned):
    d = data(planned)
    ids = {n["id"] for n in d["nodes"]}
    assert {"BR-1", "FR-1", "FR-1.1", "NFR-1.1", "ST-1", "ST-2", "ADR-1"} <= ids
    assert ["FR-1.1", "ST-1"] in d["edges"] and ["BR-1", "FR-1"] in d["edges"] and ["ST-2", "ADR-1"] in d["edges"]
    assert node(d, "ST-1")["status"] == "ready" and node(d, "FR-1.1")["status"] == "covered"
    assert node(d, "FR-2")["status"] == "unplanned"  # R2 not planned yet: not a gap
    assert not [g for g in d["gaps"] if g["level"] == "error"]
    r1 = next(r for r in d["releases"] if r["id"] == "R1")
    assert (r1["reqs_total"], r1["stories_total"], r1["plan_approved"]) == (2, 2, True)
    assert [g["status"] for g in d["gates"][:3]] == ["approved", "approved", "approved"]


def test_gap_for_uncovered_criterion_in_planned_release(sample):
    sample.edit("stories/ST-2-fast-listing.md", "implements: [NFR-1.1]", "implements: [FR-1.1]")
    sample.edit("stories/ST-2-fast-listing.md", "(NFR-1.1)", "(FR-1.1)")
    d = data(sample)
    assert node(d, "NFR-1.1")["status"] == "uncovered"
    assert any(g["id"] == "NFR-1.1" and g["level"] == "error" for g in d["gaps"])


def test_tests_and_reviews_from_story_records(planned):
    planned.edit("stories/ST-1-add-a-task.md", "- **Files changed:** -",
                 "- **Files changed:** app.py\n- **Tests:** test_add_one → AC-1; tests/test_x.py::test_two -> AC-1")
    planned.add_review("ST-1", 1, "CHANGES")
    d = data(planned)
    st = next(s for s in d["stories"] if s["id"] == "ST-1")
    assert [t["name"] for t in st["tests"]] == ["test_add_one", "tests/test_x.py::test_two"]
    assert st["tests"][0]["criteria"] == ["FR-1.1"]
    assert ["FR-1.1", "TEST:ST-1:test_add_one"] in d["edges"]
    assert st["reviews"] == [{"cycle": 1, "verdict": "CHANGES", "findings": {}}]


def test_page_is_offline_and_embeds_data(planned):
    planned("dashboard")
    html = planned.path("reports/dashboard.html").read_text(encoding="utf-8")
    assert "/*SCOPE_DATA*/null" not in html and '"ST-1"' in html
    assert not re.search(r"(src|href)\s*=\s*['\"]?\s*(https?:)?//", html), "no external resource"
    assert "http://" not in html and "https://" not in html


def test_auto_refresh_and_switch_off(planned):
    page = planned.path("reports/dashboard.html")
    planned("approve", "launch", "EP-1")
    assert '"status": "launched"' in page.read_text(encoding="utf-8") or "launched" in page.read_text(encoding="utf-8")
    planned("config", "set", "dashboard.auto", "false")
    page.unlink()
    planned("status")
    assert not page.exists()


def test_init_gitignores_dashboard(run):
    assert "docs/scope/reports/dashboard.html" in (run.root / ".gitignore").read_text().split("\n")


def test_trace_has_mermaid(planned):
    planned("trace")
    text = planned.path("reports/trace.md").read_text(encoding="utf-8")
    assert "```mermaid" in text and "BR_1 --> FR_1" in text and "FR_1 --> ST_1" in text and "ST_1 --> EP_1" in text


def test_live_server(planned):
    server = dashboard.make_server(planned.root, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode("utf-8")
        assert "var LIVE = true;" in page and '"ST-1"' in page
        t1 = urllib.request.urlopen(base + "/token").read()
        time.sleep(0.01)
        planned.edit("stories/ST-1-add-a-task.md", "- **Files changed:** -", "- **Files changed:** a.py")
        assert urllib.request.urlopen(base + "/token").read() != t1
    finally:
        server.shutdown()
        server.server_close()


def test_snapshot_on_example_project():
    root = scope.Path(scope.__file__).resolve().parent.parent / "examples" / "todo-cli"
    d = dashboard.snapshot(Project(root))
    assert len([n for n in d["nodes"] if n["type"] == "ST"]) == 5 and "R1" in d["mermaid"]


def test_auto_refresh_gitignores_page_in_existing_project(planned):
    """A project initialised before 0.2.0 has no .gitignore entry: the first refresh must add it (0.2.1)."""
    gi = planned.root / ".gitignore"
    gi.write_text("node_modules/\n")
    out = planned("status")
    assert "added docs/scope/reports/dashboard.html to .gitignore" in out
    assert gi.read_text().split("\n")[:2] == ["node_modules/", "docs/scope/reports/dashboard.html"]
    assert planned.path("reports/dashboard.html").exists()
    assert "to .gitignore" not in planned("status")  # only once
