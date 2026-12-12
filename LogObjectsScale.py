import bpy
import csv
import os
from mathutils import Vector

# ================================
# CONFIG
# ================================
OUTPUT_FILE = bpy.path.abspath("//model_dimension_manifest.csv")

# ================================
# GET ALL DESCENDANT MESH OBJECTS
# ================================
def get_mesh_descendants(obj):
    meshes = []
    
    def recurse(o):
        for child in o.children:
            if child.type == 'MESH':
                meshes.append(child)
            recurse(child)
    
    if obj.type == 'MESH':
        meshes.append(obj)
    recurse(obj)
    return meshes

# ================================
# GET WORLD BOUNDING BOX OF OBJECT LIST
# ================================
def get_combined_world_bbox(objects):
    world_points = []

    for obj in objects:
        for corner in obj.bound_box:
            world_corner = obj.matrix_world @ Vector(corner)
            world_points.append(world_corner)

    min_x = min(p.x for p in world_points)
    max_x = max(p.x for p in world_points)

    min_y = min(p.y for p in world_points)
    max_y = max(p.y for p in world_points)

    min_z = min(p.z for p in world_points)
    max_z = max(p.z for p in world_points)

    width_x = max_x - min_x
    length_y = max_y - min_y
    height_z = max_z - min_z

    return width_x, length_y, height_z

# ================================
# COUNT TOTAL VERTICES
# ================================
def count_total_vertices(objects):
    total = 0
    for obj in objects:
        if obj.type == 'MESH':
            total += len(obj.data.vertices)
    return total

# ================================
# GET TOP LEVEL VALID SELECTED OBJECTS
# avoid duplicate child export
# ================================
def get_top_level_selection():
    selected = bpy.context.selected_objects
    selected_set = set(selected)

    valid = []
    for obj in selected:
        current = obj.parent
        skip = False

        while current:
            if current in selected_set:
                skip = True
                break
            current = current.parent

        if not skip:
            valid.append(obj)

    return valid

# ================================
# EXPORT PROCESS
# ================================
def export_manifest():
    rows = []
    top_objects = get_top_level_selection()

    for obj in top_objects:
        mesh_objs = get_mesh_descendants(obj)

        if not mesh_objs:
            continue

        width_x, length_y, height_z = get_combined_world_bbox(mesh_objs)
        child_count = len(mesh_objs)
        vertex_count = count_total_vertices(mesh_objs)

        rows.append([
            obj.name,
            round(width_x, 3),
            round(length_y, 3),
            round(height_z, 3),
            child_count,
            vertex_count
        ])

    with open(OUTPUT_FILE, mode='w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow([
            "modelname",
            "width_x",
            "length_y",
            "height_z",
            "child_count",
            "vertex_count"
        ])
        writer.writerows(rows)

    print("EXPORT DONE:", OUTPUT_FILE)

# ================================
# RUN
# ================================
export_manifest()