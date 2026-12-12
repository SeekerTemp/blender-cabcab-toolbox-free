# CabCab Toolbox: one Blender add-on that holds the team's scattered scripts and add-ons as modules.
# Each module can be switched on / off in Preferences > Add-ons > CabCab Toolbox, or in the 3D View sidebar tab
# "CabCab" (panel "Toolbox"). Switching registers / unregisters that module live; the choice is kept in the
# user preferences. Every module panel lives in the same sidebar tab "CabCab".
#
# Add a module: drop a file in modules/ that defines register() / unregister() (optional: SETTINGS = PropertyGroup
# class for settings kept in the preferences, and draw_prefs(layout, settings)), then add one line to MODULES below.
bl_info = {
    "name": "CabCab Toolbox",
    "author": "CabCab team",
    "version": (1, 1, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > CabCab",
    "description": "All CabCab Blender tools in one add-on, each one switchable",
    "category": "3D View",
}

import importlib
import traceback
import bpy

# id, label, description, on by default
MODULES = [
    ("align_distribute", "Align & Distribute", "Sort and distribute objects along an axis, with parent / child support", True),
    ("face_align", "Fix Face Rotation", "Find the dominant face direction and align the object to the world axes", True),
    ("sync_names", "Sync Rename", "Keep object data names the same as object names (auto on rename + manual sync)", True),
    ("batch_export_unity", "Batch Export (Unity)", "Export objects / collections one file each, Unity axes and scale", True),
    ("capture_icon", "Capture to Icon", "Render each selected object (or empty with meshes) from the viewport to a square PNG", True),
    ("log_scale", "Log Object Scale", "Write a CSV of size, child count and vertex count for the selected models", True),
    ("break_mesh", "Break Mesh", "Split meshes into loose parts or by material, origins set to each part (placeholder; the board-break states script goes here)", True),
    ("costume_studio", "Costume Studio", "One base body + one armature, item sets as collections, save config and build the game", False),
]
_loaded = {}      # id -> module object
_active = set()   # ids registered now


def _mod(mid):
    """The module, or None when its file is not in this branch / fails to import (the toolbox still loads)."""
    if mid not in _loaded:
        try:
            _loaded[mid] = importlib.import_module(f"{__package__}.modules.{mid}")
        except ModuleNotFoundError:
            _loaded[mid] = None                       # not shipped in this branch
        except Exception:
            traceback.print_exc(); print(f"[CabCab] module {mid} failed to load"); _loaded[mid] = None
    return _loaded[mid]


def _available():
    return [m for m in MODULES if _mod(m[0])]


def _prefs(context=None):
    addon = (context or bpy.context).preferences.addons.get(__package__)
    return addon.preferences if addon else None


def settings(mid):
    """Settings group of a module (from the preferences), for module code."""
    p = _prefs()
    return getattr(p, f"set_{mid}", None) if p else None


def _enable(mid):
    if mid in _active: return
    try:
        _mod(mid).register(); _active.add(mid)
    except Exception:
        traceback.print_exc(); print(f"[CabCab] module {mid} failed to register")


def _disable(mid):
    if mid not in _active: return
    try:
        _mod(mid).unregister()
    except Exception:
        traceback.print_exc()
    _active.discard(mid)


def _toggle(mid):
    def update(self, context):
        (_enable if getattr(self, f"use_{mid}") else _disable)(mid)
    return update


def _build_prefs():
    ann = {}
    for mid, label, desc, on in _available():
        ann[f"use_{mid}"] = bpy.props.BoolProperty(name=label, description=desc, default=on, update=_toggle(mid))
        ann[f"show_{mid}"] = bpy.props.BoolProperty(name="Settings", default=False)
        S = getattr(_mod(mid), "SETTINGS", None)
        if S: ann[f"set_{mid}"] = bpy.props.PointerProperty(type=S)

    def draw(self, context):
        draw_toggles(self.layout, self, prefs_page=True)

    return type("CABCAB_AP_prefs", (bpy.types.AddonPreferences,), {"bl_idname": __package__, "__annotations__": ann, "draw": draw})


def draw_toggles(layout, p, prefs_page=False):
    col = layout.column(align=True)
    for mid, label, desc, on in _available():
        m = _mod(mid); S = getattr(m, "SETTINGS", None)
        row = col.row(align=True)
        row.prop(p, f"use_{mid}", text=label)
        if prefs_page and S and hasattr(m, "draw_prefs"):
            row.prop(p, f"show_{mid}", text="", icon="PREFERENCES", emboss=getattr(p, f"show_{mid}"))
            if getattr(p, f"show_{mid}"):
                box = col.box(); m.draw_prefs(box, getattr(p, f"set_{mid}"))
        if getattr(p, f"use_{mid}") and mid not in _active:
            col.label(text=f"   {label}: lỗi khi bật, xem System Console", icon="ERROR")


class CABCAB_PT_toolbox(bpy.types.Panel):
    bl_label = "Toolbox"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "CabCab"
    bl_order = 0

    def draw(self, context):
        p = _prefs(context)
        if p: draw_toggles(self.layout, p)


_prefs_cls = None


def register():
    global _prefs_cls
    for mid, *_ in _available():
        S = getattr(_mod(mid), "SETTINGS", None)
        if S:
            for c in getattr(_mod(mid), "SETTINGS_CLASSES", (S,)): bpy.utils.register_class(c)
    _prefs_cls = _build_prefs()
    bpy.utils.register_class(_prefs_cls)
    bpy.utils.register_class(CABCAB_PT_toolbox)
    p = _prefs()
    for mid, *_ in _available():
        if getattr(p, f"use_{mid}", False): _enable(mid)


def unregister():
    for mid in reversed([m[0] for m in _available()]): _disable(mid)
    bpy.utils.unregister_class(CABCAB_PT_toolbox)
    if _prefs_cls: bpy.utils.unregister_class(_prefs_cls)
    for mid, *_ in reversed(_available()):
        S = getattr(_mod(mid), "SETTINGS", None)
        if S:
            for c in reversed(getattr(_mod(mid), "SETTINGS_CLASSES", (S,))): bpy.utils.unregister_class(c)
