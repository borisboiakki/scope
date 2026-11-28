"""Dashboard and traceability views generated from the artifacts (no model involved).

snapshot()   -> one JSON-able dict with everything the dashboard shows
write()      -> docs/scope/reports/dashboard.html (self-contained, offline)
mermaid()    -> Mermaid flowcharts per release (used in reports/trace.md and shown in the dashboard)
serve()      -> local live view: page rebuilt on each load, reloads itself when artifacts change
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .checks import check_project
from .model import Project, id_list
from .util import read, sort_ids, today, write

ASSET = Path(__file__).resolve().parent.parent / "assets" / "dashboard.html"
COLUMNS = ["BR", "REQ", "AC", "ST", "TEST", "CTX"]
TEST_RE = re.compile(r"([A-Za-z_][\w.:/\[\]-]*)\s*(?:→|->)\s*((?:AC-\d+[\s,;/&and]*)+)")
STORY_AC_RE = re.compile(r"^\s*-\s*\*\*(AC-\d+)\*\*\s*\(([^)]*)\)", re.M)
REVIEW_ROW_RE = re.compile(r"^\|\s*(\d+)\s*\|\s*(PASS|CHANGES|BLOCKED)\s*\|(.*)\|\s*$", re.I | re.M)
SEVERITY_RE = re.compile(r"\b(blocker|major|minor|nit)\b\s*:", re.I)


def story_tests(st) -> list[dict]:
    """Tests listed in the implementation record (`- **Tests:** name → AC-1, AC-2; other → AC-3`)."""
    text = st.text.split("## Implementation record", 1)[-1]
    m = re.search(r"^-\s*\*\*Tests:\*\*\s*(.*)$", text, re.M)
    if not m:
        return []
    ac_map = {ac: ids for ac, ids in ((a, re.findall(r"(?:FR|NFR)-\d+\.\d+", refs))
                                      for a, refs in STORY_AC_RE.findall(st.definition()))}
    tests = []
    for name, acs in TEST_RE.findall(m.group(1)):
        story_acs = re.findall(r"AC-\d+", acs)
        criteria = sort_ids({c for a in story_acs for c in ac_map.get(a, [])})
        tests.append({"name": name, "acs": story_acs, "criteria": criteria})
    return tests


def story_reviews(st) -> list[dict]:
    block = re.search(r"^##\s+Review record\s*$(.*?)(?=^##\s|\Z)", st.text, re.M | re.S)
    rows = []
    for cycle, verdict, findings in REVIEW_ROW_RE.findall(block.group(1) if block else ""):
        counts = {}
        for sev in SEVERITY_RE.findall(findings):
            counts[sev.lower()] = counts.get(sev.lower(), 0) + 1
        rows.append({"cycle": int(cycle), "verdict": verdict.upper(), "findings": counts})
    return rows


def _planned(p: Project, rel: str) -> bool:
    """A release whose plan exists (epics) or is approved: missing coverage there is a gap."""
    return rel in p.releases and bool(p.plan_approved(rel) or p.epics_of_release(rel))


def _req_status(p: Project, rid: str) -> str:
    q = p.reqs[rid]
    if q["removed"]:
        return "removed"
    sts = [p.stories[s].status for s in p.stories_implementing(rid)]
    if not sts:
        return "no-story" if _planned(p, p.effective_release(rid)) else "unplanned"
    if p.req_done(rid):
        return "done"
    return "in-progress" if any(s not in ("draft", "ready") for s in sts) else "planned"


def snapshot(p: Project) -> dict:
    report = check_project(p)
    stories = {sid: s for sid, s in p.stories.items() if "#" not in sid}
    implemented = {i for s in stories.values() if s.status != "removed" for i in id_list(s.fm.get("implements"))}
    nodes, edges, gaps = [], [], []

    def node(nid, ntype, label, status="", release="", epic="", col=None):
        nodes.append({"id": nid, "type": ntype, "label": label, "status": status, "release": release,
                      "epic": epic, "col": col or ntype})

    for bid, b in p.brs.items():
        node(bid, "BR", b["title"], col="BR")
        if not any(bid in q["sources"] for q in p.reqs.values()):
            gaps.append({"level": "warn", "id": bid, "text": f"{bid} has no requirement"})
    for rid, q in p.reqs.items():
        rel = p.effective_release(rid)
        node(rid, q["kind"], q["title"], _req_status(p, rid), rel, col="REQ")
        for b in q["sources"]:
            edges.append([b, rid])
        planned = _planned(p, rel)
        for ac in q["acs"]:
            covered = rid in implemented or ac in implemented
            node(ac, "AC", p.acs[ac]["text"].split("**", 2)[-1].strip(),
                 "covered" if covered else ("uncovered" if planned else "unplanned"), rel, col="AC")
            edges.append([rid, ac])
            if not covered and not q["removed"] and planned:
                gaps.append({"level": "error", "id": ac, "text": f"{ac} ({rel}) is not implemented by any story"})
    story_data = []
    for sid, st in stories.items():
        ep = str(st.fm.get("epic", ""))
        rel = p.epics.get(ep, {}).get("release") or str(st.fm.get("release", ""))
        node(sid, "ST", st.title(), st.status, rel, ep, col="ST")
        for i in id_list(st.fm.get("implements")):
            edges.append([i, sid])
        tests = story_tests(st)
        for t in tests:
            tid = f"TEST:{sid}:{t['name']}"
            node(tid, "TEST", t["name"], "listed", rel, ep, col="TEST")
            edges.append([sid, tid])
            for c in t["criteria"]:
                edges.append([c, tid])
        if st.status == "done" and not tests:
            gaps.append({"level": "warn", "id": sid, "text": f"{sid} is done but lists no test"})
        for a in id_list(st.fm.get("adrs")):
            edges.append([sid, a])
        reviews = story_reviews(st)
        story_data.append({"id": sid, "title": st.title(), "status": st.status, "epic": ep, "release": rel,
                           "size": str(st.fm.get("size", "")), "implements": id_list(st.fm.get("implements")),
                           "depends_on": id_list(st.fm.get("depends_on")), "reviews": reviews, "tests": tests,
                           "quick_cr": str(st.fm.get("cr") or "")})
    for aid, adr in p.adrs.items():
        if "#" in aid:
            continue
        node(aid, "ADR", adr.title(), adr.status, col="CTX")
        for r in id_list(adr.fm.get("relates_to")):
            edges.append([r, aid])
    for cid, cr in p.crs.items():
        if "#" in cid:
            continue
        node(cid, "CR", cr.title(), cr.status, col="CTX")
        for a in id_list(cr.fm.get("affects")):
            edges.append([a, cid])
    for iid, row in p.register.items():
        node(iid, iid.split("-")[0], row["statement"], row["status"] + (" blocking" if row["blocking"] in
                                                                         ("yes", "y", "true") else ""), col="CTX")
        for i in row["impacts"]:
            edges.append([i, iid])
    known = {n["id"] for n in nodes}
    edges = [e for e in {tuple(e) for e in edges} if e[0] in known and e[1] in known]
    for msg in report.errors:
        gaps.append({"level": "error", "id": msg.split()[0], "text": msg})
    for msg in report.warnings:
        gaps.append({"level": "warn", "id": msg.split()[0], "text": msg})

    releases = []
    for rel, d in p.releases.items():
        reqs = [r for r, q in p.reqs.items() if not q["removed"] and p.effective_release(r) == rel]
        sts = [s for e in p.epics_of_release(rel) for s in p.stories_of_epic(e) if s in stories]
        releases.append({"id": rel, "title": d["title"], "status": d["status"], "plan_approved": p.plan_approved(rel),
                         "reqs_total": len(reqs), "reqs_done": sum(p.req_done(r) for r in reqs),
                         "stories_total": len(sts), "stories_done": sum(stories[s].status == "done" for s in sts),
                         "epics": p.epics_of_release(rel),
                         "out_of_scope": [i for i in d["out_of_scope"] if i.startswith(("FR", "NFR"))],
                         "carry": [c for c in p.state.get("carryover", []) if rel in (c.get("from"), c.get("to"))]})
    epics = [{"id": e, "title": d["title"], "release": d["release"], "status": d["status"],
              "mode": p.state.get("epic_modes", {}).get(e, ""),
              "stories": [s for s in p.stories_of_epic(e) if s in stories]} for e, d in p.epics.items()]
    from .reports import next_step  # noqa: PLC0415
    return {
        "generated": today(),
        "project": p.config.get("project", {}).get("name", p.root.name),
        "scope_version": str(p.config.get("scope_version", "")),
        "phase": p.state.get("phase"), "current": p.state.get("current") or {}, "next": next_step(p),
        "gates": _gates(p), "releases": releases, "epics": epics, "stories": story_data,
        "nodes": nodes, "edges": [list(e) for e in sorted(edges)], "gaps": gaps,
        "blockers": [b for b in p.state.get("blockers", []) if not b.get("resolved")],
        "register": [{"id": i, **{k: v for k, v in r.items() if k != "line"}} for i, r in p.register.items()],
        "crs": [{"id": c, "title": d.title(), "status": d.status, "change_type": str(d.fm.get("change_type", "")),
                 "class": str(d.fm.get("class", "")), "quick": str(d.fm.get("quick", "")).lower() == "true"}
                for c, d in p.crs.items() if "#" not in c],
        "history": _history(p),
        "mermaid": mermaid(p),
    }


def _gates(p: Project) -> list[dict]:
    def appr(target):
        a = p.last_approval(target)
        return {"date": a.get("date", ""), "version": a.get("version", ""), "by": a.get("by", "")} if a else {}

    gates = []
    for gate, target in (("G1", "brief"), ("G2", "spec"), ("G3", "architecture")):
        a = appr(target)
        doc = p.docs.get(target)
        status = "approved" if p.is_approved(target) else ("waived" if gate == "G3" and p.waived("G3") else
                                                            (doc.status if doc else "missing"))
        gates.append({"gate": gate, "target": target, "status": status, **a})
    for rel in p.releases:
        gates.append({"gate": "G4", "target": f"plan {rel}", "status": "approved" if p.plan_approved(rel) else
                      "pending", **appr(f"plan {rel}")})
    for ep in p.epics:
        a = appr(f"launch {ep}")
        gates.append({"gate": "G5", "target": f"launch {ep}", "status": "approved" if a else "pending", **a})
    for rel in p.releases:
        a = appr(f"release-close {rel}")
        gates.append({"gate": "G7", "target": f"release-close {rel}", "status": "approved" if a else "pending", **a})
    return gates


def _history(p: Project) -> list[dict]:
    items = [{"date": a.get("date", ""), "text": f"approved {a.get('target')}"
              + (f" v{a['version']}" if a.get("version") else "") + f" ({a.get('by', '')})"}
             for a in p.state.get("approvals", [])]
    for line in p.state.get("history", []):
        date, _, text = str(line).partition(" ")
        if not text.startswith("approved "):
            items.append({"date": date, "text": text})
    return sorted(items, key=lambda x: x["date"], reverse=True)


def _mid(i: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", i)


def _label(text: str) -> str:
    return text.replace('"', "'").replace("[", "(").replace("]", ")")[:60]


def mermaid(p: Project) -> dict[str, str]:
    """One flowchart per release: BR -> requirement -> story -> epic, coloured by status."""
    out = {}
    stories = {s: d for s, d in p.stories.items() if "#" not in s}
    for rel in list(p.releases) + (["later"] if any(q["release"].lower() == "later" for q in p.reqs.values())
                                   else []):
        reqs = [r for r, q in p.reqs.items() if not q["removed"] and
                (p.effective_release(r) == rel or (rel == "later" and q["release"].lower() == "later"))]
        if not reqs:
            continue
        lines = ["flowchart LR",
                 "  classDef done fill:#d3f2dc,stroke:#2e7d4f", "  classDef progress fill:#fff1c7,stroke:#a8790f",
                 "  classDef gap fill:#ffd9d9,stroke:#b3261e", "  classDef todo fill:#eef1f5,stroke:#6b7685"]
        used_brs, used_sts, used_eps = set(), set(), set()
        for r in sort_ids(reqs):
            q = p.reqs[r]
            st = _req_status(p, r)
            cls = {"done": "done", "in-progress": "progress", "no-story": "gap"}.get(st, "todo")
            lines.append(f'  {_mid(r)}["{r} {_label(q["title"])}"]:::{cls}')
            for b in q["sources"]:
                if b in p.brs:
                    used_brs.add(b)
                    lines.append(f"  {_mid(b)} --> {_mid(r)}")
            for s in p.stories_implementing(r):
                used_sts.add(s)
                lines.append(f"  {_mid(r)} --> {_mid(s)}")
        for b in sort_ids(used_brs):
            lines.append(f'  {_mid(b)}(["{b} {_label(p.brs[b]["title"])}"])')
        for s in sort_ids(used_sts):
            d = stories[s]
            cls = {"done": "done", "blocked": "gap"}.get(d.status, "progress" if d.status in
                                                         ("in-progress", "in-review", "needs-rework") else "todo")
            lines.append(f'  {_mid(s)}["{s} {_label(d.title())}"]:::{cls}')
            ep = str(d.fm.get("epic", ""))
            if ep in p.epics:
                used_eps.add(ep)
                lines.append(f"  {_mid(s)} --> {_mid(ep)}")
        for e in sort_ids(used_eps):
            lines.append(f'  {_mid(e)}{{{{"{e} {_label(p.epics[e]["title"])}"}}}}')
        out[rel] = "\n".join(lines)
    return out


def render(p: Project) -> str:
    data = json.dumps(snapshot(p), ensure_ascii=False).replace("</", "<\\/")
    return read(ASSET).replace("/*SCOPE_DATA*/null", data, 1)


def write_dashboard(p: Project) -> Path:
    path = p.dir / "reports" / "dashboard.html"
    write(path, render(p))
    return path


def artifacts_token(root: Path) -> str:
    """Changes whenever an artifact changes (used by the live view to reload)."""
    d = Path(root) / "docs" / "scope"
    h = hashlib.sha256()
    for f in sorted(d.rglob("*")):
        if f.is_file() and "reports" not in f.relative_to(d).parts:
            st = f.stat()
            h.update(f"{f}:{st.st_mtime_ns}:{st.st_size}".encode())
    return h.hexdigest()[:16]


def ensure_gitignored(root: Path) -> bool:
    """Keep the generated dashboard out of git (owner's decision, D-039). Returns True if the file changed."""
    gi = Path(root) / ".gitignore"
    entry = "docs/scope/reports/dashboard.html"
    text = read(gi) if gi.exists() else ""
    if entry in text.split("\n"):
        return False
    write(gi, (text.rstrip("\n") + "\n" if text.strip() else "") + entry + "\n")
    return True


def make_server(root: Path, port: int):
    """Local live view: / is rebuilt on every load, /token changes when an artifact changes."""
    import http.server  # noqa: PLC0415

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/token"):
                body, ctype = artifacts_token(root).encode(), "text/plain"
            elif self.path in ("/", "/index.html"):
                html = render(Project(root)).replace("/*SCOPE_LIVE*/false", "true", 1)
                body, ctype = html.encode("utf-8"), "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(root: Path, port: int, open_browser: bool = False):  # pragma: no cover - interactive
    import webbrowser  # noqa: PLC0415
    server = make_server(root, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"SCOPE dashboard live at {url} (Ctrl-C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
