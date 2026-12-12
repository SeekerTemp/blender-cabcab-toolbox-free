# Costume Studio (CabCab Toolbox module, Blender 5.0+, written for the 5.2 API). Was <game repo>/tools/reskin/costume-studio.py.
# Costume Studio for Blender. One base body + one armature, every item set as a collection,
# a sidebar panel (N > Costume) to switch sets, turn parts on/off, choose which body segments each part hides, move /
# rotate / scale parts, then save the config the build reads (docs/reskin/character/costume/studio-config.json) and
# rebuild the game (costume-build re-rigs the moved parts; the game loads the new costume.json as is).
# Standard import (PC-0398, checked by copilot/skills/art-3d-reskin/scripts/blender_import_check.py):
#   meshes welded per part with the game's normals as custom normals; bone length = distance to the child head;
#   root empty moved so the feet are at z 0 and the body centred (game space = world - root location);
#   Principled + sRGB colour texture, metallic 0; one body, outfits as collections, shrink as shape keys.
# Axes: UMSH = glTF with x negated; glTF (x, y, z) -> Blender (x, -z, y). Config matrices are row-major 4x4 in glTF
# rest space, applied by the build to the fitted part before weight transfer. Edits that are not one rigid / affine
# move (vertices pulled in edit or sculpt mode) are saved as `edits` {keys: fitted positions, finals: on screen}; the
# build moves those vertices there and interpolates the vertices it dropped when decimating. No export step: the PM
# only edits in Blender, Save reads the scene.
import bpy, json, struct, os, math, subprocess, time
import numpy as np
from mathutils import Matrix

REPO = C = CFG = GLB = BUILD_BAT = ''


def configure(repo, build_bat=None):
    """Point the studio at a game repo (set from the CabCab Toolbox preferences)."""
    global REPO, C, CFG, GLB, BUILD_BAT
    REPO = repo.rstrip('\\/')
    GLB = os.path.join(REPO, "docs", "reskin", "character", "rest", "rider-rest.glb")
    C = os.path.join(REPO, "public", "reskin", "costume")
    CFG = os.path.join(REPO, "docs", "reskin", "character", "costume", "studio-config.json")
    BUILD_BAT = build_bat or os.path.join(os.path.dirname(os.path.dirname(REPO)), 'env', 'run-build.bat')


SEGS = ['head', 'torso', 'upperarm', 'forearm', 'hand', 'leg', 'foot']
A = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # glTF -> Blender
STATE = {'build': None, 'log': '', 'items': []}


def rel(p): return os.path.join(C, os.path.basename(p))


def read_umsh(path):
    u = open(path, 'rb').read(); hl = struct.unpack_from('<I', u, 8)[0]; h = json.loads(u[12:12 + hl]); base = 12 + hl
    n = h['vertexCount']; a = h['attrs']
    f = lambda k, c, t=np.float32: np.frombuffer(u, t, n * c, base + a[k]['off']).reshape(-1, c)
    ix = h['index']
    I = np.frombuffer(u, np.uint16 if ix['fmt'] == 'u16' else np.uint32, ix['count'], base + ix['off']).reshape(-1, 3)
    return f('position', 3), f('normal', 3), f('uv0', 2), f('weights', 4), f('joints', 4, np.uint16), I


def coll(name, parent=None):
    c = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    par = parent or bpy.context.scene.collection
    if c.name not in par.children: par.children.link(c)
    return c


def material(o):
    m = bpy.data.materials.get(f"Costume_{o['id']}") or bpy.data.materials.new(f"Costume_{o['id']}")
    if bpy.app.version < (5, 0, 0): m.use_nodes = True
    nt = m.node_tree; b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    t = next((n for n in nt.nodes if n.type == 'TEX_IMAGE'), None) or nt.nodes.new('ShaderNodeTexImage')
    img = bpy.data.images.load(rel(o['texture']), check_existing=True); img.reload(); img.colorspace_settings.name = 'sRGB'
    t.image = img; nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Metallic'].default_value = 0.0; b.inputs['Roughness'].default_value = 1.0
    if 'Specular IOR Level' in b.inputs: b.inputs['Specular IOR Level'].default_value = 0.0
    m.use_backface_culling = False
    return m


def part_data(path, JN):
    """One part, welded by position inside this part only: vertices, faces, corner uvs, corner normals, weights."""
    P, N, UV, W, J, I = read_umsh(path)
    keys, V, Wd, remap = {}, [], [], np.empty(len(P), np.int64)
    for i, p in enumerate(P):
        k = (round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]), 5)); j = keys.get(k)
        if j is None:
            j = keys[k] = len(V); V.append((-p[0], -p[2], p[1]))
            Wd.append({JN[J[i, q]]: float(W[i, q]) for q in range(4) if W[i, q] > 0})
        remap[i] = j
    F = I[:, [0, 2, 1]]
    return V, remap[F], UV[F.reshape(-1)], [(-N[x][0], -N[x][2], N[x][1]) for x in F.reshape(-1)], Wd, remap


def make_object(name, chunks, o, c, root, arm, groups=None):
    """chunks = [part_data...] joined as islands; groups = {name: [vertex ids]} extra vertex groups."""
    V, F, UV, NL, Wd = [], [], [], [], []
    for v, f, uv, nl, wd, _ in chunks:
        off = len(V); V += v; F += (f + off).tolist(); UV.append(uv); NL += nl; Wd += wd
    me = bpy.data.meshes.new(name); me.from_pydata(V, [], F)
    me.uv_layers.new().data.foreach_set('uv', np.concatenate(UV).reshape(-1))
    me.materials.append(material(o)); me.shade_smooth()
    me.normals_split_custom_set(NL)  # the game's own normals
    at = me.attributes.new('cs_orig', 'FLOAT_VECTOR', 'POINT'); at.data.foreach_set('vector', np.array(V, np.float32).reshape(-1))
    me.update()
    ob = bpy.data.objects.new(name, me); c.objects.link(ob); ob.parent = root
    for v, d in enumerate(Wd):
        for nm, w in d.items():
            (ob.vertex_groups.get(nm) or ob.vertex_groups.new(name=nm)).add([v], w, 'REPLACE')
    for nm, ids in (groups or {}).items():
        g = ob.vertex_groups.new(name=nm)
        if ids: g.add(ids, 1.0, 'REPLACE')
    return ob


def fix_bones(arm):
    bpy.context.view_layer.objects.active = arm; arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT'); eb = arm.data.edit_bones; L = {}
    for b in eb:
        y = (b.tail - b.head).normalized(); ys = []
        for ch in b.children:
            v = ch.head - b.head; p = v.dot(y)
            if p > 0.01 and (v - p * y).length < 0.5 * p: ys.append(p)
        L[b.name] = min(ys) if ys else None
    for b in eb:
        l = L[b.name] or min(0.5 * ((L.get(b.parent.name) if b.parent else None) or 0.1), 0.08)
        b.length = max(0.015, min(l, 0.4))
    bpy.ops.object.mode_set(mode='OBJECT'); arm.select_set(False)
    arm.data.display_type = 'OCTAHEDRAL'; arm.show_in_front = True


def load_from_game():
    if not REPO or not os.path.exists(os.path.join(C, 'costume.json')):
        raise RuntimeError('Costume Studio: set Game repo in Preferences > Add-ons > CabCab Toolbox')
    if bpy.context.object and bpy.context.object.mode != 'OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    top = bpy.data.collections.get('Costume')
    if top:
        for c in [top, *top.children_recursive]:
            for o in list(c.objects): bpy.data.objects.remove(o)
        for c in list(top.children_recursive): bpy.data.collections.remove(c)
        bpy.data.collections.remove(top)
    for blk in (bpy.data.meshes, bpy.data.armatures):
        for d in list(blk):
            if d.users == 0: blk.remove(d)
    top = coll('Costume')
    b = open(GLB, 'rb').read(); jl = struct.unpack_from('<I', b, 12)[0]; J = json.loads(b[20:20 + jl])
    JN = [J['nodes'][n]['name'] for n in J['skins'][0]['joints']]
    man = json.load(open(os.path.join(C, 'costume.json'), encoding='utf8'))
    before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=GLB)
    new = [x for x in bpy.data.objects if x not in before]
    for x in new:
        if x.type == 'MESH': bpy.data.objects.remove(x)
    new = [x for x in bpy.data.objects if x not in before]
    rig_c = coll('cs_rig', top)
    for x in new:
        for uc in list(x.users_collection): uc.objects.unlink(x)
        rig_c.objects.link(x)
    root = next(x for x in new if x.type == 'EMPTY'); arm = next(x for x in new if x.type == 'ARMATURE')
    root.name = 'cs_root'; arm.name = 'cs_rig'
    for o in bpy.context.view_layer.objects[:]:
        if o is not None: o.select_set(False)
    bpy.context.view_layer.objects.active = arm; arm.select_set(True)
    bpy.ops.object.mode_set(mode='POSE'); bpy.ops.pose.select_all(action='SELECT'); bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode='OBJECT'); arm.select_set(False)
    fix_bones(arm)
    body = next(o for o in man['outfits'] if o['kind'] == 'body')
    bc = coll('cs_body', top)
    # body: one object, each segment its own island (welded inside the segment only), so a hidden segment leaves no gap
    chunks, offs, groups, acc = [], {}, {'_hidden': []}, 0
    for sg, p in body['parts'].items():
        d = part_data(rel(p), JN); chunks.append(d); offs[sg] = (acc, d[5])
        groups[f"seg_{sg}"] = list(range(acc, acc + len(d[0]))); acc += len(d[0])
    bob = make_object('base_body', chunks, body, bc, root, arm, groups)
    mk = bob.modifiers.new('cs_hide', 'MASK'); mk.vertex_group = '_hidden'; mk.invert_vertex_group = True
    bob.modifiers.new('Armature', 'ARMATURE').object = arm
    bob.shape_key_add(name='Basis')
    cfg = json.load(open(CFG, encoding='utf8')) if os.path.exists(CFG) else {}
    for o in [o for o in man['outfits'] if o['kind'] == 'clothes']:
        c = coll(f"set_{o['id']}", top); pcfg = cfg.get('sets', {}).get(o['id'], {}).get('parts', {})
        names = list(o['parts']) + [p for p, v in pcfg.items() if v.get('on') is False and p not in o['parts']]
        for part in names:
            path = os.path.join(C, f"{o['id']}_{part}.umsh")
            if not os.path.exists(path): continue
            ob = make_object(f"{o['id']}_{part}", [part_data(path, JN)], o, c, root, arm)
            ob.modifiers.new('Armature', 'ARMATURE').object = arm
            ob['cs_set'] = o['id']; ob['cs_part'] = part; ob['cs_on'] = part in o['parts']
            ob['cs_hides'] = ','.join((o.get('hides') or {}).get(part, pcfg.get(part, {}).get('hides', [])))
            set_p0(ob, (o.get('placed') or {}).get(part), pcfg.get(part, {}).get('edits'))
        best = {}
        for f in (o.get('shrink') or {}).values():
            d = json.load(open(rel(f), encoding='utf8'))
            for seg, e in d.items():
                if seg not in offs: continue
                o0, mp = offs[seg]
                for jj, vi in enumerate(e['i']):
                    v = e['d'][3 * jj:3 * jj + 3]; j = o0 + int(mp[vi])
                    if j not in best or math.hypot(*v) > math.hypot(*best[j]): best[j] = v
        if best:
            sk = bob.shape_key_add(name=f"shrink_{o['id']}", from_mix=False); sk.value = 0.0
            for j, v in best.items():
                p = sk.data[j].co; sk.data[j].co = (p.x - v[0], p.y - v[2], p.z + v[1])
    # root: feet on the floor, body centred (display only; game space = world - root location)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get(); e = bob.evaluated_get(dg); m = e.to_mesh()
    Z = min((e.matrix_world @ v.co).z for v in m.vertices); e.to_mesh_clear()
    h = arm.data.bones['MainCtrl'].head_local; root.location = (-h.x, -h.y, -Z)
    root['note'] = 'display offset only: game space = world - this location'
    sets = sorted(c.name[4:] for c in top.children if c.name.startswith('set_'))
    sc = bpy.context.scene
    sc.cs_set = sets[0] if sets else ''
    refresh(sc)
    return len(sets)


def set_items(self, context):
    top = bpy.data.collections.get('Costume')
    STATE['items'] = [(c.name[4:], c.name[4:], '') for c in sorted(top.children, key=lambda c: c.name) if c.name.startswith('set_')] if top else []
    return STATE['items'] or [('', '(chưa nạp)', '')]


def parts_of(sid):
    c = bpy.data.collections.get(f"set_{sid}")
    return sorted([o for o in c.objects if 'cs_part' in o], key=lambda o: o['cs_part']) if c else []


def refresh(scene, context=None):
    top = bpy.data.collections.get('Costume'); bob = bpy.data.objects.get('base_body')
    if not top or not bob: return
    sid = scene.cs_set; vl = bpy.context.view_layer.layer_collection.children.get('Costume')
    for c in top.children:
        if c.name.startswith('set_') and vl and c.name in vl.children: vl.children[c.name].hide_viewport = c.name != f"set_{sid}"
    hidden = set()
    for o in parts_of(sid):
        o.hide_set(not o['cs_on']); o.hide_render = not o['cs_on']
        if o['cs_on']: hidden |= {s for s in o['cs_hides'].split(',') if s}
    g = bob.vertex_groups['_hidden']; g.remove(list(range(len(bob.data.vertices))))
    for s in hidden:
        sg = bob.vertex_groups.get(f"seg_{s}")
        if sg: g.add([v.index for v in bob.data.vertices if any(x.group == sg.index for x in v.groups)], 1.0, 'REPLACE')
    if bob.data.shape_keys:
        for k in bob.data.shape_keys.key_blocks[1:]: k.value = 1.0 if k.name == f"shrink_{sid}" else 0.0
    bob.data.update()


def g2b(P):  # glTF -> Blender root, rows of points
    P = np.asarray(P, np.float64).reshape(-1, 3); return np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1)


def b2g(P):
    P = np.asarray(P, np.float64).reshape(-1, 3); return np.stack([P[:, 0], P[:, 2], -P[:, 1]], 1)


def set_p0(ob, placed, edits):
    """cs_p0 = where each vertex sits in the build before any studio placement (the fitted position): the screen
    position through the inverse of the placement the build applied; vertices the PM pulled are looked up in the
    saved edits (final -> key)."""
    me = ob.data; n = len(me.vertices)
    Y = np.empty(n * 3, np.float32); me.vertices.foreach_get('co', Y); Yg = b2g(Y)
    M = np.array(placed, np.float64).reshape(4, 4) if placed else np.eye(4)
    P0 = (np.linalg.inv(M) @ np.hstack([Yg, np.ones((n, 1))]).T).T[:, :3]
    if edits:
        F = np.array(edits['finals']).reshape(-1, 3); K = np.array(edits['keys']).reshape(-1, 3)
        grid = {}
        for i, f in enumerate(F): grid.setdefault(tuple(np.floor(f / 0.001).astype(int)), []).append(i)
        for v, y in enumerate(Yg):
            c = np.floor(y / 0.001).astype(int); best, bd = None, 5e-5
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for i in grid.get((c[0] + dx, c[1] + dy, c[2] + dz), ()):
                            d = float(np.abs(F[i] - y).max())
                            if d < bd: best, bd = i, d
            if best is not None: P0[v] = K[best]
    at = me.attributes.get('cs_p0') or me.attributes.new('cs_p0', 'FLOAT_VECTOR', 'POINT')
    at.data.foreach_set('vector', g2b(P0).astype(np.float32).reshape(-1))


def part_edit(o):
    """From the fitted positions (cs_p0) to what is on screen now: affine fit (object moves, Set Origin, rigid edits)
    plus the per-vertex rest when vertices were pulled one by one. Returns (row-major glTF 4x4, edits or None, max rest m)."""
    me = o.data; n = len(me.vertices)
    X = np.empty(n * 3, np.float32); me.attributes['cs_p0'].data.foreach_get('vector', X)
    Y = np.empty(n * 3, np.float32); me.vertices.foreach_get('co', Y)
    B = np.array(o.matrix_basis); Yb = Y.reshape(-1, 3) @ B[:3, :3].T + B[:3, 3]
    Xg, Yg = b2g(X), b2g(Yb)
    Xh = np.hstack([Xg, np.ones((n, 1))])
    if n >= 4:
        S, *_ = np.linalg.lstsq(Xh, Yg, rcond=None)
    else:
        S = np.vstack([np.eye(3), np.zeros((1, 3))])
    M = np.eye(4); M[:3, :] = S.T
    res = float(np.abs(Xh @ S - Yg).max()) if n else 0.0
    edits = {'keys': np.round(Xg, 6).reshape(-1).tolist(), 'finals': np.round(Yg, 6).reshape(-1).tolist()} if res > 1e-4 else None
    return np.round(M, 6).reshape(-1).tolist(), edits, res


def save_config():
    out = {'version': 2, 'note': 'written by CabCab Toolbox Costume Studio; matrix = row-major 4x4 in glTF rest space; '
           'edits = per-vertex positions (keys: fitted, finals: wanted) for parts pulled vertex by vertex', 'sets': {}}
    info = []
    for c in bpy.data.collections.get('Costume').children:
        if not c.name.startswith('set_'): continue
        for o in parts_of(c.name[4:]):
            M, edits, res = part_edit(o)
            e = {'on': bool(o['cs_on']), 'hides': [s for s in o['cs_hides'].split(',') if s], 'matrix': M}
            if edits: e['edits'] = edits; info.append(f"{o.name}: sửa từng đỉnh, lệch tối đa {res * 1000:.1f} mm so với dời/xoay/co giãn")
            out['sets'].setdefault(o['cs_set'], {'parts': {}})['parts'][o['cs_part']] = e
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    json.dump(out, open(CFG, 'w', encoding='utf8'))
    return info


class CS_OT_load(bpy.types.Operator):
    bl_idname = 'costume.load'; bl_label = 'Nạp từ game'
    def execute(self, context):
        n = load_from_game(); self.report({'INFO'}, f'Đã nạp {n} bộ'); return {'FINISHED'}


class CS_OT_toggle(bpy.types.Operator):
    bl_idname = 'costume.toggle'; bl_label = 'Bật / tắt'
    obj: bpy.props.StringProperty(); seg: bpy.props.StringProperty()
    def execute(self, context):
        o = bpy.data.objects[self.obj]
        if self.seg:
            h = [s for s in o['cs_hides'].split(',') if s]
            h = [s for s in h if s != self.seg] if self.seg in h else h + [self.seg]; o['cs_hides'] = ','.join(h)
        else: o['cs_on'] = not o['cs_on']
        refresh(context.scene); return {'FINISHED'}


class CS_OT_select(bpy.types.Operator):
    bl_idname = 'costume.select'; bl_label = 'Chọn'
    obj: bpy.props.StringProperty()
    def execute(self, context):
        for o in context.view_layer.objects: o.select_set(False)
        o = bpy.data.objects[self.obj]; o.hide_set(False); o.select_set(True); context.view_layer.objects.active = o
        return {'FINISHED'}


class CS_OT_reset(bpy.types.Operator):
    bl_idname = 'costume.reset'; bl_label = 'Về vị trí game'
    obj: bpy.props.StringProperty()
    def execute(self, context):
        o = bpy.data.objects[self.obj]; o.matrix_basis = Matrix.Identity(4)
        X = np.empty(len(o.data.vertices) * 3, np.float32); o.data.attributes['cs_orig'].data.foreach_get('vector', X)
        o.data.vertices.foreach_set('co', X); o.data.update(); return {'FINISHED'}


class CS_OT_save(bpy.types.Operator):
    bl_idname = 'costume.save'; bl_label = 'Lưu cấu hình'
    build: bpy.props.BoolProperty(default=False)
    def execute(self, context):
        warn = save_config()
        for w in warn: self.report({'INFO'}, w)
        if not self.build: self.report({'INFO'}, f'Đã lưu {CFG}'); return {'FINISHED'}
        if STATE['build'] and STATE['build'].poll() is None: self.report({'WARNING'}, 'Đang build'); return {'CANCELLED'}
        STATE['log'] = os.path.join(os.path.dirname(CFG), '_studio-build.log')
        STATE['build'] = subprocess.Popen(['cmd', '/c', BUILD_BAT], stdout=open(STATE['log'], 'w', encoding='utf8'), stderr=subprocess.STDOUT, cwd=REPO)
        STATE['t0'] = time.time(); bpy.app.timers.register(poll_build, first_interval=5)
        self.report({'INFO'}, 'Đang build game, xong sẽ tự nạp lại'); return {'FINISHED'}


def poll_build():
    p = STATE['build']
    if p is None: return None
    if p.poll() is None: return 5
    STATE['done'] = f"build {'xong' if p.returncode == 0 else 'LỖI ' + str(p.returncode)} sau {time.time() - STATE['t0']:.0f} s"
    if p.returncode == 0:
        keep = bpy.context.scene.cs_set; load_from_game(); bpy.context.scene.cs_set = keep; refresh(bpy.context.scene)
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas: a.tag_redraw()
    return None


class CS_PT_panel(bpy.types.Panel):
    bl_label = 'Costume'; bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = 'CabCab'
    def draw(self, context):
        L = self.layout; sc = context.scene
        L.operator('costume.load', icon='IMPORT')
        if not bpy.data.objects.get('base_body'): return
        L.prop(sc, 'cs_set', text='Bộ')
        for o in parts_of(sc.cs_set):
            box = L.box(); r = box.row(align=True)
            r.operator('costume.toggle', text='', icon='HIDE_OFF' if o['cs_on'] else 'HIDE_ON', depress=bool(o['cs_on'])).obj = o.name
            r.operator('costume.select', text=o['cs_part']).obj = o.name
            r.operator('costume.reset', text='', icon='LOOP_BACK').obj = o.name
            r = box.row(align=True); r.label(text='Ẩn thân:')
            h = o['cs_hides'].split(',')
            g = box.grid_flow(columns=4, align=True)
            for s in SEGS:
                op = g.operator('costume.toggle', text=s, depress=s in h); op.obj = o.name; op.seg = s
        L.separator()
        r = L.row(align=True)
        r.operator('costume.save', text='Lưu cấu hình', icon='FILE_TICK').build = False
        r.operator('costume.save', text='Lưu + build game', icon='PLAY').build = True
        p = STATE['build']
        if p is not None: L.label(text='Đang build...' if p.poll() is None else STATE.get('done', ''))
        L.label(text=os.path.basename(CFG))


CLASSES = (CS_OT_load, CS_OT_toggle, CS_OT_select, CS_OT_reset, CS_OT_save, CS_PT_panel)


class CABCAB_PG_costume(bpy.types.PropertyGroup):
    repo: bpy.props.StringProperty(name="Game repo", subtype='DIR_PATH',
                                   default="", description="Folder of the game repo (has public/reskin/costume/costume.json)")
    build_bat: bpy.props.StringProperty(name="Build .bat", subtype='FILE_PATH', default="",
                                        description="Empty = <repo>/../../env/run-build.bat")


SETTINGS = CABCAB_PG_costume


def draw_prefs(layout, s):
    layout.prop(s, "repo"); layout.prop(s, "build_bat")


def register():
    from .. import settings
    s = settings("costume_studio")
    if s: configure(bpy.path.abspath(s.repo), bpy.path.abspath(s.build_bat) if s.build_bat else None)
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.cs_set = bpy.props.EnumProperty(name='Bộ', items=set_items, update=refresh)


def unregister():
    del bpy.types.Scene.cs_set
    for c in reversed(CLASSES): bpy.utils.unregister_class(c)
