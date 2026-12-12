bl_info = {
    "name": "Align & Distribute Tool",
    "author": "Custom Script",
    "version": (1, 2),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > Align",
    "description": "Sort and distribute objects with parent/child support",
    "category": "Object",
}

import bpy
from mathutils import Vector

# --------------------------------------------------------
# Helpers
# --------------------------------------------------------

def get_root(obj):
    """Get the top-most parent of an object."""
    while obj.parent:
        obj = obj.parent
    return obj

def get_bbox_world(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    mat = eval_obj.matrix_world
    return [mat @ Vector(corner) for corner in eval_obj.bound_box]

def get_bbox_extents(obj):
    """Return min/max coordinates for object hierarchy (parent + children)."""
    root = get_root(obj)
    all_objects = [root] + list(root.children_recursive)
    points = []
    for o in all_objects:
        points.extend(get_bbox_world(o))
    min_corner = Vector((min(p.x for p in points),
                         min(p.y for p in points),
                         min(p.z for p in points)))
    max_corner = Vector((max(p.x for p in points),
                         max(p.y for p in points),
                         max(p.z for p in points)))
    return min_corner, max_corner

# --------------------------------------------------------
# Operators
# --------------------------------------------------------

class OBJECT_OT_sort_objects(bpy.types.Operator):
    """Distribute objects based on list order"""
    bl_idname = "object.sort_objects"
    bl_label = "Sort Objects"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        settings = context.scene.align_distribute_settings
        gap_x = settings.gap_x
        gap_y = settings.gap_y
        max_width = settings.max_width
        mode = settings.mode

        roots = [get_root(bpy.data.objects[item.name]) 
                 for item in settings.object_list if item.name in bpy.data.objects]

        if not roots:
            return {'CANCELLED'}

        min_x = min(get_bbox_extents(o)[0].x for o in roots)
        min_y = min(get_bbox_extents(o)[0].y for o in roots)
        cursor = Vector((min_x, min_y, 0))
        row_width = 0
        row_height = 0

        for obj in roots:
            min_corner, max_corner = get_bbox_extents(obj)
            size_x = max_corner.x - min_corner.x
            size_y = max_corner.y - min_corner.y

            if mode == "WRAP" and row_width + size_x > max_width:
                cursor.x = min_x
                cursor.y += row_height + gap_y
                row_width = 0
                row_height = 0

            offset = cursor - min_corner
            obj.location += offset

            cursor.x += size_x + gap_x
            row_width += size_x + gap_x
            row_height = max(row_height, size_y)

        return {'FINISHED'}


class OBJECT_OT_add_selected_to_list(bpy.types.Operator):
    """Add selected objects to the sort list"""
    bl_idname = "object.add_selected_to_list"
    bl_label = "Add Selected"

    def execute(self, context):
        settings = context.scene.align_distribute_settings
        settings.object_list.clear()
        for obj in context.selected_objects:
            item = settings.object_list.add()
            item.name = obj.name
        return {'FINISHED'}


class OBJECT_OT_move_list_item(bpy.types.Operator):
    """Move object in list"""
    bl_idname = "object.move_list_item"
    bl_label = "Move Item"

    direction: bpy.props.EnumProperty(
        items=[('UP', "Up", ""), ('DOWN', "Down", "")]
    )

    def execute(self, context):
        settings = context.scene.align_distribute_settings
        idx = settings.object_list_index
        if self.direction == 'UP' and idx > 0:
            settings.object_list.move(idx, idx - 1)
            settings.object_list_index -= 1
        elif self.direction == 'DOWN' and idx < len(settings.object_list) - 1:
            settings.object_list.move(idx, idx + 1)
            settings.object_list_index += 1
        return {'FINISHED'}

# --------------------------------------------------------
# UI
# --------------------------------------------------------

class AlignDistributeSettings(bpy.types.PropertyGroup):
    gap_x: bpy.props.FloatProperty(name="Gap X", default=1.0)
    gap_y: bpy.props.FloatProperty(name="Gap Y", default=1.0)
    max_width: bpy.props.FloatProperty(name="Max Row Width", default=20.0)
    mode: bpy.props.EnumProperty(
        name="Mode",
        items=[
            ("WRAP", "Wrap Mode", "Fit objects within max width"),
            ("SIMPLE", "Simple Mode", "Sort along one axis only")
        ],
        default="WRAP"
    )
    object_list: bpy.props.CollectionProperty(type=bpy.types.PropertyGroup)
    object_list_index: bpy.props.IntProperty(default=0)


class OBJECT_UL_object_list(bpy.types.UIList):
    """UI list for objects"""
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if item:
            layout.label(text=item.name, icon='MESH_CUBE')


class VIEW3D_PT_align_distribute(bpy.types.Panel):
    """Main panel"""
    bl_label = "Align & Distribute"
    bl_idname = "VIEW3D_PT_align_distribute"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Align"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.align_distribute_settings

        layout.prop(settings, "gap_x")
        layout.prop(settings, "gap_y")
        layout.prop(settings, "max_width")
        layout.prop(settings, "mode")

        row = layout.row()
        row.template_list("OBJECT_UL_object_list", "", settings, "object_list", settings, "object_list_index")

        col = row.column(align=True)
        col.operator("object.move_list_item", text="", icon="TRIA_UP").direction = 'UP'
        col.operator("object.move_list_item", text="", icon="TRIA_DOWN").direction = 'DOWN'

        layout.operator("object.add_selected_to_list", icon="PLUS")
        layout.operator("object.sort_objects", icon="SORTSIZE")


# --------------------------------------------------------
# Register
# --------------------------------------------------------

classes = (
    OBJECT_OT_sort_objects,
    OBJECT_OT_add_selected_to_list,
    OBJECT_OT_move_list_item,
    AlignDistributeSettings,
    OBJECT_UL_object_list,
    VIEW3D_PT_align_distribute,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.align_distribute_settings = bpy.props.PointerProperty(type=AlignDistributeSettings)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.align_distribute_settings

if __name__ == "__main__":
    register()
