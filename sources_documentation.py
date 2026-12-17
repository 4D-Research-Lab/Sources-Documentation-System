# sources_documentation.py

bl_info = {
    "name": "Historical Source Documentation",
    "author": "Tijm Lanjouw/Claude Sonnet 4.6",
    "version": (2, 5, 3),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > Hist. Sources",
    "description": "Document historical sources for architectural reconstruction",
    "doc_url": "https://github.com/4D-Research-Lab/Sources-Documentation-System",
    "category": "Object",
}

# GitHub repository of this add-on. Written into every exported file
# (asset.extras.reconstruction.exporter_addon_url). If left empty the field is omitted.
EXPORTER_ADDON_URL = "https://github.com/4D-Research-Lab/Sources-Documentation-System"

import bpy
import os
import re
import json
import uuid
import csv
import math
import struct
import datetime
import webbrowser
from bpy.types import PropertyGroup, Panel, Operator, UIList
from bpy.props import (
    StringProperty, EnumProperty, CollectionProperty,
    IntProperty, PointerProperty, BoolProperty
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SOURCE_TYPES = [
    ("PHOTO",      "Archival Photo",        "Historical photograph"),
    ("DRAWING",    "Architectural Drawing", "Plan, section, or elevation"),
    ("MAP",        "Map / Cadastral",       "Historical map or cadastral record"),
    ("WRITTEN",    "Written Source",        "Text, inventory, or description"),
    ("3D_SCAN",    "3D Scan / Survey",      "Photogrammetry or laser scan"),
    ("PAINTING",   "Painting",              "Oil, watercolour, or other painted depiction"),
    ("SKETCH",     "Sketch / Drawing",      "Freehand sketch or artistic drawing"),
    ("ENGRAVING",  "Engraving / Print",     "Engraving, etching, lithograph, or other print"),
    ("OTHER",      "Other",                 "Other source type"),
]

RELIABILITY = [
    ("HIGH",   "High",   "Primary source, directly depicts the element"),
    ("MEDIUM", "Medium", "Indirect or partially legible source"),
    ("LOW",    "Low",    "Speculative or secondary source"),
]

EXPORT_FORMAT = [
    ("GLB",           "GLB",           "Single binary .glb file"),
    ("GLTF_SEPARATE", "GLTF",          "Separate .gltf + .bin + textures"),
    ("GLTF_EMBEDDED", "GLTF Embedded", "Single .gltf with embedded data"),
]

EXPORT_TARGET = [
    ("OBJECTS",     "Selected Objects",     "Export the objects currently selected in the viewport"),
    ("COLLECTIONS", "Selected Collections", "Export the collections ticked in the list below, "
                                            "including nested collections and all their objects"),
]

OUTPUT_MODE = [
    ("SINGLE",   "All in Single File", "Write everything into one file"),
    ("SEPARATE", "Separate Files",     "One file per object (Selected Objects) "
                                       "or one file per collection (Selected Collections)"),
]

SORT_OPTIONS = [
    ("NONE",    "Original Order", "Keep original import/creation order"),
    ("TITLE",   "Title",          "Sort alphabetically by title"),
    ("DATE",    "Date",           "Sort alphabetically by date string"),
    ("TOPONYM", "Toponym",        "Sort alphabetically by toponym"),
]

SOURCE_TYPE_ICONS = {
    "PHOTO":     "IMAGE_DATA",
    "DRAWING":   "DOCUMENTS",
    "MAP":       "WORLD",
    "WRITTEN":   "TEXT",
    "3D_SCAN":   "MESH_DATA",
    "PAINTING":  "BRUSH_DATA",
    "SKETCH":    "GREASEPENCIL",
    "ENGRAVING": "FORCE_TEXTURE",
    "OTHER":     "QUESTION",
}

RELIABILITY_ICONS = {
    "HIGH":   "KEYTYPE_KEYFRAME_VEC",
    "MEDIUM": "KEYTYPE_BREAKDOWN_VEC",
    "LOW":    "KEYTYPE_JITTER_VEC",
}

# Object types that can be linked to sources and exported
EXPORTABLE_TYPES = {"MESH", "CURVE", "SURFACE", "META", "FONT", "GREASEPENCIL"}

# Namespace used in the glTF extras (asset, root and nodes)
EXTRAS_NS = "reconstruction"

# Value of extras.reconstruction.kind on the nodes that represent collections
COLLECTION_KIND = "collection"

# Version of the *data layout* of the "reconstruction" extras (not the add-on
# version). Increase it only when the structure changes in a way that breaks
# readers, e.g. renaming/moving keys such as refs, sources or uncertainty.
#
#   1 — namespace key was "hist"
#   2 — namespace key renamed to "reconstruction" (layout otherwise unchanged)
EXTRAS_SCHEMA_VERSION = 2

# Georeference written by the Blender GIS add-on as custom properties on the
# scene. (key in asset.extras.reconstruction.georeference, scene custom property name)
GEOREF_PROPS = (
    ("srid",  "SRID"),
    ("crs_x", "crs x"),
    ("crs_y", "crs y"),
)

CSV_HEADER = [
    "source_id", "title", "source_type", "date", "toponym",
    "repository", "inventory_nr", "url", "reliability", "description", "notes",
]

TYPE_MAP = [
    ("photo",      "PHOTO"),
    ("foto",       "PHOTO"),
    ("drawing",    "DRAWING"),
    ("tekening",   "DRAWING"),
    ("plan",       "DRAWING"),
    ("map",        "MAP"),
    ("kaart",      "MAP"),
    ("cadastral",  "MAP"),
    ("written",    "WRITTEN"),
    ("text",       "WRITTEN"),
    ("tekst",      "WRITTEN"),
    ("scan",       "3D_SCAN"),
    ("survey",     "3D_SCAN"),
    ("painting",   "PAINTING"),
    ("schilderij", "PAINTING"),
    ("sketch",     "SKETCH"),
    ("schets",     "SKETCH"),
    ("engraving",  "ENGRAVING"),
    ("print",      "ENGRAVING"),
    ("gravure",    "ENGRAVING"),
]

def map_source_type(raw):
    if not raw:
        return "OTHER"
    low = str(raw).lower().strip()
    for keyword, enum_val in TYPE_MAP:
        if keyword in low:
            return enum_val
    return "OTHER"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def generate_id():
    return str(uuid.uuid4())

def get_library(context):
    return context.scene.hist_source_library

def find_source_by_id(library, source_id):
    return next((s for s in library.sources if s.source_id == source_id), None)

def resolve_object_sources(obj, library):
    return [
        (ref, find_source_by_id(library, ref.source_id))
        for ref in obj.hist_source_refs.refs
    ]

def is_url(value):
    return value.startswith("http://") or value.startswith("https://")

def file_extension_for_format(fmt):
    return ".glb" if fmt == "GLB" else ".gltf"

def source_passes_filter(src, lib):
    f_inv     = lib.filter_inventory_nr.strip().lower()
    f_title   = lib.filter_title.strip().lower()
    f_toponym = lib.filter_toponym.strip().lower()
    f_date    = lib.filter_date.strip().lower()
    f_type    = lib.filter_type
    f_rel     = lib.filter_reliability

    if f_inv     and f_inv     not in src.inventory_nr.lower(): return False
    if f_title   and f_title   not in src.title.lower():        return False
    if f_toponym and f_toponym not in src.toponym.lower():      return False
    if f_date    and f_date    not in src.date.lower():         return False
    if f_type != "ALL" and src.source_type != f_type:           return False
    if f_rel  != "ALL" and src.reliability  != f_rel:           return False
    return True

def filters_active(lib):
    return (
        lib.filter_inventory_nr.strip() != "" or
        lib.filter_title.strip()        != "" or
        lib.filter_toponym.strip()      != "" or
        lib.filter_date.strip()         != "" or
        lib.filter_type                 != "ALL" or
        lib.filter_reliability          != "ALL"
    )

def visible_collection_names(view_layer):
    """
    Names of the collections that are visible in the given view layer:
    not excluded (Outliner checkbox), not hidden (eye icon), not disabled in
    viewports (monitor icon), and with no hidden/excluded parent.
    """
    names = set()

    def walk(layer_coll, parent_visible):
        for child in layer_coll.children:
            visible = (
                parent_visible
                and not child.exclude
                and not child.hide_viewport
                and not child.collection.hide_viewport
            )
            if visible:
                names.add(child.collection.name)
            walk(child, visible)

    walk(view_layer.layer_collection, True)
    return names

def collection_hierarchy(scene, view_layer=None):
    """
    Depth-first list of (collection, depth) for every collection reachable from
    the scene's master collection. Each collection appears once, directly
    below its (first) parent, so the list mirrors the Outliner.

    If a view layer is given, only visible collections are returned (see
    visible_collection_names); otherwise all collections are returned.
    """
    visible = visible_collection_names(view_layer) if view_layer is not None else None
    result, seen = [], set()

    def walk(coll, depth):
        for child in coll.children:
            if child.name in seen:
                continue
            if visible is not None and child.name not in visible:
                continue
            seen.add(child.name)
            result.append((child, depth))
            walk(child, depth + 1)

    walk(scene.collection, 0)
    return result

def build_collection_tree(roots, export_names):
    """
    Collection hierarchy to write into the glTF, restricted to what is exported.

    roots        — collections that become the top-level collection nodes
    export_names — names of the objects that are exported

    Returns a list of branches:
        {"name": collection name, "objects": [object names], "children": [branches]}
    A collection only appears if it contains (directly or in a nested collection)
    at least one exported object, so unused collections never become nodes.
    An object linked to several collections is placed in the first one found.
    """
    placed = set()

    def build(coll):
        objects = []
        for o in coll.objects:
            if o.name in export_names and o.name not in placed:
                placed.add(o.name)
                objects.append(o.name)
        children = []
        for child in coll.children:
            branch = build(child)
            if branch:
                children.append(branch)
        if not objects and not children:
            return None
        return {"name": coll.name, "objects": objects, "children": children}

    tree = []
    for root in roots:
        branch = build(root)
        if branch:
            tree.append(branch)
    return tree

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _copy_source_fields(src, sid, title, stype, date, topo, repo, inv, url, rel, desc, notes):
    src.source_id    = sid
    src.title        = title
    src.source_type  = stype
    src.date         = date
    src.toponym      = topo
    src.repository   = repo
    src.inventory_nr = inv
    src.url          = url
    src.reliability  = rel
    src.description  = desc
    src.notes        = notes

def _import_rows_into_library(lib, rows, skip_duplicates):
    existing_titles = {s.title for s in lib.sources} if skip_duplicates else set()
    added = skipped = 0
    for row in rows:
        title = (row.get("title") or "").strip()
        if not title:
            skipped += 1
            continue
        if skip_duplicates and title in existing_titles:
            skipped += 1
            continue
        rel = (row.get("reliability") or "MEDIUM").strip().upper()
        _copy_source_fields(
            lib.sources.add(),
            sid   = (row.get("source_id")    or generate_id()).strip(),
            title = title,
            stype = (row.get("source_type")  or "OTHER").strip(),
            date  = (row.get("date")         or "").strip(),
            topo  = (row.get("toponym")      or "").strip(),
            repo  = (row.get("repository")   or "").strip(),
            inv   = (row.get("inventory_nr") or "").strip(),
            url   = (row.get("url")          or "").strip(),
            rel   = rel if rel in {"HIGH", "MEDIUM", "LOW"} else "MEDIUM",
            desc  = (row.get("description")  or "").strip(),
            notes = (row.get("notes")        or "").strip(),
        )
        existing_titles.add(title)
        added += 1
    return added, skipped

# ---------------------------------------------------------------------------
# Extras (normalized layout)
# ---------------------------------------------------------------------------
#
#   Order of the glTF root: "asset" (general info), then "extras" (source
#   library), then everything else (scenes, nodes, meshes, ...).
#
#   asset (very top of the file):
#       gltf["asset"]["extras"]["reconstruction"] = {
#           "schema": 2,
#           "creator": "...", "organisation": "...",
#           "exported": "...", "blend_file": "...",
#           "georeference": { "srid": ..., "crs_x": ..., "crs_y": ... },
#                                             # Blender GIS scene properties
#                                             # "SRID", "crs x", "crs y";
#                                             # only the ones that are present
#           "exporter_addon_name": "...", "exporter_addon_version": "2.5.3",
#           "exporter_addon_url": "https://github.com/..."
#       }                                     # empty values are omitted
#   root extras (directly after asset; source library, stored once per file):
#       gltf["extras"]["reconstruction"] = {
#           "sources": { "<source_id>": { title, type, date, toponym,
#                        repository, inventory_nr, url, reliability,
#                        description, notes } }
#       }
#   object node:
#       node["extras"]["reconstruction"] = {
#           "refs": [ { "id": "<source_id>", "part": "..." } ],
#           "uncertainty": { "index": 2, "label": "..." }
#       }
#   collection node (first entries of "nodes", highest collections first):
#       node["extras"]["reconstruction"] = { "kind": "collection" }
#
# Only sources referenced by the exported objects are written.
#
# Schema history:
#   1 — namespace key was "hist" (same layout as above otherwise)
#   2 — namespace key renamed to "reconstruction"
# Readers should check asset.extras.reconstruction.schema (or, for schema 1
# files, asset.extras.hist.schema) to choose the right key.
# ---------------------------------------------------------------------------

def _is_empty(value):
    return value is None or value == ""

def _clean(d):
    """Drop keys whose value is None or an empty string (0 / False are kept)."""
    return {k: v for k, v in d.items() if not _is_empty(v)}

def _to_jsonable(value):
    """Convert Blender ID-property containers to plain Python types."""
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if hasattr(value, "to_list"):
        return value.to_list()
    return value

def _custom_prop(obj, key):
    return _to_jsonable(obj.get(key))

def _georef_value(value):
    """JSON-safe scalar, or None if the property is missing/empty/unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None   # NaN/inf are not valid JSON
    if isinstance(value, str):
        return value.strip() or None
    return None

def get_georeference(scene):
    """
    Read the Blender GIS georeference from the scene's custom properties
    (see GEOREF_PROPS). Returns only the entries that are present, {} if none.
    Values are passed through unchanged: no CRS is assumed and no coordinates
    are transformed or interpreted.
    """
    geo = {}
    for key, prop in GEOREF_PROPS:
        value = _georef_value(scene.get(prop))
        if value is not None:
            geo[key] = value
    return geo

def source_record(src):
    """One library source as a compact dict (empty fields omitted)."""
    return _clean({
        "title":        src.title,
        "type":         src.source_type,
        "date":         src.date,
        "toponym":      src.toponym,
        "repository":   src.repository,
        "inventory_nr": src.inventory_nr,
        "url":          src.url,
        "reliability":  src.reliability,
        "description":  src.description,
        "notes":        src.notes,
    })

def build_node_extras(obj):
    """References + uncertainty for one object (no source copies)."""
    data = {}
    refs = [
        _clean({"id": ref.source_id, "part": ref.part_note})
        for ref in obj.hist_source_refs.refs
    ]
    if refs:
        data["refs"] = refs
    uncertainty = _clean({
        "index": _custom_prop(obj, "uncertainty_index"),
        "label": _custom_prop(obj, "uncertainty_label"),
    })
    if uncertainty:
        data["uncertainty"] = uncertainty
    return {EXTRAS_NS: data} if data else {}

def build_asset_extras(settings, scene):
    """General file information. Goes into asset.extras, i.e. the top of the file."""
    blend_name = os.path.basename(bpy.data.filepath)
    data = _clean({
        "schema":                 EXTRAS_SCHEMA_VERSION,
        "creator":                settings.creator.strip(),
        "organisation":           settings.organisation.strip(),
        "exported":               datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "blend_file":             blend_name,
        "georeference":           get_georeference(scene) or None,   # omitted if no GIS data
        "exporter_addon_name":    bl_info["name"],
        "exporter_addon_version": ".".join(str(n) for n in bl_info["version"]),
        "exporter_addon_url":     EXPORTER_ADDON_URL.strip(),
    })
    return {EXTRAS_NS: data}

def build_root_extras(objs, library):
    """Source library: each source referenced by the exported objects, stored once."""
    by_id = {s.source_id: s for s in library.sources}
    sources = {}
    for obj in objs:
        for ref in obj.hist_source_refs.refs:
            sid = ref.source_id
            if sid in sources:
                continue
            src = by_id.get(sid)
            if src:
                sources[sid] = source_record(src)
    return {EXTRAS_NS: {"sources": sources}}

def build_export_payload(objs, library, settings, scene):
    """
    Return (extras_by_name, file_extras).
      extras_by_name — { blender_object_name: node_extras_dict }
      file_extras    — { "asset": dict merged into asset.extras,
                         "root":  dict merged into the root extras }
    """
    extras_by_name = {}
    for obj in objs:
        extras = build_node_extras(obj)
        if extras:
            extras_by_name[obj.name] = extras
    file_extras = {
        "asset": build_asset_extras(settings, scene),
        "root":  build_root_extras(objs, library),
    }
    return extras_by_name, file_extras

# ---------------------------------------------------------------------------
# Post-export injection — GLB (binary) and GLTF (plain JSON)
# ---------------------------------------------------------------------------
#
# After Blender has written the file, this add-on patches the glTF JSON:
#   1. node extras (references + uncertainty) on mesh nodes, matched by name
#   2. asset.extras (general info incl. georeference) and root extras (source library)
#   3. the collection hierarchy: one empty node per used collection, tagged
#      extras.reconstruction.kind = "collection", written at the START of "nodes"
#      (highest collections first), with the exported object nodes moved
#      underneath them
#   4. key order of the root: "asset" and "extras" are moved to the front, so
#      the general info and the source library are the first things in the file
#
# GLB format (little-endian):
#   12 bytes — file header  (magic 0x46546C67, version 2, total length)
#    8 bytes — chunk 0 header (length, type 0x4E4F534A = "JSON")
#    N bytes — chunk 0 data  (UTF-8 JSON, padded to 4-byte boundary with 0x20)
#    8 bytes — chunk 1 header (length, type 0x004E4942 = "BIN\0")  [optional]
#    M bytes — chunk 1 data
# ---------------------------------------------------------------------------

GLB_MAGIC       = 0x46546C67
GLB_VERSION     = 2
CHUNK_TYPE_JSON = 0x4E4F534A
CHUNK_TYPE_BIN  = 0x004E4942

_NODE_POINTER = re.compile(r"^/nodes/(\d+)")

def _shift_node_indices(gltf, offset):
    """
    Add `offset` to every node index stored in the file. Needed because the
    collection nodes are inserted at the front of the "nodes" array.
    Covers node children, scene roots, skins and animation targets.
    """
    for node in gltf.get("nodes", []):
        if "children" in node:
            node["children"] = [c + offset for c in node["children"]]

    for scene in gltf.get("scenes", []):
        if "nodes" in scene:
            scene["nodes"] = [n + offset for n in scene["nodes"]]

    for skin in gltf.get("skins", []):
        if "joints" in skin:
            skin["joints"] = [j + offset for j in skin["joints"]]
        if "skeleton" in skin:
            skin["skeleton"] += offset

    for anim in gltf.get("animations", []):
        for channel in anim.get("channels", []):
            target = channel.get("target", {})
            if "node" in target:
                target["node"] += offset
            pointer_ext = target.get("extensions", {}).get("KHR_animation_pointer")
            if pointer_ext and isinstance(pointer_ext.get("pointer"), str):
                pointer_ext["pointer"] = _NODE_POINTER.sub(
                    lambda m: f"/nodes/{int(m.group(1)) + offset}", pointer_ext["pointer"]
                )

def _apply_collection_tree(gltf, tree):
    """
    Create an empty node (identity transform, tagged as collection) for every
    collection in `tree`, put these nodes at the start of the "nodes" array
    (top-level collections first, then the next level, and so on) and move the
    matching root-level object nodes underneath them. Object nodes that are
    already children of another node (Blender parenting) stay where they are.
    Returns the number of collection nodes created.
    """
    scenes = gltf.get("scenes")
    nodes  = gltf.get("nodes")
    if not tree or not scenes or not nodes:
        return 0

    scene       = scenes[gltf.get("scene", 0)]
    scene_roots = list(scene.get("nodes", []))
    root_set    = set(scene_roots)

    index_by_name = {}
    for i, node in enumerate(nodes):
        index_by_name.setdefault(node.get("name", ""), i)

    moved = set()

    def resolve(branch):
        subs = [r for r in (resolve(s) for s in branch["children"]) if r]
        objects = []
        for object_name in branch["objects"]:
            idx = index_by_name.get(object_name)
            if idx is not None and idx in root_set and idx not in moved:
                moved.add(idx)
                objects.append(idx)
        if not subs and not objects:
            return None
        return {"name": branch["name"], "subs": subs, "objects": objects}

    resolved = [r for r in (resolve(b) for b in tree) if r]
    if not resolved:
        return 0

    # Breadth-first order: all top-level collections, then their children, ...
    order = []
    queue = list(resolved)
    while queue:
        branch = queue.pop(0)
        branch["index"] = len(order)
        order.append(branch)
        queue.extend(branch["subs"])
    offset = len(order)

    collection_nodes = []
    for branch in order:
        children = [s["index"] for s in branch["subs"]] + [offset + i for i in branch["objects"]]
        collection_nodes.append({
            "name":     branch["name"],
            "children": children,
            "extras":   {EXTRAS_NS: {"kind": COLLECTION_KIND}},
        })

    remaining_roots = [i for i in scene_roots if i not in moved]

    _shift_node_indices(gltf, offset)
    gltf["nodes"] = collection_nodes + nodes
    scene["nodes"] = [b["index"] for b in resolved] + [i + offset for i in remaining_roots]
    return len(order)

def _move_keys_to_front(gltf, keys):
    """Reorder the root of the glTF so the given keys come first (in that order)."""
    ordered = {k: gltf[k] for k in keys if k in gltf}
    for key, value in gltf.items():
        if key not in ordered:
            ordered[key] = value
    gltf.clear()
    gltf.update(ordered)

def _patch_gltf(gltf, extras_by_name, file_extras, collection_tree):
    """
    Merge extras into matching mesh nodes, asset.extras and the root extras,
    build the collection hierarchy and put "asset" and "extras" at the top of
    the file. Returns the number of nodes patched.
    """
    injected = 0
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        extras = extras_by_name.get(node.get("name", ""))
        if extras:
            node.setdefault("extras", {}).update(extras)
            injected += 1

    if file_extras:
        asset_extras = file_extras.get("asset")
        if asset_extras:
            gltf.setdefault("asset", {}).setdefault("extras", {}).update(asset_extras)
        root_extras = file_extras.get("root")
        if root_extras:
            gltf.setdefault("extras", {}).update(root_extras)

    _apply_collection_tree(gltf, collection_tree)
    _move_keys_to_front(gltf, ("asset", "extras"))
    return injected

# A JSON array consisting only of numbers, e.g. "[\n  0.0,\n  1.5,\n  -2\n]"
_NUM       = r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
_NUM_ARRAY = re.compile(r"\[\s*((?:" + _NUM + r"\s*,\s*)*" + _NUM + r")\s*\]")

def _collapse_numeric_arrays(text):
    """
    Put arrays of plain numbers (translation, rotation, scale, matrix,
    accessor min/max, ...) on a single line. Only whitespace is changed.
    """
    return _NUM_ARRAY.sub(
        lambda m: "[" + re.sub(r"\s*,\s*", ", ", m.group(1)) + "]", text
    )

def inject_extras_into_glb(filepath, extras_by_name, file_extras=None, collection_tree=None):
    """
    Patch the JSON chunk of a GLB file.
    Preserves the BIN chunk (geometry/textures) exactly as-is.
    """
    if not extras_by_name and not file_extras and not collection_tree:
        return 0

    with open(filepath, "rb") as f:
        data = f.read()

    magic, version, total_length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC or version != GLB_VERSION:
        raise ValueError(f"Not a valid GLB v2 file: {filepath}")

    chunk0_len, chunk0_type = struct.unpack_from("<II", data, 12)
    if chunk0_type != CHUNK_TYPE_JSON:
        raise ValueError("GLB chunk 0 is not JSON")

    gltf     = json.loads(data[20 : 20 + chunk0_len].decode("utf-8"))
    injected = _patch_gltf(gltf, extras_by_name, file_extras, collection_tree)

    # Re-serialise JSON chunk (compact: GLB is binary anyway)
    new_json  = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pad       = (4 - len(new_json) % 4) % 4
    new_json += b" " * pad

    bin_chunk    = data[20 + chunk0_len:]           # BIN chunk (header + data) or empty
    new_chunk0   = struct.pack("<II", len(new_json), CHUNK_TYPE_JSON) + new_json
    total_length = 12 + len(new_chunk0) + len(bin_chunk)
    header       = struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_length)

    with open(filepath, "wb") as f:
        f.write(header + new_chunk0 + bin_chunk)

    return injected

def inject_extras_into_gltf(filepath, extras_by_name, file_extras=None, collection_tree=None):
    """
    Patch a GLTF (plain JSON) file.
    Works for both GLTF_SEPARATE (.gltf + .bin) and GLTF_EMBEDDED.
    Only the .gltf file is modified; .bin and texture files are untouched.
    Output is indented, with numeric arrays collapsed onto one line.
    """
    if not extras_by_name and not file_extras and not collection_tree:
        return 0

    with open(filepath, "r", encoding="utf-8") as f:
        gltf = json.load(f)

    injected = _patch_gltf(gltf, extras_by_name, file_extras, collection_tree)

    text = json.dumps(gltf, ensure_ascii=False, indent=2)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(_collapse_numeric_arrays(text))

    return injected

def inject_extras_into_file(filepath, fmt, extras_by_name, file_extras=None, collection_tree=None):
    """Route to the correct injector based on export format."""
    if fmt == "GLB":
        return inject_extras_into_glb(filepath, extras_by_name, file_extras, collection_tree)
    # GLTF_SEPARATE and GLTF_EMBEDDED both produce a plain .gltf JSON file
    return inject_extras_into_gltf(filepath, extras_by_name, file_extras, collection_tree)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class HistoricalSource(PropertyGroup):
    source_id:    StringProperty(name="ID",                   default="")
    title:        StringProperty(name="Title",                default="Untitled Source")
    source_type:  EnumProperty(  name="Type",                 items=SOURCE_TYPES, default="PHOTO")
    date:         StringProperty(name="Date / Period",        default="")
    toponym:      StringProperty(name="Toponym",              default="")
    repository:   StringProperty(name="Repository / Archive", default="")
    inventory_nr: StringProperty(name="Inventory / Call No.", default="")
    url:          StringProperty(name="URL",                  default="")
    reliability:  EnumProperty(  name="Reliability",          items=RELIABILITY, default="HIGH")
    description:  StringProperty(name="Description",          default="")
    notes:        StringProperty(name="Notes",                default="")

FILTER_TYPE_ITEMS = [("ALL", "All Types", "")] + list(SOURCE_TYPES)
FILTER_REL_ITEMS  = [("ALL", "All",       "")] + list(RELIABILITY)

class HistoricalSourceLibrary(PropertyGroup):
    sources:             CollectionProperty(type=HistoricalSource)
    active_index:        IntProperty(name="Active Library Index", default=0)
    sort_order:          EnumProperty(name="Sort By", items=SORT_OPTIONS, default="NONE",
                             description="Sort the source library list")
    filter_inventory_nr: StringProperty(name="Inventory No.", default="",
                             description="Filter by inventory number (substring, case-insensitive)")
    filter_title:        StringProperty(name="Title",    default="",
                             description="Filter by title (substring, case-insensitive)")
    filter_toponym:      StringProperty(name="Toponym",  default="",
                             description="Filter by toponym (substring, case-insensitive)")
    filter_date:         StringProperty(name="Date",     default="",
                             description="Filter by date string (substring, case-insensitive)")
    filter_type:         EnumProperty(  name="Type",        items=FILTER_TYPE_ITEMS, default="ALL",
                             description="Filter by source type")
    filter_reliability:  EnumProperty(  name="Reliability", items=FILTER_REL_ITEMS,  default="ALL",
                             description="Filter by reliability")
    show_filters:        BoolProperty(  name="Show Filters", default=False)

class ObjectSourceRef(PropertyGroup):
    source_id: StringProperty(name="Source ID", default="")
    part_note: StringProperty(name="Part Note",
        description="Which part of this object the source applies to", default="")

class ObjectSourceRefs(PropertyGroup):
    refs:         CollectionProperty(type=ObjectSourceRef)
    active_index: IntProperty(name="Active Ref Index", default=0)

class HistExportSettings(PropertyGroup):
    directory:          StringProperty(name="Export Directory", default="//exports/")
    file_format:        EnumProperty(name="Format", items=EXPORT_FORMAT, default="GLB")
    export_target:      EnumProperty(name="Export", items=EXPORT_TARGET, default="OBJECTS")
    output_mode:        EnumProperty(name="Output", items=OUTPUT_MODE,   default="SEPARATE")
    export_filename:    StringProperty(name="File Name",
                            description="File name for single-file export (without extension)",
                            default="export")
    active_collection_index: IntProperty(name="Active Collection Row", default=0)
    creator:            StringProperty(name="Creator",
                            description="Creator of the model. Written to asset.extras.reconstruction.creator",
                            default="")
    organisation:       StringProperty(name="Organisation",
                            description="Organisation of the creator. Written to asset.extras.reconstruction.organisation",
                            default="")
    export_textures:    BoolProperty(name="Include Textures", default=True)
    apply_modifiers:    BoolProperty(name="Apply Modifiers",
                            description="Apply modifiers to exported meshes", default=False)
    active_scene_only:  BoolProperty(name="Active Scene Only",
                            description=("Only export the active scene. Prevents unrelated scenes "
                                         "(e.g. leftover 'fbx_temp.001') from appearing in the "
                                         "glTF 'scenes' array"),
                            default=True)

class HistImportSettings(PropertyGroup):
    filepath: StringProperty(name="File",
        description="Path to an Excel (.xlsx) or CSV (.csv) file containing sources",
        default="", subtype="FILE_PATH")
    skip_duplicates: BoolProperty(name="Skip Duplicate Titles",
        description="Skip rows whose Title already exists in the library", default=True)
    default_reliability: EnumProperty(name="Default Reliability",
        description="Reliability assigned to all imported sources",
        items=RELIABILITY, default="MEDIUM")

# ---------------------------------------------------------------------------
# UI Lists
# ---------------------------------------------------------------------------

class HIST_UL_LibraryList(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            row.label(text="", icon=SOURCE_TYPE_ICONS.get(item.source_type, "QUESTION"))
            title_col = row.row(align=True)
            title_col.ui_units_x = 7
            title_col.label(text=item.title if item.title else "-")
            inv_col = row.row(align=True)
            inv_col.ui_units_x = 3
            inv_col.label(text=item.inventory_nr if item.inventory_nr else "-")
            date_col = row.row(align=True)
            date_col.ui_units_x = 1
            date_col.label(text=item.date if item.date else "-")
            row.label(text="", icon=RELIABILITY_ICONS.get(item.reliability, "QUESTION"))
            if is_url(item.url):
                op = row.operator("hist.open_url", text="", icon="URL", emboss=False)
                op.url = item.url
            else:
                row.label(text="", icon="BLANK1")
        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"
            layout.label(text="", icon=SOURCE_TYPE_ICONS.get(item.source_type, "QUESTION"))

    def filter_items(self, context, data, propname):
        lib     = context.scene.hist_source_library
        sources = getattr(data, propname)
        flags   = [
            self.bitflag_filter_item if source_passes_filter(src, lib) else 0
            for src in sources
        ]
        return flags, []

class HIST_UL_ObjectRefList(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        lib = context.scene.hist_source_library
        src = find_source_by_id(lib, item.source_id)
        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            if src:
                row.label(text="", icon=SOURCE_TYPE_ICONS.get(src.source_type, "QUESTION"))
                row.label(text=src.title)
                if item.part_note:
                    row.label(text=f"({item.part_note})")
                row.label(text="", icon=RELIABILITY_ICONS.get(src.reliability, "QUESTION"))
            else:
                row.label(text=f"[missing] {item.source_id[:8]}...", icon="ERROR")
        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"
            layout.label(text="",
                icon=SOURCE_TYPE_ICONS.get(src.source_type, "QUESTION") if src else "ERROR")

# Depth of each collection in the export list (filled by filter_items, read by draw_item)
_COLLECTION_DEPTHS = {}

class HIST_UL_CollectionList(UIList):
    """
    Lists the VISIBLE collections of the scene in Outliner order (children
    indented below their parent), each with a checkbox. The underlying data is
    bpy.data.collections; filter_items hides every collection that is not
    visible in the current view layer and reorders the rest depth-first.
    """
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        depth = _COLLECTION_DEPTHS.get(item.name, 0)
        row   = layout.row(align=True)
        if depth:
            row.separator(factor=depth * 1.5)
        row.prop(item, "hist_export_select", text="")
        row.label(text=item.name, icon="OUTLINER_COLLECTION")
        row.label(text=str(len(item.all_objects)))

    def filter_items(self, context, data, propname):
        items = getattr(data, propname)
        index_by_name = {c.name: i for i, c in enumerate(items)}

        _COLLECTION_DEPTHS.clear()
        flags = [0] * len(items)
        order = []                      # original indices in display order
        for coll, depth in collection_hierarchy(context.scene, context.view_layer):
            idx = index_by_name.get(coll.name)
            if idx is None:
                continue
            flags[idx] = self.bitflag_filter_item
            _COLLECTION_DEPTHS[coll.name] = depth
            order.append(idx)

        placed = set(order)
        order.extend(i for i in range(len(items)) if i not in placed)

        neworder = [0] * len(items)     # neworder[original_index] = display position
        for new_pos, old_idx in enumerate(order):
            neworder[old_idx] = new_pos
        return flags, neworder

# ---------------------------------------------------------------------------
# Operators — filter clear
# ---------------------------------------------------------------------------

class HIST_OT_ClearFilters(Operator):
    bl_idname      = "hist.clear_filters"
    bl_label       = "Clear Filters"
    bl_description = "Reset all library filters"

    def execute(self, context):
        lib = get_library(context)
        lib.filter_inventory_nr = ""
        lib.filter_title        = ""
        lib.filter_toponym      = ""
        lib.filter_date         = ""
        lib.filter_type         = "ALL"
        lib.filter_reliability  = "ALL"
        self.report({"INFO"}, "Filters cleared.")
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — URL
# ---------------------------------------------------------------------------

class HIST_OT_OpenURL(Operator):
    bl_idname      = "hist.open_url"
    bl_label       = "Open URL"
    bl_description = "Open this URL in your web browser"
    url: StringProperty(name="URL", default="")

    def execute(self, context):
        if not self.url:
            self.report({"WARNING"}, "No URL provided.")
            return {"CANCELLED"}
        if not is_url(self.url):
            self.report({"WARNING"}, f"Not a valid URL: '{self.url}'")
            return {"CANCELLED"}
        webbrowser.open(self.url)
        self.report({"INFO"}, f"Opened: {self.url}")
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — Library management
# ---------------------------------------------------------------------------

class HIST_OT_LibAddSource(Operator):
    bl_idname      = "hist.lib_add_source"
    bl_label       = "Add Source to Library"
    bl_description = "Add a new source to the scene library"

    def execute(self, context):
        lib = get_library(context)
        src = lib.sources.add()
        src.source_id    = generate_id()
        src.title        = "New Source"
        lib.active_index = len(lib.sources) - 1
        return {"FINISHED"}

class HIST_OT_LibRemoveSource(Operator):
    bl_idname      = "hist.lib_remove_source"
    bl_label       = "Remove Source from Library"
    bl_description = "Remove the selected source from the scene library"

    def execute(self, context):
        lib = get_library(context)
        idx = lib.active_index
        if not (0 <= idx < len(lib.sources)):
            return {"CANCELLED"}
        removed_id = lib.sources[idx].source_id
        lib.sources.remove(idx)
        lib.active_index = max(0, idx - 1)
        orphaned = [
            obj.name for obj in context.scene.objects
            if any(ref.source_id == removed_id for ref in obj.hist_source_refs.refs)
        ]
        if orphaned:
            self.report({"WARNING"}, f"Source removed but still referenced by: {', '.join(orphaned)}")
        return {"FINISHED"}

class HIST_OT_LibDuplicateSource(Operator):
    bl_idname      = "hist.lib_duplicate_source"
    bl_label       = "Duplicate Source"
    bl_description = "Duplicate the selected library source (assigns a new ID)"

    def execute(self, context):
        lib = get_library(context)
        idx = lib.active_index
        if not (0 <= idx < len(lib.sources)):
            return {"CANCELLED"}
        o = lib.sources[idx]
        _copy_source_fields(
            lib.sources.add(),
            sid   = generate_id(),
            title = o.title + " (copy)",
            stype = o.source_type,
            date  = o.date,
            topo  = o.toponym,
            repo  = o.repository,
            inv   = o.inventory_nr,
            url   = o.url,
            rel   = o.reliability,
            desc  = o.description,
            notes = o.notes,
        )
        lib.active_index = len(lib.sources) - 1
        return {"FINISHED"}

class HIST_OT_LibClearAll(Operator):
    bl_idname      = "hist.lib_clear_all"
    bl_label       = "Delete Entire Library"
    bl_description = "Remove ALL sources from the scene library (asks for confirmation)"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        lib = get_library(context)
        n   = len(lib.sources)
        lib.sources.clear()
        lib.active_index = 0
        self.report({"INFO"}, f"Library cleared ({n} sources removed).")
        return {"FINISHED"}

class HIST_OT_SortSources(Operator):
    bl_idname      = "hist.sort_sources"
    bl_label       = "Apply Sort"
    bl_description = "Physically reorder the source list by the chosen sort key"

    def execute(self, context):
        lib = get_library(context)
        if lib.sort_order == "NONE":
            self.report({"INFO"}, "Sort order is 'Original' — nothing to do.")
            return {"FINISHED"}

        items = [
            (src.source_id, src.title, src.source_type, src.date,
             src.toponym, src.repository, src.inventory_nr, src.url,
             src.reliability, src.description, src.notes)
            for src in lib.sources
        ]

        if lib.sort_order == "TITLE":
            key = lambda x: x[1].lower()
        elif lib.sort_order == "DATE":
            key = lambda x: x[3].lower()
        else:  # TOPONYM
            key = lambda x: x[4].lower()

        items.sort(key=key)

        active_id = lib.sources[lib.active_index].source_id if lib.sources else ""
        lib.sources.clear()

        for sid, title, stype, date, topo, repo, inv, url, rel, desc, notes in items:
            _copy_source_fields(
                lib.sources.add(),
                sid, title, stype, date, topo, repo, inv, url, rel, desc, notes,
            )

        for i, src in enumerate(lib.sources):
            if src.source_id == active_id:
                lib.active_index = i
                break

        self.report({"INFO"}, f"Library sorted by {lib.sort_order.lower()}.")
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — Library CSV export / import
# ---------------------------------------------------------------------------

class HIST_OT_LibraryExportCSV(Operator):
    bl_idname      = "hist.library_export_csv"
    bl_label       = "Export Library to CSV"
    bl_description = "Export the entire source library to a CSV file"

    filepath:    StringProperty(name="File Path", subtype="FILE_PATH", default="library.csv")
    filter_glob: StringProperty(default="*.csv", options={"HIDDEN"})

    def execute(self, context):
        lib  = get_library(context)
        path = bpy.path.abspath(self.filepath)
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(CSV_HEADER)
                for s in lib.sources:
                    writer.writerow([
                        s.source_id, s.title, s.source_type, s.date,
                        s.toponym, s.repository, s.inventory_nr, s.url,
                        s.reliability, s.description, s.notes,
                    ])
        except Exception as e:
            self.report({"ERROR"}, f"Failed to write CSV: {e}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exported {len(lib.sources)} sources to '{path}'.")
        return {"FINISHED"}

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

class HIST_OT_LibraryImportCSV(Operator):
    bl_idname      = "hist.library_import_csv"
    bl_label       = "Import Library from CSV"
    bl_description = "Import sources from a library CSV file"

    filepath:        StringProperty(name="File Path", subtype="FILE_PATH")
    filter_glob:     StringProperty(default="*.csv", options={"HIDDEN"})
    clear_before:    BoolProperty(name="Clear Library First",
                         description="Remove all existing sources before importing", default=False)
    skip_duplicates: BoolProperty(name="Skip Duplicate Titles",
                         description="Skip rows whose Title already exists in the library", default=True)

    def execute(self, context):
        lib  = get_library(context)
        path = bpy.path.abspath(self.filepath)
        if not os.path.isfile(path):
            self.report({"ERROR"}, f"File not found: {path}")
            return {"CANCELLED"}
        if self.clear_before:
            lib.sources.clear()
            lib.active_index = 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                missing = [h for h in CSV_HEADER if h not in (reader.fieldnames or [])]
                if missing:
                    self.report({"ERROR"}, f"CSV missing columns: {', '.join(missing)}")
                    return {"CANCELLED"}
                rows = list(reader)
        except Exception as e:
            self.report({"ERROR"}, f"Failed to read CSV: {e}")
            return {"CANCELLED"}

        added, skipped = _import_rows_into_library(lib, rows, self.skip_duplicates)
        lib.active_index = max(0, len(lib.sources) - 1)
        self.report({"INFO"}, f"Imported {added} source(s) from CSV, skipped {skipped}.")
        return {"FINISHED"}

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

# ---------------------------------------------------------------------------
# Operators — Object references
# ---------------------------------------------------------------------------

class HIST_OT_LinkToSelected(Operator):
    bl_idname      = "hist.link_to_selected"
    bl_label       = "Link to Selected Objects"
    bl_description = ("Link the active library source to all selected objects. "
                      "Objects that already have this source linked are skipped.")

    def execute(self, context):
        lib = get_library(context)
        if not lib.sources:
            self.report({"WARNING"}, "No sources in library.")
            return {"CANCELLED"}
        src     = lib.sources[lib.active_index]
        targets = [o for o in context.selected_objects if o.type in EXPORTABLE_TYPES]
        if not targets:
            self.report({"WARNING"}, "No valid objects selected.")
            return {"CANCELLED"}
        linked, skipped = [], []
        for obj in targets:
            if any(ref.source_id == src.source_id for ref in obj.hist_source_refs.refs):
                skipped.append(obj.name)
            else:
                ref = obj.hist_source_refs.refs.add()
                ref.source_id = src.source_id
                obj.hist_source_refs.active_index = len(obj.hist_source_refs.refs) - 1
                linked.append(obj.name)
        msg = f"Linked '{src.title}' to {len(linked)} object(s)"
        if skipped:
            msg += f" | already linked on {len(skipped)}: {', '.join(skipped)}"
        self.report({"INFO"}, msg)
        return {"FINISHED"}

class HIST_OT_RefRemoveSource(Operator):
    bl_idname      = "hist.ref_remove_source"
    bl_label       = "Unlink Source from Object"
    bl_description = "Remove the selected source reference from the active object"

    def execute(self, context):
        refs = context.object.hist_source_refs
        idx  = refs.active_index
        if 0 <= idx < len(refs.refs):
            refs.refs.remove(idx)
            refs.active_index = max(0, idx - 1)
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — Excel / external CSV import into library
# ---------------------------------------------------------------------------

def _cell(row, key):
    val = row.get(key, "")
    if val is None:
        return ""
    try:
        if math.isnan(float(val)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(val).strip()

def _build_date(row):
    date  = _cell(row, "Date")
    early = _cell(row, "Date early")
    late  = _cell(row, "Date late")
    if early or late:
        range_str = f"{early}-{late}".strip("-")
        return f"{date} ({range_str})" if date else range_str
    return date

class HIST_OT_ImportSources(Operator):
    bl_idname      = "hist.import_sources"
    bl_label       = "Import Sources"
    bl_description = "Import sources from an Excel (.xlsx) or CSV (.csv) file into the library"

    def execute(self, context):
        settings = context.scene.hist_import_settings
        filepath = bpy.path.abspath(settings.filepath)
        if not filepath:
            self.report({"ERROR"}, "No file path set.")
            return {"CANCELLED"}
        if not os.path.isfile(filepath):
            self.report({"ERROR"}, f"File not found: {filepath}")
            return {"CANCELLED"}
        try:
            import pandas as pd
            ext = os.path.splitext(filepath)[1].lower()
            if ext in {".xlsx", ".xls"}:
                df = pd.read_excel(filepath, dtype=str)
            elif ext == ".csv":
                df = pd.read_csv(filepath, dtype=str)
            else:
                self.report({"ERROR"}, f"Unsupported file type: '{ext}'. Use .xlsx or .csv")
                return {"CANCELLED"}
        except Exception as e:
            self.report({"ERROR"}, f"Could not read file: {e}")
            return {"CANCELLED"}

        if "Title" not in df.columns:
            self.report({"ERROR"}, "File must contain a 'Title' column.")
            return {"CANCELLED"}

        lib  = get_library(context)
        rows = []
        for raw in df.to_dict(orient="records"):
            rows.append({
                "title":        _cell(raw, "Title"),
                "source_type":  map_source_type(_cell(raw, "Type")),
                "date":         _build_date(raw),
                "toponym":      _cell(raw, "Toponym"),
                "repository":   _cell(raw, "Origin"),
                "inventory_nr": _cell(raw, "File Name"),
                "url":          _cell(raw, "Link"),
                "reliability":  settings.default_reliability,
                "description":  _cell(raw, "Description"),
                "notes":        "",
            })

        added, skipped = _import_rows_into_library(lib, rows, settings.skip_duplicates)
        lib.active_index = max(0, len(lib.sources) - 1)
        self.report({"INFO"}, f"Imported {added} source(s), skipped {skipped}.")
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — Export directory browser + collection selection
# ---------------------------------------------------------------------------

class HIST_OT_BrowseExportDir(Operator):
    bl_idname      = "hist.browse_export_dir"
    bl_label       = "Browse"
    bl_description = "Browse for export directory"

    directory:   StringProperty(subtype="DIR_PATH")
    filter_glob: StringProperty(default="", options={"HIDDEN"})

    def invoke(self, context, event):
        self.directory = bpy.path.abspath(context.scene.hist_export_settings.directory)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        context.scene.hist_export_settings.directory = self.directory
        return {"FINISHED"}

class HIST_OT_SelectExportCollections(Operator):
    bl_idname      = "hist.select_export_collections"
    bl_label       = "Select Export Collections"
    bl_description = ("Select All: tick all visible collections. "
                      "Select None: untick every collection, including hidden ones")

    action: EnumProperty(items=[("ALL", "All", ""), ("NONE", "None", "")], default="ALL")

    def execute(self, context):
        if self.action == "ALL":
            for coll, _depth in collection_hierarchy(context.scene, context.view_layer):
                coll.hist_export_select = True
        else:
            for coll, _depth in collection_hierarchy(context.scene):
                coll.hist_export_select = False
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operators — text report
# ---------------------------------------------------------------------------

class HIST_OT_ExportReport(Operator):
    bl_idname      = "hist.export_report"
    bl_label       = "Export Source Report"
    bl_description = "Write a full source report for all objects to a text block"

    def execute(self, context):
        lib   = get_library(context)
        lines = ["HISTORICAL SOURCE REPORT", "=" * 60, ""]
        for obj in context.scene.objects:
            pairs = resolve_object_sources(obj, lib)
            if not pairs:
                continue
            lines += [f"Object: {obj.name}", "-" * 40]
            for i, (ref, src) in enumerate(pairs, 1):
                label = src.title if src else f"[missing id: {ref.source_id[:8]}...]"
                lines.append(f"  [{i}] {label}")
                if ref.part_note:
                    lines.append(f"      Part:         {ref.part_note}")
                if src:
                    lines.append(f"      ID:           {src.source_id}")
                    lines.append(f"      Type:         {src.source_type}")
                    lines.append(f"      Date:         {src.date or '-'}")
                    lines.append(f"      Toponym:      {src.toponym or '-'}")
                    lines.append(f"      Repository:   {src.repository or '-'}")
                    lines.append(f"      Inventory No: {src.inventory_nr or '-'}")
                    lines.append(f"      URL:          {src.url or '-'}")
                    lines.append(f"      Reliability:  {src.reliability}")
                    if src.description:
                        lines.append(f"      Description:  {src.description}")
                    if src.notes:
                        lines.append(f"      Notes:        {src.notes}")
                else:
                    lines.append("      [Source not found in library]")
                lines.append("")
            lines.append("")
        name = "Historical_Source_Report.txt"
        if name in bpy.data.texts:
            bpy.data.texts.remove(bpy.data.texts[name])
        bpy.data.texts.new(name).write("\n".join(lines))
        self.report({"INFO"}, f"Report written to Text Editor: '{name}'")
        return {"FINISHED"}

# ---------------------------------------------------------------------------
# Operator — glTF export (selected objects / selected collections)
# ---------------------------------------------------------------------------
#
# Every export is a list of "jobs": (label, file stem, [objects], [root collections]).
#
#   Selected Objects     + Single file    -> 1 job  : all selected objects
#   Selected Objects     + Separate files -> N jobs : one per selected object
#   Selected Collections + Single file    -> 1 job  : all objects in the ticked
#                                                      collections (incl. nested)
#   Selected Collections + Separate files -> N jobs : one per ticked collection
#                                                      (incl. nested)
#
# For each job the objects are selected and the Blender glTF exporter runs with
# use_selection=True. Blender is NOT asked to write collection nodes (that would
# also write unused collections). Instead, this add-on adds the collection
# hierarchy itself afterwards, restricted to the collections that are actually
# used (see build_collection_tree / _apply_collection_tree):
#   - Selected Collections: the selected collection is the top node, followed by
#     its nested collections that contain exported objects.
#   - Selected Objects: the chain of collections leading to the selected objects.
# Only visible objects and visible collections are exported.
# ---------------------------------------------------------------------------

def _gltf_exporter_has_property(prop_name):
    """True if the installed Blender glTF exporter supports the given option."""
    try:
        return prop_name in bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    except Exception:
        return False

class HIST_OT_BatchExport(Operator):
    bl_idname      = "hist.batch_export"
    bl_label       = "Export glTF / GLB"
    bl_description = (
        "Export the selected objects or ticked collections as glTF/GLB, in a single "
        "file or separate files, with the used collection hierarchy and historical "
        "sources written into the file"
    )

    # ------------------------------------------------------------------
    # Job building
    # ------------------------------------------------------------------

    @staticmethod
    def _is_exportable(view_layer, obj):
        return (
            obj.type in EXPORTABLE_TYPES
            and obj.name in view_layer.objects
            and obj.visible_get(view_layer=view_layer)
        )

    def _build_jobs(self, context, settings):
        vl       = context.view_layer
        separate = settings.output_mode == "SEPARATE"
        jobs     = []

        if settings.export_target == "OBJECTS":
            scene_roots = list(context.scene.collection.children)
            objs = [o for o in context.selected_objects if self._is_exportable(vl, o)]
            if not objs:
                return jobs
            if separate:
                jobs = [(o.name, bpy.path.clean_name(o.name), [o], scene_roots) for o in objs]
            else:
                jobs = [("selection", self._single_stem(settings), objs, scene_roots)]
            return jobs

        # --- Collections (only visible ones can be ticked / are exported) ---
        colls = [c for c, _d in collection_hierarchy(context.scene, vl) if c.hist_export_select]
        if not colls:
            return jobs

        def objects_of(coll):
            return [o for o in coll.all_objects if self._is_exportable(vl, o)]

        if separate:
            for coll in colls:
                objs = objects_of(coll)
                if objs:
                    jobs.append((coll.name, bpy.path.clean_name(coll.name), objs, [coll]))
                else:
                    self.report({"WARNING"}, f"Collection '{coll.name}' has no exportable visible objects; skipped.")
        else:
            merged = {}                      # de-duplicate objects shared by nested selections
            for coll in colls:
                for o in objects_of(coll):
                    merged[o.name] = o
            if merged:
                # A ticked collection inside another ticked collection is nested
                # under it, so only collections without a ticked ancestor are roots.
                nested = set()
                for coll in colls:
                    nested.update(d.name for d in coll.children_recursive)
                roots = [c for c in colls if c.name not in nested]
                jobs = [("collections", self._single_stem(settings), list(merged.values()), roots)]
        return jobs

    @staticmethod
    def _single_stem(settings):
        name = os.path.basename(settings.export_filename.strip()) or "export"
        return name

    # ------------------------------------------------------------------
    # Selection helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _select_only(view_layer, objs):
        for o in view_layer.objects:
            if o.select_get(view_layer=view_layer):
                o.select_set(False, view_layer=view_layer)
        for o in objs:
            try:
                o.select_set(True, view_layer=view_layer)
            except RuntimeError:
                pass
        view_layer.objects.active = objs[0]

    @staticmethod
    def _restore_selection(view_layer, selection, active):
        for o in view_layer.objects:
            if o.select_get(view_layer=view_layer):
                o.select_set(False, view_layer=view_layer)
        for o in selection:
            try:
                o.select_set(True, view_layer=view_layer)
            except (RuntimeError, ReferenceError):
                pass
        try:
            view_layer.objects.active = active      # also restores "no active object"
        except (RuntimeError, ReferenceError):
            pass

    # ------------------------------------------------------------------
    # Export of one job
    # ------------------------------------------------------------------

    def _do_export(self, filepath, settings):
        """Run the glTF exporter for the currently selected objects (export_extras=False)."""
        kwargs = dict(
            filepath=filepath,
            use_selection=True,
            use_visible=True,
            export_format=settings.file_format,
            export_extras=False,
            export_apply=settings.apply_modifiers,
            export_hierarchy_full_collections=False,   # collections are added by this add-on
            export_materials="EXPORT" if settings.export_textures else "NONE",
        )
        # Keep unrelated scenes (e.g. leftover "fbx_temp.001") out of glTF "scenes".
        if settings.active_scene_only and _gltf_exporter_has_property("use_active_scene"):
            kwargs["use_active_scene"] = True

        bpy.ops.export_scene.gltf(**kwargs)

    def _inject(self, filepath, objs, roots, library, settings, scene):
        """Add extras and the collection hierarchy to the exported file."""
        extras_by_name, file_extras = build_export_payload(objs, library, settings, scene)
        tree = build_collection_tree(roots, {o.name for o in objs})
        try:
            return inject_extras_into_file(
                filepath, settings.file_format, extras_by_name, file_extras, tree
            )
        except Exception as e:
            self.report({"WARNING"}, f"Injection failed for '{filepath}': {e}")
            return 0

    def _warn_mirrored(self, objs):
        """
        Warn about objects with a negative world-matrix determinant (mirrored,
        e.g. scale -1,-1,-1). Not changed automatically — apply scale (Ctrl+A).
        """
        mirrored = [o.name for o in objs if o.matrix_world.determinant() < 0]
        if mirrored:
            shown = ", ".join(mirrored[:10])
            more  = f" (+{len(mirrored) - 10} more)" if len(mirrored) > 10 else ""
            self.report(
                {"WARNING"},
                f"{len(mirrored)} object(s) have negative/mirrored scale, which can cause "
                f"normal or shadow issues in viewers. Consider applying scale (Ctrl+A): "
                f"{shown}{more}",
            )

    def _warn_incomplete_georeference(self, scene):
        """Warn when only some of the Blender GIS scene properties are usable."""
        georef  = get_georeference(scene)
        missing = [prop for key, prop in GEOREF_PROPS if key not in georef]
        if georef and missing:
            self.report(
                {"WARNING"},
                f"Georeference incomplete, not written: {', '.join(missing)}",
            )

    # ------------------------------------------------------------------
    # execute
    # ------------------------------------------------------------------

    def execute(self, context):
        settings  = context.scene.hist_export_settings
        directory = bpy.path.abspath(settings.directory)
        if not directory:
            self.report({"ERROR"}, "No export directory set.")
            return {"CANCELLED"}

        jobs = self._build_jobs(context, settings)
        if not jobs:
            what = "collections ticked" if settings.export_target == "COLLECTIONS" else "objects selected"
            self.report({"WARNING"}, f"Nothing to export: no exportable visible {what}.")
            return {"CANCELLED"}

        os.makedirs(directory, exist_ok=True)

        all_objs = {}
        for _label, _stem, objs, _roots in jobs:
            for o in objs:
                all_objs[o.name] = o
        self._warn_mirrored(list(all_objs.values()))
        self._warn_incomplete_georeference(context.scene)

        lib                = get_library(context)
        ext                = file_extension_for_format(settings.file_format)
        view_layer         = context.view_layer
        original_selection = list(context.selected_objects)
        original_active    = view_layer.objects.active
        exported, failed   = [], []

        try:
            for label, stem, objs, roots in jobs:
                filepath = os.path.join(directory, stem + ext)
                try:
                    self._select_only(view_layer, objs)
                    self._do_export(filepath, settings)
                    self._inject(filepath, objs, roots, lib, settings, context.scene)
                    exported.append(label)
                except Exception as e:
                    failed.append(label)
                    self.report({"WARNING"}, f"Failed '{label}': {e}")
        finally:
            self._restore_selection(view_layer, original_selection, original_active)

        msg = f"Exported {len(exported)} file(s) to '{directory}'"
        if failed:
            msg += f" | {len(failed)} failed: {', '.join(failed)}"
        self.report({"WARNING" if failed else "INFO"}, msg)
        return {"FINISHED"} if exported else {"CANCELLED"}

# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------

def draw_url_field(layout, src, editable=True):
    row      = layout.row(align=True)
    text_col = row.row(align=True)
    text_col.enabled = editable
    text_col.prop(src, "url")
    if is_url(src.url):
        op     = row.operator("hist.open_url", text="", icon="URL")
        op.url = src.url

def draw_source_fields(layout, src, editable=True):
    col         = layout.column(align=True)
    col.enabled = editable
    col.prop(src, "title")
    row = col.row(align=True)
    row.prop(src, "source_type")
    row.prop(src, "reliability")
    col.prop(src, "date")
    col.prop(src, "toponym")
    col.prop(src, "repository")
    col.prop(src, "inventory_nr")
    col.separator()
    col.prop(src, "description")
    col.prop(src, "notes")
    draw_url_field(layout, src, editable=editable)

# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------

SIDEBAR_CATEGORY = "Hist. Sources"

class HIST_PT_LibraryPanel(Panel):
    bl_label       = "Source Library"
    bl_idname      = "HIST_PT_library_panel"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = SIDEBAR_CATEGORY

    def draw(self, context):
        layout = self.layout
        lib    = get_library(context)

        row = layout.row(align=True)
        row.prop(lib, "sort_order", text="Sort")
        row.operator("hist.sort_sources", text="", icon="FILE_REFRESH")

        active = filters_active(lib)
        box    = layout.box()
        row    = box.row(align=True)
        row.prop(lib, "show_filters",
                 icon="TRIA_DOWN" if lib.show_filters else "TRIA_RIGHT",
                 icon_only=True, emboss=False)
        if active:
            row.label(text="Filter  [active]", icon="FILTER")
            row.operator("hist.clear_filters", text="", icon="X")
        else:
            row.label(text="Filter", icon="FILTER")

        if lib.show_filters:
            col = box.column(align=True)
            col.prop(lib, "filter_inventory_nr", icon="SHORTDISPLAY")
            col.prop(lib, "filter_title",        icon="SORTALPHA")
            col.prop(lib, "filter_toponym",      icon="WORLD")
            col.prop(lib, "filter_date",         icon="TIME")
            col.prop(lib, "filter_type")
            col.prop(lib, "filter_reliability")
            if active:
                col.separator()
                col.operator("hist.clear_filters", icon="X", text="Clear All Filters")

        if active:
            total   = len(lib.sources)
            visible = sum(1 for s in lib.sources if source_passes_filter(s, lib))
            layout.label(text=f"Showing {visible} of {total} sources", icon="INFO")

        row = layout.row()
        row.template_list("HIST_UL_LibraryList", "", lib, "sources", lib, "active_index", rows=6)
        col = row.column(align=True)
        col.operator("hist.lib_add_source",       icon="ADD",       text="")
        col.operator("hist.lib_remove_source",    icon="REMOVE",    text="")
        col.separator()
        col.operator("hist.lib_duplicate_source", icon="DUPLICATE", text="")
        col.separator()
        col.operator("hist.lib_clear_all",        icon="TRASH",     text="")

        if lib.sources and 0 <= lib.active_index < len(lib.sources):
            src = lib.sources[lib.active_index]
            box = layout.box()
            box.label(text="Edit Source", icon="GREASEPENCIL")
            draw_source_fields(box, src, editable=True)
            row         = box.row()
            row.enabled = False
            row.prop(src, "source_id", text="ID")
            layout.separator()
            layout.operator("hist.link_to_selected", icon="LINKED")

        layout.separator()
        row = layout.row(align=True)
        row.operator("hist.library_export_csv", icon="EXPORT", text="Export Library CSV")
        row.operator("hist.library_import_csv", icon="IMPORT", text="Import Library CSV")

class HIST_PT_ObjectPanel(Panel):
    bl_label       = "Object Sources"
    bl_idname      = "HIST_PT_object_panel"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = SIDEBAR_CATEGORY

    @classmethod
    def poll(cls, context):
        return context.object is not None

    def draw(self, context):
        layout = self.layout
        obj    = context.object
        lib    = get_library(context)
        refs   = obj.hist_source_refs
        layout.label(text=f"Object: {obj.name}", icon="OBJECT_DATA")
        row = layout.row()
        row.template_list("HIST_UL_ObjectRefList", "", refs, "refs", refs, "active_index", rows=4)
        col = row.column(align=True)
        col.operator("hist.ref_remove_source", icon="UNLINKED", text="")

        if refs.refs and 0 <= refs.active_index < len(refs.refs):
            active_ref = refs.refs[refs.active_index]
            src        = find_source_by_id(lib, active_ref.source_id)
            box        = layout.box()
            box.label(text="Reference detail", icon="GREASEPENCIL")
            box.prop(active_ref, "part_note")
            if src:
                draw_source_fields(box, src, editable=False)
            else:
                box.label(text="Source not found in library.", icon="ERROR")

class HIST_PT_ImportPanel(Panel):
    bl_label       = "Import Sources from File"
    bl_idname      = "HIST_PT_import_panel"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = SIDEBAR_CATEGORY
    bl_options     = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s      = context.scene.hist_import_settings
        layout.prop(s, "filepath")
        col = layout.column(align=True)
        col.prop(s, "default_reliability")
        col.prop(s, "skip_duplicates")
        layout.separator()
        box = layout.box()
        box.label(text="Column mapping:", icon="INFO")
        col = box.column(align=True)
        col.scale_y = 0.8
        for excel_col, addon_field in [
            ("Title",       "title  (required)"),
            ("Type",        "source_type"),
            ("Date",        "date"),
            ("Toponym",     "toponym"),
            ("Origin",      "repository"),
            ("File Name",   "inventory_nr"),
            ("Link",        "url"),
            ("Description", "description"),
        ]:
            col.label(text=f"  {excel_col}  ->  {addon_field}")
        layout.separator()
        layout.operator("hist.import_sources", icon="IMPORT", text="Import into Library")

class HIST_PT_ExportPanel(Panel):
    bl_label       = "Export"
    bl_idname      = "HIST_PT_export_panel"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = SIDEBAR_CATEGORY
    bl_options     = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s      = context.scene.hist_export_settings

        # 1. Where + file type
        row = layout.row(align=True)
        row.prop(s, "directory", text="Directory")
        row.operator("hist.browse_export_dir", text="", icon="FILE_FOLDER")
        layout.prop(s, "file_format", text="Format")

        layout.separator()

        # 2. What to export
        layout.label(text="What to export")
        layout.row(align=True).prop(s, "export_target", expand=True)

        if s.export_target == "COLLECTIONS":
            box = layout.box()
            n_ticked = sum(
                1 for c, _d in collection_hierarchy(context.scene, context.view_layer)
                if c.hist_export_select
            )
            box.label(text=f"Tick the collections to export ({n_ticked} selected)",
                      icon="OUTLINER_COLLECTION")
            box.template_list("HIST_UL_CollectionList", "", bpy.data, "collections",
                              s, "active_collection_index", rows=6)
            row = box.row(align=True)
            row.operator("hist.select_export_collections", text="Select All").action = "ALL"
            row.operator("hist.select_export_collections", text="Select None").action = "NONE"
            box.label(text="Only visible collections are listed.", icon="INFO")
            box.label(text="Nested collections and their objects are included.")
        else:
            layout.label(text=f"{len(context.selected_objects)} object(s) selected", icon="RESTRICT_SELECT_OFF")

        # 3. How to write it
        layout.separator()
        layout.prop(s, "output_mode", text="Output")
        if s.output_mode == "SINGLE":
            layout.prop(s, "export_filename", text="File Name")
        else:
            unit = "collection" if s.export_target == "COLLECTIONS" else "object"
            layout.label(text=f"One file per {unit}", icon="INFO")

        # 4. Options
        layout.separator()
        box = layout.box()
        box.label(text="Options")
        col = box.column(align=True)
        col.prop(s, "creator")
        col.prop(s, "organisation")
        box.separator()
        col = box.column(align=True)
        col.prop(s, "export_textures")
        col.prop(s, "apply_modifiers")
        col.prop(s, "active_scene_only")

        layout.separator()
        layout.operator("hist.batch_export",  icon="EXPORT", text="Export")
        layout.operator("hist.export_report", icon="TEXT")

# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (
    HistoricalSource,
    HistoricalSourceLibrary,
    ObjectSourceRef,
    ObjectSourceRefs,
    HistExportSettings,
    HistImportSettings,
    HIST_UL_LibraryList,
    HIST_UL_ObjectRefList,
    HIST_UL_CollectionList,
    HIST_OT_ClearFilters,
    HIST_OT_OpenURL,
    HIST_OT_LibAddSource,
    HIST_OT_LibRemoveSource,
    HIST_OT_LibDuplicateSource,
    HIST_OT_LibClearAll,
    HIST_OT_SortSources,
    HIST_OT_LibraryExportCSV,
    HIST_OT_LibraryImportCSV,
    HIST_OT_LinkToSelected,
    HIST_OT_RefRemoveSource,
    HIST_OT_ImportSources,
    HIST_OT_BrowseExportDir,
    HIST_OT_SelectExportCollections,
    HIST_OT_ExportReport,
    HIST_OT_BatchExport,
    HIST_PT_LibraryPanel,
    HIST_PT_ObjectPanel,
    HIST_PT_ImportPanel,
    HIST_PT_ExportPanel,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.hist_source_library  = PointerProperty(type=HistoricalSourceLibrary)
    bpy.types.Scene.hist_export_settings = PointerProperty(type=HistExportSettings)
    bpy.types.Scene.hist_import_settings = PointerProperty(type=HistImportSettings)
    bpy.types.Object.hist_source_refs    = PointerProperty(type=ObjectSourceRefs)
    bpy.types.Collection.hist_export_select = BoolProperty(
        name="Export", description="Include this collection in the export", default=False)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.hist_source_library
    del bpy.types.Scene.hist_export_settings
    del bpy.types.Scene.hist_import_settings
    del bpy.types.Object.hist_source_refs
    del bpy.types.Collection.hist_export_select

if __name__ == "__main__":
    register()
