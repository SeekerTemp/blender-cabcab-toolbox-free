import bpy
import os
import mathutils

# =========================
# SETTINGS
# =========================
OUTPUT_PATH = bpy.path.abspath("//renders/")
RENDER_SIZE = 512
PADDING = 0.85

scene = bpy.context.scene
scene.render.resolution_x = RENDER_SIZE
scene.render.resolution_y = RENDER_SIZE
scene.render.film_transparent = True

os.makedirs(OUTPUT_PATH, exist_ok=True)

# =========================
# GET VIEWPORT CONTEXT
# =========================
area = None
space = None
region = None

for a in bpy.context.screen.areas:
    if a.type == 'VIEW_3D':
        area = a
        for s in a.spaces:
            if s.type == 'VIEW_3D':
                space = s
        for r in a.regions:
            if r.type == 'WINDOW':
                region = r
        break

if not area or not space or not region:
    raise Exception("No VIEW_3D found")

space.region_3d.view_perspective = 'PERSP'
space.shading.type = 'RENDERED'
space.shading.use_scene_lights = True
space.shading.use_scene_world = True

# =========================
# CREATE PIVOT
# =========================
pivot = bpy.data.objects.new("RenderPivot", None)
scene.collection.objects.link(pivot)

# Save original state
original = {}
for obj in bpy.data.objects:
    original[obj.name] = {
        "hide_viewport": obj.hide_get(),
        "parent": obj.parent,
        "matrix": obj.matrix_world.copy(),
        "scale": obj.scale.copy()
    }

# =========================
# HELPERS
# =========================
def get_bounds_from_meshes(meshes):
    if not meshes:
        return None, None

    coords = []
    for mesh_obj in meshes:
        coords.extend([mesh_obj.matrix_world @ mathutils.Vector(corner) for corner in mesh_obj.bound_box])

    min_corner = mathutils.Vector((
        min(c.x for c in coords),
        min(c.y for c in coords),
        min(c.z for c in coords)
    ))

    max_corner = mathutils.Vector((
        max(c.x for c in coords),
        max(c.y for c in coords),
        max(c.z for c in coords)
    ))

    size = max_corner - min_corner
    center = (max_corner + min_corner) / 2
    return center, size

def normalize_target(root_obj, bound_meshes):
    root_obj.parent = pivot

    center, size = get_bounds_from_meshes(bound_meshes)
    if center is None:
        return False

    root_obj.location -= center

    max_dim = max(size.x, size.y, size.z)
    if max_dim == 0:
        return False

    scale_factor = (1.0 / max_dim) * PADDING
    root_obj.scale = root_obj.scale * scale_factor
    return True

# =========================
# RENDER LOOP
# =========================
selected_objects = bpy.context.selected_objects
render_targets = []
used_mesh_names = set()

for obj in selected_objects:
    if obj.type == 'EMPTY':
        child_meshes = [c for c in obj.children_recursive if c.type == 'MESH']
        if child_meshes:
            render_targets.append({
                "name": obj.name,
                "root": obj,
                "visible_meshes": child_meshes,
                "frame_objects": child_meshes,
            })
            used_mesh_names.update(m.name for m in child_meshes)

for obj in selected_objects:
    if obj.type == 'MESH' and obj.name not in used_mesh_names:
        render_targets.append({
            "name": obj.name,
            "root": obj,
            "visible_meshes": [obj],
            "frame_objects": [obj],
        })

if not render_targets:
    raise Exception("No render targets. Select mesh objects or empty objects with mesh children")

for target in render_targets:
    root_obj = target["root"]
    visible_meshes = target["visible_meshes"]
    frame_objects = target["frame_objects"]

    print(f"Rendering: {target['name']}")

    # Hide only other mesh objects so lights and world remain active.
    for o in bpy.data.objects:
        if o.type == 'MESH':
            o.hide_set(o not in visible_meshes)

    # Reset pivot
    pivot.location = (0, 0, 0)
    pivot.scale = (1, 1, 1)
    pivot.rotation_euler = (0, 0, 0)

    normalized = normalize_target(root_obj, visible_meshes)
    if not normalized:
        print(f"Skipped (no valid bounds): {target['name']}")
        continue

    # Focus viewport on the current object so it fills the frame.
    bpy.ops.object.select_all(action='DESELECT')
    for frame_obj in frame_objects:
        frame_obj.select_set(True)
    bpy.context.view_layer.objects.active = frame_objects[0]

    filepath = os.path.join(OUTPUT_PATH, f"{target['name']}.png")
    scene.render.filepath = filepath

    with bpy.context.temp_override(area=area, region=region, space_data=space):
        bpy.ops.view3d.view_selected(use_all_regions=False)
        bpy.ops.render.opengl(write_still=True)

    # Restore transform
    root_obj.parent = None
    root_obj.matrix_world = original[root_obj.name]["matrix"]
    root_obj.scale = original[root_obj.name]["scale"]

# =========================
# RESTORE SCENE
# =========================
for obj in bpy.data.objects:
    if obj.name in original:
        obj.hide_set(original[obj.name]["hide_viewport"])
        obj.parent = original[obj.name]["parent"]
        obj.matrix_world = original[obj.name]["matrix"]
        obj.scale = original[obj.name]["scale"]

bpy.data.objects.remove(pivot, do_unlink=True)

print("DONE")