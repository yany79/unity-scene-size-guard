---
name: unity-scene-size-guard
description: Audits a Unity YAML scene or prefab for size — what is actually big inside it, which hierarchy subtree owns those bytes, and whether that content legitimately belongs in a scene. Use when a .unity file looks heavy, grew sharply, or produces an unreadable diff; when this package's commit-time advisory fires and the answer is "analyze now"; or when the user says scene size, scene audit, why is this scene so big, what is bloating this scene, or asks to shrink or slim a scene.
---

# Unity Scene Size Guard

> Template — copy to `.claude/skills/unity-scene-size-guard/SKILL.md` in your project and replace
> the `{{...}}` placeholders. See `{{package}}/README.md` for the full install steps.

The authoritative body is the portable core at `{{package}}/unity-scene-size-guard.core.md`.
Open and follow it — it carries the run commands, the fixed top-5 output contract, and the
judgement heuristics. Read it together with this project's config at `{{config}}`, which supplies
the specifics the core deliberately leaves out (the clear-and-regenerate call sites, the marker
component, the advisory scope, and where the remedy traps are written down).

The mechanical half is the checked-in parser beside the core,
`{{package}}/scene_size_audit.py` — Python 3.8+, standard library only, no install step.

```bash
python {{package}}/scene_size_audit.py <path-to-scene>.unity
```

Read-only analysis — **analyzing is not fixing.** The config carries the rest of the scoping.

There is no config in a fresh project and that is fine: the mechanical half runs unchanged and
the generic heuristics still apply, so you lose the shortcuts, not the capability. See
`{{package}}/config.example.md` when you want to write one.
