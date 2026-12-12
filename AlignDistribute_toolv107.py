bl_info = {
    "name": "Align & Distribute Tool (v109)",
    "author": "You + ChatGPT",
    "version": (1, 0, 7),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar > Align",
    "description": "Sort, reorder, and distribute selected objects (wrap/simple). Arrow moves include distribution logic; safe A/D natural sorting.",
    "category": "Object",
}

import bpy
import re
from mathutils import Vector

# ---------------------------
# Helpers
# ---------------------------

def natural_key(s: str):
    """Natural sort key: split numeric parts and convert to int when possible."""
    parts = re.split(r'(\d+)', s)
    key = []
    for p in parts:
        if p.isdigit():
            key.append(int(p))
        else:
            key.append(p.lower())
    return key

def get_root(obj):
    """Return top-most parent of obj."""
    while obj.parent:
        obj = obj.parent
    return obj

def get_bbox_world(obj):
    """Return list of 8 world-space bbox corner vectors for object (evaluated)."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    mat = eval_obj.matrix_world
    return [mat @ Vector(c) for c in eval_obj.bound_box]

def get_bbox_extents(obj):
    """Return (min_corner, max_corner) for object + entire hierarchy (root + children)."""
    root = get_root(obj)
    objs = [root] + list(root.children_recursive)
    pts = []
    for o in objs:
        try:
            pts.extend(get_bbox_world(o))
        except Exception:
            # fallback to object origin if bounding box unavailable
            pts.append(o.matrix_world.translation)
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    minc = Vector((min(xs), min(ys), min(zs)))
    maxc = Vector((max(xs), max(ys), max(zs)))
    return minc, maxc


# ---------------------------
# Data
# ---------------------------

class AlignItem(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty(name="Object Name")


class AlignProps(bpy.types.PropertyGroup):
    gap_x: bpy.props.FloatProperty(name="Gap X", default=1.0, min=0.0)
    gap_y: bpy.props.FloatProperty(name="Gap Y", default=1.0, min=0.0)
    max_width: bpy.props.FloatProperty(name="Max Row Width", default=50.0, min=0.01)
    mode: bpy.props.EnumProperty(
        name="Mode",
        items=[('WRAP', "Wrap Mode", "Fill rows until width then wrap"),
               ('SIMPLE', "Simple Mode", "Single-line along X")],
        default='WRAP'
    )
    auto_apply: bpy.props.BoolProperty(
        name="Auto Apply on Reorder",
        default=True,
        description="Automatically re-apply layout after moving an item"
    )

    object_list: bpy.props.CollectionProperty(type=AlignItem)
    active_index: bpy.props.IntProperty(default=0)


# ---------------------------
# Operators
# ---------------------------

class ALIGN_OT_add_selected(bpy.types.Operator):
    bl_idname = "align_distribute.add_selected"
    bl_label = "Add Selected"
    bl_description = "Replace list with currently selected objects (selection order)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.align_props
        props.object_list.clear()
        for obj in context.selected_objects:
            it = props.object_list.add()
            it.name = obj.name
        props.active_index = 0 if len(props.object_list) else -1
        self.report({'INFO'}, f"Added {len(props.object_list)} objects")
        return {'FINISHED'}


class ALIGN_OT_move_list_item(bpy.types.Operator):
    """Move item up/down in the list. Also optionally re-apply distribution (merged logic)."""
    bl_idname = "align_distribute.move_list_item"
    bl_label = "Move List Item"
    bl_options = {'REGISTER', 'UNDO'}

    direction: bpy.props.EnumProperty(items=[('UP', "Up", ""), ('DOWN', "Down", "")])

    def execute(self, context):
        props = context.scene.align_props
        idx = props.active_index
        count = len(props.object_list)
        if idx < 0 or idx >= count:
            return {'CANCELLED'}

        if self.direction == 'UP' and idx > 0:
            props.object_list.move(idx, idx - 1)
            props.active_index -= 1
        elif self.direction == 'DOWN' and idx < count - 1:
            props.object_list.move(idx, idx + 1)
            props.active_index += 1
        else:
            return {'CANCELLED'}

        # If auto_apply is enabled, perform distribution after reordering
        if props.auto_apply:
            bpy.ops.align_distribute.distribute_objects('INVOKE_DEFAULT')

        return {'FINISHED'}


class ALIGN_OT_sort_list_by_name(bpy.types.Operator):
    bl_idname = "align_distribute.sort_list_by_name"
    bl_label = "Sort List By Name"
    bl_options = {'REGISTER', 'UNDO'}

    order: bpy.props.EnumProperty(
        items=[('ASC', "Ascending", ""), ('DESC', "Descending", "")]
    )

    def execute(self, context):
        props = context.scene.align_props
        if not props.object_list:
            self.report({'WARNING'}, "List is empty")
            return {'CANCELLED'}

        # store previous selected name to restore selection if possible
        prev_name = None
        if 0 <= props.active_index < len(props.object_list):
            prev_name = props.object_list[props.active_index].name

        # Extract names and sort using natural key
        names = [it.name for it in props.object_list]
        names_sorted = sorted(names, key=natural_key, reverse=(self.order == 'DESC'))

        # Rebuild collection safely
        props.object_list.clear()
        for n in names_sorted:
            it = props.object_list.add()
            it.name = n

        # restore selection to previous name if present, else to 0
        if prev_name and prev_name in names_sorted:
            props.active_index = names_sorted.index(prev_name)
        else:
            props.active_index = 0 if props.object_list else -1

        # auto apply distribution only if enabled
        if props.auto_apply:
            bpy.ops.align_distribute.distribute_objects('INVOKE_DEFAULT')

        return {'FINISHED'}


class ALIGN_OT_distribute_objects(bpy.types.Operator):
    bl_idname = "align_distribute.distribute_objects"
    bl_label = "Distribute Objects"
    bl_description = "Distribute objects in list into grid (wrap or simple)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        props = context.scene.align_props
        # gather actual objects (roots) in the order of the list
        roots = []
        for it in props.object_list:
            obj = bpy.data.objects.get(it.name)
            if obj:
                roots.append(get_root(obj))

        if not roots:
            self.report({'WARNING'}, "No valid objects in list")
            return {'CANCELLED'}

        # compute extents and sizes for each root to avoid overlap
        items = []
        for o in roots:
            minc, maxc = get_bbox_extents(o)
            size_x = maxc.x - minc.x
            size_y = maxc.y - minc.y
            items.append((o, minc, maxc, size_x, size_y))

        # anchor to smallest X and Y among items
        min_x = min(entry[1].x for entry in items)
        min_y = min(entry[1].y for entry in items)

        cursor_x = min_x
        cursor_y = min_y
        max_row_width = props.max_width
        gap_x = props.gap_x
        gap_y = props.gap_y
        current_row_height = 0.0

        if props.mode == 'SIMPLE':
            # place in a single line along X
            x = min_x
            for o, minc, maxc, sx, sy in items:
                # move so object's min corner aligns with x
                offset = Vector((x - minc.x, 0.0, 0.0))
                o.location += offset
                x += sx + gap_x
        else:
            # WRAP mode: pack by size, wrap when exceeding max_row_width
            first_col = cursor_x
            for o, minc, maxc, sx, sy in items:
                # If placing this item would exceed width and not the first in row, wrap
                if (cursor_x - first_col) + sx > max_row_width and (cursor_x != first_col):
                    cursor_x = first_col
                    cursor_y -= (current_row_height + gap_y)
                    current_row_height = 0.0

                # compute offset to move object's min corner to cursor
                offset = Vector((cursor_x - minc.x, cursor_y - minc.y, 0.0))
                o.location += offset

                # advance cursor
                cursor_x += sx + gap_x
                current_row_height = max(current_row_height, sy)

        self.report({'INFO'}, f"Distributed {len(items)} objects")
        return {'FINISHED'}


# ---------------------------
# UI
# ---------------------------

class ALIGN_UL_object_list(bpy.types.UIList):
    """UIList showing object names"""
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        if item and item.name:
            layout.label(text=item.name, icon='OBJECT_DATAMODE')
        else:
            layout.label(text="<missing>", icon='ERROR')


class ALIGN_PT_main(bpy.types.Panel):
    bl_label = "Align & Distribute"
    bl_idname = "ALIGN_PT_main"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Align"

    def draw(self, context):
        layout = self.layout
        props = context.scene.align_props

        row = layout.row()
        row.prop(props, "gap_x")
        row.prop(props, "gap_y")

        layout.prop(props, "max_width")
        layout.prop(props, "mode")
        layout.prop(props, "auto_apply")

        layout.separator()

        row = layout.row()
        row.template_list("ALIGN_UL_object_list", "", props, "object_list", props, "active_index", rows=7)

        col = row.column(align=True)
        col.operator("align_distribute.move_list_item", text="", icon='TRIA_UP').direction = 'UP'
        col.operator("align_distribute.move_list_item", text="", icon='TRIA_DOWN').direction = 'DOWN'
        col.separator()
        col.operator("align_distribute.sort_list_by_name", text="A", icon='SORTALPHA').order = 'ASC'
        col.operator("align_distribute.sort_list_by_name", text="D", icon='SORTALPHA').order = 'DESC'

        layout.separator()
        layout.operator("align_distribute.add_selected", text="Add Selected", icon='PLUS')
        layout.operator("align_distribute.distribute_objects", text="Distribute", icon='ALIGN_CENTER')


# ---------------------------
# Registration
# ---------------------------

classes = (
    AlignItem,
    AlignProps,
    ALIGN_OT_add_selected,
    ALIGN_OT_move_list_item,
    ALIGN_OT_sort_list_by_name,
    ALIGN_OT_distribute_objects,
    ALIGN_UL_object_list,
    ALIGN_PT_main,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.align_props = bpy.props.PointerProperty(type=AlignProps)

def unregister():
    del bpy.types.Scene.align_props
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

if __name__ == "__main__":
    register()
