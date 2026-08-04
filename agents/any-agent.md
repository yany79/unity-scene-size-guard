# Any other agent

There is nothing agent-specific in this package. The skill is **one Markdown file plus one Python
script** — no runtime, no plugin format, no registration step. Any agent that can read a file in
your repository can run it.

The recipe is three lines:

1. **Point the agent at the core**, `{{package}}/unity-scene-size-guard.core.md`. Tell it to open
   and follow that file, and to treat it as the complete specification of the behaviour rather
   than as background reading.
2. **Hand it the config path**, `{{config}}` — your project's instantiation of the core's §0 keys.
   Omit this if you have not written one; the core states its own fallbacks, the mechanical half
   runs unchanged, and the generic heuristics still apply. You lose the shortcuts, not the
   capability. See `{{package}}/config.example.md`.
3. **Done.** The parser it needs, `{{package}}/scene_size_audit.py`, sits beside the core and runs
   on Python 3.8+ with the standard library only.

Replace `{{package}}` with wherever you put this folder and `{{config}}` with your config file's
path. If your agent has a native "skill", "mode", "command" or "custom instructions" mechanism,
wrap those three lines in it and give it a trigger-focused description — the templates beside
this file (`claude.SKILL.md`, `codex.agent.md`, `copilot.agent.md`) are worked examples of exactly
that, and the description line in any of them is a good starting point.

If your agent has no such mechanism, pasting the three lines into a prompt works. So does telling
it: *"read `{{package}}/unity-scene-size-guard.core.md` and follow it to audit `<scene>`."*

## What the agent adds over the hook

The `pre-commit` hook this package installs needs no agent at all: it prints the heaviest rows at
commit time and always exits 0. What an agent adds is the half a hook cannot do — deciding
whether a heavy subtree *legitimately belongs* in a scene, writing the top-5 judgement table, and
talking through a remedy. Neither tier requires the other.
