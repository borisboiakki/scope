# Changelog

## 0.2.1 — 2026-11-28

- Fix: in a project set up before 0.2.0, the automatic dashboard refresh wrote
  `docs/scope/reports/dashboard.html` without adding it to `.gitignore`, so a git policy where the agent
  commits could commit it. The first refresh now adds the entry (once, with a one-line note).

## 0.2.0 — 2026-11-28

- Dashboard: `scope.py dashboard` writes `docs/scope/reports/dashboard.html`, an offline page generated
  from the artifacts: status, gates, releases, story board, interactive traceability graph (business goal
  → requirement → criterion → story → test, with ADRs, CRs and register items), criterion × story matrix,
  review cycles and findings, register, CRs, history, Mermaid source. Refreshed by every command
  (`dashboard.auto`), live view with `--serve`, data with `--json`; kept out of git.
- `scope.py trace` adds Mermaid diagrams per release to `reports/trace.md`.
- Stories list their tests as `test_name → AC-n` so the graph reaches the tests.

## 0.1.1 — 2026-11-28

- Fix (Windows): when `scope.py` switched to `.scope/.venv`, a failed check or refused gate returned exit
  code 0 (`os.execv` does not replace the process on Windows). The tool now runs the venv's Python as a
  child process and returns its exit code.
- Fix (Windows): accented text printed without `PYTHONUTF8=1`; git and pip output decoded as UTF-8.
- `.gitattributes` keeps LF line endings; CI runs on Windows too; skills mention the `py` launcher.

## 0.1.0 — 2026-11-27

First release: method, templates, tool, six skills, reviewer agent, installer.
Pilot on opencode 1.18.29 passed (token use roughly 70 % lower than comparable BMAD runs).


- Method definition (`METHOD.md`), authoring guide, compatibility notes for Claude Code and opencode V2,
  design decision log.
- Compatibility with opencode 1.x (from 1.18.29) and 2.x; MIT license.
- Artifact templates (brief, spec, architecture, ADR, roadmap, epics, story, CR) and init templates
  (config, state, register, AGENTS section); artifact formats in `docs/artifacts.md`.
- Tool `scope.py` (setup, doctor, init, status, check, approvals with content hashes, CRs, story
  transitions with review-cycle and stop rules, release close with carry-over, register, trace,
  remaining, impact, extract, next-id, config, git policy) with pytest suite and CI.
- Skills `scope` (init, status, approvals, config), `scope-spec`, `scope-arch`, `scope-plan`; skill
  authoring checks in the test suite; example project `examples/todo-cli` up to the R1 plan approval.
- Tool: release ids allowed before the roadmap exists; coverage checked per acceptance criterion;
  `epics.md` versioned like the other planning documents.
- Skills `scope-build` (supervised and autonomous build, review cycles, stop rules B1–B7, git events)
  and `scope-change` (normal and quick change requests, apply and re-approve); reviewer agent source
  `agents/scope-reviewer.md` (read-only, fixed verdict format).
- Tool: reworked stories can restart in a done epic; quick stories relaunch a done epic; reopening a
  blocked story for a CR resolves the blocker; clearer messages.
- Installer `install.py` (install, upgrade keeping `.scope/.venv` and `docs/scope/`, uninstall, opencode
  v1/v2 agent formats, optional setup); getting started guide in the README.
- Verified with Claude Code 2.1.332: skills and reviewer agent discovered; reviewer subagent run read-only.
- Tool: ticking a story's task checkboxes is not a change of its approved definition.
- Installer: `--global` (skills in `~/.claude/skills`, agents in `~/.claude/agents` and
  `~/.config/opencode/agents`, tool in `~/.scope`) and custom folders (`--skills-dir`,
  `--claude-agents-dir`, `--opencode-agents-dir`, `--tool-dir`); the tool path is written into skills,
  agents and `AGENTS.md` when the tool is outside the project; `doctor` finds global and custom installs
  and notes a version mismatch.
- Python 3.9 supported (installer and tool); clearer installer usage message.
