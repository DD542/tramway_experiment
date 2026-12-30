"""Fonctions communes : collections, maillages, matériaux, courbes d'animation."""
import math
import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

from . import config as C


# ---------------------------------------------------------------- scène
def get_scene():
    return bpy.data.scenes.get(C.SCENE)


def collection(name, parent=None):
    name = C.PREFIX + name
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        (parent or get_scene().collection).children.link(col)
    return col


def clear_collection(col):
    """Supprime les objets d'une collection, et leurs données devenues inutiles."""
    for child in list(col.children):
        clear_collection(child)
        bpy.data.collections.remove(child)
    for ob in list(col.objects):
        data, action = ob.data, ob.animation_data and ob.animation_data.action
        bpy.data.objects.remove(ob, do_unlink=True)
        if action and action.users == 0:
            bpy.data.actions.remove(action)
        if data and data.users == 0:
            bpy.data.batch_remove([data])
    for ng in [g for g in bpy.data.node_groups if g.name.startswith(C.PREFIX) and g.users == 0]:
        bpy.data.node_groups.remove(ng)


def obj(name, data, col, parent=None, loc=None):
    ob = bpy.data.objects.new(C.PREFIX + name, data)
    col.objects.link(ob)
    if parent:
        ob.parent = parent
    if loc is not None:
        ob.location = loc
    return ob


# ---------------------------------------------------------------- maillages
class MeshBuilder:
    """Accumule des primitives, avec un matériau par primitive."""

    def __init__(self):
        self.v, self.f, self.m, self.n = [], [], [], 0

    def add(self, verts, faces, mat=0):
        self.v.extend(tuple(p) for p in verts)
        self.f.extend(tuple(i + self.n for i in f) for f in faces)
        self.m.extend([mat] * len(faces))
        self.n += len(verts)

    def box(self, center, size, mat=0, rot=None):
        h = Vector(size) / 2
        pts = [Vector((x * h.x, y * h.y, z * h.z))
               for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        if rot is not None:
            pts = [rot @ p for p in pts]
        c = Vector(center)
        self.add([p + c for p in pts],
                 [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
                  (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat)

    def tube(self, p0, p1, r0, r1=None, mat=0, seg=16, caps=True):
        r1 = r0 if r1 is None else r1
        p0, p1 = Vector(p0), Vector(p1)
        q = (p1 - p0).to_track_quat('Z', 'Y')
        ring = [Vector((math.cos(a), math.sin(a), 0))
                for a in (2 * math.pi * i / seg for i in range(seg))]
        vs = [p0 + q @ (r * r0) for r in ring] + [p1 + q @ (r * r1) for r in ring]
        fs = [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]
        if caps:
            fs += [tuple(reversed(range(seg))), tuple(range(seg, 2 * seg))]
        self.add(vs, fs, mat)

    def capsule(self, p0, r0, p1, r1, mat=0, seg=16, rings=6, scale=(1, 1, 1)):
        """Capsule conique ; scale aplatit la section dans les axes du monde."""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        q = d.to_track_quat('Z', 'Y') if d.length > 1e-6 else Matrix.Identity(3).to_quaternion()
        s = Vector(scale)
        vs, rows = [], []
        for c, r, lo, hi in ((p0, r0, -math.pi / 2, 0), (p1, r1, 0, math.pi / 2)):
            for k in range(rings + 1):
                a = lo + (hi - lo) * k / rings
                row = []
                for i in range(seg):
                    t = 2 * math.pi * i / seg
                    o = q @ Vector((math.cos(a) * math.cos(t), math.cos(a) * math.sin(t), math.sin(a)))
                    row.append(len(vs))
                    vs.append(c + Vector((o.x * s.x, o.y * s.y, o.z * s.z)) * r)
                rows.append(row)
        fs = [(a[i], a[(i + 1) % seg], b[(i + 1) % seg], b[i])
              for a, b in zip(rows, rows[1:]) for i in range(seg)]
        fs += [tuple(reversed(rows[0])), tuple(rows[-1])]
        self.add(vs, fs, mat)

    def ellipsoid(self, c, r, mat=0, seg=24, rings=10):
        self.capsule(c, 1.0, c, 1.0, mat, seg, rings, r)

    def sweep(self, profile, frames, mat=0, closed=True, caps=True):
        """Extrude un profil (y, z) le long d'une liste de (position, cap)."""
        n = len(profile)
        vs = []
        for pos, heading in frames:
            nx, ny = -math.sin(heading), math.cos(heading)
            vs += [(pos[0] + nx * y, pos[1] + ny * y, pos[2] + z) for y, z in profile]
        cnt = n if closed else n - 1
        fs = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i)
              for k in range(len(frames) - 1) for i in range(cnt)]
        if closed and caps:
            last = (len(frames) - 1) * n
            fs += [tuple(reversed(range(n))), tuple(last + i for i in range(n))]
        self.add(vs, fs, mat)

    def mesh(self, name, materials=(), smooth=None, fix_normals=True):
        me = bpy.data.meshes.new(C.PREFIX + name)
        me.from_pydata(self.v, [], self.f)
        for m in materials:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.m)
        if fix_normals:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(me)
            bm.free()
        if smooth is not None:
            me.shade_smooth()
            me.set_sharp_from_angle(angle=math.radians(smooth))
        me.update()
        return me


def merged(name, col, models, pos, scale, yaw, tilt=None, mat=None, render=False):
    """Copies réunies en un seul maillage statique : bien plus fluide que des instances dans l'aperçu EEVEE."""
    n, V, F, base = len(pos), [], [], 0
    pick = np.arange(n) % len(models)
    tilt = np.zeros((n, 2)) if tilt is None else tilt
    cx, sx, cy, sy = np.cos(tilt[:, 0]), np.sin(tilt[:, 0]), np.cos(tilt[:, 1]), np.sin(tilt[:, 1])
    cz, sz = np.cos(yaw), np.sin(yaw)
    R = np.empty((n, 3, 3))                                               # Rz Ry Rx
    R[:, 0] = np.stack([cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx], 1)
    R[:, 1] = np.stack([sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx], 1)
    R[:, 2] = np.stack([-sy, cy * sx, cy * cx], 1)
    R *= np.asarray(scale)[:, None, None]
    for k, (v, f) in enumerate(models):
        q = np.flatnonzero(pick == k)
        V.append((np.einsum('nij,vj->nvi', R[q], v) + np.asarray(pos)[q][:, None]).reshape(-1, 3))
        F.append((f[None] + (np.arange(len(q)) * len(v) + base)[:, None, None]).reshape(-1, f.shape[1]))
        base += len(q) * len(v)
    V, F = np.concatenate(V), np.concatenate(F)
    me = bpy.data.meshes.new(C.PREFIX + name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, F.shape[1], dtype=np.int32))
    me.update(calc_edges=True)
    if mat:
        me.materials.append(mat)
    ob = obj(name, me, col)
    ob.hide_render = not render
    ob.hide_select = True
    return ob


def _bsdf(mat):
    return next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def upright(mat, k=.75):
    """Normale proche de la verticale : l'herbe et les feuilles s'éclairent sans scintiller."""
    nt = mat.node_tree
    if "Verticale" in nt.nodes:
        return mat
    ge, mx, no = nt.nodes.new("ShaderNodeNewGeometry"), nt.nodes.new("ShaderNodeMix"), nt.nodes.new("ShaderNodeVectorMath")
    mx.name, mx.data_type, no.operation = "Verticale", 'VECTOR', 'NORMALIZE'
    mx.inputs[0].default_value = k
    mx.inputs[5].default_value = (0, 0, 1)
    nt.links.new(ge.outputs["Normal"], mx.inputs[4])
    nt.links.new(mx.outputs[1], no.inputs[0])
    nt.links.new(no.outputs[0], _bsdf(mat).inputs["Normal"])
    b = _bsdf(mat)
    b.inputs["Specular IOR Level"].default_value = .08
    # feuilles minces : la lumière passe au travers, sinon l'herbe est noire à contre-jour
    tr, ms = nt.nodes.new("ShaderNodeBsdfTranslucent"), nt.nodes.new("ShaderNodeMixShader")
    ms.inputs[0].default_value = .5
    src = b.inputs["Base Color"]
    if src.links:
        nt.links.new(src.links[0].from_socket, tr.inputs["Color"])
    else:
        tr.inputs["Color"].default_value = src.default_value
    out = b.outputs[0].links[0].to_socket
    nt.links.new(b.outputs[0], ms.inputs[1])
    nt.links.new(tr.outputs[0], ms.inputs[2])
    nt.links.new(ms.outputs[0], out)
    return mat


def haze(mat, full=620., amount=.50):
    """Perspective atmosphérique : les lointains se fondent dans le ciel, sans volume ni grain."""
    nt = mat.node_tree
    if "Brume" in nt.nodes:
        return mat
    out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
    cam, mr = nt.nodes.new("ShaderNodeCameraData"), nt.nodes.new("ShaderNodeMapRange")
    lp, mu = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMath")
    em, mx = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeMixShader")
    mx.name, mu.operation = "Brume", 'MULTIPLY'
    mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 20., full
    mr.inputs["To Max"].default_value = amount
    em.inputs[0].default_value = (*C.HAZE, 1)
    nt.links.new(cam.outputs["View Distance"], mr.inputs["Value"])
    nt.links.new(mr.outputs[0], mu.inputs[0])
    nt.links.new(lp.outputs["Is Camera Ray"], mu.inputs[1])
    nt.links.new(mu.outputs[0], mx.inputs[0])
    nt.links.new(out.inputs[0].links[0].from_socket, mx.inputs[1])
    nt.links.new(em.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs[0])
    return mat


def _scatter_tree(model):
    """Groupe de nœuds : une copie de l'objet modèle sur chaque point, orientée par ses attributs."""
    ng = bpy.data.node_groups.new(model.name + "_semis", 'GeometryNodeTree')
    ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    new, link = ng.nodes.new, ng.links.new
    gi, go = new("NodeGroupInput"), new("NodeGroupOutput")
    ip, oi = new("GeometryNodeInstanceOnPoints"), new("GeometryNodeObjectInfo")
    oi.inputs["Object"].default_value = model
    link(gi.outputs[0], ip.inputs["Points"])
    link(oi.outputs["Geometry"], ip.inputs["Instance"])
    for name in ("Rotation", "Scale"):
        at = new("GeometryNodeInputNamedAttribute")
        at.data_type = 'FLOAT_VECTOR'
        at.inputs["Name"].default_value = "i_" + name
        link(at.outputs["Attribute"], ip.inputs[name])
    link(ip.outputs[0], go.inputs[0])
    return ng


def instancer(name, col, child_mesh, pos, scale, yaw, normal_tilt=None, viewport=True):
    """Sème child_mesh par instances : léger en mémoire, compatible Cycles et EEVEE."""
    n = len(pos)
    if n == 0:
        return None
    model = obj(name + "_modele", child_mesh, col)
    model.hide_viewport = model.hide_render = True
    me = bpy.data.meshes.new(C.PREFIX + name + "_pts")
    me.vertices.add(n)
    me.vertices.foreach_set("co", np.asarray(pos, float).ravel())
    rot = np.column_stack([normal_tilt if normal_tilt is not None else np.zeros((n, 2)), yaw])
    for key, val in (("i_Rotation", rot), ("i_Scale", np.repeat(np.asarray(scale)[:, None], 3, 1))):
        me.attributes.new(key, 'FLOAT_VECTOR', 'POINT').data.foreach_set("vector", val.ravel())
    ob = obj(name, me, col)
    ob.modifiers.new("Semis", 'NODES').node_group = _scatter_tree(model)
    ob.hide_viewport = not viewport
    return ob


# ---------------------------------------------------------------- matériaux
def material(name, color=(.5, .5, .5), rough=.5, metal=0., noise=None, bump=0.,
             bump_scale=40., color2=None, detail=6., stretch=None, coat=0.,
             emission=None, strength=0., alpha=1., subsurface=0., rough_var=0., sheen=0.):
    """Matériau PBR procédural (Principled BSDF) ; réutilisé s'il existe déjà."""
    full = C.PREFIX + name
    old = bpy.data.materials.get(full)
    if old:
        return old
    mat = bpy.data.materials.new(full)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs[0], out.inputs[0])
    i = b.inputs
    i["Base Color"].default_value = (*color, 1)
    i["Roughness"].default_value = rough
    i["Metallic"].default_value = metal
    i["Coat Weight"].default_value = coat
    i["Coat Roughness"].default_value = .08
    i["Alpha"].default_value = alpha
    i["Sheen Weight"].default_value = sheen
    if subsurface:
        i["Subsurface Weight"].default_value = subsurface
        i["Subsurface Radius"].default_value = (1., .35, .2)
        i["Subsurface Scale"].default_value = .012
    if emission:
        i["Emission Color"].default_value = (*emission, 1)
        i["Emission Strength"].default_value = strength

    def noise_node(scale):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        if stretch:
            mp.inputs["Scale"].default_value = stretch
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = scale
        nz.inputs["Detail"].default_value = detail
        nt.links.new(tc.outputs["Object"], mp.inputs[0])
        nt.links.new(mp.outputs[0], nz.inputs["Vector"])
        return nz

    if color2 is not None:
        nz = noise_node(noise or 5.)
        rp = nt.nodes.new("ShaderNodeValToRGB")
        rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = .35, .65
        rp.color_ramp.elements[0].color = (*color, 1)
        rp.color_ramp.elements[1].color = (*color2, 1)
        nt.links.new(nz.outputs[0], rp.inputs[0])
        nt.links.new(rp.outputs[0], i["Base Color"])
        if rough_var:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.inputs["To Min"].default_value = max(0, rough - rough_var)
            mr.inputs["To Max"].default_value = min(1, rough + rough_var)
            nt.links.new(nz.outputs[0], mr.inputs[0])
            nt.links.new(mr.outputs[0], i["Roughness"])
    if bump:
        nb = noise_node(bump_scale)
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = min(1., bump * 10)
        bp.inputs["Distance"].default_value = bump
        nt.links.new(nb.outputs[0], bp.inputs["Height"])
        nt.links.new(bp.outputs[0], i["Normal"])
    return mat


# ---------------------------------------------------------------- animation
def clear_anim(idb):
    ad = idb.animation_data
    if ad:
        act = ad.action
        idb.animation_data_clear()
        if act and act.users == 0:
            bpy.data.actions.remove(act)


def write_curve(idb, path, index, frames, values, interp='LINEAR', group=None):
    """Écrit une courbe complète en un seul appel (bien plus rapide que keyframe_insert)."""
    if idb.animation_data is None:
        idb.animation_data_create()
    ad = idb.animation_data
    if ad.action is None:
        ad.action = bpy.data.actions.new(C.PREFIX + idb.name + "_action")
    fc = ad.action.fcurve_ensure_for_datablock(idb, path, index=index)
    fc.keyframe_points.clear()
    n = len(frames)
    fc.keyframe_points.add(n)
    co = np.empty(2 * n)
    co[0::2], co[1::2] = frames, values
    fc.keyframe_points.foreach_set("co", co)
    code = {'CONSTANT': 0, 'LINEAR': 1, 'BEZIER': 2}[interp]
    fc.keyframe_points.foreach_set("interpolation", [code] * n)
    fc.update()
    return fc


def write_vector(idb, path, frames, values, interp='LINEAR'):
    values = np.asarray(values, float)
    for k in range(values.shape[1]):
        write_curve(idb, path, k, frames, values[:, k], interp)


def smooth(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / max(1e-9, b - a), 0, 1)
    return t * t * (3 - 2 * t)
