# unity-scene-size-guard — settings.
#
# Plain POSIX sh, sourced by scene-size-advisory.sh. Edit freely; it is yours.
# install.py writes SCENE_ABSOLUTE_BYTES here after measuring your project; the
# growth settings keep the documented defaults below, unless you answer `edit` at
# its prompt, which writes all four.
#
# Nothing in this file can block a commit. The hook always exits 0.

# --- Why there are two bars -------------------------------------------------
#
# An ABSOLUTE bar catches a scene that is born huge. It is the obvious one to
# reach for, and on its own it is the weaker of the two: by the time a scene
# crosses it, the growth happened months ago and the fix is archaeology.
#
# A GROWTH bar catches a scene creeping back up, which is the realistic failure
# mode. It fires while the change is small and the context is still fresh --
# which is the only moment the warning is cheap to act on.
#
# Keep both. They fail in opposite directions.

# --- Absolute bar -----------------------------------------------------------
# Fire when the resulting scene is at least this many bytes.
# Default 3 MiB. install.py replaces this with a value derived from your own
# scenes -- a bar that is not relative to your project means very little.
SCENE_ABSOLUTE_BYTES=3145728

# --- Growth bar -------------------------------------------------------------
# Fire when this change grows a scene by more than SCENE_GROWTH_BYTES,
# or by more than SCENE_GROWTH_PCT percent once the RESULTING scene has
# reached SCENE_GROWTH_FLOOR_BYTES.
#
# The floor is what keeps ordinary authoring on small scenes quiet: without it,
# a 40 KB scene growing to 50 KB fires. It is a tunable starting value, not a
# spec'd one -- lower it if your scenes are small and you want a tighter watch.
SCENE_GROWTH_BYTES=256000          # 250 KB
SCENE_GROWTH_PCT=20                # percent
SCENE_GROWTH_FLOOR_BYTES=512000    # 500 KB

# --- Scope ------------------------------------------------------------------
# Restrict the hook to scenes under this path prefix. EMPTY BY DEFAULT: your
# project's layout is yours, and a tool that ships someone else's folder
# convention watches nothing in most repositories.
#
# Narrow it when part of the tree is not yours to act on -- vendored packages,
# imported sample scenes -- because an advisory nobody can act on is noise.
# It is a plain path prefix matched from the repository root, not a glob:
#
#     SCENE_SCOPE_PREFIX=Assets/Game/
#
SCENE_SCOPE_PREFIX=
