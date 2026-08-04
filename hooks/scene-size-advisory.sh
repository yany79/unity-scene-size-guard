# unity-scene-size-guard -- commit-time advisory.
#
# This file is SOURCED, never executed. It is sourced by hooks/pre-commit, and
# users who already have their own pre-commit source it from theirs.
#
# THREE RULES, all load-bearing:
#
#   1. It NEVER calls exit. An exit here would terminate the sourcing hook and
#      silently swallow whatever checks came after it. A tool that breaks
#      someone else's guard is worse than no tool.
#   2. It leaves the shell exactly as it found it -- `set -e` state, IFS,
#      and a zero exit status -- because the source line may be the last
#      statement of the user's own hook.
#   3. Every external call tolerates failure. No interpreter, an unreadable
#      scene, a parser error, a repository with no commits: all of them reduce
#      to "say nothing further and carry on".
#
# Nothing here can block a commit or modify a file.

# ---------------------------------------------------------------------------
# Locate the package.
#
# `$0` is NOT this file: when sourced it is whichever hook sourced us. That is
# fine for hooks/pre-commit (core.hooksPath makes its dirname our hooks/), but
# wrong for a line spliced into the user's own .git/hooks/pre-commit. So the
# recorded location comes first: install.py writes it per clone with
#     git config scene-size-guard.dir <abs path to hooks/>
# ---------------------------------------------------------------------------
_ssg_pkg_dir() {
    if [ -n "${SCENE_GUARD_DIR:-}" ] && [ -r "${SCENE_GUARD_DIR}/guard-config.sh" ]; then
        printf '%s' "${SCENE_GUARD_DIR}"
        return 0
    fi

    _ssg_d=$(git config --get scene-size-guard.dir 2>/dev/null)
    if [ -n "${_ssg_d:-}" ] && [ -r "${_ssg_d}/guard-config.sh" ]; then
        printf '%s' "${_ssg_d}"
        return 0
    fi

    _ssg_d=$(dirname "$0" 2>/dev/null)
    if [ -n "${_ssg_d:-}" ] && [ -r "${_ssg_d}/guard-config.sh" ]; then
        printf '%s' "${_ssg_d}"
        return 0
    fi

    return 1
}

# Resolve a Python 3.8+ interpreter. Prints the command; empty if there is none.
# `py -3` is the Windows launcher and is two words on purpose -- the caller
# leaves the expansion unquoted so it splits.
_ssg_python() {
    # One statement of the floor: a future bump changes this line, not two.
    _ssg_probe='import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)'

    for _ssg_c in python3 python; do
        command -v "${_ssg_c}" >/dev/null 2>&1 || continue
        "${_ssg_c}" -c "${_ssg_probe}" >/dev/null 2>&1 || continue
        printf '%s' "${_ssg_c}"
        return 0
    done

    if command -v py >/dev/null 2>&1; then
        if py -3 -c "${_ssg_probe}" >/dev/null 2>&1; then
            printf 'py -3'
            return 0
        fi
    fi

    return 1
}

# Bytes -> a short human string. Integer arithmetic only; no bc, no printf %f.
_ssg_human() {
    if [ "$1" -ge 1048576 ] 2>/dev/null; then
        printf '%s.%s MB' "$(( $1 / 1048576 ))" "$(( ( $1 % 1048576 ) * 10 / 1048576 ))"
    elif [ "$1" -ge 1024 ] 2>/dev/null; then
        printf '%s KB' "$(( $1 / 1024 ))"
    else
        printf '%s B' "$1"
    fi
}

_ssg_run() {
    _ssg_dir=$(_ssg_pkg_dir) || return 0

    # `.` is a POSIX special built-in: sourcing a file that is missing -- or
    # that a user's edit left syntactically broken -- kills a non-interactive
    # shell on the spot. Check both before touching it, so a typo in the
    # settings file costs the user their advisory, never their commit.
    [ -r "${_ssg_dir}/guard-config.sh" ] || return 0
    sh -n "${_ssg_dir}/guard-config.sh" >/dev/null 2>&1 || return 0
    . "${_ssg_dir}/guard-config.sh"

    _ssg_root=$(dirname "${_ssg_dir}" 2>/dev/null) || _ssg_root="${_ssg_dir}/.."
    _ssg_parser="${_ssg_root}/scene_size_audit.py"

    # For display only: shorten the parser path to a repo-relative one when the
    # package lives inside the repository, so the printed command is copy-pasteable
    # rather than a wall of someone's home directory.
    _ssg_shown="${_ssg_parser}"
    _ssg_top=$(git rev-parse --show-toplevel 2>/dev/null) || _ssg_top=
    if [ -n "${_ssg_top}" ]; then
        case "${_ssg_parser}" in
            "${_ssg_top}"/*) _ssg_shown="${_ssg_parser#"${_ssg_top}"/}" ;;
        esac
    fi

    _ssg_staged=$(git diff --cached --name-only --diff-filter=d 2>/dev/null)
    [ -n "${_ssg_staged:-}" ] || return 0

    _ssg_py=
    _ssg_py_tried=0
    _ssg_warned=0

    # A here-doc keeps the loop in THIS shell, so _ssg_warned survives it.
    while IFS= read -r _ssg_path; do
        [ -n "${_ssg_path}" ] || continue

        case "${_ssg_path}" in
            *.unity) ;;
            *) continue ;;
        esac

        # An empty prefix makes this pattern `*`, which matches everything --
        # so the shipped default needs no special case.
        case "${_ssg_path}" in
            "${SCENE_SCOPE_PREFIX:-}"*) ;;
            *) continue ;;
        esac

        # Staged blob; skip anything git cannot size.
        _ssg_new=$(git cat-file -s ":${_ssg_path}" 2>/dev/null) || continue
        [ -n "${_ssg_new}" ] || continue

        # No previous blob means a new file, or a repository with no commits.
        # Absolute check only -- never report infinite growth.
        _ssg_old=$(git cat-file -s "HEAD:${_ssg_path}" 2>/dev/null) || _ssg_old=

        _ssg_note=
        if [ "${_ssg_new}" -ge "${SCENE_ABSOLUTE_BYTES:-3145728}" ] 2>/dev/null; then
            _ssg_note="over the $(_ssg_human "${SCENE_ABSOLUTE_BYTES:-3145728}") bar"
        elif [ -n "${_ssg_old}" ] && [ "${_ssg_old}" -gt 0 ] 2>/dev/null; then
            _ssg_delta=$(( _ssg_new - _ssg_old ))
            if [ "${_ssg_delta}" -gt "${SCENE_GROWTH_BYTES:-256000}" ] 2>/dev/null; then
                _ssg_note="grew $(_ssg_human "${_ssg_delta}") this change"
            elif [ "${_ssg_new}" -ge "${SCENE_GROWTH_FLOOR_BYTES:-512000}" ] 2>/dev/null &&
                 [ "$(( _ssg_delta * 100 / _ssg_old ))" -gt "${SCENE_GROWTH_PCT:-20}" ] 2>/dev/null
            then
                _ssg_note="grew $(( _ssg_delta * 100 / _ssg_old ))% this change"
            fi
        fi

        [ -n "${_ssg_note}" ] || continue

        printf '\nscene-size-guard: %s  %s  (%s)\n' \
            "${_ssg_path}" "$(_ssg_human "${_ssg_new}")" "${_ssg_note}" >&2

        if [ "${_ssg_py_tried}" -eq 0 ]; then
            _ssg_py_tried=1
            _ssg_py=$(_ssg_python) || _ssg_py=
        fi

        if [ -z "${_ssg_py}" ]; then
            if [ "${_ssg_warned}" -eq 0 ]; then
                _ssg_warned=1
                printf '  (no Python 3.8+ on PATH - install one to see the breakdown)\n' >&2
            fi
            continue
        fi

        if [ ! -r "${_ssg_parser}" ]; then
            if [ "${_ssg_warned}" -eq 0 ]; then
                _ssg_warned=1
                printf '  (scene_size_audit.py not found beside the hook)\n' >&2
            fi
            continue
        fi

        # A hook's working directory is the repository root, so the parser's
        # walk-up for Assets/ finds it and --assets-root is not needed -- which
        # matters here because we pipe from `git show`, and piping from outside
        # the project root is exactly the case that needs it.
        # Order matters: 1>&2 first, so stdout goes to the REAL stderr; only then
        # is stderr silenced. The other order sends the report to /dev/null.
        git show ":${_ssg_path}" 2>/dev/null |
            ${_ssg_py} "${_ssg_parser}" - --top 3 1>&2 2>/dev/null

        printf '  Full report: %s %s %s\n' \
            "${_ssg_py}" "${_ssg_shown}" "${_ssg_path}" >&2
    done <<_SSG_EOF
${_ssg_staged}
_SSG_EOF

    return 0
}

# ---------------------------------------------------------------------------
# Run it, restoring the caller's shell options around the body, and finish on a
# true statement so sourcing this file never changes the caller's exit status.
# ---------------------------------------------------------------------------
case "$-" in *e*) _ssg_had_e=1 ;; *) _ssg_had_e=0 ;; esac
set +e

_ssg_run

[ "${_ssg_had_e}" -eq 1 ] && set -e

unset _ssg_c _ssg_d _ssg_dir _ssg_root _ssg_parser _ssg_shown _ssg_top _ssg_probe
unset _ssg_staged _ssg_path _ssg_new _ssg_old
unset _ssg_delta _ssg_note _ssg_py _ssg_py_tried _ssg_warned _ssg_had_e
unset -f _ssg_pkg_dir _ssg_python _ssg_human _ssg_run 2>/dev/null

:
