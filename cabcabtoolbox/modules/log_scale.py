# Log Object Scale. Source: LogObjectsScale.py, same rows, now an operator:
# one CSV row per top-level selected object (children of a selected parent are not repeated):
# modelname, width_x, length_y, height_z (world bounding box of all its meshes), child_count, vertex_count.
import csv
import os
import bpy
from mathutils import Vector


class CABCAB_PG_log_scale(bpy.types.PropertyGroup):
    output: bpy.props.StringProperty(name="CSV", default="//model_dimension_manifest.csv", subtype='FILE_PATH')


def _meshes(obj):
    out = [obj] if obj.type == 'MESH' else []
    return out + [c for c in obj.children_recursive if c.type == 'MESH']


def _bbox(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return tuple(max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3))


class CABCAB_OT_log_scale(bpy.types.Operator):
    bl_idname = "cabcab.log_scale"
    bl_label = "Write size CSV"
    bl_description = "Write width / length / height, child count and vertex count of the selected models to a CSV"

    def execute(self, context):
        path = bpy.path.abspath(context.scene.cabcab_log_scale.output)
        sel = set(context.selected_objects); rows = []
        for o in context.selected_objects:
            p = o.parent
            while p and p not in sel: p = p.parent
            if p: continue
            ms = _meshes(o)
            if not ms: continue
            w, l, h = _bbox(ms)
            rows.append([o.name, round(w, 3), round(l, 3), round(h, 3), len(ms), sum(len(m.data.vertices) for m in ms)])
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', newline='', encoding='utf-8') as f:
            wr = csv.writer(f); wr.writerow(["modelname", "width_x", "length_y", "height_z", "child_count", "vertex_count"]); wr.writerows(rows)
        self.report({'INFO'}, f"{len(rows)} row(s) -> {path}")
        return {'FINISHED'}


class CABCAB_PT_log_scale(bpy.types.Panel):
    bl_label = "Log Object Scale"; bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = "CabCab"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        self.layout.prop(context.scene.cabcab_log_scale, "output")
        self.layout.operator("cabcab.log_scale", icon='SPREADSHEET')


classes = (CABCAB_PG_log_scale, CABCAB_OT_log_scale, CABCAB_PT_log_scale)


def register():
    for c in classes: bpy.utils.register_class(c)
    bpy.types.Scene.cabcab_log_scale = bpy.props.PointerProperty(type=CABCAB_PG_log_scale)


def unregister():
    del bpy.types.Scene.cabcab_log_scale
    for c in reversed(classes): bpy.utils.unregister_class(c)
