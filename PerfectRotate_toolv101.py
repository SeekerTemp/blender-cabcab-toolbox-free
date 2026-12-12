# SPDX-License-Identifier: GPL-2.0-or-later
# © 2025 ChatGPT | Face Normal Align Tool
#
# Analyze dominant face direction and align object to world axes.

bl_info = {
    "name": "Face Align to World",
    "author": "ChatGPT",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > Tool > Face Align",
    "description": "Analyzes dominant face normal direction and aligns the object to world axis",
    "category": "Object",
}

import bpy
import math
import mathutils
from mathutils import Vector, Matrix
import statistics

# =========================================================
# === Utilities
# =========================================================

def get_dominant_face_direction(obj):
    """Get the average normal direction of the majority of faces (world space)."""
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(deps)
    mesh = eval_obj.data

    if not mesh or not mesh.polygons:
        raise ValueError("Mesh has no faces")

    normals = []
    for f in mesh.polygons:
        n = obj.matrix_world.to_3x3() @ f.normal
        n.normalize()
        normals.append(n)

    # Group normals by approximate facing direction (rounded)
    def rounded_vec(v):
        return (round(v.x, 1), round(v.y, 1), round(v.z, 1))

    clusters = {}
    for n in normals:
        key = rounded_vec(n)
        clusters[key] = clusters.get(key, []) + [n]

    # Find the cluster with the most faces
    dominant_key = max(clusters, key=lambda k: len(clusters[k]))
    dominant_normals = clusters[dominant_key]

    # Average that cluster
    avg = Vector((0.0, 0.0, 0.0))
    for n in dominant_normals:
        avg += n
    avg.normalize()
    return avg, len(dominant_normals), len(normals)


def compute_alignment_matrix(obj, target_axis=Vector((0, -1, 0))):
    """Compute rotation matrix that aligns dominant face normal to target axis."""
    normal, count, total = get_dominant_face_direction(obj)
    axis = normal.cross(target_axis)
    if axis.length < 1e-6:
        return Matrix.Identity(4), normal, count, total  # already aligned
    axis.normalize()
    angle = normal.angle(target_axis)
    rot_mat = Matrix.Rotation(angle, 4, axis)
    return rot_mat, normal, count, total


def align_object_by_faces(obj, target_axis=Vector((0, -1, 0))):
    """Align the object so that dominant face direction faces target_axis."""
    rot, normal, count, total = compute_alignment_matrix(obj, target_axis)
    loc = obj.location.copy()
    obj.matrix_world = rot @ obj.matrix_world
    obj.location = loc
    return normal, count, total


# =========================================================
# === Operators
# =========================================================

class OBJECT_OT_face_analyze(bpy.types.Operator):
    """Analyze dominant face direction"""
    bl_idname = "object.face_analyze"
    bl_label = "Analyze Face Direction"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            self.report({'ERROR'}, "Active object must be a mesh")
            return {'CANCELLED'}

        normal, count, total = get_dominant_face_direction(obj)
        print(f"Dominant face direction (world): {normal}")
        self.report({'INFO'}, f"Dominant direction {normal}, {count}/{total} faces")
        return {'FINISHED'}


class OBJECT_OT_face_align(bpy.types.Operator):
    """Align object so dominant faces point toward target axis"""
    bl_idname = "object.face_align"
    bl_label = "Align by Dominant Face"
    bl_options = {'REGISTER', 'UNDO'}

    target_axis: bpy.props.EnumProperty(
        name="Target Axis",
        items=[
            ('-Y', "World -Y", "Align faces toward world -Y"),
            ('Y', "World +Y", "Align faces toward world +Y"),
            ('X', "World +X", "Align faces toward world +X"),
            ('-X', "World -X", "Align faces toward world -X"),
            ('Z', "World +Z", "Align faces toward world +Z"),
            ('-Z', "World -Z", "Align faces toward world -Z"),
        ],
        default='-Y'
    )

    def execute(self, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            self.report({'ERROR'}, "Active object must be a mesh")
            return {'CANCELLED'}

        axis_map = {
            'X': Vector((1, 0, 0)),
            '-X': Vector((-1, 0, 0)),
            'Y': Vector((0, 1, 0)),
            '-Y': Vector((0, -1, 0)),
            'Z': Vector((0, 0, 1)),
            '-Z': Vector((0, 0, -1)),
        }
        target = axis_map[self.target_axis]

        normal, count, total = align_object_by_faces(obj, target)
        self.report({'INFO'}, f"Aligned {obj.name} to {self.target_axis}, {count}/{total} faces matched")
        return {'FINISHED'}


# =========================================================
# === UI Panel
# =========================================================

class VIEW3D_PT_face_align_panel(bpy.types.Panel):
    bl_label = "Face Align to World"
    bl_idname = "VIEW3D_PT_face_align_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tool"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.operator("object.face_analyze", icon='INFO', text="Analyze Dominant Face")
        col.separator()
        col.label(text="Align Faces To:")
        for axis in ['-Y', 'Y', 'X', '-X', 'Z', '-Z']:
            op = col.operator("object.face_align", text=f"World {axis}")
            op.target_axis = axis


# =========================================================
# === Register
# =========================================================

classes = (
    OBJECT_OT_face_analyze,
    OBJECT_OT_face_align,
    VIEW3D_PT_face_align_panel,
)

def register():
    for c in classes:
        bpy.utils.register_class(c)

def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)

if __name__ == "__main__":
    register()
