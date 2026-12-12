# Source: SuperBatchExport_Unity_v2.py (Blender addons folder). Changes: panel in the CabCab tab; the unused
# AddonPreferences class dropped (a sub-module cannot own add-on preferences); scene property renamed
# batch_export -> cabcab_batch_export (the third-party Blender-Super-Batch-Export add-on uses the same name).
bl_info = {
    "name": "Super Batch Export (Unity Ready, Simple)",
    "author": "ChatGPT + MrTriPie",
    "version": (3, 0, 1),
    "blender": (4, 0, 0),
    "category": "Import-Export",
    "description": "Batch export multiple objects or collections, with Unity-friendly options (axes, scale, embedded textures)"
}

import bpy, os, math
from bpy.types import Operator, Panel, PropertyGroup, AddonPreferences
from bpy.props import (
    StringProperty, BoolProperty, EnumProperty,
    FloatProperty, FloatVectorProperty, PointerProperty
)

# ------------------------------------------------------------------------
#  Addon preferences (where to show UI)
# ------------------------------------------------------------------------
class BatchExportPreferences(AddonPreferences):
    bl_idname = __name__
    addon_location: EnumProperty(
        name="Addon Location",
        description="Where to display the batch exporter",
        items=[
            ('TOPBAR', "Top Bar", ""),
            ('3DHEADER', "3D View Header", ""),
            ('3DSIDE', "3D View Side Panel", "")
        ],
        default='3DSIDE'
    )
    def draw(self, context):
        self.layout.prop(self, "addon_location")

# ------------------------------------------------------------------------
#  Property Group for Scene
# ------------------------------------------------------------------------
class BatchExportSettings(PropertyGroup):
    directory: StringProperty(
        name="Export Folder", default="//", subtype='DIR_PATH')
    prefix: StringProperty(name="Prefix", default="")
    suffix: StringProperty(name="Suffix", default="")
    file_format: EnumProperty(
        name="Format",
        items=[
            ("FBX", "FBX (.fbx)", ""),
            ("GLB", "glTF Binary (.glb)", ""),
            ("OBJ", "Wavefront (.obj)", "")
        ],
        default="FBX"
    )
    mode: EnumProperty(
        name="Mode",
        items=[
            ("OBJECTS", "Each Object", ""),
            ("COLLECTIONS", "Each Collection", "")
        ],
        default="OBJECTS"
    )
    limit_selected: BoolProperty(name="Only Selected", default=True)

    # Transform options
    reset_location: BoolProperty(name="Reset Location", default=False)
    reset_rotation: BoolProperty(name="Reset Rotation", default=True)
    reset_scale: BoolProperty(name="Reset Scale", default=True)

    # Unity-friendly options
    embed_textures: BoolProperty(name="Embed Textures", default=True)
    fix_rotation: BoolProperty(name="Rotate -90° X for Unity", default=True)
    normalize_scale: BoolProperty(name="Normalize to Meters", default=True)
    scale_factor: FloatProperty(name="Scale Factor", default=1.0)
    axis_forward: StringProperty(default='-Z')
    axis_up: StringProperty(default='Y')

# ------------------------------------------------------------------------
#  Operator
# ------------------------------------------------------------------------
class EXPORT_OT_unity_batch(Operator):
    bl_idname = "export_scene.unity_batch"
    bl_label = "Batch Export for Unity"

    def execute(self, context):
        s = context.scene.cabcab_batch_export
        base_dir = bpy.path.abspath(s.directory)
        if not os.path.exists(base_dir):
            self.report({'ERROR'}, "Export folder not found!")
            return {'CANCELLED'}

        objects = (
            context.selected_objects if s.limit_selected
            else [o for o in context.scene.objects if o.type == 'MESH']
        )

        for obj in objects:
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)

            # temporary transform
            old_loc, old_rot, old_scale = obj.location.copy(), obj.rotation_euler.copy(), obj.scale.copy()

            if s.reset_location: obj.location = (0, 0, 0)
            if s.reset_rotation: obj.rotation_euler = (0, 0, 0)
            if s.reset_scale: obj.scale = (1, 1, 1)
            if s.normalize_scale and s.scale_factor != 1.0:
                obj.scale = (s.scale_factor, s.scale_factor, s.scale_factor)
            if s.fix_rotation:
                obj.rotation_euler[0] += math.radians(-90)

            # file path
            name = f"{s.prefix}{obj.name}{s.suffix}"
            fp = os.path.join(base_dir, name)

            try:
                if s.file_format == "FBX":
                    bpy.ops.export_scene.fbx(
                        filepath=fp + ".fbx",
                        use_selection=True,
                        apply_unit_scale=True,
                        apply_scale_options='FBX_SCALE_ALL',
                        axis_forward=s.axis_forward,
                        axis_up=s.axis_up,
                        embed_textures=s.embed_textures,
                        path_mode='COPY' if s.embed_textures else 'AUTO'
                    )
                elif s.file_format == "GLB":
                    bpy.ops.export_scene.gltf(
                        filepath=fp + ".glb",
                        use_selection=True,
                        export_format='GLB',
                        export_yup=True,
                        export_apply=True,
                        export_embed_images=s.embed_textures
                    )
                elif s.file_format == "OBJ":
                    bpy.ops.wm.obj_export(
                        filepath=fp + ".obj",
                        export_selected_objects=True
                    )
                self.report({'INFO'}, f"Exported {name}")
            except Exception as e:
                self.report({'WARNING'}, f"Failed {obj.name}: {e}")

            # restore
            obj.location, obj.rotation_euler, obj.scale = old_loc, old_rot, old_scale

        return {'FINISHED'}

# ------------------------------------------------------------------------
#  UI Panel
# ------------------------------------------------------------------------
class VIEW3D_PT_unity_batch(Panel):
    bl_label = "Batch Export (Unity)"
    bl_category = "CabCab"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"

    def draw(self, context):
        s = context.scene.cabcab_batch_export
        layout = self.layout
        layout.prop(s, "directory")
        layout.prop(s, "file_format")
        layout.prop(s, "prefix")
        layout.prop(s, "suffix")
        layout.prop(s, "limit_selected")

        box = layout.box()
        box.label(text="Transform:")
        box.prop(s, "reset_location")
        box.prop(s, "reset_rotation")
        box.prop(s, "reset_scale")

        box2 = layout.box()
        box2.label(text="Unity Options:")
        box2.prop(s, "fix_rotation")
        box2.prop(s, "normalize_scale")
        if s.normalize_scale:
            box2.prop(s, "scale_factor")
        box2.prop(s, "embed_textures")

        layout.operator("export_scene.unity_batch", icon="EXPORT")

# ------------------------------------------------------------------------
#  Register
# ------------------------------------------------------------------------
classes = (BatchExportSettings, EXPORT_OT_unity_batch, VIEW3D_PT_unity_batch)

def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.cabcab_batch_export = PointerProperty(type=BatchExportSettings)

def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    del bpy.types.Scene.cabcab_batch_export

if __name__ == "__main__":
    register()
