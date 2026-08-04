---
name: unity-scene-size-guard
description: "Audits a Unity YAML scene or prefab for size — what is actually big inside it, which hierarchy subtree owns those bytes, and whether that content legitimately belongs in a scene. Use when a .unity file looks heavy, grew sharply, or produces an unreadable diff; when this package's commit-time advisory fires and the answer is \"analyze now\"; or when the user says scene size, scene audit, why is this scene so big, what is bloating this scene, or asks to shrink or slim a scene."
---

> Template — copy to `.github/agents/unity-scene-size-guard.agent.md` in your project and replace
> the `{{...}}` placeholders. See `{{package}}/README.md` for the full install steps.

Audits a Unity YAML scene or prefab for size and reports what belongs there and what does not.

**Authoritative definition:** open and follow `{{package}}/unity-scene-size-guard.core.md`,
reading this project's config at `{{config}}` and any files they reference. Treat the core as the
complete specification of this agent's behavior. The mechanical half is the checked-in parser
beside the core, `{{package}}/scene_size_audit.py` — Python 3.8+, standard library only, no
install step.

Read-only analysis — **analyzing is not fixing.** The config carries the rest of the scoping; with
no config the mechanical half runs unchanged and the generic heuristics still apply.

This wrapper exists only to expose the capability to GitHub Copilot CLI, which has no native
skills mechanism.
