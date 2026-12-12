# Capture to Icon. Source: Blender_Render_byViewPort.py, same steps, now an
# operator with settings in the sidebar: each selected mesh (or empty with mesh children) is centred, scaled to fit,
# framed in the 3D viewport and saved as <name>.png (viewport render, transparent film). The scene is restored after.
import os
import bpy
import mathutils


class CABCAB_PG_capture(bpy.types.PropertyGroup):
    output: bpy.props.StringProperty(name="Folder", default="//renders/", subtype='DIR_PATH')
    size: bpy.props.IntProperty(name="Size", default=512, min=16, max=4096)
    padding: bpy.props.FloatProperty(name="Padding", default=0.85, min=0.1, max=1.0)
    rendered: bpy.props.BoolProperty(name="Rendered shading", default=True, description="Switch the viewport to Rendered with scene lights and world")


def _bounds(meshes):
    coords = [m.matrix_world @ mathutils.Vector(c) for m in meshes for c in m.bound_box]
    if not coords: return None, None
    lo = mathutils.Vector((min(c.x for c in coords), min(c.y for c in coords), min(c.z for c in coords)))
    hi = mathutils.Vector((max(c.x for c in coords), max(c.y for c in coords), max(c.z for c in coords)))
    return (lo + hi) / 2, hi - lo


class CABCAB_OT_capture_icon(bpy.types.Operator):
    bl_idname = "cabcab.capture_icon"
    bl_label = "Capture selected to icons"
    bl_description = "Render each selected object from the current viewport angle to a square transparent PNG"
    bl_options = {'REGISTER'}

    def execute(self, context):
        s = context.scene.cabcab_capture; scene = context.scene
        out = bpy.path.abspath(s.output); os.makedirs(out, exist_ok=True)
        area = next((a for a in context.screen.areas if a.type == 'VIEW_3D'), None)
        if not area: self.report({'ERROR'}, "No 3D viewport"); return {'CANCELLED'}
        space = next(sp for sp in area.spaces if sp.type == 'VIEW_3D'); region = next(r for r in area.regions if r.type == 'WINDOW')
        keep_render = (scene.render.resolution_x, scene.render.resolution_y, scene.render.film_transparent, scene.render.filepath)
        keep_view = (space.region_3d.view_perspective, space.shading.type, space.shading.use_scene_lights, space.shading.use_scene_world,
                     space.region_3d.view_location.copy(), space.region_3d.view_distance)
        scene.render.resolution_x = scene.render.resolution_y = s.size; scene.render.film_transparent = True
        space.region_3d.view_perspective = 'PERSP'
        if s.rendered:
            space.shading.type = 'RENDERED'; space.shading.use_scene_lights = True; space.shading.use_scene_world = True
        sel = list(context.selected_objects)
        targets, used = [], set()
        for o in sel:
            if o.type == 'EMPTY':
                ch = [c for c in o.children_recursive if c.type == 'MESH']
                if ch: targets.append((o.name, o, ch)); used.update(c.name for c in ch)
        for o in sel:
            if o.type == 'MESH' and o.name not in used: targets.append((o.name, o, [o]))
        if not targets: self.report({'ERROR'}, "Select meshes or empties with mesh children"); return {'CANCELLED'}
        original = {o.name: (o.hide_get(), o.parent, o.matrix_world.copy()) for o in bpy.data.objects}
        pivot = bpy.data.objects.new("RenderPivot", None); scene.collection.objects.link(pivot)
        done = 0
        try:
            for name, root, meshes in targets:
                for o in bpy.data.objects:
                    if o.type == 'MESH': o.hide_set(o not in meshes)
                pivot.location = (0, 0, 0); pivot.scale = (1, 1, 1); pivot.rotation_euler = (0, 0, 0)
                root.parent = pivot
                c, size = _bounds(meshes)
                if c is None or max(size) == 0: continue
                root.location -= c; root.scale = root.scale * (s.padding / max(size))
                bpy.ops.object.select_all(action='DESELECT')
                for m in meshes: m.select_set(True)
                context.view_layer.objects.active = meshes[0]
                scene.render.filepath = os.path.join(out, f"{name}.png")
                with context.temp_override(area=area, region=region, space_data=space):
                    bpy.ops.view3d.view_selected(use_all_regions=False)
                    bpy.ops.render.opengl(write_still=True)
                root.parent = original[root.name][1]; root.matrix_world = original[root.name][2]; done += 1
        finally:
            for o in bpy.data.objects:
                if o.name in original:
                    h, par, mw = original[o.name]; o.hide_set(h); o.parent = par; o.matrix_world = mw
            bpy.data.objects.remove(pivot, do_unlink=True)
            for o in sel: o.select_set(True)
            scene.render.resolution_x, scene.render.resolution_y, scene.render.film_transparent, scene.render.filepath = keep_render
            (space.region_3d.view_perspective, space.shading.type, space.shading.use_scene_lights, space.shading.use_scene_world,
             space.region_3d.view_location, space.region_3d.view_distance) = keep_view
        self.report({'INFO'}, f"{done} icon(s) in {out}")
        return {'FINISHED'}


class CABCAB_PT_capture_icon(bpy.types.Panel):
    bl_label = "Capture to Icon"; bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = "CabCab"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        s = context.scene.cabcab_capture; L = self.layout
        L.prop(s, "output"); L.prop(s, "size"); L.prop(s, "padding"); L.prop(s, "rendered")
        L.operator("cabcab.capture_icon", icon='RENDER_STILL')


classes = (CABCAB_PG_capture, CABCAB_OT_capture_icon, CABCAB_PT_capture_icon)


def register():
    for c in classes: bpy.utils.register_class(c)
    bpy.types.Scene.cabcab_capture = bpy.props.PointerProperty(type=CABCAB_PG_capture)


def unregister():
    del bpy.types.Scene.cabcab_capture
    for c in reversed(classes): bpy.utils.unregister_class(c)
