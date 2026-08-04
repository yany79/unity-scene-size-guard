# Unity Scene Size Guard config (template)

Copy this file to a location in your project — `.agents/unity-scene-size-guard/config.md` and
`docs/scene-size-guard-config.md` are both fine — fill it in, and point your agent's stub at it
via the `{{config}}` placeholder (see `agents/`).

It is plain Markdown read by an agent, not by a parser. Keep the key names, write whatever prose
makes the answer clear underneath them, and link to files in your own repository rather than
copying their contents here.

**Everything project-specific belongs in this file**, which is what keeps
`unity-scene-size-guard.core.md` portable. If you find yourself wanting to name a class, a commit
or an asset path in the core, it belongs here instead.

## Do you need one?

No. **With no config the mechanical half runs unchanged and the generic heuristics still apply —
you lose the shortcuts, not the capability.** Every key below has a documented fallback, and each
fallback is a way of *working the answer out* rather than a degraded mode.

What a config buys you is time and precision: instead of searching for your clear-and-regenerate
idiom, the agent is told where it is; instead of diffing two children's components to guess which
one is generated, it is told the marker. Write the keys you can answer and leave the rest out.

## The keys

Each corresponds to a row in core §0.

| Key | What it answers | If you omit it |
|---|---|---|
| `regeneration_calls` | Where your project clears and regenerates content at runtime, with call sites | The agent searches for the idiom itself (core §1) |
| `generated_content_marker` | How to tell generated content from a hand-authored container | The agent inspects a known-generated child and a known-baked one and diffs their components |
| `container_prefab_rule` | Your project's rule for where a container prefab may sit | Core §2's generic rule |
| `advisory_scope` | Which scene paths the commit-time advisory watches — a *narrowing* of the default | Every scene; the shipped hook watches everything until `SCENE_SCOPE_PREFIX` is set |
| `guard_doc` | Your own write-up of a size guard, if you have one beyond the shipped hook | none |
| `remedy_docs` | Where your project writes down the Unity traps in core §Remedy | Core §Remedy's generic statements only |
| `search_note` | Any project-specific search gotcha | none |

`regeneration_calls` is the one worth the most effort. Most projects have exactly one shared
"destroy all children" helper, and its call sites are a codebase-wide index of precisely the
content that has no business being serialized into a scene. Finding it once and writing it down
here turns the tool's first heuristic from a search into a lookup.

`search_note` looks trivial and is not. If your repository has an ignore file, a search tool
default, or a submodule boundary that quietly excludes your asset folder, then a search returns
nothing — which reads exactly like *no callers*, and sends the whole audit down the wrong path.
Write the gotcha down.

---

# Worked example

Everything below is **fictional** — a made-up project, to show the shape. Replace all of it.

# Unity Scene Size Guard config — Orchard

Project config for the portable unity-scene-size-guard skill. Read by the core, whose §0 defines
these keys and their fallbacks.

## Core keys

- `advisory_scope`: `.unity` files under `Assets/Orchard/` only — the `Assets/ThirdParty/` sample
  scenes are vendor content nobody here would act on, so an advisory on them is pure noise.
- `guard_doc`: [docs/scene-size-policy.md](docs/scene-size-policy.md)
- `search_note`: `Assets/` is listed in this repo's `.ignore`, so an unscoped `rg` silently skips
  the entire codebase. Always pass the path explicitly: `rg -n "ClearChildren" Assets/`.

### `regeneration_calls`

`TransformExtensions.ClearChildren` (`Assets/Orchard/Scripts/Util/TransformExtensions.cs:31`) is
the shared clear-children helper, so its call sites index the content that is rebuilt at runtime.
Verified 2026-05-12:

`TransformExtensions.cs:31` (the definition) · `OrchardGrid.Awake:88` ·
`InventoryPanel.Rebuild:142` · `WeatherOverlay.Start:57`

The find that motivated writing this config:

| What | Owner | Weight |
|---|---|---|
| 640 tree instances | `OrchardGrid.Awake` | 1.9 MB (78% of the scene) |

### `generated_content_marker`

Generated trees always carry a `PlantedTree` component, so a child **without** one is a
hand-authored container about to be lost. Note that the editor-time generator uses
`PrefabUtility.InstantiatePrefab`, so generated trees *are* prefab instance roots and
`IsAnyPrefabInstanceRoot` false-positives — the marker component is the test, not
prefab-instance-ness.

### `container_prefab_rule`

The container prefab goes **under** `OrchardGrid`, never **on** it. `ClearChildren` runs
`DestroyImmediate` in edit mode, which is legal on a whole prefab-instance root but throws on
children *inside* one — so a container placed *on* the managed parent breaks the regeneration it
was meant to survive.

### `remedy_docs`

| Core §Remedy item | Where it is written down |
|---|---|
| Identity-preserving overwrite | [docs/assets.md](docs/assets.md#overwriting-in-place) |
| Inbound scene references | [docs/prefabs.md](docs/prefabs.md#replacing-an-instance) |
| Redundant overrides | [docs/prefabs.md](docs/prefabs.md#overrides) |
| Per-document diff recipe | [docs/yaml-diffs.md](docs/yaml-diffs.md) |

`*.unity` is pinned `eol=lf` in `.gitattributes` here, so the core's CRLF warning applies: write
scene files with a tool that does not inject CRLF.

## Worked example — the run that motivated this config

```bash
git show HEAD~40:Assets/Orchard/Scenes/Farm.unity | python scene_size_audit.py -
```

2,431,088 B total; `Grid` 78%; one collapsed row of `640 x prefab instances (9 variants)`. That
subtree moved into `BakedOrchard.prefab` and took the scene to 244 KB. Keep a note like this: the
answer is known, so it doubles as a regression fixture.
