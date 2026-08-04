"""Install unity-scene-size-guard's commit-time advisory into a Unity project.

The install is the project's first audit: rather than asking for thresholds nobody can
answer before running one, this measures the project's scenes, prints the real
distribution, proposes an absolute bar derived from it, and says how many of the current
scenes that bar would flag today. You confirm or adjust.

Usage:
    python install.py [--yes] [--dry-run] [--uninstall]

Run it from anywhere inside the target repository. Python 3.8+, standard library only.
"""

import argparse
import os
import re
import subprocess
import sys

if sys.version_info < (3, 8):
    sys.stderr.write("install.py requires Python 3.8 or newer\n")
    raise SystemExit(2)

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
HOOKS_DIR = os.path.join(PKG_DIR, "hooks")
CONFIG_PATH = os.path.join(HOOKS_DIR, "guard-config.sh")

MIB = 1024 * 1024

# Directories Unity and the build generate. Every Unity .gitignore excludes them, so
# the hook can never see a scene inside one -- but Library/PackageCache alone can hold
# a hundred package sample scenes, which would headline the "heaviest" list with a file
# nobody here authored AND skew the percentile the bar is derived from. Matched
# case-insensitively, the way Unity's own .gitignore writes them ([Ll]ibrary/, ...).
SKIP_DIRS = {".git", "library", "temp", "logs", "obj", "build", "builds"}

# The absolute bar is rounded up to one of these, and clamped to the range. Round
# numbers on purpose: a bar of "4.37 MB" invites tuning nobody has the data to do.
BUCKETS_MIB = [0.5, 1, 2, 3, 5, 8, 10, 15, 20]
FALLBACK_MIB = 3  # middle bucket, used when the project has no scenes to measure

# Growth defaults. Unlike the absolute bar these are NOT derived: the size of a
# reasonable *change* is a property of authoring rhythm, not of project scale.
GROWTH_BYTES = 256000  # 250 KB
GROWTH_PCT = 20
GROWTH_FLOOR_BYTES = 512000  # 500 KB

# git config keys we own. `dir` is what lets the advisory find itself when it has
# been sourced from the user's own hook, where $0 is their file, not ours.
KEY_DIR = "scene-size-guard.dir"
KEY_CLAIMED = "scene-size-guard.hookspathclaimed"
KEY_PREVIOUS = "scene-size-guard.previoushookspath"


# --------------------------------------------------------------------------- git


def git(args, root=None):
    """Run a git command. Returns stripped stdout, or None if it failed."""
    try:
        out = subprocess.run(
            ["git"] + args,
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            universal_newlines=True,
        )
    except (OSError, ValueError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip()


def repo_root():
    root = git(["rev-parse", "--show-toplevel"])
    if not root:
        sys.stderr.write(
            "Not inside a git repository.\n"
            "\n"
            "This installs a git hook, so it needs one. cd into your Unity project\n"
            "(or run `git init` there first) and try again.\n"
        )
        raise SystemExit(1)
    return os.path.abspath(root)


def git_dir(root):
    d = git(["rev-parse", "--absolute-git-dir"], root)
    return os.path.abspath(d) if d else os.path.join(root, ".git")


# ----------------------------------------------------------------------- measure


def find_scenes(root):
    """Every .unity file under root, as (size, repo-relative path), largest first."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        for name in filenames:
            if not name.endswith(".unity"):
                continue
            full = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            found.append((size, rel))
    found.sort(key=lambda item: (-item[0], item[1]))
    return found


def nearest_rank(sorted_sizes, num, den):
    """Nearest-rank quantile: the ceil(num/den * N)-th smallest size.

    The quantile arrives as a fraction rather than a float so the rank is exact
    integer arithmetic -- no rounding to argue about at a bucket boundary.
    """
    n = len(sorted_sizes)
    rank = (num * n + den - 1) // den  # ceil(num * n / den)
    return sorted_sizes[max(1, min(n, rank)) - 1]


def propose_bar(scenes):
    """(bytes, explanation) for the proposed absolute bar."""
    if not scenes:
        return int(FALLBACK_MIB * MIB), "no scenes found, so this is the documented default"

    ascending = sorted(size for size, _ in scenes)
    p90 = nearest_rank(ascending, 9, 10)
    raw = p90 * 1.5

    for bucket in BUCKETS_MIB:
        if bucket * MIB >= raw:
            return int(bucket * MIB), "1.5x your 90th-percentile scene, rounded up"
    return int(BUCKETS_MIB[-1] * MIB), "1.5x your 90th-percentile scene, clamped to the maximum"


def human(size):
    if size >= MIB:
        return "%.1f MB" % (size / float(MIB))
    if size >= 1024:
        return "%d KB" % (size // 1024)
    return "%d B" % size


def print_distribution(scenes):
    if not scenes:
        print("No .unity files found under this repository.")
        print("Nothing to measure, so the shipped default is used instead.")
        print()
        return

    ascending = sorted(size for size, _ in scenes)
    print("%d scene%s found." % (len(scenes), "" if len(scenes) == 1 else "s"))
    print("  smallest   %10s" % human(ascending[0]))
    print("  median     %10s" % human(nearest_rank(ascending, 1, 2)))
    print("  p90        %10s" % human(nearest_rank(ascending, 9, 10)))
    print("  largest    %10s   %s" % (human(scenes[0][0]), scenes[0][1]))
    print()
    print("Heaviest:")
    for size, path in scenes[:5]:
        print("  %10s   %s" % (human(size), path))
    print()


# ------------------------------------------------------------------------- write


def write_config(bar, growth_bytes, growth_pct, growth_floor, dry_run):
    """Rewrite the threshold assignments in guard-config.sh, preserving every comment."""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        sys.stderr.write("Cannot read %s: %s\n" % (CONFIG_PATH, exc))
        raise SystemExit(1)

    replacements = {
        "SCENE_ABSOLUTE_BYTES": str(bar),
        "SCENE_GROWTH_BYTES": str(growth_bytes),
        "SCENE_GROWTH_PCT": str(growth_pct),
        "SCENE_GROWTH_FLOOR_BYTES": str(growth_floor),
    }
    for key, value in replacements.items():
        pattern = re.compile(r"^%s=\S*" % re.escape(key), re.MULTILINE)
        if not pattern.search(text):
            sys.stderr.write("guard-config.sh has no %s= line; not editing it.\n" % key)
            raise SystemExit(1)
        text = pattern.sub("%s=%s" % (key, value), text, count=1)

    if dry_run:
        print("would write %s" % CONFIG_PATH.replace(os.sep, "/"))
        for key, value in replacements.items():
            print("    %s=%s" % (key, value))
        return

    # newline="\n": the hook must stay LF even when written from Windows.
    with open(CONFIG_PATH, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote %s" % CONFIG_PATH.replace(os.sep, "/"))


# -------------------------------------------------------------------------- wire


def same_path(a, b):
    if not a or not b:
        return False
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def existing_own_hooks(root):
    """Non-sample hooks already present in the repository's hooks directory."""
    hooks = os.path.join(git_dir(root), "hooks")
    if not os.path.isdir(hooks):
        return []
    return sorted(
        name
        for name in os.listdir(hooks)
        if not name.endswith(".sample") and os.path.isfile(os.path.join(hooks, name))
    )


def undo_line(previous):
    if previous:
        return "git config core.hooksPath '%s'" % previous
    return "git config --unset core.hooksPath"


def splice_line(root):
    """The line to paste into an existing pre-commit.

    `if ...; then ...; fi`, never `[ -r f ] && . f`: the && form returns 1 when the
    file is absent, which would fail the user's hook if pasted at its end. And a
    concrete path, never $(dirname "$0") -- there $0 is *their* hook.
    """
    advisory = os.path.join(HOOKS_DIR, "scene-size-advisory.sh")
    advisory = os.path.relpath(advisory, root).replace(os.sep, "/")
    if advisory.startswith(".."):
        advisory = os.path.abspath(os.path.join(HOOKS_DIR, "scene-size-advisory.sh"))
        advisory = advisory.replace(os.sep, "/")
    return 'if [ -r "%s" ]; then . "%s"; fi' % (advisory, advisory)


def wire(root, dry_run):
    """DD5's three cases. Returns nothing; prints what it did and how to undo it."""
    configured = git(["config", "--get", "core.hooksPath"], root)
    hooks_posix = HOOKS_DIR.replace(os.sep, "/")

    resolved = configured
    if configured and not os.path.isabs(configured):
        resolved = os.path.join(root, configured)
    ours = same_path(resolved, HOOKS_DIR)

    if not dry_run:
        # Record where we are, in every case. The advisory cannot work this out for
        # itself when it has been sourced from the user's own hook -- there $0 is
        # their file, not ours -- so this key is what makes case (c) function at all.
        git(["config", KEY_DIR, hooks_posix], root)

        # Remember the pre-install value BEFORE case (a) below claims it, so
        # --uninstall can put it back. Not when it is already ours: on a re-run that
        # would record our own path as "previous", and --uninstall would then
        # restore us to us.
        if configured and not ours and not git(["config", "--get", KEY_PREVIOUS], root):
            git(["config", KEY_PREVIOUS, configured], root)

    # (b) already wired to us -- an honest re-run
    if ours:
        previous = git(["config", "--get", KEY_PREVIOUS], root)
        print("already installed, hook wiring unchanged")
        print()
        print("To remove the wiring:")
        print("    %s" % undo_line(previous))
        return

    # (c) someone else owns core.hooksPath, or the repo has its own hooks
    own = existing_own_hooks(root)
    if configured or own:
        if configured:
            reason = "core.hooksPath is already set to '%s'" % configured
        else:
            reason = "this repository already has hooks (%s)" % ", ".join(own)
        print("Not changing your hook wiring: %s." % reason)
        if dry_run:
            print("would run: git config %s '%s'" % (KEY_DIR, hooks_posix))
        print()
        print("core.hooksPath is repository-wide, so claiming it would silently disable")
        print("every hook you already have. Add this line to your pre-commit instead:")
        print()
        print("    %s" % splice_line(root))
        print()
        print("It is self-guarding and status-neutral, so it is safe as the last line of")
        print("your hook and stays safe if this package is later deleted.")
        return

    # (a) nothing in the way -- claim it
    if dry_run:
        print("would run: git config core.hooksPath '%s'" % hooks_posix)
        print("would run: git config %s '%s'" % (KEY_DIR, hooks_posix))
        print()
        print("To undo afterwards: %s" % undo_line(None))
        return

    git(["config", "core.hooksPath", hooks_posix], root)
    git(["config", KEY_CLAIMED, "true"], root)
    print("wired core.hooksPath -> %s" % hooks_posix)
    print()
    print("To undo:")
    print("    %s" % undo_line(None))
    print("or run this installer with --uninstall.")


def uninstall(root):
    # We only ever claim core.hooksPath when it was empty (DD5 case (a)) -- an
    # existing value makes the installer refuse to touch it. So there is never an
    # overwritten value to put back, and unsetting IS the restore.
    claimed = git(["config", "--get", KEY_CLAIMED], root)

    if claimed == "true":
        git(["config", "--unset", "core.hooksPath"], root)
        print("unset core.hooksPath")
    else:
        print("core.hooksPath was not claimed by this installer; leaving it alone.")

    for key in (KEY_DIR, KEY_CLAIMED, KEY_PREVIOUS):
        git(["config", "--unset", key], root)

    print()
    print("If you spliced the source line into your own pre-commit, remove it by hand -")
    print("this installer never edited that file, so it will not edit it now.")


# -------------------------------------------------------------------------- main


def confirm(bar, scenes, interactive):
    """Returns the accepted (bar, growth_bytes, growth_pct, growth_floor)."""
    if not interactive:
        return bar, GROWTH_BYTES, GROWTH_PCT, GROWTH_FLOOR_BYTES

    while True:
        try:
            answer = input("Accept these? [Y/n/edit] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return bar, GROWTH_BYTES, GROWTH_PCT, GROWTH_FLOOR_BYTES

        if answer in ("", "y", "yes"):
            return bar, GROWTH_BYTES, GROWTH_PCT, GROWTH_FLOOR_BYTES
        if answer in ("n", "no"):
            print("Nothing written.")
            raise SystemExit(0)
        if answer in ("e", "edit"):
            # KB here means 1024 bytes, matching human() and the summary line above.
            # Dividing by 1000 would offer "256" one screen after printing "250 KB".
            bar = ask_int("Absolute bar, in MB", bar // MIB) * MIB
            growth = ask_int("Growth bar, in KB", GROWTH_BYTES // 1024) * 1024
            pct = ask_int("Growth bar, in percent", GROWTH_PCT)
            floor = ask_int("Percentage arm applies above, in KB", GROWTH_FLOOR_BYTES // 1024) * 1024
            print()
            report_flagged(bar, scenes)
            print()
            return bar, growth, pct, floor
        print("Please answer y, n, or edit.")


def ask_int(prompt, default):
    while True:
        try:
            raw = input("%s [%d]: " % (prompt, default)).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        if not raw:
            return default
        try:
            value = int(raw)
        except ValueError:
            print("Please enter a whole number.")
            continue
        if value <= 0:
            print("Please enter a positive number.")
            continue
        return value


def report_flagged(bar, scenes, why=None):
    """The sentence that makes the number real."""
    suffix = ("  (%s)" % why) if why else ""
    print("Proposed absolute bar: %s%s" % (human(bar), suffix))
    if not scenes:
        return

    flagged = [item for item in scenes if item[0] >= bar]
    if flagged:
        print(
            "  flags %d of %d today: %s"
            % (
                len(flagged),
                len(scenes),
                ", ".join(path for _, path in flagged[:3])
                + (", ..." if len(flagged) > 3 else ""),
            )
        )
        return
    # A zero count is an expected outcome, not a miss -- but say so out loud, and
    # name the largest scene so the reader can see it is headroom and lower it.
    print(
        "  flags 0 of %d today; largest is %s at %s"
        % (len(scenes), scenes[0][1], human(scenes[0][0]))
    )
    print("  That is headroom, not a miss: the absolute bar is the born-huge backstop,")
    print("  and the growth bar below is what catches a scene creeping back up.")


def main():
    parser = argparse.ArgumentParser(
        description="Install the unity-scene-size-guard commit-time advisory.",
    )
    parser.add_argument("--yes", action="store_true", help="accept the derived proposal without prompting")
    parser.add_argument("--dry-run", action="store_true", help="print every action, write nothing")
    parser.add_argument("--uninstall", action="store_true", help="restore the previous state")
    args = parser.parse_args()

    root = repo_root()

    if args.uninstall:
        uninstall(root)
        return

    # A closed or piped stdin means CI or a scripted setup: never hang on a prompt
    # that will never be answered.
    interactive = sys.stdin.isatty() and not args.yes and not args.dry_run

    print("unity-scene-size-guard")
    print("repository: %s" % root.replace(os.sep, "/"))
    print()

    scenes = find_scenes(root)
    print_distribution(scenes)

    bar, why = propose_bar(scenes)
    report_flagged(bar, scenes, why)
    print(
        "Growth bar: %s, or %d%% once the resulting scene reaches %s."
        % (human(GROWTH_BYTES), GROWTH_PCT, human(GROWTH_FLOOR_BYTES))
    )
    print()

    bar, growth, pct, floor = confirm(bar, scenes, interactive)

    write_config(bar, growth, pct, floor, args.dry_run)
    print()

    wire(root, args.dry_run)
    print()
    print("From now on, `git commit` warns when a staged scene crosses either bar.")
    print("It prints a table and always exits 0 - it can never block a commit.")
    print("Settings live in hooks/guard-config.sh and are safe to edit.")


if __name__ == "__main__":
    main()
