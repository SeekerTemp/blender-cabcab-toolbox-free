"""Make the damage states of a board from its finished model (Blender, headless).

Usage:
  blender -b --factory-startup --python make_states.py -- <board.fbx> --out <dir> [--name <id>]
          [--seed 1] [--blend]

Input: one board, length along Y, deck up (+Z), pivot bottom centre, as art returns it
(or as batch_3d.py hands it off). Output <out>/<id>_states.fbx with, all on the board's pivot:
  <id>                 full board
  <id>_Broken_2_Sides  nose broken off across (NOSE of the length); children <id>_Broken_2_Sides1..2 =
                       the nose's left and right chunks
  <id>_Broken_Left     by-product: only the left nose chunk off, child <id>_Broken_Left1 = that chunk
  <id>_Broken_Right    by-product: only the right nose chunk off, child <id>_Broken_Right1
  <id>_Broken          empty, parent of <id>_Broken1..6: shattered (two cracks across, each band
                       split lengthwise; at least 5 pieces)
Side states: the nose breaks off across a jagged crack about NOSE (0.22) of the length
from the tip, then splits lengthwise into a left and a right chunk; the shattered board breaks into at least 5 pieces (PO 2026-10-08: three states really
matter - full, both rails broken with their chunks, shattered). Nose = +Y when the tail (fin, taller parts) is at
-Y as on Surfer_Default; --flip if the board's nose is at -Y.
Cut faces keep the board's material and UV map (UVs on the cut point at one texel): art
paints them. The cut faces and the ngons on the cut rim are triangulated (triangulate_cut); the
rest of the quad mesh is untouched.
"""
import argparse
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

# ---- SETTINGS (Text Editor run inside a .blend; ignored on the command line) ----
TARGET = ""      # board object name; "" = the active object
NAME = ""        # base name of the states; "" = the object's name
OFFSET_X = 0.8   # metres between states, along X
OFFSET_Y = 2.5   # the row of states sits this far behind the board (+Y), clear of a row of boards
FLIP = False     # True when the board's nose points to -Y
SEED = 1         # another number = another crack pattern
NOSE = 0.22      # share of the length that breaks off at the nose in the side states
JAG = 1.3        # crack zigzag strength (1.0 = first test; PO 08/10: 1.3 so cracks do not read as straight cuts)
# ------------------------------------------------------------------------------


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--flip", action="store_true", help="nose at -Y")
    ap.add_argument("--blend", action="store_true", help="also save <id>_states.blend for review")
    ap.add_argument("--no-maya", dest="maya", action="store_false",
                    help="export with identity transforms instead of the reference's 90 deg X / 0.01")
    return ap.parse_args(sys.argv[sys.argv.index("--") + 1:])


def jag(p0, p1, n, amp, rnd):
    """Points from p0 to p1 with n zigzag steps of +-amp across the line."""
    d = p1 - p0
    nrm = Vector((-d.y, d.x)).normalized()
    amp *= JAG
    pts = []
    for i in range(1, n):
        t = i / n
        pts.append(p0 + d * t + nrm * amp * (1 if i % 2 else -1) * (0.6 + 0.8 * rnd.random()))
    return [p0] + pts + [p1]


def ccw(poly):
    """Counter-clockwise order, so the prism's normals point out (a clockwise cutter cuts nothing)."""
    area = sum(poly[i].x * poly[(i + 1) % len(poly)].y - poly[(i + 1) % len(poly)].x * poly[i].y
               for i in range(len(poly)))
    return poly if area > 0 else list(reversed(poly))


def prism(name, poly, z0, z1, mat, uvname):
    """Closed prism from a 2D polygon, with the board's material and UV name."""
    poly = ccw(poly)
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    lo = [bm.verts.new((p.x, p.y, z0)) for p in poly]
    hi = [bm.verts.new((p.x, p.y, z1)) for p in poly]
    bm.faces.new(list(reversed(lo)))
    bm.faces.new(hi)
    n = len(poly)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
    uv = bm.loops.layers.uv.new(uvname)
    for f in bm.faces:
        for l in f.loops:
            l[uv].uv = (0.5, 0.5)
    bm.to_mesh(me)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    link(o)
    return o


def boolean(target, cutter, op):
    m = target.modifiers.new("cut", "BOOLEAN")
    m.operation = op
    m.solver = "EXACT"
    m.object = cutter
    m.use_hole_tolerant = True  # AI meshes have open edges
    m.use_self = False
    if hasattr(m, "material_mode"):
        m.material_mode = "TRANSFER"  # the cut faces carry the cutter's marker material
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=m.name)


CUT_MAT = "__cut_face"  # marker material of the cutters: tells the cut faces from the board's own
CUT_CREASE = 30         # deg: where two cut faces meet at more than this, the edge is marked sharp too


def triangulate_cut(o, board_mat):
    """Triangulate only the faces the cut made (PO 13/10: the engine needs them as triangles, the
    rest of the quad mesh stays as art made it): the cap faces carry CUT_MAT; ngons left on the
    rim are split too. The cap faces go back to the board's material, the marker slot is removed."""
    slots = [s.material for s in o.material_slots]
    cut_i = next((i for i, m in enumerate(slots) if m and m.name.startswith(CUT_MAT)), None)
    board_i = next((i for i, m in enumerate(slots) if m is board_mat), 0)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    caps = [f for f in bm.faces if cut_i is not None and f.material_index == cut_i]
    rim = [f for f in bm.faces if len(f.verts) > 4 and f not in set(caps)]
    res = bmesh.ops.triangulate(bm, faces=caps + rim, quad_method="BEAUTY", ngon_method="BEAUTY")
    cap_set = {f for f in res["faces"] if cut_i is not None and f.material_index == cut_i}
    for f in cap_set:
        f.material_index = board_i
    # PO 13/10: the cut edges are sharp - the rim between the cut and the board, and the crease
    # where two cuts meet; the board's own sharp edges and smoothing stay as art made them
    for e in bm.edges:
        fs = e.link_faces
        if len(fs) == 2 and (fs[0] in cap_set) != (fs[1] in cap_set):
            e.smooth = False
        elif len(fs) == 2 and fs[0] in cap_set and fs[1] in cap_set and e.calc_face_angle(0) > math.radians(CUT_CREASE):
            e.smooth = False
    bm.faces.index_update()
    cap_ids = {f.index for f in cap_set}
    bm.to_mesh(o.data)
    bm.free()
    if cut_i is not None:
        o.data.materials.pop(index=cut_i)
    me = o.data
    if hasattr(me, "use_auto_smooth"):  # Blender < 4.1: sharp edges split normals only with auto smooth
        me.use_auto_smooth = True
    if me.has_custom_normals and hasattr(me, "calc_normals_split"):
        # art's custom normals stay; the cut faces get their own flat normal (interpolated ones
        # would shade the break like a soft bulge)
        me.calc_normals_split()
        ln = [l.normal.copy() for l in me.loops]
        for p in me.polygons:
            if p.index in cap_ids:
                for li in p.loop_indices:
                    ln[li] = p.normal.copy()
        me.normals_split_custom_set(ln)
    return len(cap_ids), len(rim)


COLL = None  # collection that receives every new object (set by build)


def link(o):
    (COLL or bpy.context.scene.collection).objects.link(o)


def copy(src, name):
    o = src.copy()
    o.data = src.data.copy()
    o.name = name
    for c in list(o.users_collection):
        c.objects.unlink(o)
    link(o)
    return o


def build(board, bid, seed=1, flip=False, maya=True, coll=None, name_full=True):
    """Make the states from <board> (mesh in its own space: pivot at 0, length Y, deck +Z, nose +Y
    unless flip). <board> becomes the full state <bid>. Returns [full, states..., empty, pieces...]."""
    global COLL
    COLL = coll
    rnd = random.Random(seed)
    if name_full:  # in a .blend the source keeps its name: renaming would steal it (Blender 5)
        board.name = bid
    if flip:  # work with the nose at +Y, turn back at the end
        board.data.transform(Matrix.Rotation(math.pi, 4, "Z"))

    vs = [v.co for v in board.data.vertices]
    x0, x1 = min(v.x for v in vs), max(v.x for v in vs)
    y0, y1 = min(v.y for v in vs), max(v.y for v in vs)
    z0, z1 = min(v.z for v in vs) - 0.5, max(v.z for v in vs) + 0.5
    W, L = x1 - x0, y1 - y0
    cx = (x0 + x1) / 2
    m = 0.2 * max(W, L)  # margin outside the board
    mat = board.material_slots[0].material if board.material_slots else bpy.data.materials.new(bid)
    uvname = board.data.uv_layers[0].name if board.data.uv_layers else "UVMap"
    V = Vector

    # the nose breaks off across a jagged crack (NOSE of the length from the tip), and the broken
    # nose splits lengthwise into a left and a right chunk (PO 08/10: 2_Sides cut clean across,
    # not two rail bites leaving a thin spine)
    yc = y1 - NOSE * L
    crack = jag(V((x0 - m, yc)), V((x1 + m, yc + rnd.uniform(-0.02, 0.02) * L)), 8, 0.02 * L, rnd)
    mid = min(range(1, len(crack) - 1), key=lambda i: abs(crack[i].x - cx))
    split = jag(crack[mid], V((cx + rnd.uniform(-0.05, 0.05) * W, y1 + m)), 5, 0.05 * W, rnd)

    def bite(side):
        """The left (-1) or right (+1) half of the broken nose."""
        if side < 0:
            return crack[:mid + 1] + split[1:] + [V((x0 - m, y1 + m))]
        return crack[mid:] + [V((x1 + m, y1 + m))] + list(reversed(split))[:-1]

    cut_mat = bpy.data.materials.get(CUT_MAT) or bpy.data.materials.new(CUT_MAT)

    def cut(src, name, poly, op):
        o = copy(src, name)
        c = prism("cutter_" + name, poly, z0, z1, cut_mat, uvname)
        boolean(o, c, op)
        bpy.data.objects.remove(c)
        return o

    def attach(o, parent):
        o.parent = parent
        children.append(o)

    # 2_Sides first: the body without the nose, its two nose chunks attached as children.
    # Left / Right are by-products: one half of the nose off, that chunk attached.
    states, children = {}, []
    bites = {-1: bite(-1), 1: bite(1)}
    # the whole nose in one cut: two half cuts meeting on the split line leave a thin spine
    two = cut(board, bid + "_Broken_2_Sides", crack + [V((x1 + m, y1 + m)), V((x0 - m, y1 + m))], "DIFFERENCE")
    states["_Broken_2_Sides"] = two
    for k, side in enumerate((-1, 1), 1):
        attach(cut(board, f"{bid}_Broken_2_Sides{k}", bites[side], "INTERSECT"), two)
    for suffix, side in (("_Broken_Left", -1), ("_Broken_Right", 1)):
        o = cut(board, bid + suffix, bites[side], "DIFFERENCE")
        states[suffix] = o
        attach(cut(board, f"{bid}{suffix}1", bites[side], "INTERSECT"), o)

    # shattered: two jagged cracks across (about 1/3 and 2/3 of the length), each band split
    # lengthwise by a jagged crack -> 6 pieces (at least 5 even if a band misses the board)
    N = 16  # points per crack line: enough to pick a meeting point near the centre
    def across(y, amp):
        return jag(V((x0 - m, y)), V((x1 + m, y + rnd.uniform(-0.03, 0.03) * L)), N, amp, rnd)
    lines = [jag(V((x0 - m, y0 - m)), V((x1 + m, y0 - m)), N, 0, rnd)]
    for f in (0.33, 0.66):
        lines.append(across(y0 + (f + rnd.uniform(-0.04, 0.04)) * L, 0.025 * L))
    lines.append(jag(V((x0 - m, y1 + m)), V((x1 + m, y1 + m)), N, 0, rnd))
    cells = []
    for lo, up in zip(lines, lines[1:]):
        # the lengthwise crack meets both lines near the board's centre (+-15 % of the width)
        aim = cx + rnd.uniform(-0.15, 0.15) * W
        k = min(range(1, N), key=lambda i: abs((lo[i].x + up[i].x) / 2 - aim))
        down = jag(lo[k], up[k], 5, 0.07 * W, rnd)
        cells.append(lo[:k + 1] + down[1:-1] + list(reversed(up[:k + 1])))
        cells.append(lo[k:] + list(reversed(up[k:])) + list(reversed(down))[1:-1])
    empty = bpy.data.objects.new(bid + "_Broken", None)
    link(empty)
    pieces = []
    for poly in cells:
        o = cut(board, f"{bid}_Broken{len(pieces) + 1}", poly, "INTERSECT")
        if len(o.data.polygons) < 4:  # a cell that missed the board
            bpy.data.objects.remove(o)
            continue
        o.parent = empty
        pieces.append(o)

    objs = [board, *states.values(), *children, empty, *pieces]
    for o in [*states.values(), *children, *pieces]:
        bm = bmesh.new()  # the boolean can leave a few faces pointing inward
        bm.from_mesh(o.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(o.data)
        bm.free()
        # after the normals are outward: triangulate the cut faces, mark the cut rims sharp, flat
        # normals on the cut; art's smoothing and normals elsewhere are kept
        triangulate_cut(o, mat)
    # every root sits on the board's pivot with the reference's export convention
    # (Surfer_Default from Maya: rotation 90 deg X, scale 0.01); the mesh data is compensated,
    # so the world shape does not move. Pieces sit under the empty with identity transforms.
    turn = Matrix.Rotation(math.pi, 4, "Z") if flip else Matrix.Identity(4)
    conv = (Matrix.Rotation(math.radians(90), 4, "X") @ Matrix.Scale(0.01, 4)) if maya else Matrix.Identity(4)
    inv = conv.inverted()
    for o in objs:
        if o.type == "MESH":
            o.data.transform(inv @ turn)
        if o.parent is None:
            o.matrix_world = conv
        else:
            o.matrix_parent_inverse = Matrix.Identity(4)
            o.matrix_basis = Matrix.Identity(4)

    return objs


def report(objs):
    for o in objs:
        if o.type != "MESH":
            continue
        vs = [o.matrix_world @ v.co for v in o.data.vertices]  # bound_box can be stale after data.transform
        d = Vector([max(v[i] for v in vs) - min(v[i] for v in vs) for i in range(3)])
        f = len(o.data.polygons)
        q = sum(1 for p in o.data.polygons if len(p.vertices) == 4)
        print(f"STATE {o.name} faces {f} quad {100 * q // max(f, 1)}% size {d.x:.3f} x {d.y:.3f} x {d.z:.3f}")


def main():
    a = args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=os.path.abspath(a.model))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    board = bpy.context.view_layer.objects.active
    for o in list(bpy.context.scene.objects):
        if o is not board:
            bpy.data.objects.remove(o)
    board.parent = None
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bid = a.name or os.path.splitext(os.path.basename(a.model))[0]
    objs = build(board, bid, a.seed, a.flip, a.maya)
    os.makedirs(a.out, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    path = os.path.join(a.out, f"{bid}_states.fbx")
    bpy.ops.export_scene.fbx(filepath=path, use_selection=True, use_triangles=False,
                             mesh_smooth_type="EDGE", path_mode="STRIP", embed_textures=False)
    if a.blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(a.out, f"{bid}_states.blend"))
    report(objs)
    print("WROTE", path)


def in_file():
    """Text Editor / MCP run inside the open .blend: the four broken states of SETTINGS TARGET
    (or the active object) into a new collection <id>_states, OFFSET_X metres apart beside the
    board (a row OFFSET_Y behind it). The board itself is the full state and is not touched (name, mesh, transform)."""
    src = bpy.data.objects.get(TARGET) if TARGET else bpy.context.view_layer.objects.active
    if not src or src.type != "MESH":
        raise SystemExit("select a board mesh or set TARGET")
    bid = NAME or src.name
    coll = bpy.data.collections.new(bid + "_states")
    bpy.context.scene.collection.children.link(coll)
    board = src.copy()  # work copy; the source board stays as the full state, untouched
    board.data = src.data.copy()
    board.name = bid + "__work"
    for c in list(board.users_collection):
        c.objects.unlink(board)
    coll.objects.link(board)
    board.parent = None
    pivot = src.matrix_world.translation.copy()
    board.data.transform(Matrix.Translation(-pivot) @ src.matrix_world)  # world shape, pivot at 0
    board.matrix_world = Matrix.Identity(4)
    objs = build(board, bid, SEED, FLIP, True, coll, name_full=False)
    bpy.data.objects.remove(objs[0])  # the work copy; the source is the full state
    objs = objs[1:]
    names = ["_Broken_2_Sides", "_Broken", "_Broken_Left", "_Broken_Right"]  # main states first
    for o in objs:
        if o.parent is None:
            i = names.index(o.name[len(bid):])
            o.matrix_world = Matrix.Translation(pivot + Vector((OFFSET_X * i, OFFSET_Y, 0))) @ o.matrix_world
    bpy.context.view_layer.update()
    report(objs)
    print("IN-FILE", coll.name, len(objs), "objects")


if __name__ == "__main__":
    if "--" in sys.argv:
        main()
    else:
        in_file()
