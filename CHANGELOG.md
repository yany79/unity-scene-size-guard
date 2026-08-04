# Changelog

Notable changes to this project. Versions follow [semantic versioning](https://semver.org/).

## 1.0.0 — 2026-08-04

First public release. The package had already shipped and been used inside one production Unity
project before this; `1.0.0` reflects that, rather than starting at `0.1.0` for a tool that is
past its trial run. There is no synthesized history below this entry.

### The skill

- `unity-scene-size-guard.core.md` — the project- and agent-neutral skill body. Splits the audit
  into a **mechanical** half (deterministic, the parser's job) and a **judgement** half (whether
  a heavy subtree legitimately belongs in a scene, the agent's job), and states a fixed top-5
  output contract so the deliverable is the same table every time.
- Judgement heuristics: the regeneration idiom, the container-prefab rule, generated content vs a
  baked container, and verifying the resulting diff by document rather than by eye.
- A configuration layer (§0). Every key has a documented fallback, so the tool degrades to
  generic heuristics rather than failing when a project has no config.

### The parser

- `scene_size_audit.py` — Python 3.8+, standard library only. Splits a Unity YAML asset into
  documents, sizes each byte-exactly, attributes it to the owning hierarchy node, rolls bytes up
  the parent chain, and collapses same-type sibling groups into one row.
- Reads a path **or stdin**, so any revision or staged blob can be audited via `git show` with no
  checkout.
- Works on any Unity YAML asset, not only scenes.
- `--top`, `--detail`, `--json`, `--assets-root`.
- Asserts two invariants before emitting anything — the document split and the hierarchy
  attribution must each tile the input byte-exactly — and exits non-zero rather than print a
  misleading report.
- Refuses to run on Python older than 3.8 with a one-line message and exit code 2.

### The guard

- `hooks/pre-commit` — a four-line POSIX `sh` wrapper that sources the advisory and always exits
  0. The `[ -r ]` guard around the source is load-bearing: `.` is a POSIX special built-in, so a
  failed source would otherwise terminate the hook before `exit 0` could run.
- `hooks/scene-size-advisory.sh` — the advisory logic. Resolves an interpreter, lists staged
  scenes, applies an absolute bar and a growth bar, and runs the parser on whatever fires. Never
  calls `exit`, so it is safe to source from an existing hook.
- `hooks/guard-config.sh` — one user-editable settings file. `SCENE_SCOPE_PREFIX` is empty by
  default: the hook watches every scene until you narrow it.
- `install.py` — measures the project's scenes, prints the real distribution, derives a proposed
  absolute bar from it, and says how many current scenes that bar would flag before writing
  anything. `--yes`, `--dry-run`, `--uninstall`. Refuses to claim `core.hooksPath` when the
  repository already has hooks, printing a self-guarding source line instead.

### Repository

- `README.md`, `LICENSE` (MIT), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, this file.
- `config.example.md` — every core §0 key with its meaning and fallback, plus one worked example.
- `agents/` — stub templates for Claude Code, OpenAI Codex and GitHub Copilot CLI, plus a recipe
  for any other agent.
