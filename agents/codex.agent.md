# Unity Scene Size Guard — OpenAI Codex

> Template — replace the `{{...}}` placeholders, then either paste the section below into your
> project's `AGENTS.md`, or save it as a reusable prompt in your Codex prompts directory
> (`~/.codex/prompts/unity-scene-size-guard.md`) so it is available as a slash command. Codex has
> no per-project agent-definition folder; check your Codex version's docs if either location has
> moved. See `{{package}}/README.md` for the full install steps.

## Unity scene size audits

**When to reach for this:** a `.unity` file looks heavy, grew sharply, or produces an unreadable
diff; this package's commit-time advisory fired and the answer is *analyze now*; or someone asks
why a scene is so big, what is bloating it, or how to shrink it.

**Authoritative definition:** open and follow `{{package}}/unity-scene-size-guard.core.md`. It
carries the run commands, the fixed top-5 output contract, and the judgement heuristics — treat it
as the complete specification of the behaviour, and do not re-derive it in prose. Read it together
with this project's config at `{{config}}`, which supplies the specifics the core deliberately
leaves out (the clear-and-regenerate call sites, the marker component, the advisory scope, and
where the remedy traps are written down).

The mechanical half is the checked-in parser beside the core, `{{package}}/scene_size_audit.py` —
Python 3.8+, standard library only, no install step:

```bash
python {{package}}/scene_size_audit.py <path-to-scene>.unity
```

Read-only analysis — **analyzing is not fixing.** With no config the mechanical half runs
unchanged and the generic heuristics still apply, so you lose the shortcuts, not the capability.
