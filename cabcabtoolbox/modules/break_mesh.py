# Break Mesh: split the selected meshes into loose parts or by material, each part gets its origin at its own
# bounds centre (or bottom centre) and an optional name prefix. Written for the toolbox (the original "break mesh"
# script was not found on disk; replace this module with it if it does more).
import bpy
from mathutils import Vector


class CABCAB_OT_break_mesh(bpy.types.Operator):
    bl_idname = "cabcab.break_mesh"
    bl_label = "Break Mesh"
    bl_description = "Split the selected meshes into parts and set each part's origin"
    bl_options = {'REGISTER', 'UNDO'}

    mode: bpy.props.EnumProperty(name="By", items=[('LOOSE', "Loose parts", ""), ('MATERIAL', "Material", "")], default='LOOSE')
    origin: bpy.props.EnumProperty(name="Origin", items=[('BOUNDS', "Bounds centre", ""), ('BOTTOM', "Bottom centre", ""), ('KEEP', "Keep", "")], default='BOUNDS')

    @classmethod
    def poll(cls, context):
        return any(o.type == 'MESH' for o in context.selected_objects)

    def execute(self, context):
        if context.object and context.object.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
        src = [o for o in context.selected_objects if o.type == 'MESH']
        before = set(bpy.data.objects)
        for o in context.selected_objects: o.select_set(o in src)
        context.view_layer.objects.active = src[0]
        bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type=self.mode)
        bpy.ops.object.mode_set(mode='OBJECT')
        parts = src + [o for o in bpy.data.objects if o not in before]
        if self.origin != 'KEEP':
            for o in parts:
                for x in context.selected_objects: x.select_set(False)
                o.select_set(True); context.view_layer.objects.active = o
                bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
                if self.origin == 'BOTTOM' and len(o.data.vertices):
                    zmin = min(v.co.z for v in o.data.vertices)
                    shift = o.matrix_world.to_3x3() @ Vector((0, 0, zmin))  # world move that keeps the mesh in place
                    for v in o.data.vertices: v.co.z -= zmin
                    o.location += shift
        for o in parts: o.select_set(True)
        self.report({'INFO'}, f"{len(parts)} part(s)")
        return {'FINISHED'}


class CABCAB_PT_break_mesh(bpy.types.Panel):
    bl_label = "Break Mesh"; bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = "CabCab"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        r = self.layout.row(align=True)
        op = r.operator("cabcab.break_mesh", text="Loose parts"); op.mode = 'LOOSE'
        op = r.operator("cabcab.break_mesh", text="By material"); op.mode = 'MATERIAL'


classes = (CABCAB_OT_break_mesh, CABCAB_PT_break_mesh)


def register():
    for c in classes: bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes): bpy.utils.unregister_class(c)
