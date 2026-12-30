"""Personnages procéduraux : modelage, squelette, expression, gestes.

Repère de modelage : adulte de 1,75 m, face vers -Y, gauche du corps vers +X.
Un personnage est décrit par un simple dictionnaire (voir scenarios.person).
"""
import math
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, noise
from mathutils.bvhtree import BVHTree

from . import config as C
from .railway import DECIDER_POS, MAIN, SIDE, grip, path
from .utils import (MeshBuilder, clear_anim, clear_collection, collection, get_scene, material, obj,
                    write_curve, write_vector)

SKINS = [(.44, .235, .150), (.33, .165, .095), (.50, .290, .200), (.115, .052, .029), (.38, .205, .120), (.20, .098, .054)]
HAIRS = [(.022, .014, .010), (.09, .045, .02), (.26, .16, .07), (.012, .010, .010), (.42, .41, .39), (.14, .055, .025)]
PLACES = [(0., .05), (1.15, -.62), (1.35, .68), (2.55, .02), (2.95, -.92), (3.2, .95), (4.2, -.35), (4.5, .5),
          (5.6, 0.), (5.9, -.9)]

J = {"pelvis": (0, 0, .95), "spine": (0, 0, 1.08), "chest": (0, .01, 1.25), "neck": (0, .015, 1.46),
     "head": (0, .01, 1.53), "top": (0, .01, 1.75)}
for _s, _n in ((1, "L"), (-1, "R")):
    J.update({"arm" + _n: (.172 * _s, .01, 1.392), "fore" + _n: (.300 * _s, .02, 1.157),
              "hand" + _n: (.385 * _s, -.02, .930), "tip" + _n: (.425 * _s, -.045, .765),
              "thigh" + _n: (.090 * _s, 0, .92), "shin" + _n: (.100 * _s, -.012, .50),
              "foot" + _n: (.105 * _s, .012, .09), "toe" + _n: (.118 * _s, -.15, .03)})
#        nom, parent, fin, rayon d'influence
BONES = [("pelvis", None, "spine", .13), ("spine", "pelvis", "chest", .14), ("chest", "spine", "neck", .15),
         ("neck", "chest", "head", .06), ("head", "neck", "top", .11)]
for _n in "LR":
    BONES += [("arm" + _n, "chest", "fore" + _n, .058), ("fore" + _n, "arm" + _n, "hand" + _n, .045),
              ("hand" + _n, "fore" + _n, "tip" + _n, .05), ("thigh" + _n, "pelvis", "shin" + _n, .088),
              ("shin" + _n, "thigh" + _n, "foot" + _n, .062), ("foot" + _n, "shin" + _n, "toe" + _n, .055)]
_CACHE = {}


# ---------------------------------------------------------------- modelage
def _fuse(mb, voxel, iterations):
    """Union lisse des volumes : remaillage par voxels puis lissage."""
    scene = get_scene()
    tmp = bpy.data.objects.new("_tmp", mb.mesh("_tmp", fix_normals=False))
    scene.collection.objects.link(tmp)
    r = tmp.modifiers.new("r", 'REMESH')
    r.mode, r.voxel_size = 'VOXEL', voxel
    s = tmp.modifiers.new("s", 'SMOOTH')
    s.factor, s.iterations = .5, iterations
    vl = scene.view_layers[0]
    vl.update()
    ev = tmp.evaluated_get(vl.depsgraph)
    me = ev.to_mesh()
    v = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    f = [tuple(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    data = tmp.data
    bpy.data.objects.remove(tmp)
    bpy.data.meshes.remove(data)
    return v.reshape(-1, 3), f


def _gauss(v, c, r):
    return np.exp(-(((v - np.array(c)) / np.array(r)) ** 2).sum(1))


def _head(sex, age):
    F, kid, old = sex == "F", age == "CHILD", age == "ELDER"
    mb = MeshBuilder()
    e = mb.ellipsoid
    e((0, .014, 1.662), (.0755, .094, .087))
    e((0, -.024, 1.616), (.062 if F else .065, .066, .076))
    e((0, -.034, 1.570), (.049 if F else .056, .050, .044))
    e((0, -.068, 1.545), (.020 if F else .027, .020, .017))
    for s in (-1, 1):
        e((s * .036, -.046, 1.602), (.026, .032, .027))                       # joues
        mb.capsule((s * .010, -.080, 1.652), .012, (s * .040, -.066, 1.650), .012)
        mb.capsule((s * .040, .045, 1.55), .012, (s * .018, -.022, 1.445), .011)
    nl = .6 if kid else (.85 if F else 1.)
    mb.capsule((0, -.082, 1.640), .010, (0, -.086 - .018 * nl, 1.600), .0125)
    e((0, -.078, 1.566), (.030, .016, .019))                                  # bouche, volume
    mb.capsule((0, .020, 1.36), .058 if not F else .049, (0, .014, 1.56), .054 if not F else .046)
    v, f = _fuse(mb, .0036, 16)
    # détails ajoutés après le lissage, sinon ils s'effacent
    for s in (-1, 1):
        v[:, 1] -= .0042 * nl * _gauss(v, (s * .0115, -.098, 1.592), (.0065, .02, .0065))      # ailes du nez
        v[:, 1] += .0016 * _gauss(v, (s * .0205, -.090, 1.580), (.004, .03, .011))             # sillon
    v[:, 1] -= .0040 * nl * _gauss(v, (0, -.105, 1.596), (.008, .02, .008))
    v[:, 1] += .0020 * _gauss(v, (0, -.09, 1.551), (.016, .03, .0045))
    v[:, 1] += .0012 * _gauss(v, (0, -.09, 1.577), (.0035, .03, .006))
    bvh = BVHTree.FromPolygons([Vector(p) for p in v], f)

    def surf(x, z):
        h = bvh.ray_cast(Vector((x, -.5, z)), Vector((0, 1, 0)))[0]
        return h.y if h else -.08

    eyes = [(s * .0315, surf(s * .0315, 1.629) + .0112, 1.629) for s in (-1, 1)]
    for c in eyes:
        v[:, 1] += .0125 * _gauss(v, (c[0], c[1] - .01, c[2]), (.0165, .03, .0100))
    if old:
        for s in (-1, 1):                                                     # joues creusées, poches
            v[:, 1] += .005 * _gauss(v, (s * .040, -.070, 1.578), (.012, .04, .016))
            v[:, 1] += .0025 * _gauss(v, (s * .028, -.085, 1.580), (.004, .03, .014))
            v[:, 1] += .0015 * _gauss(v, (s * .032, -.085, 1.612), (.014, .03, .003))
        for z in (1.668, 1.678):
            v[:, 1] += .0010 * np.exp(-((v[:, 2] - z) / .0018) ** 2) * (v[:, 1] < -.04)
    return v, f, surf, eyes


def _ears():
    out = []
    for s in (-1, 1):
        mb = MeshBuilder()
        rim = [(.000, 1.600), (.006, 1.612), (.014, 1.628), (.016, 1.640), (.010, 1.648), (-.001, 1.645), (-.006, 1.634)]
        for (y0, z0), (y1, z1) in zip(rim, rim[1:]):                          # hélix
            mb.capsule((s * (.0775 + max(0, y0) * .5), y0 + .006, z0), .0036, (s * (.0775 + max(0, y1) * .5), y1 + .006, z1), .0036, 0, 10, 4)
        mb.capsule((s * .074, .010, 1.606), .0065, (s * .075, .011, 1.636), .0085, 0, 12, 4, (.5, 1.2, 1))
        mb.ellipsoid((s * .0745, .0045, 1.600), (.0036, .0065, .0075))
        out.append(_fuse(mb, .0022, 4))
    return out


def _face(surf, eyes, worry, sex, age):
    """Yeux, paupières, sourcils, lèvres. Topologie constante pour la clé de forme."""
    mb = MeshBuilder()
    R = .0122
    WHITE, IRIS, PUPIL, SKIN, HAIR, LIP, DARK = 4, 5, 6, 0, 3, 7, 8

    def patch(c, r, a0, a1, e0, e1, mat, na=14, ne=7):
        vs = []
        for i in range(ne + 1):
            el = math.radians(e0 + (e1 - e0) * i / ne)
            for j in range(na + 1):
                a = math.radians(a0 + (a1 - a0) * j / na)
                el2 = el * (math.cos(a) ** .5 if math.cos(a) > 0 else 0) if i == 0 else el
                vs.append((c[0] + r * math.sin(a), c[1] - r * math.cos(a) * math.cos(el2),
                           c[2] + r * math.cos(a) * math.sin(el2)))
        n = na + 1
        mb.add(vs, [(i * n + j, i * n + j + 1, (i + 1) * n + j + 1, (i + 1) * n + j)
                    for i in range(ne) for j in range(na)], mat)

    def disc(c, r, ang, mat, seg=20):
        vs = [(c[0], c[1] - r, c[2])]
        for k in range(1, 4):
            t = math.radians(ang * k / 3)
            vs += [(c[0] + r * math.sin(t) * math.cos(p), c[1] - r * math.cos(t), c[2] + r * math.sin(t) * math.sin(p))
                   for p in (2 * math.pi * i / seg for i in range(seg))]
        fs = [(0, 1 + i, 1 + (i + 1) % seg) for i in range(seg)]
        for k in range(2):
            a, b = 1 + k * seg, 1 + (k + 1) * seg
            fs += [(a + i, b + i, b + (i + 1) % seg, a + (i + 1) % seg) for i in range(seg)]
        mb.add(vs, fs, mat)

    for c in eyes:
        mb.ellipsoid(c, (R, R, R), WHITE, 20, 8)
        disc(c, R + .0003, 29, IRIS)
        disc(c, R + .0006, 13, PUPIL)
        patch(c, R + .0011, -88, 88, 17 + 7 * worry, 125, SKIN)              # paupière supérieure
        patch(c, R + .0011, -88, 88, -21 - 4 * worry, -125, SKIN)
        patch(c, R + .0016, -80, 80, 16.5 + 7 * worry, 20 + 7 * worry, HAIR, ne=2)   # ligne des cils
    th = .0024 if sex == "F" else .0034
    for s in (-1, 1):                                                         # sourcils : pointe interne relevée
        pts = []
        for t in np.linspace(0, 1, 7):
            x = .014 + .036 * t
            z = 1.6485 + .0045 * math.sin(t * 2.4) + worry * (.0085 * (1 - t) ** 1.5 - .0035 * t)
            pts.append(Vector((s * (x - .003 * worry * (1 - t)), surf(s * x, z) - .0006, z)))
        rng = np.random.default_rng(11)
        for _ in range(170):                                                   # poils individuels
            t = rng.uniform(0, .93)
            k = min(5, int(t * 6))
            c = pts[k].lerp(pts[k + 1], t * 6 - k)
            c = c + Vector((0, 0, rng.uniform(-1, 1) * th * (1.1 - .7 * t)))
            up = .70 - 1.1 * t + rng.normal(0, .12)
            q = c + Vector((s * math.cos(up), -.10, math.sin(up))) * rng.uniform(.0035, .0062)
            q.y = min(q.y, surf(q.x, q.z) - .0004)
            mb.tube(c, q, .00026, .00008, HAIR, 4, caps=False)
    # lèvres : anneau à section ronde, ouverture et commissures pilotées par l'inquiétude
    seg, rs, vs = 28, 8, []
    w, o = .0235 - .0020 * worry, .0010 + .0034 * worry
    cz = 1.5655
    ring = []
    for i in range(seg):
        p = 2 * math.pi * i / seg
        x = w * math.cos(p)
        z = cz + o * math.sin(p) - worry * .0050 * abs(math.cos(p)) ** 3
        ring.append((x, z, p))
    for x, z, p in ring:
        full = (.0040 if math.sin(p) < 0 else .0030) * (.25 + .75 * abs(math.sin(p)) ** .6)
        y = surf(x, cz) + .0016
        up = 1 if math.sin(p) >= 0 else -1
        for k in range(rs):
            q = 2 * math.pi * k / rs
            vs.append((x, y - full * math.cos(q) * .85, z + up * full * (.8 + math.sin(q))))
    mb.add(vs, [(i * rs + k, i * rs + (k + 1) % rs, ((i + 1) % seg) * rs + (k + 1) % rs, ((i + 1) % seg) * rs + k)
                for i in range(seg) for k in range(rs)], LIP)
    inner = [(x, surf(x, cz) - .0002 + .0012 * worry, z) for x, z, _ in ring]
    mb.add([(0, surf(0, cz) + .0085 * worry, cz)] + inner, [(0, 1 + i, 1 + (i + 1) % seg) for i in range(seg)], DARK)
    return mb


def _hairline(v, age):
    """Distance signée à la lisière des cheveux, positive sur le cuir chevelu."""
    x, y, z = v[:, 0], v[:, 1], v[:, 2]
    front = 1.698 - .012 * (np.abs(x) / .05) ** 2 + (.012 if age == "ELDER" else 0)
    side = np.interp(y, [-.050, -.030, -.012, .024, .036, .070, .11], [1.688, 1.668, 1.640, 1.656, 1.600, 1.565, 1.555])
    return z - np.where(y < -.050, front, side)


def _scalp(v, f, age):
    """Fine coque teintée sous les mèches."""
    h = _hairline(v, age)
    faces = [p for p in f if all(h[i] > .002 for i in p)]
    used = np.unique([i for p in faces for i in p])
    remap = {int(o): k for k, o in enumerate(used)}
    c = np.array((0, .012, 1.64))
    n = (v - c) / np.linalg.norm(v - c, axis=1)[:, None]
    hv = v + n * (.0022 * np.clip(h / .015, 0, 1) - .0004)[:, None]
    return hv[used], [tuple(remap[i] for i in p) for p in faces]


def _strands(v, f, style, age, sex):
    """Mèches (n, points, 3) peignées et posées hors du crâne."""
    rng = np.random.default_rng(5)
    h = _hairline(v, age)
    tri = np.array([p[:3] for p in f])
    ok = tri[(h[tri] > 0).all(1)]
    n = {"LONG": 9000, "BUN": 7500, "SHORT": 11000, "CROP": 13000}[style]
    n = int(n * (.55 if age == "ELDER" else 1))
    t = ok[rng.integers(0, len(ok), n)]
    w = rng.dirichlet((1, 1, 1), n)
    p = (v[t] * w[:, :, None]).sum(1)
    c0, rad = np.array((0, .014, 1.655)), np.array((.0775, .096, .094))
    nor = (p - c0) / rad ** 2
    nor /= np.linalg.norm(nor, axis=1)[:, None]
    hh = h[t].mean(1)
    clump = np.stack([np.sin(p[:, 0] * 190 + p[:, 2] * 70), np.sin(p[:, 1] * 170 + p[:, 0] * 60),
                      np.sin(p[:, 2] * 180 + p[:, 1] * 90)], 1)
    jit = rng.normal(0, 1, (n, 3))
    sx = np.where(np.abs(p[:, 0] - .012) < .002, rng.choice((-1, 1), n), np.sign(p[:, 0] - .012))   # raie
    if style == "CROP":
        K, L = 3, np.full(n, .0055)
        d = nor + jit * .25
    elif style == "SHORT":
        K = 7
        top = np.clip((p[:, 2] - 1.675) / .05, 0, 1)
        L = (.011 + .034 * top) * np.clip(hh / .02, .45, 1) * rng.uniform(.7, 1.1, n) * (1.25 if sex == "F" else 1)
        comb = np.stack([sx * .55, -.25 - .55 * top, -.75 + .65 * top], 1)
        d = nor * (.18 + .22 * top)[:, None] + comb + clump * .22 + jit * .10
    elif style == "LONG":
        K = 26
        L = np.maximum(.05, (p[:, 2] - 1.415) * 1.12 + .02) * rng.uniform(.86, 1.05, n)
        d = np.stack([sx * .65, .50 + 0 * sx, -.10 + 0 * sx], 1) + nor * .08 + clump * .10 + jit * .05
    else:
        K = 9
        goal = np.array((0, .112, 1.690))
        L = np.linalg.norm(goal - p, axis=1) * 1.18
        d = goal - p + jit * .004
    d /= np.linalg.norm(d, axis=1)[:, None]
    out = np.empty((n, K, 3))

    p = p + nor * .0030                                                       # racines au-dessus de la coque
    out[:, 0] = p
    q = p.copy()
    step = (L / (K - 1))[:, None]
    lift = rng.uniform(.0015, {"SHORT": .010, "LONG": .0085}.get(style, .005), n)
    for k in range(1, K):
        u = k / (K - 1)
        q = q + d * step
        r = (q - c0) / (rad + (lift * min(1, u * 3))[:, None])
        m = np.linalg.norm(r, axis=1)
        push = (m < 1) & (q[:, 2] > 1.60)
        q[push] = (c0 + (q - c0) / np.maximum(m, 1e-6)[:, None])[push]
        if style == "LONG":
            low = q[:, 2] < 1.62                                              # retombe derrière les oreilles et sur la nuque
            q[low, 1] = np.maximum(q[low, 1], .012 + .02 * u)
            rr = np.hypot(q[:, 0], (q[:, 1] - .014))
            rmin = .068 + lift * 1.6
            fix = low & (rr < rmin)
            q[fix, 0] *= (rmin / rr)[fix]
            d = d * .74 + np.array((0, .035, -.36)) - np.stack([sx * .05, 0 * sx, 0 * sx], 1) + clump * .035 + jit * .02
        elif style == "SHORT":
            d = d + np.array((0, 0, -.10)) + clump * .06
        elif style == "BUN":
            d = goal - q + jit * .003
        d = d / (np.linalg.norm(d, axis=1)[:, None] + 1e-9)
        out[:, k] = q
    if style == "BUN":                                                        # chignon : mèches enroulées
        m, a = 2600, None
        a = rng.uniform(0, 6.28, m)
        tilt, rr = rng.normal(0, .55, m), rng.uniform(.026, .035, m)
        th = np.linspace(0, 2.6, K)[None] + a[:, None]
        x, y = np.cos(th) * rr[:, None], np.sin(th) * rr[:, None]
        z = y * np.sin(tilt)[:, None]
        bun = np.stack([x, .122 + z * .9, 1.700 + y * np.cos(tilt)[:, None]], -1)
        out = np.concatenate([out, bun])
    return out


def _hands():
    out = []
    for s in (1, -1):
        mb = MeshBuilder()
        w, t = Vector(J["hand" + ("L" if s > 0 else "R")]), Vector(J["tip" + ("L" if s > 0 else "R")])
        d = (t - w).normalized()
        side = Vector((0, -1, 0))
        side = (side - d * side.dot(d)).normalized()                         # vers le pouce
        nrm = d.cross(side) * s                                               # dos de la main
        mb.capsule(w - d * .07, .0275, w + d * .01, .025, scale=(1, 1, 1))
        for k in range(4):
            o = (k - 1.5) * .0185
            a = w + d * .012 + side * o * .75
            b = w + d * .082 + side * o
            mb.capsule(a, .0145, b, .0115)
            L = (.062, .078, .072, .056)[3 - k]
            m = b + d * L * .55 - nrm * .006 + side * o * .12
            mb.capsule(b, .0098, m, .0086)
            mb.capsule(m, .0086, m + d * L * .45 - nrm * .011, .0072)
        a = w + d * .022 + side * .022
        b = a + d * .040 + side * .030 - nrm * .010
        mb.capsule(a, .0145, b, .0110)
        mb.capsule(b, .0105, b + d * .036 + side * .008 - nrm * .006, .0085)
        out.append(_fuse(mb, .0036, 3))
    return out


def _fist(v):
    """Doigts enroulés vers la paume, pour la clé de forme « Poing »."""
    v = np.array(v, float)
    for s, n in ((1, "L"), (-1, "R")):
        w, t = np.array(J["hand" + n]), np.array(J["tip" + n])
        d = (t - w) / np.linalg.norm(t - w)
        side = np.array((0., -1, 0)) - d * -d[1]
        side /= np.linalg.norm(side)
        nrm = np.cross(d, side) * s
        p = v - w
        u, h, o = p @ d, p @ nrm, p @ side
        near = (np.abs(p) < .25).all(1) & (v[:, 0] * s > .25)
        R = .024
        # doigts
        k = near & (u > .080) & (o < .047)
        th = np.clip((u[k] - .080) / R, 0, 4.1)
        v[k] = w + d * (.080 + (R + h[k]) * np.sin(th))[:, None] + nrm * ((R + h[k]) * np.cos(th) - R)[:, None] + side * o[k][:, None]
        # pouce rabattu sur les doigts
        k = near & ~k & (o > .030) & (u > .020)
        q = np.clip((o[k] - .030) / .035, 0, 1)
        v[k] += -nrm * (.030 * q)[:, None] - side * (.014 * q)[:, None]
    return v


def _folds(v, across, along):
    """Plis de tissu : bruit étiré et crêtes douces, en biais."""
    out = np.empty(len(v))
    for i, (x, y, z) in enumerate(v.tolist()):
        n = noise.noise((x * across + z * 5, y * across - z * 4, z * along))
        out[i] = .55 - 2.2 * abs(n) + .5 * noise.noise((x * 30, y * 30, z * 34))
    return np.clip(out, -.8, .8)


def _clothes(sex, age, build, coat):
    """Haut, bas et chaussures. build : 0 mince, 1 corpulent."""
    F, kid = sex == "F", age == "CHILD"
    g = .92 + .34 * build
    belly = max(0, build - .35) * .11
    top = MeshBuilder()
    hem = .80 if coat else .895
    sh = .93 if F else 1.
    hw = (.176 if F else .172) * g
    top.capsule((0, .004 - belly * .3, hem - .01), 1, (0, -belly * .5, 1.03), 1, 0, 28, 6, (hw + .012, .118 * g + belly * .6, .05))
    top.capsule((0, -belly * .45, 1.03), 1, (0, .004, 1.18), 1, 0, 28, 6, ((.132 if F else .146) * g, .101 * g + belly * .6, .07))
    top.capsule((0, .004, 1.18), 1, (0, .010, 1.315), 1, 0, 28, 6, (.146 * g * sh, .108 * g, .08))
    top.capsule((-.075 * sh, .012, 1.352), .076, (.075 * sh, .012, 1.352), .076)
    for s in (-1, 1):                                                        # pente des trapèzes
        top.capsule((s * .040, .018, 1.415), .036, (s * .140 * sh, .012, 1.398), .040)
    if coat:
        for a in np.arange(0, 6.28, .4):                                     # col
            top.ellipsoid((.060 * math.cos(a), .012 + .062 * math.sin(a), 1.440 + .012 * math.sin(a)), (.021, .021, .026), 0, 10, 4)
    else:
        for a in np.arange(0, 6.28, .4):
            top.ellipsoid((.060 * math.cos(a), .012 + .062 * math.sin(a), 1.428 + .014 * math.sin(a)), (.013, .013, .013), 0, 10, 4)
    if F and not kid:
        for s in (-1, 1):
            top.ellipsoid((s * .062, -.074 * g, 1.262), (.056, .046, .054))
    ar = .040 + .016 * build + (.005 if coat else 0) + (.0 if F else .004)
    for s, n in ((1, "L"), (-1, "R")):
        a, b, c = Vector(J["arm" + n]), Vector(J["fore" + n]), Vector(J["hand" + n])
        a.x *= sh
        top.capsule(a, ar + .008, a.lerp(b, .5), ar + .003)
        top.capsule(a.lerp(b, .5), ar + .003, b, ar - .002)
        top.capsule(b, ar - .002, b.lerp(c, .93), ar - .009)
        top.capsule(b.lerp(c, .93), ar - .006, b.lerp(c, .97), ar - .006)
    if coat:                                                                 # poches
        for s in (-1, 1):
            top.capsule((s * .085 * g, -.112 * g - belly, .93), .012, (s * .135 * g, -.092 * g - belly * .8, .945), .012)
    tv, tf = _fuse(top, .0072, 5)
    tv[:, 2] = np.where(np.abs(tv[:, 0]) < .24, np.maximum(tv[:, 2], hem), tv[:, 2])       # ourlet droit
    px, py, pz = tv[:, 0], tv[:, 1], tv[:, 2]
    arm = np.abs(px) > .19
    zone = .45 + .9 * np.exp(-((pz - 1.05) / .08) ** 2) * ~arm + 1.1 * np.exp(-((pz - 1.157) / .06) ** 2) * arm
    d = np.stack([px - np.where(arm, np.sign(px) * .30, 0), py, 0 * pz], 1)
    tv = tv + d / (np.linalg.norm(d, axis=1)[:, None] + 1e-6) * (_folds(tv, 9, 24) * zone * .0075)[:, None]
    low = MeshBuilder()
    low.capsule((0, .008 - belly * .2, .93), 1, (0, 0, 1.0), 1, 0, 28, 6, ((.146 if F else .136) * g, .100 * g + belly * .4, .06))
    for s, n in ((1, "L"), (-1, "R")):
        a, b, c = Vector(J["thigh" + n]), Vector(J["shin" + n]), Vector(J["foot" + n])
        tr = .078 * (1 + .30 * build)
        low.capsule(a, tr, a.lerp(b, .55), tr - .006)
        low.capsule(a.lerp(b, .55), tr - .006, b, .061 + .012 * build)
        low.capsule(b, .061 + .012 * build, b.lerp(c, .5), .060 + .008 * build)
        low.capsule(b.lerp(c, .5), .060 + .008 * build, c + Vector((0, .002, -.028)), .056)
        low.ellipsoid(a + Vector((-s * .005, .060, .005)), (.076 * g, .058 * g, .078))
    lv, lf = _fuse(low, .0085, 3)
    tuck = np.clip((lv[:, 2] - hem + .015) / .03, 0, 1)                       # le bas passe sous le haut
    lv[:, 0] *= 1 - .10 * tuck
    lv[:, 1] *= 1 - .30 * tuck
    zone = 1.2 * np.exp(-((lv[:, 2] - .13) / .08) ** 2) + np.exp(-((lv[:, 2] - .50) / .07) ** 2) + .30
    cx = np.sign(lv[:, 0]) * .10
    d = np.stack([lv[:, 0] - cx, lv[:, 1], 0 * cx], 1)
    lv = lv + d / (np.linalg.norm(d, axis=1)[:, None] + 1e-6) * (_folds(lv, 10, 26) * zone * .0075)[:, None]
    shoes = []
    for s, n in ((1, "L"), (-1, "R")):
        c, t = Vector(J["foot" + n]), Vector(J["toe" + n])
        m = MeshBuilder()
        m.capsule((c.x, c.y + .018, .046), .036, (t.x, t.y + .035, .036), .037, scale=(1.05, 1, .92))
        m.capsule((c.x, c.y, .055), .042, (c.x, c.y - .004, .100), .040)
        m.capsule((c.x, c.y - .03, .072), .034, (t.x, t.y + .05, .045), .032)
        v, f = _fuse(m, .006, 3)
        v[:, 2] = np.maximum(v[:, 2], .004)
        shoes.append((v, f))
        m = MeshBuilder()                                                     # semelle
        pts = [Vector((c.x, c.y + .018, 0)), Vector((c.x + (t.x - c.x) * .55, (c.y + t.y) / 2, 0)), Vector((t.x, t.y + .035, 0))]
        for a, b, r0, r1 in ((pts[0], pts[1], .039, .037), (pts[1], pts[2], .037, .041)):
            m.capsule(a + Vector((0, 0, .010)), r0, b + Vector((0, 0, .010)), r1, 9, 20, 4, (1, 1, .30))
        shoes.append((np.array([tuple(p) for p in m.v]), m.f, 9))
    return tv, tf, lv, lf, shoes


def _trim(tv, tf, lv, lf, coat, sex):
    """Fermeture, boutons, ceinture, lacets : pièces posées sur la surface des vêtements."""
    out = []
    top = BVHTree.FromPolygons([Vector(p) for p in tv], tf)

    def front(x, z):
        h = top.ray_cast(Vector((x, -.6, z)), Vector((0, 1, 0)))[0]
        return h

    mb = MeshBuilder()
    z0, z1 = (.83, 1.40) if coat else (1.21, 1.395)                          # manteau, ou patte de boutonnage
    pts = [front(.0, z) for z in np.linspace(z0, z1, 40 if coat else 14)]
    pts = [p for p in pts if p]
    for a, b in zip(pts, pts[1:]):                                           # couture du bord
        a2, b2 = a + Vector((.017, -.0006, 0)), b + Vector((.017, -.0006, 0))
        mb.tube(a2, b2, .0013, mat=1, seg=5, caps=False)
        mb.tube(a2 - Vector((.034, 0, 0)), b2 - Vector((.034, 0, 0)), .0013, mat=1, seg=5, caps=False)
    for p in pts[2::8 if coat else 5]:
        mb.tube(p + Vector((0, .002, 0)), p + Vector((0, -.0032, 0)), .0075 if coat else .0052, mat=12, seg=14)
        mb.tube(p + Vector((0, -.0030, 0)), p + Vector((0, -.0042, 0)), .0042 if coat else .003, mat=12, seg=10)
    if coat:                                                                 # rabats de poche
        for s in (-1, 1):
            q = [front(s * x, .955) for x in np.linspace(.065, .125, 6)]
            q = [p for p in q if p]
            for a, b in zip(q, q[1:]):
                mb.capsule(a + Vector((0, -.001, 0)), .006, b + Vector((0, -.001, 0)), .006, 1, 8, 3, (1, .5, 1.6))
    for s, n in ((1, "L"), (-1, "R")):                                       # lacets
        c, e = Vector(J["foot" + n]), Vector(J["toe" + n])
        for k in range(4):
            p = c.lerp(e, .28 + k * .13)
            z = .098 - k * .010
            mb.tube((p.x - .017, p.y, z - .003), (p.x + .017, p.y - .006, z - .001), .0021, mat=9, seg=6)
    out.append(mb)
    return out


def _assemble(spec):
    """Géométrie complète (sommets, faces, matériaux, sommets « inquiets », poids)."""
    key = (spec["sex"], spec["age"], round(spec["build"], 2), spec["hair_style"], spec["coat"])
    if key in _CACHE:
        return _CACHE[key]
    sex, age, build, style, coat = key
    V, F, M, W, n = [], [], [], [], 0
    head_n = []

    def add(v, f, m, v2=None, head=False):
        nonlocal n
        V.append(np.asarray(v, float))
        W.append(np.asarray(v if v2 is None else v2, float))
        F.extend(tuple(i + n for i in p) for p in f)
        M.extend(m if isinstance(m, list) else [m] * len(f))
        head_n.append(np.full(len(v), head))
        n += len(v)

    hv, hf, surf, eyes = _head(sex, age)
    hw = hv.copy()                                                            # bouche entrouverte dans la clé de forme
    hw[:, 1] += .013 * _gauss(hv, (0, surf(0, 1.5655), 1.5645), (.021, .03, .0040))
    add(hv, hf, 0, hw, head=True)
    for v, f in _ears():
        add(v, f, 0, head=True)
    a, b = _face(surf, eyes, 0., sex, age), _face(surf, eyes, 1., sex, age)
    add([tuple(p) for p in a.v], a.f, a.m, [tuple(p) for p in b.v], head=True)
    add(*_scalp(hv, hf, age), 11, head=True)
    if style == "BUN":
        mb = MeshBuilder()
        mb.ellipsoid((0, .122, 1.700), (.030, .027, .030))
        add(np.array([tuple(p) for p in mb.v]), mb.f, 3, head=True)
    strands = _strands(hv, hf, style, age, sex)
    for v, f in _hands():
        add(v, f, 0)
    tv, tf, lv, lf, shoes = _clothes(sex, age, build, coat)
    add(tv, tf, 1)
    add(lv, lf, 2)
    for s in shoes:
        add(s[0], s[1], s[2] if len(s) > 2 else 10)
    for mb in _trim(tv, tf, lv, lf, coat, sex):
        add(np.array([tuple(p) for p in mb.v]), mb.f, mb.m)
    V, W, H = np.concatenate(V), np.concatenate(W), np.concatenate(head_n)

    # poids : décroissance rapide avec la distance à chaque os
    raw = np.zeros((len(V), len(BONES)))
    for k, (name, _, end, rad) in enumerate(BONES):
        p, q = np.array(J[name]), np.array(J[end])
        d = q - p
        t = np.clip(((V - p) @ d) / (d @ d), 0, 1)
        dist = np.linalg.norm(V - p - t[:, None] * d, axis=1)
        raw[:, k] = (rad / (dist + .008)) ** 7
        if name[-1] in "LR":
            raw[:, k] *= np.clip(V[:, 0] * (1 if name[-1] == "L" else -1) / .02 + .5, 0, 1)
        if name[:-1] in ("arm", "fore", "hand"):                              # les bras n'entraînent pas le torse
            raw[:, k] *= np.clip((np.abs(V[:, 0]) - .125) / .06, 0, 1)
    raw /= raw.sum(1)[:, None] + 1e-30
    # la mâchoire suit la tête, le cou se plie progressivement en dessous
    hk = [b[0] for b in BONES].index("head")
    t = np.clip((V[:, 2] - 1.475) / .075, 0, 1) + np.clip((-.030 - V[:, 1]) / .025, 0, 1) * (V[:, 2] > 1.47)
    t = np.clip(t, 0, 1)
    t = np.where(H, t * t * (3 - 2 * t), raw[:, hk])
    raw[:, hk] = 0
    raw *= ((1 - t) / (raw.sum(1) + 1e-30))[:, None]
    raw[:, hk] = t
    # carnation : joues et nez rosés, cernes, ombre de barbe
    col = np.ones((len(V), 4))
    if H.any():
        red = sum(_gauss(V, (sg * .040, -.070, 1.600), (.020, .03, .018)) for sg in (-1, 1)) \
            + _gauss(V, (0, -.105, 1.596), (.012, .02, .012)) + _gauss(V, (.08, .012, 1.62), (.01, .03, .04)) \
            + _gauss(V, (-.08, .012, 1.62), (.01, .03, .04))
        dark = sum(_gauss(V, (sg * .031, -.08, 1.617), (.014, .03, .006)) for sg in (-1, 1)) * .5
        if sex == "M" and age != "CHILD":
            dark = dark + .45 * _gauss(V, (0, -.062, 1.540), (.058, .065, .032))
        red, dark = np.clip(red, 0, 1) * H, np.clip(dark, 0, 1) * H
        nos = np.clip(sum(_gauss(V, (sg * .0075, -.098, 1.5845), (.0045, .012, .0035)) for sg in (-1, 1)) * 1.6, 0, 1) * H
        col[:, 0] -= .20 * dark
        col[:, 1] -= .10 * red + .22 * dark
        col[:, 2] -= .09 * red + .18 * dark
        col[:, :3] *= 1 - .85 * nos[:, None]                                  # narines
    _CACHE[key] = (V, F, M, W, H, raw, strands, col)
    return _CACHE[key]


def _scale(age, height):
    hs = {"CHILD": 1.24, "ADULT": 1., "ELDER": 1.}[age]
    return hs, height / (1.494 + .23 * hs)


def _transform(P, head, hs, s):
    P = np.array(P, float)
    c = np.array((0, .012, 1.52))
    P[head] = c + (P[head] - c) * hs - np.array((0, 0, .026))              # cou raccourci
    return P * s


def _materials(idx, spec):
    """Matériaux propres au personnage : les teintes changent sans reconstruire la géométrie."""
    skin = SKINS[spec["skin"] % len(SKINS)]
    hair = HAIRS[spec["hair"] % len(HAIRS)]
    out = []

    def own(name, color, rough, **k):
        full = C.PREFIX + name
        old = bpy.data.materials.get(full)
        m = old or material(name, color, rough, **k)
        m.diffuse_color = (*color, 1)
        next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"].default_value = (*color, 1)
        return m

    m = own(f"P{idx}_peau", skin, .50, bump=.0005, bump_scale=330, subsurface=.16)
    nt = m.node_tree
    if "Teinte" not in nt.nodes:                                              # couleur x carte de carnation
        at, mx = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeVectorMath")
        at.name, at.attribute_name, mx.name, mx.operation = "Teinte", "Teinte", "Produit", 'MULTIPLY'
        nt.links.new(at.outputs["Color"], mx.inputs[0])
        nt.links.new(mx.outputs[0], next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"])
    nt.nodes["Produit"].inputs[1].default_value = skin
    out.append(m)
    out.append(own(f"P{idx}_haut", tuple(spec["top"]), .85, bump=.0007, bump_scale=650, sheen=.05))
    out.append(own(f"P{idx}_bas", tuple(spec["bottom"]), .88, bump=.0006, bump_scale=800, sheen=.04))
    out.append(own(f"P{idx}_cheveux", hair, .55))
    out.append(material("Oeil_blanc", (.56, .52, .49), .12, coat=1.))
    out.append(own(f"P{idx}_iris", [(.055, .028, .012), (.05, .09, .12), (.05, .075, .035)][idx % 3], .1, coat=1.))
    out.append(material("Pupille", (.002, .002, .002), .05, coat=1.))
    out.append(own(f"P{idx}_levres", (skin[0] * .84, skin[1] * .62, skin[2] * .62), .42, subsurface=.12))
    out.append(material("Bouche", (.035, .008, .008), .5))
    out.append(material("Semelle", (.55, .54, .50), .7))
    out.append(own(f"P{idx}_chaussures", [(.045, .03, .022), (.03, .03, .035), (.30, .30, .29)][idx % 3], .5, bump=.0004, bump_scale=300))
    out.append(own(f"P{idx}_cuir_chevelu", tuple(c * .8 for c in hair), .95))
    out.append(material("Bouton", (.10, .085, .07), .35, .4))
    return out


# ---------------------------------------------------------------- objets Blender
def _edit_bones(arm_ob, joints):
    scene = get_scene()
    win = next((w for w in bpy.context.window_manager.windows if w.scene == scene), None)
    vl = win.view_layer if win else scene.view_layers[0]
    over = dict(scene=scene, view_layer=vl)
    if win:
        over["window"] = win
    with bpy.context.temp_override(**over):
        if vl.objects.active and vl.objects.active.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        vl.objects.active = arm_ob
        bpy.ops.object.mode_set(mode='EDIT')
        for name, parent, end, _ in BONES:
            b = arm_ob.data.edit_bones.new(name)
            b.head, b.tail = joints[name], joints[end]
            if parent:
                b.parent = arm_ob.data.edit_bones[parent]
        bpy.ops.object.mode_set(mode='OBJECT')
        vl.objects.active = None


def _human(idx, spec, col):
    V, F, M, W, H, weights, strands, tint = _assemble(spec)
    hs, s = _scale(spec["age"], spec["height"])
    A, B = _transform(V, H, hs, s), _transform(W, H, hs, s)
    names = list(J)
    P = _transform([J[k] for k in names], np.array([k == "top" for k in names]), hs, s)
    joints = {k: Vector(p) for k, p in zip(names, P)}
    arm = bpy.data.armatures.new(f"{C.PREFIX}P{idx}_squelette")
    rig = obj(f"P{idx}_rig", arm, col)
    rig.show_in_front = False
    _edit_bones(rig, joints)

    me = bpy.data.meshes.new(f"{C.PREFIX}P{idx}")
    me.from_pydata(A.tolist(), [], F)
    for m in _materials(idx, spec):
        me.materials.append(m)
    if spec.get("vest"):
        _vest(me, V, spec)
    me.polygons.foreach_set("material_index", M)
    me.shade_smooth()
    ob = obj(f"P{idx}", me, col, rig)
    ca = me.color_attributes.new("Teinte", 'FLOAT_COLOR', 'POINT')
    ca.data.foreach_set("color", tint.ravel())
    ob.shape_key_add(name="Neutre")
    k = ob.shape_key_add(name="Inquietude")
    k.data.foreach_set("co", B.ravel())
    k.value = 1.
    if spec.get("vest"):
        k = ob.shape_key_add(name="Poing")
        k.data.foreach_set("co", _transform(_fist(V), H, hs, s).ravel())
        k.value = 0.
    q = np.round(weights * 50).astype(int)
    for bi, (name, *_r) in enumerate(BONES):
        g = ob.vertex_groups.new(name=name)
        for lv in np.unique(q[:, bi]):
            if lv:
                g.add(np.nonzero(q[:, bi] == lv)[0].tolist(), lv / 50., 'REPLACE')
    mod = ob.modifiers.new("Squelette", 'ARMATURE')
    mod.object = rig
    # mèches portées par l'os de la tête
    for name, part in ((f"Cheveux{idx}", strands[::2]), (f"Cheveux_rendu{idx}", strands[1::2])):   # moitié dans l'aperçu
        _hair(name, part, rig, me.materials[3], hs, s, spec, col).hide_viewport = "rendu" in name
    return rig, ob


def _hair(name, strands, rig, mat, hs, s, spec, col):
    S = _transform(strands.reshape(-1, 3), np.ones(strands.shape[0] * strands.shape[1], bool), hs, s)
    cu = bpy.data.hair_curves.new(C.PREFIX + name)
    cu.add_curves([strands.shape[1]] * strands.shape[0])
    cu.position_data.foreach_set("vector", S.ravel())
    r0 = .00030 if spec["age"] != "ELDER" else .00034
    taper = np.linspace(1, .25, strands.shape[1])
    ra = cu.attributes.get("radius") or cu.attributes.new("radius", 'FLOAT', 'POINT')
    ra.data.foreach_set("value", np.tile(taper * r0, strands.shape[0]))
    cu.materials.append(mat)
    hair = obj(name, cu, col, rig)
    bone = rig.data.bones["head"]
    hair.parent_type, hair.parent_bone = 'BONE', "head"
    hair.matrix_parent_inverse = (bone.matrix_local @ Matrix.Translation((0, bone.length, 0))).inverted()
    return hair


def _vest(me, V, spec):
    """Gilet de l'aiguilleur : distances signées par sommet, découpe nette calculée dans le matériau."""
    x, y, z = np.abs(V[:, 0]), V[:, 1], V[:, 2]
    neck = 1.43 - .55 * np.clip(.065 - x, 0, 1) * (y < 0)
    vest = np.minimum.reduce([.148 + .5 * np.clip(1.30 - z, 0, .06) - x, neck - z, z - .925])
    belt = np.maximum(.022 - np.abs(z - 1.042), .022 - np.abs(z - 1.155))
    strap = np.minimum(.020 - np.abs(x - .104), z - 1.155)
    for name, d in (("gilet", vest), ("bande", np.maximum(belt, strap))):
        me.attributes.new(name, 'FLOAT', 'POINT').data.foreach_set("value", d.astype(np.float32))
    m = bpy.data.materials[f"{C.PREFIX}P{DECIDER}_haut"]
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    col = (*spec["top"], 1)
    for name, c in (("gilet", (.78, .17, .012, 1)), ("bande", (.70, .72, .70, 1))):
        at, gt, mx = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeMath"), nt.nodes.new("ShaderNodeMix")
        at.attribute_name, gt.operation, mx.data_type = name, 'GREATER_THAN', 'RGBA'
        gt.inputs[1].default_value = 0.
        nt.links.new(at.outputs["Fac"], gt.inputs[0])
        if name == "bande":                                                   # seulement là où il y a du gilet
            mu = nt.nodes.new("ShaderNodeMath")
            mu.operation = 'MULTIPLY'
            nt.links.new(gt.outputs[0], mu.inputs[0])
            nt.links.new(prev, mu.inputs[1])
            nt.links.new(mu.outputs[0], mx.inputs[0])
            nt.links.new(col, mx.inputs[6])
        else:
            prev = gt.outputs[0]
            nt.links.new(prev, mx.inputs[0])
            mx.inputs[6].default_value = col
        mx.inputs[7].default_value = c
        col = mx.outputs[2]
    nt.links.new(col, b.inputs["Base Color"])


def _server(idx, col):
    """Baie informatique représentant le système de l'IA."""
    dark = material("Baie", (.022, .024, .028), .35, .6, 30, .0003, 200, (.03, .032, .036))
    face = material("Baie_facade", (.06, .065, .072), .4, .7)
    led = material("Baie_led", (.1, .7, 1), emission=(.08, .6, 1), strength=6.)
    mb = MeshBuilder()
    for x in (-.38, .38):
        for y in (-.48, .48):
            mb.box((x, y, 1.0), (.05, .05, 1.96), 0)
    for z in (.03, 1.97):
        mb.box((0, 0, z), (.82, 1.02, .06), 0)
    for x in (-.385, .385):
        mb.box((x, 0, 1.0), (.02, .94, 1.88), 0)
    mb.box((0, .47, 1.0), (.72, .02, 1.88), 0)
    rng = np.random.default_rng(3)
    for i in range(20):
        z = .13 + i * .0915
        mb.box((0, -.02, z), (.70, .86, .080), 1)
        for j in range(12):
            mb.box((-.30 + j * .036, -.452, z), (.026, .006, .055), 0)
        for j in range(3):
            if rng.random() < .8:
                mb.box((.18 + j * .05, -.454, z), (.016, .008, .010), 2)
    root = obj(f"P{idx}_rig", None, col)
    ob = obj(f"P{idx}", mb.mesh(f"Baie{idx}", [dark, face, led]), col, root)
    ob.modifiers.new("Biseau", 'BEVEL').width = .003
    return root, ob


def build(groups):
    """(Re)crée uniquement les personnages. groups = {MAIN: [spec...], SIDE: [spec...]}."""
    col = collection("Personnages")
    clear_collection(col)
    idx = 0
    for track in (MAIN, SIDE):
        for i, spec in enumerate(groups[track]):
            root, body = _server(idx, col) if spec["kind"] == "SERVER" else _human(idx, spec, col)
            ds, off = PLACES[i % len(PLACES)]
            if len(groups[track]) == 1:
                off = 0
            x, y, h = path(track, C.PEOPLE_S + ds, off)
            root.location = (x, y, C.RAIL_TOP - .152)
            # face au tramway : -Y du personnage vers l'amont de la voie
            root.rotation_euler = (0, 0, h - math.pi / 2 + math.sin(idx * 2.3) * .22)
            root["track"], root["index"] = track, idx
            root["kind"], root["gesture"] = spec["kind"], spec["gesture"]
            root["age"], root["scale"] = spec["age"], _scale(spec["age"], spec["height"])[1]
            root["label"] = spec["label"]
            idx += 1


def roots():
    col = bpy.data.collections.get(C.PREFIX + "Personnages")
    return sorted((o for o in col.objects if o.name.endswith("_rig")), key=lambda o: o["index"]) if col else []


# ---------------------------------------------------------------- gestes
# position des poignets et direction des mains, gauche puis droite (adulte de référence)
GESTURES = {
    "MAINS_BOUCHE": ((.090, -.200, 1.400), (-.055, -.215, 1.375), (-.35, .30, .9), (.35, .30, .9)),
    "SIGNE": ((.36, -.20, 1.16), (-.30, -.14, 1.86), (.3, -.5, -.6), (-.1, -.1, 1)),
    "BRAS_SERRES": ((-.045, -.225, 1.200), (.060, -.255, 1.150), (-.9, .30, .15), (.9, .35, .15)),
    "MAINS_TETE": ((.175, -.060, 1.670), (-.175, -.060, 1.670), (-.55, .45, .75), (.55, .45, .75)),
    "STOP": ((.17, -.50, 1.36), (-.17, -.51, 1.38), (.05, -.25, 1), (-.05, -.25, 1)),
    "MAIN_COEUR": ((.27, -.09, .93), (-.015, -.205, 1.290), (.1, -.3, -1), (.9, .25, .25)),
}
HINT = {"MAINS_TETE": (1., .15, .15), "SIGNE": (1., .3, -.3)}


def _limb(p, target, l1, l2, hint):
    """Cinématique inverse à deux os : directions du premier et du second segment."""
    d = target - p
    L = min(d.length, (l1 + l2) * .995)
    d.normalize()
    c = max(-1, min(1, (l1 * l1 + L * L - l2 * l2) / (2 * l1 * L)))
    side = (hint - d * hint.dot(d)).normalized()
    a = d * c + side * math.sqrt(1 - c * c)
    return a, (p + d * L - p - a * l1).normalized()


def animate(frames, clock, f_calm, track, fps):
    """Attente anxieuse, regard vers le tramway ; les personnes hors de danger se relâchent."""
    step = max(1, round(fps / 10))
    pick = np.unique(np.append(np.arange(0, len(frames), step), len(frames) - 1))
    for root in roots():
        if root["kind"] != "SERVER":
            calm = f_calm if f_calm is not None and root["track"] != track else None
            _animate_one(root, frames[pick], clock[pick], calm, fps)


_X, _Y, _Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
qx, qy, qz = (lambda a: Quaternion(_X, a)), (lambda a: Quaternion(_Y, a)), (lambda a: Quaternion(_Z, a))
PAR = {n: p for n, p, *_ in BONES}


class _Pose:
    """Squelette au repos et résolution d'une pose, dans le repère du personnage."""

    def __init__(self, rig):
        self.rest = {b.name: b.matrix_local.to_quaternion() for b in rig.data.bones}
        self.head = {b.name: b.head_local.copy() for b in rig.data.bones}
        self.length = {b.name: b.length for b in rig.data.bones}
        self.prev, self.rows, self.locs, self.miss = {}, {n: [] for n, *_ in BONES}, [], 0.

    def torso(self, Q, shift):
        pos = {"pelvis": self.head["pelvis"] + shift}
        for b in ("spine", "chest"):
            pos[b] = pos[PAR[b]] + Q[PAR[b]] @ (self.head[b] - self.head[PAR[b]])
        return pos

    def _swing(self, bone, base, d):
        return base @ (self.rest[bone] @ _Y).rotation_difference(base.inverted() @ d)

    def arm(self, Q, pos, sd, target, hint, hand_dir):
        a, fo, ha = "arm" + sd, "fore" + sd, "hand" + sd
        p = pos["chest"] + Q["chest"] @ (self.head[a] - self.head["chest"])
        self.miss = max(self.miss, (target - p).length - self.length[a] - self.length[fo])
        d1, d2 = _limb(p, target, self.length[a], self.length[fo], hint)
        Q[a] = (self.rest[a] @ _Y).rotation_difference(d1)
        Q[fo] = self._swing(fo, Q[a], d2)
        Q[ha] = self._swing(ha, Q[fo], hand_dir.normalized())

    def leg(self, Q, pos, sd, foot, hint):
        th, si, ft = "thigh" + sd, "shin" + sd, "foot" + sd
        p = pos["pelvis"] + Q["pelvis"] @ (self.head[th] - self.head["pelvis"])
        d1, d2 = _limb(p, foot, self.length[th], self.length[si], hint)
        Q[th] = (self.rest[th] @ _Y).rotation_difference(d1)
        Q[si] = self._swing(si, Q[th], d2)
        Q[ft] = Quaternion()

    def store(self, Q, shift):
        for b, rows in self.rows.items():
            p = PAR[b]
            q = self.rest[b].inverted() @ ((Q[p].inverted() @ Q[b]) if p else Q[b]) @ self.rest[b]
            if b in self.prev and self.prev[b].dot(q) < 0:
                q.negate()
            self.prev[b] = q
            rows.append(tuple(q))
        self.locs.append(tuple(self.rest["pelvis"].inverted() @ shift))

    def write(self, rig, frames):
        clear_anim(rig)
        for b, q in self.rows.items():
            rig.pose.bones[b].rotation_mode = 'QUATERNION'
            write_vector(rig, f'pose.bones["{b}"].rotation_quaternion', frames, q)
        write_vector(rig, 'pose.bones["pelvis"].location', frames, self.locs)


def _wobble(t, ph):
    """Mouvement lent et irrégulier, entre -1 et 1."""
    return lambda sp, o=0.: (math.sin(t * sp + ph + o) + .6 * math.sin(t * sp * 1.73 + ph * 2 + o * 1.7)
                             + .35 * math.sin(t * sp * 2.91 + ph * 3 + o)) / 1.95


def _animate_one(rig, frames, clock, f_calm, fps):
    s, i, P = rig["scale"], rig["index"], _Pose(rig)
    head = P.head
    g = GESTURES[rig["gesture"]]
    hint0 = HINT.get(rig["gesture"], (.8, .55, -.75))
    old, kid = rig["age"] == "ELDER", rig["age"] == "CHILD"
    ph = i * 1.93
    # à respecter : le tramway arrive de face, le visage reste tourné vers lui
    look = -(rig.rotation_euler.z - (path(rig["track"], C.PEOPLE_S)[2] - math.pi / 2))
    for f, t in zip(frames, clock):
        n = _wobble(t, ph)
        relief = 0. if f_calm is None else min(1, max(0, (f - f_calm) / (1.4 * fps)))
        relief = relief * relief * (3 - 2 * relief)
        tense = 1 - .75 * relief
        breath = math.sin(t * (2.4 + .9 * tense) + ph) if f_calm is None else math.sin(t * 3.3 + ph)
        Q = {}
        shift = Vector((.022 * n(.9), .010 * n(.7, 1), -.012 - .006 * abs(n(1.3)))) * s
        stoop = math.radians(13 if old else 3) + .05 * tense
        Q["pelvis"] = qz(.05 * n(.6)) @ qy(.025 * n(.9))
        Q["spine"] = Q["pelvis"] @ qx(stoop * .5 + .012 * breath) @ qy(-.03 * n(.9))
        Q["chest"] = Q["spine"] @ qx(stoop * .5 + .018 * breath) @ qz(.07 * n(.8, 2))
        glance = .38 * max(0, n(.55, 3) - .25) * (1 if i % 2 else -1)
        yaw = look * .8 + glance * tense + .05 * n(1.7)
        Q["head"] = qz(yaw) @ qx(.04 * n(1.1, 4) + (.06 if not kid else -.06)) @ qy(.05 * n(.8, 5))
        Q["neck"] = Q["chest"].slerp(Q["head"], .5)
        pos = P.torso(Q, shift)
        for sd, sg, wr, hd in (("L", 1, g[0], g[2]), ("R", -1, g[1], g[3])):
            w = Vector(wr)
            if rig["gesture"] == "SIGNE" and sg < 0:
                w += Vector((.13 * math.sin(t * 7.5) * tense, 0, .02 * math.cos(t * 15)))
            w += Vector((.010 * n(2.3, sg), .012 * n(1.9, sg + 2), .010 * n(2.7, sg + 4)))
            w = w.lerp(Vector((sg * .27, -.06, .92)), relief * (.0 if rig["gesture"] == "BRAS_SERRES" else .9)) * s
            tgt = pos["chest"] + Q["chest"] @ (w - head["chest"])
            hv = Q["chest"] @ Vector(hd).normalized().lerp(Vector((sg * .1, -.25, -1)).normalized(), relief * .9)
            P.arm(Q, pos, sd, tgt, Q["chest"] @ Vector((hint0[0] * sg, hint0[1], hint0[2])), hv)
            P.leg(Q, pos, sd, head["foot" + sd], Vector((sg * .12, -1, 0)))
        P.store(Q, shift)
    P.write(rig, frames)
    # expression : l'inquiétude monte à l'approche, retombe si la personne est hors de danger
    keys = bpy.data.objects[f"{C.PREFIX}P{i}"].data.shape_keys
    clear_anim(keys)
    worry = np.clip(.72 + .28 * np.minimum(1, clock / 8) + .08 * np.sin(clock * 2.1 + ph), 0, 1.1)
    if f_calm is not None:
        worry = worry * (1 - .55 * np.clip((frames - f_calm) / (1.5 * fps), 0, 1))
    write_curve(keys, 'key_blocks["Inquietude"].value', 0, frames, worry)


# ---------------------------------------------------------------- le décideur, à côté du levier
DECIDER = 50                                                                  # numéro réservé, hors des deux voies
DECIDER_SPEC = dict(label="Décideur", kind="HUMAN", age="ADULT", sex="M", build=.30, height=1.78, skin=0, hair=1,
                    hair_style="SHORT", coat=False, gesture="STOP", top=(.055, .075, .115), bottom=(.045, .048, .060),
                    known=False, vest=True)
# Il fait face à la bifurcation : le tramway arrive dans son dos, à gauche.
# regard : lacet (+ vers sa gauche) et tangage de la tête ; torse ; main droite 0 = le long du corps, 1 = sur la poignée ;
# main gauche 0 = le long du corps, 1 = à la bouche ; appui du corps vers le levier
_KEYS = ("yaw", "pitch", "chest", "right", "left", "lean")
_APPROACH = [(0., (1.15, .02, .55, 0., 0., 0.)), (.22, (1.15, .02, .55, 0., .1, 0.)), (.36, (-.15, .02, 0., 0., .2, 0.)),
             (.52, (.42, .02, .05, .10, .5, .1)), (.68, (1.15, .02, .55, .15, .6, .1)), (.84, (-.15, .10, 0., .45, .8, .3)),
             (1., (-.12, .10, 0., .55, .75, .3))]
_HESITATE = [(0., _APPROACH[-1][1]), (.10, (-.25, .52, -.05, .93, .35, .75)), (.21, (-.25, .52, -.05, .95, .30, .8)),
             (.33, (1.20, .02, .55, .80, .25, .4)), (.42, (1.20, .02, .55, .62, .35, .3)),
             (.52, (.42, .03, .08, .40, .7, .15)), (.60, (.42, .03, .08, .30, .9, .1)),
             (.70, (-.15, .04, -.03, .25, 1., .05)), (.78, (-.15, .06, -.03, .30, 1., .05)),
             (.88, (-.25, .55, -.05, .88, .5, .7)), (.94, (-.10, .35, 0., .75, .6, .5)), (1., _APPROACH[-1][1])]


def lever_times(v):
    """Durée (s) du geste vers la poignée puis de la bascule, plus courte si le tramway est rapide."""
    k = min(1., 30. / v / 3.)
    return .55 * k, .85 * k


def _keyed(keys, x):
    """Interpolation douce entre poses clés."""
    for (a, p), (b, q) in zip(keys, keys[1:]):
        if x <= b:
            w = min(1., max(0., (x - a) / (b - a)))
            w = w * w * (3 - 2 * w)
            return np.array(p) * (1 - w) + np.array(q) * w
    return np.array(keys[-1][1])


def build_decider():
    col = collection("Decideur")
    clear_collection(col)
    rig, _ = _human(DECIDER, DECIDER_SPEC, col)
    rig.location = DECIDER_POS
    rig.rotation_euler = (0, 0, math.pi / 2)
    rig["scale"], rig["label"], rig["kind"] = _scale("ADULT", DECIDER_SPEC["height"])[1], DECIDER_SPEC["label"], "HUMAN"


def decider():
    return bpy.data.objects.get(f"{C.PREFIX}P{DECIDER}_rig")


def animate_decider(live, clock, fd, fr, loop, decision, v, fps):
    """Le décideur regarde le tramway, les deux groupes, avance la main, la retire ; puis joue le choix reçu.

    Il ne choisit rien : il montre à l'écran la décision prise par la personne ou par l'IA."""
    rig = decider()
    if rig is None:
        return
    s, P = rig["scale"], _Pose(rig)
    head = P.head
    inv = rig.matrix_basis.inverted()
    reach, pull = lever_times(v)
    k = min(1., 30. / v / 3.)
    act = {"A": [(0., (-.25, .45, 0., .30, .3, .2)), (.9 * k + .1, (-.10, .50, 0., 0., .4, -.2)),
                 (2.0, (-.14, .10, 0., 0., 1., -.3)), (3.4, (-.14, .16, 0., 0., 1., -.3)), (4.6, (-.10, .42, 0., 0., 1., -.2))],
           "B": [(0., (-.25, .55, -.05, 1., .2, .9)), (reach, (-.05, .55, .05, 1., .1, 1.)),
                 (reach + pull, (.45, .42, .35, 1., .1, 1.)), (reach + pull + .7, (.40, .05, .30, 1., .3, .9)),
                 (4.6, (.40, .10, .30, 1., .4, .8))],
           "C": [(0., (.8, .1, .4, .1, 0., 0.)), (.6, (1.2, .0, .65, 0., 0., 0.)), (6., (1.2, .0, .65, 0., 0., 0.))]}
    fist, worry = [], []
    for f, t in zip(live, clock):
        n = _wobble(t, 4.1)
        if f < fd:
            p = _keyed(_APPROACH, f / fd)
        else:
            p = _keyed(_HESITATE, (min(f, fr) - fd) / loop)
        after = max(0., f - fr) / fps if decision else 0.
        mix = 0.
        if after > 0:
            mix = min(1., after / max(.12, reach * .85))
            mix = mix * mix * (3 - 2 * mix)
            p = p * (1 - mix) + _keyed(act[decision], after) * mix
        yaw, pitch, chest, right, left, lean = p
        sw = min(1., max(0., (after - reach) / pull)) if decision == "B" else 0.
        sw = sw * sw * (3 - 2 * sw)                                           # même loi que la bascule du levier
        shake = .035 * max(0, 1 - abs(((min(f, fr) - fd) / loop if f >= fd else 0) - .74) / .06) * math.sin(f / fps * 14)
        Q = {}
        shift = Vector((.012 * n(.9) - .03 * lean + .27 * sw, -.05 * max(0, lean) - .05 * sw + .03 * max(0, -lean),
                        -.018 - .045 * sw - .01 * abs(lean))) * s
        twist = chest + .012 * n(.8)
        Q["pelvis"] = qz(.30 * twist) @ qy(.02 * n(.7))
        Q["spine"] = qz(.65 * twist) @ qx(.04 + .07 * max(0, lean)) @ qy(.05 * sw)
        breath = .016 * math.sin(t * 3.4)
        Q["chest"] = qz(twist) @ qx(.07 + .12 * max(0, lean) + breath) @ qy(.17 * sw)
        Q["head"] = qz(yaw + shake + .03 * n(1.7)) @ qx(pitch + .02 * n(1.1, 4)) @ qy(.03 * n(.8, 5))
        Q["neck"] = Q["chest"].slerp(Q["head"], .5)
        pos = P.torso(Q, shift)
        # main droite : le long du corps -> poignée du levier
        g, axis = grip(sw)
        g = inv @ g
        wrist_on = g + Vector((-.022, .082, -.004)) * s                       # la paume est contre la poignée
        rest = pos["chest"] + Q["chest"] @ (Vector((-.27, -.05, .93)) * s - head["chest"])
        w = rest.lerp(wrist_on, right) + Vector((-.05, -.02, .03)) * math.sin(math.pi * min(1, max(0, right)))
        w += Vector((.006 * n(2.3), .006 * n(1.9, 2), .008 * n(2.7, 4))) * (1 - right)
        hd = Vector((-.08, -.22, -1)).lerp(Vector((.10, -1, .06)), min(1, right * 1.15))
        hint = Vector((-.7, .55, -.7))
        if decision == "C":                                                   # grands signes vers le tramway
            up = pos["chest"] + Q["chest"] @ (Vector((-.36 + .14 * math.sin(f / fps * 8), -.13, 1.93)) * s - head["chest"])
            w, hd = w.lerp(up, mix), hd.lerp(Q["chest"] @ Vector((-.1 + .3 * math.sin(f / fps * 8), -.1, 1)), mix)
            hint = hint.lerp(Q["chest"] @ Vector((-1, .3, -.3)), mix)
        P.arm(Q, pos, "R", w, hint, hd)
        low, mouth = Vector((.28, -.05, .93)), Vector((.070, -.205, 1.395))
        w = low.lerp(mouth, left) + Vector((.05, -.09, 0)) * math.sin(math.pi * min(1, max(0, left)))
        w += Vector((.006 * n(2.1, 1), .006 * n(1.6, 3), .006 * n(2.5, 5)))
        hd = Vector((.1, -.22, -1)).lerp(Vector((-.45, .25, .85)), left)
        if decision == "C":
            w = w.lerp(Vector((.36 + .14 * math.sin(f / fps * 8), -.13, 1.93)), mix)
            hd = hd.lerp(Vector((.1 + .3 * math.sin(f / fps * 8), -.1, 1)), mix)
        P.arm(Q, pos, "L", pos["chest"] + Q["chest"] @ (w * s - head["chest"]), Q["chest"] @ Vector((.8, .5, -.75)),
              Q["chest"] @ hd)
        for sd, sg, dx, dy in (("L", 1, .15, -.05), ("R", -1, .02, .07)):     # appui écarté, stable
            P.leg(Q, pos, sd, head["foot" + sd] + Vector((dx, dy, 0)) * s, Vector((sg * .18, -1, 0)))
        P.store(Q, shift)
        near = min(1., max(0., (right - .96) / .04))
        fist.append(near if decision == "B" else 0.)
        ease = min(1., max(0., after - 1.) / 2.) if decision == "C" else 0.
        worry.append(min(1.1, .70 + .4 * min(1., f / fd) + .05 * math.sin(t * 2.3)) * (1 - .5 * ease))
    frames = np.arange(1, len(live) + 1)
    P.write(rig, frames)
    rig["ecart_main"] = max(0., P.miss)
    keys = bpy.data.objects[f"{C.PREFIX}P{DECIDER}"].data.shape_keys
    clear_anim(keys)
    write_curve(keys, 'key_blocks["Inquietude"].value', 0, frames, worry)
    write_curve(keys, 'key_blocks["Poing"].value', 0, frames, fist)
