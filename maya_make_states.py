"""Broken states of a surfboard in Maya (port of make_states.py, same logic). NOT TESTED in Maya:
written 2026-10-13 without a Maya at hand; the art team runs it first and reports errors.

Use (Script Editor, Python tab):
    exec(open(r"<path>/maya_make_states.py", encoding="utf-8").read())
    make_states()                       # the selected board
    make_states("pirate_hat_board", seed=2, spacing=80)

Input: one finished board mesh (closed, one shading group, UVs), up = +Y (Maya default), lying
along X or Z. Put it at the origin first if the states must sit at 0 for export.
Output, all on the board's place and pivot (pieces stay in place):
    <id>                  the board, untouched
    <id>_Broken_2_Sides   nose broken off across (NOSE of the length); children ..1, ..2 = the
                          nose's left and right chunks
    <id>_Broken_Left      only the left nose chunk off; child <id>_Broken_Left1
    <id>_Broken_Right     only the right nose chunk off; child <id>_Broken_Right1
    <id>_Broken           empty group, parent of <id>_Broken1..6 (shattered)
Cut faces: triangulated (plus ngons on the cut rim), board's shading group, hard edges on the cut
rim and where two cuts meet over CREASE degrees, UVs collapsed to one texel (CUT_UV). The rest
of the board keeps its quads, soft/hard edges and normals.
"""
import math
import random

import maya.api.OpenMaya as om
import maya.cmds as cmds

# ---- SETTINGS -------------------------------------------------------------------------
NOSE = 0.22          # share of the length that breaks off at the nose
JAG = 1.3            # crack zigzag strength (PO 08/10: 1.3 so cracks do not read as straight cuts)
CREASE = 30          # deg: where two cut faces meet at more than this, the edge is hard
CUT_UV = (0.5, 0.5)  # UV point the cut faces take (one texel of the board's texture)
MARKER = "cut_face_marker"  # temporary shader that tells the cut faces from the board's own
# -----------------------------------------------------------------------------------------


def _v(a):
    return om.MVector(a[0], a[1], a[2])


def _jag(p0, p1, n, amp, rnd):
    """2D points from p0 to p1 with n zigzag steps of +-amp across the line."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    ln = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / ln, dx / ln
    amp *= JAG
    pts = [p0]
    for i in range(1, n):
        t = i / n
        s = amp * (1 if i % 2 else -1) * (0.6 + 0.8 * rnd.random())
        pts.append((p0[0] + dx * t + nx * s, p0[1] + dy * t + ny * s))
    return pts + [p1]


def _ccw(poly):
    area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly)))
    return poly if area > 0 else list(reversed(poly))


def _frame(board, flip):
    """Board frame in world space: up = +Y; length = the longer of X / Z; nose = the lower end
    (the tail carries the taller parts, as on Surfer_Default) unless flip."""
    pts = cmds.xform(board + ".vtx[*]", q=True, ws=True, t=True)
    vs = [(pts[i], pts[i + 1], pts[i + 2]) for i in range(0, len(pts), 3)]
    ext = [max(v[i] for v in vs) - min(v[i] for v in vs) for i in range(3)]
    li = 0 if ext[0] >= ext[2] else 2
    up = om.MVector(0, 1, 0)
    L = om.MVector(1, 0, 0) if li == 0 else om.MVector(0, 0, 1)
    lo, hi = min(v[li] for v in vs), max(v[li] for v in vs)
    span = hi - lo
    h_lo = max(v[1] for v in vs if v[li] < lo + 0.2 * span)
    h_hi = max(v[1] for v in vs if v[li] > hi - 0.2 * span)
    if h_hi > h_lo:  # the + end is taller -> tail at +, nose at -
        L = -L
    if flip:
        L = -L
    W = L ^ up  # (W, L, up) right-handed: a counter-clockwise polygon in (w, l) faces up
    c = om.MVector(*(sum(v[i] for v in vs) / len(vs) for i in range(3)))
    loc = [((_v(v) - c) * W, (_v(v) - c) * L, v[1]) for v in vs]
    return c, W, L, up, loc


def _shading_group(shape):
    sg = cmds.listConnections(shape, type="shadingEngine") or []
    return sg[0] if sg else "initialShadingGroup"


def _marker_sg():
    if cmds.objExists(MARKER + "SG"):
        return MARKER + "SG"
    sh = cmds.shadingNode("lambert", asShader=True, name=MARKER)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=MARKER + "SG")
    cmds.connectAttr(sh + ".outColor", sg + ".surfaceShader", force=True)
    return sg


def _prism(name, poly, frame, z0, z1):
    """Closed prism over a 2D polygon (board frame), outward normals, marker shader."""
    c, W, L, up, _ = frame
    poly = _ccw(poly)
    n = len(poly)
    pts = om.MPointArray()
    for z in (z0, z1):
        for w, l in poly:
            p = c + W * w + L * l
            pts.append(om.MPoint(p.x, z, p.z))
    counts, conn = [n, n], list(reversed(range(n))) + [n + i for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        counts.append(4)
        conn += [i, j, n + j, n + i]
    obj = om.MFnMesh().create(pts, counts, conn)
    t = cmds.rename(om.MFnDagNode(obj).fullPathName(), name)
    cmds.sets(t, e=True, forceElement=_marker_sg())
    return t


def _bool(board, cutter, op, name):
    """op 'diff' or 'inter'; returns the new mesh, history deleted."""
    a = cmds.duplicate(board, name=name + "_in")[0]
    res = cmds.polyCBoolOp(a, cutter, op=2 if op == "diff" else 3, ch=False, name=name)[0]
    for x in (a, cutter):
        if cmds.objExists(x):
            cmds.delete(x)
    return res


def _faces(mesh, sg):
    members = cmds.ls(cmds.sets(sg, q=True) or [], flatten=True)
    shape = (cmds.listRelatives(mesh, shapes=True, fullPath=False) or [mesh])[0]
    return [m for m in members if m.startswith(mesh + ".f[") or m.startswith(shape + ".f[")]


def _finish(mesh, board_sg):
    """Triangulate the cut faces and the rim ngons; board shader back; hard cut edges; UV point."""
    sg = _marker_sg()
    cut = _faces(mesh, sg)
    sel = om.MSelectionList()
    sel.add(mesh)
    fn = om.MFnMesh(sel.getDagPath(0))
    counts, _ = fn.getVertices()
    ngons = ["%s.f[%d]" % (mesh, i) for i, k in enumerate(counts) if k > 4]
    tri = list(set(cut) | set(ngons))
    if tri:
        cmds.polyTriangulate(tri, ch=False)
    cut = _faces(mesh, sg)  # face ids changed
    if not cut:
        return 0
    cmds.polyPlanarProjection(cut, md="b", ch=False)  # cut faces get their own UV shell...
    uvs = cmds.polyListComponentConversion(cut, fromFace=True, toUV=True)
    cmds.polyEditUV(uvs, relative=False, uValue=CUT_UV[0], vValue=CUT_UV[1])  # ...on one texel
    vf = cmds.polyListComponentConversion(cut, fromFace=True, toVertexFace=True)
    cmds.polyNormalPerVertex(vf, unFreezeNormal=True)  # locked art normals stay off the cut only
    inner = cmds.polyListComponentConversion(cut, fromFace=True, toEdge=True, internal=True)
    if inner:
        cmds.polySoftEdge(inner, angle=CREASE, ch=False)
    rim = cmds.polyListComponentConversion(cut, fromFace=True, toEdge=True, border=True)
    if rim:
        cmds.polySoftEdge(rim, angle=0, ch=False)  # hard
    cmds.sets(cut, e=True, forceElement=board_sg)
    return len(cut)


def make_states(board=None, seed=1, flip=False, spacing=0.0):
    """Build the four broken states of `board` (or the selected mesh). spacing > 0 moves the
    states side by side along the board's width for review (scene units); 0 keeps them on the board."""
    board = board or (cmds.ls(selection=True, transforms=True) or [None])[0]
    if not board:
        raise RuntimeError("select a board mesh")
    bid = board.split("|")[-1]
    shape = cmds.listRelatives(board, shapes=True, fullPath=True)[0]
    board_sg = _shading_group(shape)
    rnd = random.Random(seed)
    frame = _frame(board, flip)
    c, W, L, up, loc = frame
    x0, x1 = min(p[0] for p in loc), max(p[0] for p in loc)
    y0, y1 = min(p[1] for p in loc), max(p[1] for p in loc)
    z0, z1 = min(p[2] for p in loc), max(p[2] for p in loc)
    Wd, Ln = x1 - x0, y1 - y0
    z0, z1 = z0 - 0.3 * Ln, z1 + 0.3 * Ln
    m = 0.2 * max(Wd, Ln)
    cx = (x0 + x1) / 2
    pivot = cmds.xform(board, q=True, ws=True, rp=True)

    # nose: one jagged crack across at NOSE of the length, the nose split lengthwise in two
    yc = y1 - NOSE * Ln
    crack = _jag((x0 - m, yc), (x1 + m, yc + rnd.uniform(-0.02, 0.02) * Ln), 8, 0.02 * Ln, rnd)
    mid = min(range(1, len(crack) - 1), key=lambda i: abs(crack[i][0] - cx))
    split = _jag(crack[mid], (cx + rnd.uniform(-0.05, 0.05) * Wd, y1 + m), 5, 0.05 * Wd, rnd)
    bites = {-1: crack[:mid + 1] + split[1:] + [(x0 - m, y1 + m)],
             1: crack[mid:] + [(x1 + m, y1 + m)] + list(reversed(split))[:-1]}
    nose = crack + [(x1 + m, y1 + m), (x0 - m, y1 + m)]

    def cut(name, poly, op):
        res = _bool(board, _prism(name + "_cutter", poly, frame, z0, z1), op, name)
        _finish(res, board_sg)
        cmds.xform(res, ws=True, piv=pivot)
        return res

    roots = []
    two = cut(bid + "_Broken_2_Sides", nose, "diff")
    roots.append(two)
    for k, side in enumerate((-1, 1), 1):
        cmds.parent(cut("%s_Broken_2_Sides%d" % (bid, k), bites[side], "inter"), two)
    for suffix, side in (("_Broken_Left", -1), ("_Broken_Right", 1)):
        st = cut(bid + suffix, bites[side], "diff")
        roots.append(st)
        cmds.parent(cut(bid + suffix + "1", bites[side], "inter"), st)

    # shattered: two jagged cracks across (~1/3, 2/3), each band split lengthwise -> 6 pieces
    N = 16
    def across(y, amp):
        return _jag((x0 - m, y), (x1 + m, y + rnd.uniform(-0.03, 0.03) * Ln), N, amp, rnd)
    lines = [_jag((x0 - m, y0 - m), (x1 + m, y0 - m), N, 0, rnd)]
    for f in (0.33, 0.66):
        lines.append(across(y0 + (f + rnd.uniform(-0.04, 0.04)) * Ln, 0.025 * Ln))
    lines.append(_jag((x0 - m, y1 + m), (x1 + m, y1 + m), N, 0, rnd))
    cells = []
    for lo, hi in zip(lines, lines[1:]):
        aim = cx + rnd.uniform(-0.15, 0.15) * Wd
        k = min(range(1, N), key=lambda i: abs((lo[i][0] + hi[i][0]) / 2 - aim))
        down = _jag(lo[k], hi[k], 5, 0.07 * Wd, rnd)
        cells.append(lo[:k + 1] + down[1:-1] + list(reversed(hi[:k + 1])))
        cells.append(lo[k:] + list(reversed(hi[k:])) + list(reversed(down))[1:-1])
    grp = cmds.group(empty=True, name=bid + "_Broken")
    cmds.xform(grp, ws=True, piv=pivot)
    roots.append(grp)
    n = 0
    for poly in cells:
        p = cut("%s_Broken%d" % (bid, n + 1), poly, "inter")
        if cmds.polyEvaluate(p, face=True) < 4:  # a cell that missed the board
            cmds.delete(p)
            continue
        cmds.parent(p, grp)
        n += 1

    if spacing:
        for i, r in enumerate(roots, 1):
            d = W * (spacing * i)
            cmds.move(d.x, d.y, d.z, r, relative=True, worldSpace=True)
    if cmds.objExists(MARKER + "SG") and not cmds.sets(MARKER + "SG", q=True):
        cmds.delete(MARKER + "SG", MARKER)
    cmds.select(roots)
    print("make_states: %s -> %d states, %d shattered pieces" % (bid, len(roots), n))
    return roots
