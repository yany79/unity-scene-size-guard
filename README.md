# unity-scene-size-guard

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)
[![Latest release](https://img.shields.io/github/v/release/yany79/unity-scene-size-guard?sort=semver)](https://github.com/yany79/unity-scene-size-guard/releases)

Find out what is actually inside a heavy Unity scene — and get told at commit time when one starts
putting on weight.

The name invites the wrong assumption, so: *guard* means lookout, not gate. It reads, reports, and
stops there. Never edits a file, never fails a commit — the hook exits 0 whatever it finds, and the
parser only ever opens things read-only.

## Where it fits

One box in a loop you already have. Both branches end in the same place.

```mermaid
flowchart LR
    E["edit a scene"] --> C["git commit"]
    C --> G["scene-size-guard<br/>reads the staged .unity"]
    G -->|under both bars| Q["prints nothing"]
    G -->|over a bar| R["prints the heaviest<br/>subtrees, grouped"]
    Q --> P["commit lands — always"]
    R --> P
    R -.->|optional second tier| S["an agent judges<br/>what belongs there"]
    S -.-> F["you move it out"]

    classDef guard fill:#2d6a4f,stroke:#1b4332,color:#ffffff
    class G guard
```

## The problem

The Editor hierarchy shows you what is in a scene. It never shows you what any of it *costs* — a
transform holding a thousand baked instances looks exactly like an empty one, and the real answer
is a few megabytes of YAML nobody reads by choice.

The heaviest content is usually content the game throws away anyway: generated instances, baked
previews, a subtree some `Start` method clears before the first frame. Serialized faithfully, never
read at runtime. It earns nothing and costs plenty — unreadable diffs, worse merges, and it is in
your git history for good.

So it accumulates quietly, and you find out years later, when sorting it out has become
archaeology.

## The proof

All measured, all from one production Unity project. A case study, not a benchmark — your
numbers will differ.

- One scene went from **3.59 MB to 361 KB** — about a **90% reduction** — once the audit showed
  what was actually in it.
- In that scene, a **single subtree was 84.1% of the file**: 1,148 prefab instances across 28
  variants. None of it looked like a problem in the Editor.
- A second scene sat at **2.48 MB with 55% dead weight**. It was comfortably under any size
  threshold anyone would have thought to set, and had never been flagged by anything.
- Roughly **4.6 MB of dead weight** across two scenes, all of it found this way.

Those 1,148 instances arrive as **one row**, not 1,148. A tool that prints a thousand lines has
told you everything and nothing. Same-type siblings roll up; what survives is the handful of rows
worth reading.

It is cheap to reach for, which matters — anything you hesitate before running, you eventually
stop running. A 3.6 MB scene parses and attributes in about **0.25 s**, or **1.2 s** with GUIDs
resolved to asset paths across the project's `.meta` files.

Nothing to install alongside it: **Python 3.8+ and the standard library**, full stop. It is not a
YAML parser and never tries to be — a deliberate trade, not a corner cut. A real parse of a 4 MB
scene is slow, drags in PyYAML, and loses the byte-exact sizing the tool exists for. Splitting on
the document-header line keeps the arithmetic honest.

It checks its own work before printing. Two invariants must hold — the document split and the
hierarchy attribution each tile the input byte-for-byte — and if either fails it exits non-zero
rather than hand you a number you would have believed. Across **75 scenes and 289 prefabs** neither
has fired. That is why the percentages are worth trusting.

## Advantages of slimmer scene files

What you get back once the dead weight is out:

- Bulk moves into prefabs — reusable, edited once
- Fewer merge conflicts on a file everyone touches
- Merge tools stand a fighting chance
- Diffs small enough to actually read
- Faster clone, fetch and checkout
- Scenes open and save quicker in the Editor
- Less dead weight in git history — permanently
- Clear ownership: prefabs have one, scenes do not
- Generated content stops leaking in unnoticed
- Creep caught early, not excavated later

## Install

Two prerequisites: **Python 3.8+** on `PATH` (`python3`, `python`, or the Windows `py` launcher),
and your Unity project must be a **git repository** — this installs a git hook, so there has to be
somewhere to put it.

```sh
git clone https://github.com/yany79/unity-scene-size-guard.git
cd your-unity-project
python /path/to/unity-scene-size-guard/install.py
```

Or copy the folder into your project and run `python unity-scene-size-guard/install.py`. Either
works; nothing cares where it lives. Copying it in is the better habit on a team — the settings
travel with the project, and each person runs the installer once to wire their own clone.

It does not ask "what is your maximum scene size?", because at that point you cannot answer. It
walks your scenes, shows the real distribution, proposes a bar derived from it, and tells you how
many of your scenes that bar would catch today. Accept or adjust. Either way, the install was your
first audit.

```
40 scenes found.
  smallest         12 KB
  median          180 KB
  p90             1.9 MB
  largest         2.9 MB   Assets/Scenes/Level_01.unity

Heaviest:
      2.9 MB   Assets/Scenes/Level_01.unity
      1.9 MB   Assets/Scenes/Hub.unity
      ...

Proposed absolute bar: 5.0 MB  (1.5x your 90th-percentile scene, rounded up)
  flags 0 of 40 today; largest is Assets/Scenes/Level_01.unity at 2.9 MB
  That is headroom, not a miss: the absolute bar is the born-huge backstop,
  and the growth bar below is what catches a scene creeping back up.
Growth bar: 250 KB, or 20% once the resulting scene reaches 500 KB.

Accept these? [Y/n/edit]
```

| Flag | Effect |
|---|---|
| `--yes` | accept the derived proposal without prompting (also the behaviour when stdin is not a terminal, so CI and scripted setup never hang) |
| `--dry-run` | print every action, write nothing |
| `--uninstall` | restore the previous state |

The undo command is printed before anything changes. And the installer will not take over
`core.hooksPath` if you already have hooks — it hands you one line for your existing `pre-commit`
instead (see *Configure and uninstall*).

That is the whole setup. From then on you hear about the next scene putting on weight without
having to remember this tool exists.

## What happens at commit time

On `git commit`, the hook looks at the staged `.unity` files and checks two bars:

- an **absolute** bar — the resulting scene is simply too big;
- a **growth** bar — this change grew the scene by more than 250 KB, or by more than 20% once the
  result reaches 500 KB.

The growth bar earns its keep. Scenes are rarely born huge — they creep, a couple of hundred
kilobytes at a time, over months of unremarkable work, and creep is exactly what an absolute bar
sails past until the damage is done.

Most days neither fires and you hear nothing. When one does, you get the parser's own report
against the staged blob — the same multi-section breakdown as running it by hand, trimmed to three
rows a section — and the commit goes through regardless.

It is a few dozen lines, not a one-liner. That is deliberate: what you need is *where* the weight
sits, read at the one moment it is still cheap to act on. Abbreviated, using the case-study scene:

```
scene-size-guard: Assets/Scenes/Level_01.unity  3.6 MB  (grew 880 KB this change)
Scene size audit: <stdin>
Total: 3,767,413 B (3.59 MB) in 4,412 documents
Byte accounting: 3,767,372 B documents + 41 B header = 3,767,413 B (input 3,767,413 B) OK
Attribution:     3,767,287 B in roots + 85 B unattributed + 41 B header = 3,767,413 B OK

Scene roots by subtree size
  bytes             %  name
  3,202,109     85.0%  Landscape (GameObject)
  ...

Heaviest subtrees (direct children, same-type groups collapsed)
  3,202,109     85.0%  Landscape
    3,168,674     84.1%  1,148 x prefab instances (28 variants)

  Full report: python unity-scene-size-guard/scene_size_audit.py Assets/Scenes/Level_01.unity
```

That single collapsed row is the entire pitch: 1,148 objects, one line, 84.1% of the file.

When something goes wrong it gets out of the way. No Python on `PATH`, an unreadable scene, a
parser that chokes, a repository with no commits, a scene with no previous version, the package
deleted under a hook that still sources it — each ends in one warning line at most, and `exit 0`.
Better useless on a bad day than expensive on one.

Exercised on Windows under the `sh` that Git for Windows ships, and under `dash` — what `/bin/sh`
is on Debian and Ubuntu. The scripts are POSIX `sh` with no bashisms; macOS has not been tested
directly.

## The two tiers

Two ways of finding out a scene has got fat, and **neither needs the other**.

| | What it is | Needs an agent? |
|---|---|---|
| **The hook** | The automatic floor. Fires at commit time, prints the heaviest rows, always exits 0. Plain POSIX `sh` plus the parser. | No |
| **The skill** | The optional upgrade. `unity-scene-size-guard.core.md` is a Markdown body you point Claude Code, Codex, Copilot CLI or any other agent at — it adds the half a hook cannot do. | Yes |

A hook counts bytes, and that is all it will ever do. It will tell you a subtree is 84.1% of your
scene; it cannot tell you whether that subtree belongs there, write the judgement table, or think
through a remedy. That needs something reading your code as well as your scene — and that is where
the real wins are.

No AI tooling? The hook alone is complete and useful. [`agents/`](agents/) is there when you want
the second tier.

## Manual usage

The parser is fine on its own; the hook is optional. Paths below assume you copied the folder
into your project — adjust the prefix if it lives somewhere else.

```sh
python unity-scene-size-guard/scene_size_audit.py Assets/Scenes/Level_01.unity
```

- **Reads a path or stdin**, so any revision is auditable with no checkout and no temp file:
  ```sh
  git show <rev>:<path> | python unity-scene-size-guard/scene_size_audit.py -
  ```
  The same trick reaches a *staged* blob rather than the working copy: `git show :<path>`.
- **Works on any Unity YAML asset**, not just scenes — point it at a `.prefab` for the same
  breakdown.
- **`--json`** gives the same data as one object, drill-down groups included, for scripting.

| Flag | Effect |
|---|---|
| `--top N` | rows per section (default 5) |
| `--detail` | the per-kind drill-down behind rolled-up rows |
| `--json` | the same data as one object |
| `--assets-root PATH` | folder containing `Assets/`, for GUID resolution. Defaults to walking up from the input, then the cwd — set it explicitly when piping from `git show` outside the project root. |

## What it deliberately does not do

- **Never edits.** Analyzing is not fixing — shrinking a scene is a separate job with its own
  review. If you point agents at your repository, that boundary is a feature.
- **Never blocks a commit.** The hook exits 0 whatever it finds. A tool that stops your commit on
  a heuristic gets uninstalled the same afternoon.
- **Does nothing until you run the installer.** Git hooks are per-clone by design: cloning this
  repository wires up nothing, and a teammate cloning *your* project gets no hook either until
  they run it themselves. If you skimmed the install section, you are not covered.
- **Does not parse YAML**, as above — a deliberate trade, and why the byte figures are exact
  rather than roughly right.

## Configure and uninstall

Everything tunable lives in one sourced shell file, `hooks/guard-config.sh`. The installer writes
it; you are meant to edit it afterwards.

| Setting | Meaning |
|---|---|
| `SCENE_ABSOLUTE_BYTES` | the absolute bar |
| `SCENE_GROWTH_BYTES` | the growth bar, in bytes |
| `SCENE_GROWTH_PCT` | the growth bar, as a percentage |
| `SCENE_GROWTH_FLOOR_BYTES` | the percentage arm only applies once the resulting scene reaches this size |
| `SCENE_SCOPE_PREFIX` | restrict the hook to one subdirectory. **Empty by default** — it watches everything, because your project's layout is yours. |

To take it back out again:

```sh
python /path/to/unity-scene-size-guard/install.py --uninstall
```

That puts `core.hooksPath` back to exactly what it was. The same line is printed at install time,
so you should not have to come back here for it.

`core.hooksPath` is a repository-wide switch, so aiming it here would quietly disable every other
hook you have. The installer only claims it when you have none. Otherwise it changes nothing and
gives you a line for your existing `pre-commit`:

```sh
if [ -r "<repo>/unity-scene-size-guard/hooks/scene-size-advisory.sh" ]; then . "<repo>/unity-scene-size-guard/hooks/scene-size-advisory.sh"; fi
```

It guards itself and returns cleanly — safe as the very last statement of your hook, and still
safe if you delete this package later and forget the line is there.

## Agents

The skill body is `unity-scene-size-guard.core.md`: plain Markdown, nothing agent-specific in it.
[`agents/`](agents/) holds thin stubs for the usual suspects.

| Agent | Template | Copy to |
|---|---|---|
| Claude Code | [`agents/claude.SKILL.md`](agents/claude.SKILL.md) | `.claude/skills/unity-scene-size-guard/SKILL.md` |
| OpenAI Codex | [`agents/codex.agent.md`](agents/codex.agent.md) | a section of your `AGENTS.md`, or `~/.codex/prompts/` |
| GitHub Copilot CLI | [`agents/copilot.agent.md`](agents/copilot.agent.md) | `.github/agents/unity-scene-size-guard.agent.md` |
| Anything else | [`agents/any-agent.md`](agents/any-agent.md) | — |

Two placeholders each: `{{package}}` (where you put this folder) and `{{config}}` (your project's
config). Write that config from [`config.example.md`](config.example.md) — naming your own
clear-and-regenerate calls and marker components is what makes the generic heuristics bite in
*your* codebase. Skip it and nothing breaks: the mechanical half runs unchanged and the generic
heuristics still apply. You lose the shortcuts, not the capability.

## Contributing

Issues and pull requests are welcome — see [`CONTRIBUTING.md`](CONTRIBUTING.md) and our
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). Release history is in
[`CHANGELOG.md`](CHANGELOG.md).

## License

[MIT](LICENSE) © 2026 yany79
