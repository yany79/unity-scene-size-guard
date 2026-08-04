# Unity Scene Size Guard — Core

> Portable, project- and agent-neutral body of the unity-scene-size-guard skill. It contains
> **no** project specifics — those live in the per-project **config** (§0). Don't edit this file
> to fit one project; change the config instead. To reuse the skill in another project, copy this
> package's folder and write a config — see *Porting it* at the end.
>
> Per-agent entry points are thin pointers at this file; the mechanics live in
> `scene_size_audit.py` beside it.
>
> **It reports; it never edits, and it never blocks.** The name says *guard* in the sense of a
> lookout, not a gate.

A scene is a shared conflict zone. Content lands in it that nobody meant to commit — generated
instances, baked previews, stray hierarchies — and none of it is visible from the Editor
hierarchy, because the hierarchy shows what is *there*, not what is *expensive*.

The audit has two halves, and only one is deterministic:

- **Mechanical** — split the scene into YAML documents, size each, attribute each to the
  hierarchy node that owns it, roll up per scene root, group prefab instances by source
  prefab. Same input, same answer, every time. That is `scene_size_audit.py`.
- **Judgement** — deciding whether a heavy subtree *legitimately* belongs in a scene. That is
  the rest of this document, and it is what actually finds the wins.

Do not re-derive the mechanical half in prose, and do not try to encode the judgement half in
the script.

This is an **analysis, not a change**. Analyzing is not fixing — shrinking a scene is its own
work, with its own review.

---

## 0. Configuration

The heuristics below are generic; what makes them *bite* is each project's own instantiation of
them — its clear-and-regenerate call, its marker component, its own write-ups of the Unity
traps. That lives in a project **config**, whose path your agent's pointer names.

Read these keys; if one is absent, use the fallback.

| Key | Meaning | Fallback |
|---|---|---|
| `regeneration_calls` | The project's clear-and-regenerate entry points, with call sites | Search for the idiom yourself (§1) |
| `generated_content_marker` | How to tell generated content from a hand-authored container | Inspect a known-generated child and a known-baked one, and diff their components |
| `container_prefab_rule` | The project's rule for where a container prefab may sit | §2's generic rule |
| `advisory_scope` | Which scene paths the commit-time advisory watches — a *narrowing* of the default | Every scene in the project; the shipped hook watches everything until `SCENE_SCOPE_PREFIX` narrows it |
| `guard_doc` | The project's own write-up of its commit-time size guard, if it has one beyond the shipped hook | none |
| `remedy_docs` | Where the project writes down the Unity traps in §Remedy | §Remedy's generic statements only |
| `search_note` | Any project-specific search gotcha | none |

If there is no config, the mechanical half still works unchanged and the generic heuristics
still apply — you lose the shortcuts, not the capability.

---

## When to reach for it

- A `.unity` file looks heavy, grew sharply, or produces an unreadable diff.
- A commit-time size advisory fired — the shipped hook, or a project's own guard named by
  `guard_doc` — and the answer was *analyze now*.
- Before moving bulk out of a scene, to size the target — and after, to prove it left.
- Any Unity YAML asset, not only scenes: point it at a `.prefab` for the same breakdown.

## Two tiers — the hook and this skill

The package ships **two** ways of noticing a fat scene. Neither requires the other, and they do
different jobs.

- **The hook is the automatic floor.** `hooks/pre-commit` sources `hooks/scene-size-advisory.sh`,
  which checks the staged `.unity` files against the two bars in `hooks/guard-config.sh` and, on a
  hit, prints the heaviest rows. It needs **no agent** — it is plain POSIX `sh` plus the parser —
  and it **always exits 0**. Someone with no AI tooling at all still gets told when a scene starts
  getting fat.
- **This skill is the optional upgrade.** A hook cannot hold a conversation: it cannot apply the
  judgement heuristics below, cannot write the top-5 table, and cannot discuss a remedy. That is
  what an agent reading this file adds. It is on-demand — the hook's output is one of the things
  that prompts it, but so is any of the triggers above.

**If you are an agent installing this package**, do what `install.py` does, conversationally — do
not accept the shipped defaults silently. Walk the project for `.unity` files, show the real
distribution, propose an absolute bar derived from it, say how many of the project's current
scenes that bar would flag *today*, and let the user confirm or adjust before you write
`hooks/guard-config.sh`. The install is the project's first audit; that is the moment the tool
proves its value, and a silent install throws it away.

## Run it

Paths below are relative to wherever you installed the package.

```bash
python scene_size_audit.py <path-to-scene>.unity
```

Any revision, with no checkout and no temp file — the script reads `-` as stdin:

```bash
git show <rev>:<path> | python scene_size_audit.py -
```

That form is also how a **staged** blob is audited (`git show :<path>`) rather than the working
copy.

| Flag | Effect |
|---|---|
| `--top N` | rows per section (default 5) |
| `--detail` | the per-kind drill-down behind rolled-up rows (also implied by raising `--top`) |
| `--json` | the same data as one object, including every drill-down group |
| `--assets-root PATH` | folder containing `Assets/`, for GUID resolution. Defaults to walking up from the input, then the cwd — set it explicitly when piping from `git show` outside the project root. |

Python 3, **standard library only** — no PyYAML, no other dependency. The scene is split on the
document-header line pattern, never parsed as real YAML: a true parse is slow, needs a
dependency, and loses the byte-accurate sizing this tool exists for.

**The script asserts two invariants before emitting anything**, and exits non-zero with an
internal-consistency error rather than printing a misleading report:

1. per-document bytes + the file header equal the input length — the *document split* is sound;
2. scene-root subtree bytes + `<unattributed>` + the header equal the input length — the
   *hierarchy attribution* is sound.

The second is the one that catches a dropped or double-counted subtree, which is the likelier
regression. There is no Python test harness here, so these assertions are the tool's regression
check: if one fires, fix the parser — don't read around it.

## Output contract

The script gives you mechanics. The **deliverable** is a judgement table you write from it:

> a **top-5 table**, one row per item or collapsed group, with exactly these columns —
> **short name** · **size** · **one-sentence description** · **is it legitimately in a scene,
> and why** · **how to move it out, if that is sane**.

Two rules make it readable:

- **Collapse same-type groups into a single row.** A list of many objects of one kind is one
  row naming the group — never one row per item, however large each item is. A thousand tiles
  produce **one** row, not a thousand. The script already collapses siblings by kind and rolls
  a parent's repeated prefab-instance children into a single `N x prefab instances (V variants)`
  row; keep that shape in the table.
- **Five rows maximum, and never pad.** A scene with three interesting things gets three rows.

## Judgement heuristics

### 1. The regeneration idiom — check this first

**Content baked into a scene that the code destroys and regenerates at runtime has no business
being serialized.** It is pure dead weight: it inflates every diff, and the running game never
uses the serialized copy.

Look for a clear-and-regenerate pair — a "destroy all children" call followed by a rebuild from
data — then ask, for each heavy subtree, whether that subtree is one of its targets. Projects
usually have one shared helper for this, so its call sites are a codebase-wide index of exactly
the content that should not be in a scene. `regeneration_calls` names them; otherwise search for
the idiom:

```bash
rg -n "DestroyImmediate|foreach.*transform.*Destroy" <asset-root>
```

**Pass the search path explicitly**, and check `search_note` — a tool that silently skips the
asset folder returns nothing, which reads exactly like "no callers".

### 2. The container-prefab rule

When the remedy is to move a subtree into a container prefab, that prefab goes **under** the
managed parent, never **on** it. A clear-children call that runs `DestroyImmediate` in edit mode
is legal on a whole prefab-instance root but **throws** on children *inside* one — so a
container placed *on* the managed parent breaks the very regeneration it was meant to survive.
See `container_prefab_rule` for the project's own statement of this.

### 3. Generated content vs a baked container — check the marker component

Do not discriminate by prefab-instance-ness. Editor-time generators commonly use
`PrefabUtility.InstantiatePrefab`, so freshly generated content *is* a prefab instance root and
`IsAnyPrefabInstanceRoot` false-positives. Check for a **marker component** the generator always
attaches instead: a child missing it is the hand-authored container you are about to lose. See
`generated_content_marker`.

### 4. Verify the resulting diff by document, never by eye

Unity reorders documents on save, so a textual diff is noise. Compare the **set** of
document-level `m_Name` values between `git show HEAD:<scene>` and the working copy: every
vanished name must be explainable, and **zero names added** is the signal that no self-dirty
drift crept in. If the project has a fuller per-document comparison recipe, `remedy_docs` names
it — read it there rather than reinventing one.

## Remedy

Moving bulk out of a scene has its own traps. Each is a real Unity behaviour, and
`remedy_docs` should point at the project's own write-up of it:

- **Identity-preserving overwrite** — replacing an asset's contents without minting a new GUID
  or new internal fileIDs, which would break every reference to it.
- **Replacing a prefab instance breaks inbound scene references** — a scene reference *into* an
  instance is keyed by that instance's stripped-object fileIDs, so re-instantiating silently
  nulls every field pointing at it. Silent in the Editor, `NullReferenceException` at runtime.
- **Redundant prefab-instance overrides cannot be stripped.** When the heavy row is *N copies
  of one prefab*, the weight is the per-instance override lists — and they cannot be trimmed
  after the fact, because Unity re-derives them from live object state. The only real lever is
  baking the shared laid-out values into the prefab so consumers have nothing to override. Do
  not plan a stripping tool.
- **Two file-level constraints, both of which corrupt quietly:** the scene must be **closed in
  the Editor** before any rewrite (an open scene overwrites the file on its next save), and if
  `*.unity` is pinned to LF in `.gitattributes`, a CRLF-injecting shell cmdlet must never touch
  it.

Analysis and remedy are separate steps. *Analyze now* means analyze.

## Scope

The parser works on **any Unity YAML asset** — point it at a `.prefab` and it reports the same
breakdown.

Whether a project's *commit-time advisory* watches prefabs as well as scenes is a project
decision, recorded with its reasoning in `guard_doc` — not a gap in this skill. The usual
argument for exempting prefabs: a prefab has already survived at least one round of deliberate
authoring, whereas a scene is where strays accumulate by accident — and relocating bulk from a
scene *into* a prefab is the intended fix, so penalising the destination would fight the goal.

## Porting it

Copy this repository's folder into the other project — anywhere you like, since nothing here
depends on its location — write a config supplying the §0 keys, and point the agent's own skill
mechanism at this file. The parser needs no changes: it takes a path or stdin and resolves GUIDs
by scanning `.meta` files under `Assets/`, which is a Unity convention rather than a project one.
Run `install.py` from inside the target repository to wire the hook; see `README.md`.

Keep project specifics **out of this file**. If you find yourself wanting to name a class, a
commit, or an asset path here, it belongs in the config.
