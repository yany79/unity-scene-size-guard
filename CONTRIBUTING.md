# Contributing

Thanks for looking. This is a small, single-purpose tool and it is meant to stay that way —
a Markdown skill body, one Python script, a config example and a git hook. The most useful
contributions are the ones that keep it that size.

## Ground rules the code has to keep

These are not style preferences; breaking one of them breaks the tool's promise.

1. **The hook never blocks.** `hooks/pre-commit` ends in an unconditional `exit 0`, and every
   external call inside the advisory tolerates failure. No interpreter, an unreadable scene, a
   parser error, a repository with no commits — all of them reduce to "say nothing further and
   carry on". A guard that can cost someone their commit gets uninstalled the same day.
2. **`hooks/scene-size-advisory.sh` never calls `exit`.** It is *sourced*, both by our own
   `pre-commit` and — for users who already have hooks — from theirs. An `exit` in it would
   terminate their hook early and silently swallow their own later checks.
3. **The parser never edits.** It reads a path or stdin and prints. Analyzing is not fixing.
4. **Zero dependencies.** Python 3.8+, standard library only. No PyYAML: a true YAML parse is
   slow, adds a dependency, and loses the byte-accurate sizing the tool exists for.
5. **The two invariants stay.** Before any report is emitted the parser asserts that the document
   split and the hierarchy attribution each tile the input byte-exactly, and exits non-zero if
   either fails. There is no test harness here; those assertions *are* the regression check. Do
   not weaken one to make a new case pass.
6. **Shell is POSIX `sh`, not `bash`.** Git executes hooks with `sh`, including the one bundled
   with Git for Windows. No arrays, no `[[ ]]`, no `local` in the strict sense, no bashisms.
7. **The core stays project-neutral.** `unity-scene-size-guard.core.md` must name no specific
   project's classes, paths or commits. Anything project-specific belongs in a config — see
   `config.example.md`.

## Changing the parser

If you touch `scene_size_audit.py`, re-check the Python floor. The version guard near the top
catches an *old interpreter*, but it cannot rescue a `SyntaxError` — so if you introduce syntax
newer than 3.8 (`match`, `str.removeprefix`, builtin generic subscripts, the walrus operator in a
3.8-invalid position), the guard will never run and the file will simply fail to parse. Either
avoid the syntax or raise the stated floor in the guard, the module docstring, and the README
together.

Run it against a real scene before and after, and diff the output. `--json` makes that easy.

## Changing the hook

Test the failure paths as deliberately as the happy path:

- no Python interpreter on `PATH`
- a malformed or truncated `.unity` file
- a newly added scene with no previous blob
- a repository with no commits
- `hooks/scene-size-advisory.sh` missing, moved or unreadable
- the whole package directory deleted while a spliced source line remains in an existing hook

Every one of those must leave the commit intact and the exit code 0. The last two are the ones
people get wrong: `.` is a POSIX *special built-in*, so a failed source terminates a
non-interactive shell immediately, before any trailing `exit 0` can run. That is why
`hooks/pre-commit` guards the source with `[ -r ... ]`, and why the line the installer prints for
manual splicing uses the `if ...; then ...; fi` form rather than `&&`. Plain `bash` happens to
return 0 in these cases, which is exactly why the bug hides during development and fires for
someone else.

Test on Windows as well as a Unix. This is a Unity tool; a great many of its users are on
Windows, and "untested on Windows" is not acceptable here.

## Pull requests

- One change per pull request, with a sentence on the problem it solves.
- If you are adding a capability, say why it belongs in a two-file tool rather than in the
  caller. "It would be handy" is a fair answer to hear *no* to.
- Update `CHANGELOG.md`.
- Be kind — see [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## Reporting a bug

Include the Unity version, the Python version, the operating system, and — if you can share it —
the output of `python scene_size_audit.py <scene> --json`. If an invariant assertion fired, that
message is the whole bug report; paste it verbatim.
