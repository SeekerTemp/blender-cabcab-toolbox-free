"""Check a refined model with damage states against the reference model (Blender, headless).

Usage:
  blender -b --factory-startup --python check_states.py -- <refined.fbx|.glb> --ref <reference.fbx>
          [--name <base name>] [--tolerance 0.25] [--max-tris 20000] [--out <dir>]

States (names as in the reference; case and underscores are ignored):
  full          <name>
  left          <name>_Broken_Left   (BrokenLeft also accepted)
  right         <name>_Broken_Right
  both          <name>_Broken_2_Sides
  shattered     <name>_Broken (empty or mesh) with pieces <name>_Broken1..N
Standard names for new assets: _Broken_Left, _Broken_Right, _Broken_2_Sides, _Broken + _Broken1..N.

Checks, each PASS / FAIL / WARN:
  states      all five present; shattered has >= 2 pieces
  pivot       every state root AND every shattered piece sits on the default board's
              pivot (reference full state origin); the pivot sits inside the full state's
              box where it sits on the default board (centre x, y; bottom z), 1 % tolerance.
              A shattered group offset from the others is an error (the reference
              Surfer_Default has one: Broken group at Z 0.117; it is not copied).
  transform   every state root has the same rotation and scale as the reference full state
              (FBX from Maya carries 90 deg X / 0.01; that convention is kept, not "applied" away)
  size        full state width and length within --tolerance of the reference;
              every other state inside the full state's box (+2 %)
  normals     faces pointing inward after a consistency recalc (FAIL if > 1 %)
  hard_edges  sharp edges marked or flat shading on every broken state (WARN if none)
  tris        every state under --max-tris
  material    one material and one UV map, the same on every state
Writes <out>/check_states.json and prints a STATES line. Exit code 1 on FAIL.
"""
import json
import math
import os
import re
import sys

import bmesh
import bpy
from mathutils import Vector

STATE_RE = {
    "left": r"_?broken_?left$",
    "right": r"_?broken_?right$",
    "both": r"_?broken_?2_?sides?$",
    "shattered": r"_?broken$",
}


def args():
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--ref", required=True)
    ap.add_argument("--name")
    ap.add_argument("--tolerance", type=float, default=0.25)
    ap.add_argument("--max-tris", type=int, default=20000)
    ap.add_argument("--out")
    return ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if path.lower().endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=path)
    elif path.lower().endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    return {o.name: o for o in bpy.context.scene.objects}


def key(name):
    return re.sub(r"\.\d+$", "", name).lower()


def find_states(objs, base):
    roots = [o for o in objs.values() if o.parent is None]
    if not base:
        meshes = [o for o in roots if o.type == "MESH" and "broken" not in o.name.lower()]
        base = min(meshes, key=lambda o: len(o.name)).name if meshes else ""
    b = key(base)
    found = {}
    for o in roots:
        k = key(o.name)
        if k == b:
            found["full"] = o
            continue
        if not k.startswith(b):
            continue
        rest = k[len(b):]
        for st, rx in STATE_RE.items():
            if re.fullmatch(rx, rest):
                found[st] = o
    pieces = []
    if "shattered" in found:
        g = found["shattered"]
        pieces = [c for c in g.children if c.type == "MESH"] or ([g] if g.type == "MESH" else [])
    return base, found, pieces


def bbox(objs):
    pts = [o.matrix_world @ v.co for o in objs for v in o.data.vertices]
    mn = Vector([min(p[i] for p in pts) for i in range(3)])
    mx = Vector([max(p[i] for p in pts) for i in range(3)])
    return mn, mx


def meshes_of(o, pieces=None):
    if pieces is not None and o.type != "MESH":
        return pieces
    return [o] + [c for c in o.children if c.type == "MESH"] if o.type == "MESH" else [c for c in o.children if c.type == "MESH"]


def inward_ratio(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    before = [f.normal.copy() for f in bm.faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    flipped = sum(1 for f, n in zip(bm.faces, before) if f.normal.dot(n) < 0)
    n = len(bm.faces)
    bm.free()
    return flipped / max(1, n)


def close(a, b, eps=1e-3):
    return all(abs(x - y) <= eps for x, y in zip(a, b))


def main():
    a = args()
    ref_objs = load(a.ref)
    _, ref_states, _ = find_states(ref_objs, None)
    ref_full = ref_states["full"]
    ref_rot = tuple(ref_full.rotation_euler)
    ref_scl = tuple(ref_full.scale)
    rmn, rmx = bbox([ref_full])
    ref_size = rmx - rmn
    ref_origin = ref_full.matrix_world.translation.copy()
    ref_off = rmn - ref_origin, rmx - ref_origin

    objs = load(a.model)
    base, st, pieces = find_states(objs, a.name)
    res = {"model": a.model, "base": base, "checks": {}}
    C = res["checks"]

    missing = [s for s in ("full", "left", "right", "both", "shattered") if s not in st]
    C["states"] = {"result": "PASS" if not missing and len(pieces) >= 2 else "FAIL",
                   "found": {k: v.name for k, v in st.items()}, "missing": missing, "pieces": len(pieces)}
    if "full" not in st:
        print("STATES " + json.dumps(res))
        sys.exit(1)
    full = st["full"]

    # pivot: every state of every board uses the default board's pivot
    # (same world origin, same origin-to-box offset as the reference full state)
    origin = full.matrix_world.translation
    fmn, fmx = bbox([full])
    tol = max(ref_size) * 0.01 + 0.002
    bad = [o.name for o in st.values() if not close(o.matrix_world.translation, ref_origin, tol)]
    bad += [p.name for p in pieces if not close(p.matrix_world.translation, ref_origin, tol)]
    # where the pivot sits inside the box: bottom (z) and centre (x, y) as on the default board
    rel = [(fmn[i] + fmx[i]) / 2 - origin[i] for i in range(2)] + [fmn.z - origin.z]
    ref_rel = [(ref_off[0][i] + ref_off[1][i]) / 2 for i in range(2)] + [ref_off[0].z]
    rel_ok = all(abs(x - y) <= tol for x, y in zip(rel, ref_rel))
    C["pivot"] = {"result": "PASS" if not bad and rel_ok else "FAIL",
                  "ref_origin": [round(v, 4) for v in ref_origin],
                  "not_on_ref_origin": bad,
                  "pivot_in_box_xyz": [round(v, 4) for v in rel], "ref_pivot_in_box_xyz": [round(v, 4) for v in ref_rel]}

    # transform convention
    tbad = [o.name for o in st.values()
            if not (close(tuple(o.rotation_euler), ref_rot) and close(tuple(o.scale), ref_scl, 1e-4))]
    C["transform"] = {"result": "PASS" if not tbad else "FAIL", "ref_rotation_deg": [round(math.degrees(v), 1) for v in ref_rot],
                      "ref_scale": [round(v, 4) for v in ref_scl], "different": tbad}

    # size
    fs = fmx - fmn
    dev = {"x": round(fs.x / ref_size.x - 1, 3), "y": round(fs.y / ref_size.y - 1, 3), "z": round(fs.z / ref_size.z - 1, 3)}
    outside = []
    for s, o in st.items():
        if s == "full":
            continue
        ms = meshes_of(o, pieces if s == "shattered" else None)
        if not ms:
            continue
        mn, mx = bbox(ms)
        pad = fs * 0.02
        if any(mn[i] < fmn[i] - pad[i] or mx[i] > fmx[i] + pad[i] for i in range(3)):
            outside.append(o.name)
    size_ok = abs(dev["x"]) <= a.tolerance and abs(dev["y"]) <= a.tolerance and not outside
    C["size"] = {"result": "PASS" if size_ok else "FAIL", "full_size_m": [round(v, 3) for v in fs],
                 "ref_size_m": [round(v, 3) for v in ref_size], "deviation": dev, "outside_full_box": outside}

    # per mesh: normals, hard edges, tris, material
    all_meshes = []
    for s, o in st.items():
        for m in meshes_of(o, pieces if s == "shattered" else None):
            all_meshes.append((s, m))
    inward, soft, tris, mats = {}, [], {}, set()
    for s, m in all_meshes:
        r = inward_ratio(m)
        if r > 0.01:
            inward[m.name] = round(r, 3)
        sharp = sum(1 for e in m.data.edges if e.use_edge_sharp)
        flat = all(not f.use_smooth for f in m.data.polygons)
        if s != "full" and sharp == 0 and not flat:
            soft.append(m.name)
        tris[m.name] = sum(len(f.vertices) - 2 for f in m.data.polygons)
        mats.add((tuple(sl.material.name if sl.material else "" for sl in m.material_slots), len(m.data.uv_layers)))
    C["normals"] = {"result": "PASS" if not inward else "FAIL", "inward_share": inward}
    C["hard_edges"] = {"result": "PASS" if not soft else "WARN", "no_sharp_edges": soft}
    over = {k: v for k, v in tris.items() if v >= a.max_tris}
    C["tris"] = {"result": "PASS" if not over else "FAIL", "per_mesh": tris}
    one = len(mats) == 1 and len(next(iter(mats))[0]) == 1 and next(iter(mats))[1] == 1
    C["material"] = {"result": "PASS" if one else "WARN", "variants": [list(m[0]) + [f"uv_maps={m[1]}"] for m in mats]}

    res["pass"] = all(c["result"] != "FAIL" for c in C.values())
    out = a.out or os.path.dirname(os.path.abspath(a.model))
    json.dump(res, open(os.path.join(out, os.path.splitext(os.path.basename(a.model))[0] + "_states.json"), "w"), indent=2)
    print("STATES " + json.dumps({k: v["result"] for k, v in C.items()} | {"pass": res["pass"]}))
    if not res["pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
