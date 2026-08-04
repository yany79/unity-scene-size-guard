"""Scene size audit - the mechanical half of the unity-scene-size-guard skill.

Parses a Unity YAML scene (or any Unity YAML asset) as a stream of documents, sizes each
document exactly, attributes it to the hierarchy node that owns it, rolls the bytes up the
parent chain, and collapses same-type sibling groups into one row.

Deliberately NOT a YAML parser: a scene is split on the document header line pattern only.
A real YAML parse of a 4 MB scene is slow, needs a third-party dependency, and would lose the
byte-accurate sizing this tool exists for. Python 3.8+, standard library only.

The judgement half - whether a heavy subtree legitimately belongs in a scene - is not here.
It lives in unity-scene-size-guard.core.md and is applied by the agent reading this output.

Usage:
    python scene_size_audit.py <scene-path|-> [--top N] [--json] [--detail]
                                              [--assets-root PATH]

    git show <rev>:<path> | python scene_size_audit.py -
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict

if sys.version_info < (3, 8):
    sys.stderr.write("scene_size_audit.py requires Python 3.8 or newer\n")
    raise SystemExit(2)

DEFAULT_TOP = 5

# A parent's children of one family (prefab instances / plain GameObjects) collapse into a
# single rolled-up row once they form more than this many distinct kind groups AND repeat
# often enough for the roll-up to be removing flooding rather than hiding distinct objects
# (see ROLLUP_MIN_REPEAT). Below either bar the per-kind rows carry more information.
ROLLUP_GROUP_THRESHOLD = 3
ROLLUP_MIN_REPEAT = 2

# The subtree tree descends only into nodes holding at least this share of the file, so the
# hot path is followed to where the weight actually sits instead of stopping at the root.
HOT_FRACTION = 0.10
MAX_TREE_DEPTH = 4

# How many of the heaviest scene roots get a subtree breakdown under them.
TREE_ROOT_LIMIT = 3

DOC_RE = re.compile(rb"^--- !u!(\d+) &(\d+)( stripped)?\r?$", re.MULTILINE)
ROOT_KEY_RE = re.compile(rb"^([A-Za-z_][A-Za-z0-9_]*):\r?$", re.MULTILINE)
NAME_RE = re.compile(rb"^  m_Name: (.*?)\r?$", re.MULTILINE)
GAMEOBJECT_RE = re.compile(rb"^\s*m_GameObject: \{fileID: (-?\d+)\}", re.MULTILINE)
PREFAB_INSTANCE_RE = re.compile(rb"^\s*m_PrefabInstance: \{fileID: (-?\d+)\}", re.MULTILINE)
FATHER_RE = re.compile(rb"^\s*m_Father: \{fileID: (-?\d+)\}", re.MULTILINE)
TRANSFORM_PARENT_RE = re.compile(rb"^\s*m_TransformParent: \{fileID: (-?\d+)\}", re.MULTILINE)
SOURCE_PREFAB_RE = re.compile(
    rb"^\s*m_SourcePrefab: \{fileID: -?\d+, guid: ([0-9a-fA-F]{32}), type: \d+\}", re.MULTILINE
)
MOD_NAME_RE = re.compile(rb"^\s*propertyPath: m_Name\r?\n\s*value: (.*?)\r?$", re.MULTILINE)
META_GUID_RE = re.compile(rb"^guid: ([0-9a-fA-F]{32})", re.MULTILINE)

# Common class ids, used when a document's own root key cannot be read. The root key is the
# authoritative name (it covers every class id without a table), so this is only a fallback.
CLASS_NAMES = {
    1: "GameObject",
    4: "Transform",
    23: "MeshRenderer",
    33: "MeshFilter",
    65: "BoxCollider",
    114: "MonoBehaviour",
    224: "RectTransform",
    1001: "PrefabInstance",
    1660057539: "SceneRoots",
}

TRANSFORM_CLASS_IDS = (4, 224)
GAMEOBJECT_CLASS_ID = 1
PREFAB_INSTANCE_CLASS_ID = 1001

UNATTRIBUTED = "<unattributed>"
FILE_HEADER = "<file header>"


class SceneParseError(Exception):
    """Raised when the input is not a parseable Unity YAML document stream."""


class Document:
    __slots__ = ("class_id", "anchor", "stripped", "nbytes", "body")

    def __init__(self, class_id, anchor, stripped, nbytes, body):
        self.class_id = class_id
        self.anchor = anchor
        self.stripped = stripped
        self.nbytes = nbytes
        self.body = body


class Node:
    """A hierarchy node - either a GameObject or a whole PrefabInstance."""

    __slots__ = (
        "kind",
        "anchor",
        "name",
        "guid",
        "component_ids",
        "own_bytes",
        "subtree_bytes",
        "parent_ref",
        "parent",
        "children",
    )

    def __init__(self, kind, anchor):
        self.kind = kind  # "go" or "pi"
        self.anchor = anchor
        self.name = None
        self.guid = None
        self.component_ids = []
        self.own_bytes = 0
        self.subtree_bytes = 0
        self.parent_ref = None  # fileID of the parent transform; 0 means scene root
        self.parent = None
        self.children = []

    @property
    def key(self):
        return (self.kind, self.anchor)

    @property
    def kind_key(self):
        """What makes two siblings 'the same type' for collapsing purposes."""
        if self.kind == "pi":
            return ("pi", self.guid or "?")
        return ("go", tuple(sorted(self.component_ids)))

    @property
    def display_name(self):
        return self.name or ("PrefabInstance &%d" % self.anchor)


# --------------------------------------------------------------------------- parsing


def read_input(path):
    if path == "-":
        return sys.stdin.buffer.read()
    with open(path, "rb") as handle:
        return handle.read()


def decode_scalar(raw):
    text = raw.decode("utf-8", "replace").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1]
    return text


def split_documents(data):
    """Return (header_bytes, [Document]) with byte lengths that tile the input exactly."""
    matches = list(DOC_RE.finditer(data))
    if not matches:
        raise SceneParseError(
            "no Unity YAML documents found - the input does not look like a .unity/.prefab file"
        )
    header_bytes = matches[0].start()
    documents = []
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(data)
        documents.append(
            Document(
                class_id=int(match.group(1)),
                anchor=int(match.group(2)),
                stripped=match.group(3) is not None,
                nbytes=end - start,
                body=data[start:end],
            )
        )
    return header_bytes, documents


def root_key_of(document):
    newline = document.body.find(b"\n")
    if newline == -1:
        return None
    match = ROOT_KEY_RE.match(document.body, newline + 1)
    return match.group(1).decode("ascii") if match else None


def first_int(pattern, body):
    match = pattern.search(body)
    return int(match.group(1)) if match else None


def build_nodes(documents):
    """Create one node per non-stripped GameObject and per PrefabInstance document."""
    nodes = {}
    for document in documents:
        if document.stripped:
            continue
        if document.class_id == GAMEOBJECT_CLASS_ID:
            node = Node("go", document.anchor)
            name = NAME_RE.search(document.body)
            if name:
                node.name = decode_scalar(name.group(1))
            nodes[node.key] = node
        elif document.class_id == PREFAB_INSTANCE_CLASS_ID:
            node = Node("pi", document.anchor)
            source = SOURCE_PREFAB_RE.search(document.body)
            node.guid = source.group(1).decode("ascii") if source else None
            node.parent_ref = first_int(TRANSFORM_PARENT_RE, document.body)
            # m_Modifications is one flat array covering every object in the instance, ordered
            # by target fileID - so a renamed child adds a second m_Name entry and first-match
            # would label the root with the child's name. Only an unambiguous single entry is
            # the instance root's rename; otherwise fall back to the source prefab's file name.
            renames = MOD_NAME_RE.findall(document.body)
            if len(renames) == 1:
                node.name = decode_scalar(renames[0])
            nodes[node.key] = node
    return nodes


def attribute_documents(documents, nodes):
    """Charge every document's bytes to its owning node; return the unattributed remainder."""
    unattributed = 0
    transform_owner = {}
    for document in documents:
        owner = None
        if document.stripped:
            # Every stripped document belongs to the PrefabInstance that backreferences it.
            # A missing or {fileID: 0} backreference both mean "no owner", hence truthiness.
            instance = first_int(PREFAB_INSTANCE_RE, document.body)
            if instance:
                owner = nodes.get(("pi", instance))
        elif document.class_id == GAMEOBJECT_CLASS_ID:
            owner = nodes.get(("go", document.anchor))
        elif document.class_id == PREFAB_INSTANCE_CLASS_ID:
            owner = nodes.get(("pi", document.anchor))
        else:
            # Use the component's backreference, not the GameObject's m_Component list - the
            # backreference survives a malformed or partial list.
            game_object = first_int(GAMEOBJECT_RE, document.body)
            if game_object:
                owner = nodes.get(("go", game_object))

        if owner is None:
            # Per-scene singletons (OcclusionCullingSettings, RenderSettings, LightmapSettings,
            # NavMeshSettings, SceneRoots) own no node. Expected, not an attribution bug.
            unattributed += document.nbytes
            continue

        owner.own_bytes += document.nbytes
        if owner.kind == "go" and document.class_id != GAMEOBJECT_CLASS_ID:
            owner.component_ids.append(document.class_id)
        if document.class_id in TRANSFORM_CLASS_IDS:
            transform_owner[document.anchor] = owner
            if owner.kind == "go" and not document.stripped:
                owner.parent_ref = first_int(FATHER_RE, document.body)
    return unattributed, transform_owner


def link_hierarchy(nodes, transform_owner):
    """Resolve each node's parent and return the scene roots.

    A node whose parent is dangling or self-referential is deliberately left unlinked: it is
    then unreachable from any root, so roll_up never visits it and build_report charges it to
    <unattributed> along with cycle victims. One stranded set, counted once."""
    roots = []
    for node in nodes.values():
        if not node.parent_ref:
            roots.append(node)
            continue
        parent = transform_owner.get(node.parent_ref)
        if parent is None or parent is node:
            continue
        node.parent = parent
        parent.children.append(node)
    return roots


def roll_up(roots):
    """Post-order subtree sums. The visited set is also the cycle guard - a node reached
    twice is never expanded twice, so a cyclic m_Father chain cannot loop."""
    visited = set()
    for root in roots:
        stack = [(root, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                node.subtree_bytes = node.own_bytes + sum(
                    child.subtree_bytes for child in node.children if child.key in visited
                )
                continue
            if node.key in visited:
                continue
            visited.add(node.key)
            stack.append((node, True))
            for child in node.children:
                if child.key not in visited:
                    stack.append((child, False))
    return visited


# --------------------------------------------------------------------------- guid resolution


def find_assets_root(scene_path, explicit):
    if explicit:
        return os.path.abspath(explicit)
    start = os.path.dirname(os.path.abspath(scene_path)) if scene_path != "-" else os.getcwd()
    current = start
    while True:
        if os.path.isdir(os.path.join(current, "Assets")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return os.getcwd()
        current = parent


def resolve_guids(assets_root, wanted):
    """Map GUID -> asset path by scanning .meta files for the wanted GUIDs only."""
    resolved = {}
    remaining = set(guid for guid in wanted if guid)
    assets_dir = os.path.join(assets_root, "Assets")
    if not remaining or not os.path.isdir(assets_dir):
        return resolved
    for dirpath, _dirnames, filenames in os.walk(assets_dir):
        for filename in filenames:
            if not filename.endswith(".meta"):
                continue
            full = os.path.join(dirpath, filename)
            try:
                with open(full, "rb") as handle:
                    head = handle.read(512)
            except OSError:
                continue
            match = META_GUID_RE.search(head)
            if match is None:
                continue
            guid = match.group(1).decode("ascii")
            if guid not in remaining:
                continue
            relative = os.path.relpath(full[: -len(".meta")], assets_root)
            resolved[guid] = relative.replace("\\", "/")
            remaining.discard(guid)
            if not remaining:
                return resolved
    return resolved


# --------------------------------------------------------------------------- collapsing


def collapse_children(node, total_bytes, guid_paths):
    """Collapse a node's children into rows: one row per kind group, then a parent-level
    roll-up per family once a family spreads over more than ROLLUP_GROUP_THRESHOLD groups.

    Grouping by m_SourcePrefab GUID alone does not satisfy the one-row-per-group rule: a
    parent holding 1,148 baked instances can resolve to 28 distinct source GUIDs, so a
    GUID-only key emits 28 rows and the headline never appears.
    """
    families = {"pi": defaultdict(list), "go": defaultdict(list)}
    for child in node.children:
        families[child.kind][child.kind_key].append(child)

    rows = []
    for family, groups in families.items():
        if not groups:
            continue
        members = [child for group in groups.values() for child in group]

        if len(groups) > ROLLUP_GROUP_THRESHOLD and len(members) >= ROLLUP_MIN_REPEAT * len(groups):
            noun = "prefab instances" if family == "pi" else "GameObjects"
            unit = "variants" if family == "pi" else "kinds"
            # Never hide several unrelated objects behind a bare kind label - name the
            # heaviest member so the row still points somewhere.
            leader = max(members, key=lambda child: child.subtree_bytes)
            rows.append(
                {
                    "label": "%s x %s (%d %s, e.g. '%s')"
                    % (fmt_int(len(members)), noun, len(groups), unit, leader.display_name),
                    "count": len(members),
                    "bytes": sum(child.subtree_bytes for child in members),
                    "node": None,
                    "detail": group_detail(family, groups, guid_paths),
                }
            )
            continue

        for group in groups.values():
            leader = max(group, key=lambda child: child.subtree_bytes)
            rows.append(
                {
                    "label": group_label(family, group, leader, guid_paths),
                    "count": len(group),
                    "bytes": sum(child.subtree_bytes for child in group),
                    "node": leader if len(group) == 1 else None,
                    "detail": [],
                }
            )

    rows.sort(key=lambda row: row["bytes"], reverse=True)
    for row in rows:
        row["pct"] = pct(row["bytes"], total_bytes)
    return rows


def group_detail(family, groups, guid_paths):
    """The per-kind drill-down behind a rolled-up row, heaviest first.

    Only built when a roll-up actually happens - the per-kind rows are the report themselves
    when it does not, so there is nothing to drill into."""
    detail = [
        {
            "count": len(group),
            "bytes": sum(child.subtree_bytes for child in group),
            "name": group_label(family, group, leader, guid_paths),
            "source": guid_paths.get(leader.guid, leader.guid) if family == "pi" else None,
        }
        for group, leader in (
            (group, max(group, key=lambda child: child.subtree_bytes))
            for group in groups.values()
        )
    ]
    detail.sort(key=lambda row: row["bytes"], reverse=True)
    return detail


def group_label(family, group, leader, guid_paths):
    if len(group) == 1:
        if family == "pi":
            source = guid_paths.get(leader.guid)
            if source:
                return "%s [%s]" % (leader.display_name, os.path.basename(source))
        return leader.display_name
    if family == "pi":
        source = guid_paths.get(leader.guid)
        name = os.path.splitext(os.path.basename(source))[0] if source else (leader.guid or "?")
        return "%s x %s" % (fmt_int(len(group)), name)
    return "%s x GameObject like '%s'" % (fmt_int(len(group)), leader.display_name)


def build_tree(node, total_bytes, guid_paths, depth=0):
    rows = collapse_children(node, total_bytes, guid_paths)
    result = []
    for row in rows:
        entry = {
            "label": row["label"],
            "count": row["count"],
            "bytes": row["bytes"],
            "pct": row["pct"],
            "detail": row["detail"],
            "children": [],
        }
        child = row["node"]
        if (
            child is not None
            and depth + 1 < MAX_TREE_DEPTH
            and total_bytes
            and child.subtree_bytes >= HOT_FRACTION * total_bytes
        ):
            entry["children"] = build_tree(child, total_bytes, guid_paths, depth + 1)
        result.append(entry)
    return result


# --------------------------------------------------------------------------- reporting


def fmt_int(value):
    return "{:,}".format(value)


def human(nbytes):
    if nbytes >= 1024 * 1024:
        return "%.2f MB" % (nbytes / (1024.0 * 1024.0))
    if nbytes >= 1024:
        return "%.1f KB" % (nbytes / 1024.0)
    return "%d B" % nbytes


def pct(part, whole):
    return (100.0 * part / whole) if whole else 0.0


def build_report(data, scene_path, top, assets_root):
    header_bytes, documents = split_documents(data)

    document_bytes = sum(document.nbytes for document in documents)
    accounted = document_bytes + header_bytes
    byte_check = {
        "documents": document_bytes,
        "header": header_bytes,
        "sum": accounted,
        "input": len(data),
        "ok": accounted == len(data),
    }
    if not byte_check["ok"]:
        raise SceneParseError(
            "internal consistency error: %s B in documents + %s B header = %s B, but the input "
            "is %s B. The document split or the byte accounting is wrong - the report would be "
            "misleading, so nothing was emitted."
            % (
                fmt_int(document_bytes),
                fmt_int(header_bytes),
                fmt_int(accounted),
                fmt_int(len(data)),
            )
        )

    class_names = {}
    class_totals = defaultdict(lambda: [0, 0])  # class_id -> [count, bytes]
    for document in documents:
        class_totals[document.class_id][0] += 1
        class_totals[document.class_id][1] += document.nbytes
        if document.class_id not in class_names:
            name = root_key_of(document)
            if name:
                class_names[document.class_id] = name

    nodes = build_nodes(documents)
    unattributed_bytes, transform_owner = attribute_documents(documents, nodes)
    roots = link_hierarchy(nodes, transform_owner)
    visited = roll_up(roots)

    # Any node left unvisited - a dangling parent, a self-reference, or a cyclic m_Father
    # chain - is charged to the synthetic <unattributed> root rather than presented as a
    # scene root.
    stranded = [node for node in nodes.values() if node.key not in visited]
    for node in stranded:
        unattributed_bytes += node.own_bytes

    total_bytes = len(data)

    # Second invariant, and the one that actually guards the attribution logic: every byte of
    # the file must end up either inside a scene root's subtree, in <unattributed>, or in the
    # header. The split check above only proves the documents tile the input - it would still
    # pass if a subtree were double-counted or dropped, which is the likelier regression.
    attributed = sum(root.subtree_bytes for root in roots)
    if attributed + unattributed_bytes + header_bytes != len(data):
        raise SceneParseError(
            "internal consistency error: %s B in scene roots + %s B unattributed + %s B header "
            "= %s B, but the input is %s B. The hierarchy attribution is wrong - the report "
            "would be misleading, so nothing was emitted."
            % (
                fmt_int(attributed),
                fmt_int(unattributed_bytes),
                fmt_int(header_bytes),
                fmt_int(attributed + unattributed_bytes + header_bytes),
                fmt_int(len(data)),
            )
        )
    byte_check["attributed"] = attributed
    guid_paths = resolve_guids(assets_root, {node.guid for node in nodes.values() if node.guid})

    # A PrefabInstance with no unambiguous m_Name override falls back to its source prefab's
    # file name, which is only resolvable once the GUID map exists.
    for node in nodes.values():
        if node.kind == "pi" and node.name is None:
            source = guid_paths.get(node.guid)
            if source:
                node.name = os.path.splitext(os.path.basename(source))[0]

    roots.sort(key=lambda node: node.subtree_bytes, reverse=True)

    prefab_groups = defaultdict(lambda: [0, 0])  # guid -> [count, bytes]
    for node in nodes.values():
        if node.kind == "pi" and node.key in visited:
            prefab_groups[node.guid][0] += 1
            prefab_groups[node.guid][1] += node.subtree_bytes

    tree = []
    for root in roots[: min(TREE_ROOT_LIMIT, top)]:
        tree.append(
            {
                "label": root.display_name,
                "count": 1,
                "bytes": root.subtree_bytes,
                "pct": pct(root.subtree_bytes, total_bytes),
                "detail": [],
                "children": build_tree(root, total_bytes, guid_paths),
            }
        )

    return {
        "file": scene_path,
        "total_bytes": total_bytes,
        "total_human": human(total_bytes),
        "document_count": len(documents),
        "byte_check": byte_check,
        "classes": [
            {
                "class_id": class_id,
                "name": class_names.get(class_id, CLASS_NAMES.get(class_id, "!u!%d" % class_id)),
                "count": counts[0],
                "bytes": counts[1],
                "pct": pct(counts[1], total_bytes),
            }
            for class_id, counts in sorted(
                class_totals.items(), key=lambda item: item[1][1], reverse=True
            )
        ],
        "roots": [
            {
                "name": root.display_name,
                "kind": "PrefabInstance" if root.kind == "pi" else "GameObject",
                "own_bytes": root.own_bytes,
                "subtree_bytes": root.subtree_bytes,
                "pct": pct(root.subtree_bytes, total_bytes),
            }
            for root in roots
        ],
        "tree": tree,
        "prefab_groups": [
            {
                "guid": guid,
                "source": guid_paths.get(guid, guid or "?"),
                "count": counts[0],
                "bytes": counts[1],
                "pct": pct(counts[1], total_bytes),
            }
            for guid, counts in sorted(
                prefab_groups.items(), key=lambda item: item[1][1], reverse=True
            )
        ],
        "unattributed_bytes": unattributed_bytes,
        "unattributed_pct": pct(unattributed_bytes, total_bytes),
        "stranded_count": len(stranded),
    }


def print_rows(rows, indent, top, show_detail):
    for row in rows[:top]:
        print(
            "%s%-11s %6.1f%%  %s"
            % (" " * indent, fmt_int(row["bytes"]), row["pct"], row["label"])
        )
        if show_detail:
            for detail in row["detail"][:top]:
                print(
                    "%s  %-11s %6s   %s x %s"
                    % (
                        " " * indent,
                        fmt_int(detail["bytes"]),
                        "",
                        fmt_int(detail["count"]),
                        detail["source"] or detail["name"],
                    )
                )
        print_rows(row["children"], indent + 2, top, show_detail)


def print_report(report, top, show_detail):
    print("Scene size audit: %s" % report["file"])
    print(
        "Total: %s B (%s) in %s documents"
        % (fmt_int(report["total_bytes"]), report["total_human"], fmt_int(report["document_count"]))
    )
    check = report["byte_check"]
    print(
        "Byte accounting: %s B documents + %s B header = %s B (input %s B) OK"
        % (
            fmt_int(check["documents"]),
            fmt_int(check["header"]),
            fmt_int(check["sum"]),
            fmt_int(check["input"]),
        )
    )
    print(
        "Attribution:     %s B in roots + %s B unattributed + %s B header = %s B OK"
        % (
            fmt_int(check["attributed"]),
            fmt_int(report["unattributed_bytes"]),
            fmt_int(check["header"]),
            fmt_int(check["attributed"] + report["unattributed_bytes"] + check["header"]),
        )
    )

    print("\nPer-class totals")
    print("  %-11s %7s %8s  %s" % ("bytes", "%", "count", "class"))
    for entry in report["classes"][:top]:
        print(
            "  %-11s %6.1f%% %8s  %s (!u!%d)"
            % (
                fmt_int(entry["bytes"]),
                entry["pct"],
                fmt_int(entry["count"]),
                entry["name"],
                entry["class_id"],
            )
        )
    if len(report["classes"]) > top:
        print("  ... %d more classes" % (len(report["classes"]) - top))

    print("\nScene roots by subtree size")
    if not report["roots"]:
        print("  (none)")
    print("  %-11s %7s  %s" % ("bytes", "%", "name"))
    for entry in report["roots"][:top]:
        print(
            "  %-11s %6.1f%%  %s (%s)"
            % (fmt_int(entry["subtree_bytes"]), entry["pct"], entry["name"], entry["kind"])
        )
    if len(report["roots"]) > top:
        print("  ... %d more roots" % (len(report["roots"]) - top))
    print(
        "  %-11s %6.1f%%  %s (per-scene singletons with no owning node)"
        % (fmt_int(report["unattributed_bytes"]), report["unattributed_pct"], UNATTRIBUTED)
    )

    print("\nHeaviest subtrees (direct children, same-type groups collapsed)")
    if not report["tree"]:
        print("  (none)")
    for entry in report["tree"]:
        print(
            "  %-11s %6.1f%%  %s"
            % (fmt_int(entry["bytes"]), entry["pct"], entry["label"])
        )
        print_rows(entry["children"], 4, top, show_detail)

    print("\nPrefab instances by source prefab")
    if not report["prefab_groups"]:
        print("  (none)")
    else:
        print("  %-11s %7s %8s  %s" % ("bytes", "%", "count", "source"))
        for entry in report["prefab_groups"][:top]:
            print(
                "  %-11s %6.1f%% %8s  %s"
                % (
                    fmt_int(entry["bytes"]),
                    entry["pct"],
                    fmt_int(entry["count"]),
                    entry["source"],
                )
            )
        if len(report["prefab_groups"]) > top:
            print("  ... %d more source prefabs" % (len(report["prefab_groups"]) - top))

    if show_detail:
        return
    if any(row_has_detail(entry) for entry in report["tree"]):
        print("\n(Rolled-up rows have a per-kind drill-down: use --detail, or --json.)")


def row_has_detail(entry):
    if entry["detail"]:
        return True
    return any(row_has_detail(child) for child in entry["children"])


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="scene_size_audit.py",
        description="Size, attribute and group the documents of a Unity YAML scene or asset.",
    )
    parser.add_argument("path", help="path to a .unity/.prefab file, or - to read stdin")
    parser.add_argument(
        "--top", type=int, default=None, help="rows per section (default: %d)" % DEFAULT_TOP
    )
    parser.add_argument("--json", action="store_true", help="emit the same data as JSON")
    parser.add_argument(
        "--detail",
        action="store_true",
        help="show the per-kind drill-down behind rolled-up rows (also implied by raising --top)",
    )
    parser.add_argument(
        "--assets-root",
        default=None,
        help="folder containing Assets/ (default: walk up from the input, then the cwd)",
    )
    args = parser.parse_args(argv)

    top = DEFAULT_TOP if args.top is None else args.top
    if top < 1:
        parser.error("--top must be at least 1")
    # Asking for more rows than the default asks for the drill-down by intent; passing the
    # default value explicitly does not, which is why --top defaults to None rather than 5.
    show_detail = args.detail or top > DEFAULT_TOP

    try:
        data = read_input(args.path)
    except OSError as error:
        print("error: cannot read %s: %s" % (args.path, error), file=sys.stderr)
        return 2

    assets_root = find_assets_root(args.path, args.assets_root)
    label = args.path if args.path != "-" else "<stdin>"
    try:
        report = build_report(data, label, top, assets_root)
    except SceneParseError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1

    if args.json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print_report(report, top, show_detail)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())
