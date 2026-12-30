"""Décor naturel : relief, herbe, fleurs, arbres."""
import math
import bpy
import numpy as np
from mathutils import Vector, noise

from . import config as C
from .railway import distance_to_track
from .utils import MeshBuilder, collection, haze, instancer, material, merged, obj, smooth, upright


def height(xy, dist):
    """Plat près des voies, collines au loin."""
    h = np.array([noise.noise((x * .012, y * .012, 3.1)) * 9 + noise.noise((x * .05, y * .05, 8.)) * 1.3
                  for x, y in xy])
    far = np.hypot(xy[:, 0] - 10, xy[:, 1])
    return -.27 + smooth(5, 70, dist) * (h + 1.5) + smooth(140, 520, far) * (28 + h * 3.2)


def build():
    col = collection("Decor")
    rng = np.random.default_rng(C.SEED + 1)
    _terrain(col)
    _grass(col, rng)
    _trees(col, rng)
    _flora(col, rng)


def _ground():
    """Prairie : trois teintes à trois échelles, terre nue près des voies."""
    m = material("Sol", (.070, .092, .024), .95, 0, .30, .05, 7, (.150, .140, .050), detail=12)
    nt = m.node_tree
    if "Terre" in nt.nodes:
        return m
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    src = b.inputs["Base Color"].links[0].from_socket
    tc, nz = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = 2.6, 8
    rp = nt.nodes.new("ShaderNodeValToRGB")
    rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = .30, .72
    rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = (.62, .66, .55, 1), (1.30, 1.24, 1.05, 1)
    mu = nt.nodes.new("ShaderNodeMix")
    mu.data_type, mu.blend_type = 'RGBA', 'MULTIPLY'
    mu.inputs[0].default_value = 1.
    at, dirt = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeMix")
    dirt.name, dirt.data_type, at.attribute_name = "Terre", 'RGBA', "terre"
    dirt.inputs[7].default_value = (.135, .105, .070, 1)
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nt.links.new(nz.outputs[0], rp.inputs[0])
    nt.links.new(src, mu.inputs[6])
    nt.links.new(rp.outputs[0], mu.inputs[7])
    nt.links.new(mu.outputs[2], dirt.inputs[6])
    nt.links.new(at.outputs["Fac"], dirt.inputs[0])
    nt.links.new(dirt.outputs[2], b.inputs["Base Color"])
    return haze(m)


def _terrain(col):
    u = np.linspace(-1, 1, 261)
    warp = np.sign(u) * (np.abs(u) * 95 + np.abs(u) ** 5 * 560)   # maille fine au centre
    X, Y = np.meshgrid(warp + 10, warp, indexing='ij')
    xy = np.stack([X.ravel(), Y.ravel()], 1)
    dist = distance_to_track(xy)
    z = height(xy, dist)
    n = len(u)
    me = bpy.data.meshes.new(C.PREFIX + "Terrain")
    i = np.arange(n * n).reshape(n, n)
    f = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    me.from_pydata(np.column_stack([xy, z]).tolist(), [], f.tolist())
    me.materials.append(_ground())
    me.attributes.new("terre", 'FLOAT', 'POINT').data.foreach_set("value", .8 * (1 - smooth(2.3, 4.6, dist)))
    me.shade_smooth()
    obj("Terrain", me, col)


def _grass(col, rng):
    greens = [((.055, .095, .018), (.13, .15, .035)), ((.09, .11, .025), (.24, .20, .07))]
    n = C.GRASS_COUNT
    m = n * 2
    near = np.column_stack([rng.uniform(-62, 78, m), rng.normal(0, 18, m)])
    wide = np.column_stack([rng.uniform(-75, 125, m), rng.uniform(-48, 48, m)])
    strip = np.column_stack([rng.uniform(-140, -58, m), rng.uniform(-15, 15, m)])   # passage du tramway
    pos = np.where(rng.random(m)[:, None] < .60, near, np.where(rng.random(m)[:, None] < .45, wide, strip))
    d = distance_to_track(pos)
    keep = (d > 2.35 + rng.exponential(.25, len(d))) & (np.abs(pos[:, 1]) < 48)
    keep &= ~((pos[:, 0] > -3.7) & (pos[:, 0] < .65) & (pos[:, 1] > -4.95) & (pos[:, 1] < -2.5))   # plate-forme
    keep &= ~((pos[:, 0] < -4) & (np.abs(pos[:, 1] + 3.12) < .24))                               # caniveau
    pos, d = pos[keep][:n], d[keep][:n]
    z = height(pos, d)
    p3 = np.column_stack([pos, z - .02])
    # aperçu interactif : brins simplifiés réunis en un seul maillage par teinte
    for k in range(2):
        models = []
        for _ in range(8):
            a, r = rng.uniform(0, 6.28, 14), np.abs(rng.normal(0, .17, 14))
            base = np.stack([r * np.cos(a), r * np.sin(a), 0 * a], 1)
            b, w, h = rng.uniform(0, 6.28, 14), rng.uniform(.006, .011, 14), rng.uniform(.09, .27, 14)
            side = np.stack([np.cos(b) * w, np.sin(b) * w, 0 * b], 1)
            tip = base + np.stack([-np.sin(b) * h * .4, np.cos(b) * h * .4, h], 1)
            models.append((np.stack([base - side, base + side, tip], 1).reshape(-1, 3), np.arange(42).reshape(-1, 3)))
        c, q = greens[k], p3[k::2][:C.LIVE_BLADES // 28]
        m = len(q)
        merged(f"Herbe_apercu{k}", col, models, q, rng.uniform(.8, 1.8, m), rng.uniform(0, 6.28, m), None,
               haze(upright(material(f"Herbe{k}", c[0], .7, 0, .6, 0, 1, c[1]))))
    for k in range(4):
        mb = MeshBuilder()
        for _ in range(34):
            a, r = rng.uniform(0, 6.28), abs(rng.normal(0, .16))
            x, y, h = r * math.cos(a), r * math.sin(a), rng.uniform(.10, .30)
            b, w, lean = rng.uniform(0, 6.28), rng.uniform(.003, .006), rng.uniform(.02, .16)
            dx, dy, lx, ly = math.cos(b) * w, math.sin(b) * w, -math.sin(b) * lean, math.cos(b) * lean
            mb.add([(x - dx, y - dy, 0), (x + dx, y + dy, 0),
                    (x + dx * .7 + lx * .4, y + dy * .7 + ly * .4, h * .6),
                    (x - dx * .7 + lx * .4, y - dy * .7 + ly * .4, h * .6),
                    (x + lx, y + ly, h)], [(0, 1, 2, 3), (3, 2, 4)], 0)
        c = greens[k % 2]
        me = mb.mesh(f"Herbe{k}", [haze(upright(material(f"Herbe{k % 2}", c[0], .7, 0, .6, 0, 1, c[1])))], fix_normals=False)
        q = slice(k, None, 4)
        m = len(p3[q])
        instancer(f"Herbes{k}", col, me, p3[q], rng.uniform(.8, 1.9, m), rng.uniform(0, 6.28, m), viewport=False)


def _broadleaf(k, rng):
    """Arbre feuillu : ramification récursive et feuilles individuelles."""
    mb, tips = MeshBuilder(), []

    def branch(p, d, length, r, depth):
        q = p
        for _ in range(3):
            d = (d + Vector(rng.normal(0, .10, 3))).normalized()
            e = q + d * (length / 3)
            mb.tube(q, e, r, r * .86, 0, 10 if depth < 2 else 5, caps=False)
            q, r = e, r * .86
            if depth >= 3:
                tips.append(q.copy())
        if depth >= 4:
            return
        for _ in range(3 if depth else 5):
            side = Vector(rng.normal(0, 1, 3))
            nd = (d * .75 + side.normalized() * .8 + Vector((0, 0, .18))).normalized()
            branch(q - d * rng.uniform(0, length * .3), nd, length * rng.uniform(.62, .8), r * .62, depth + 1)

    branch(Vector((0, 0, -.3)), Vector((0, 0, 1)), 2.9, .17, 0)
    per = max(8, int(15000 / len(tips)))
    vs, fs = [], []
    for t in tips:
        for _ in range(per):
            c = t + Vector(rng.normal(0, .27, 3))
            a = Vector(rng.normal(0, 1, 3)).normalized()
            b = a.cross(Vector(rng.normal(0, 1, 3))).normalized()
            a, b, n = a * rng.uniform(.06, .10), b * .038, len(vs)
            vs += [c - a, c + b, c + a, c - b]
            fs.append((n, n + 1, n + 2, n + 3))
    mb.add(vs, fs, 1)
    leaf = [((.045, .085, .015), (.10, .15, .03)), ((.075, .10, .018), (.19, .17, .035))][k % 2]
    return mb.mesh(f"Feuillu{k}", [
        material("Ecorce", (.085, .062, .045), .95, 0, 5, .02, 14, (.17, .135, .10), stretch=(1, 1, .2)),
        haze(upright(material(f"Feuille{k % 2}", leaf[0], .55, 0, 1.5, 0, 1, leaf[1]), .35))], fix_normals=False)


def _conifer(k, rng):
    mb = MeshBuilder()
    H = 11.
    mb.tube((0, 0, -.3), (0, 0, H), .17, .015, 0, 10, caps=False)
    vs, fs = [], []
    z = 1.3
    while z < H - .2:
        R = (H - z) * .27 + .15
        for j in range(9):
            a = j * 2.399 + z * 5 + rng.normal(0, .2)
            r = R * rng.uniform(.8, 1.1)
            tip = Vector((math.cos(a) * r, math.sin(a) * r, z - r * .30))
            o = Vector((0, 0, z))
            mb.tube(o, tip, .02, .004, 0, 4, caps=False)
            for _ in range(int(34 * r) + 6):
                t = rng.uniform(.12, 1) ** .8
                c = o.lerp(tip, t) + Vector((0, 0, -.02))
                b = a + rng.choice((-1, 1)) * rng.uniform(.4, 1.1)
                L = rng.uniform(.16, .34) * (1.15 - t * .5)
                d = Vector((math.cos(b), math.sin(b), rng.uniform(-.5, .1))) * L
                w = d.cross(Vector((rng.normal(0, .4), rng.normal(0, .4), 1))).normalized() * .028
                n = len(vs)
                vs += [c - w, c + w, c + d + w * .4, c + d - w * .4]
                fs.append((n, n + 1, n + 2, n + 3))
        z += .27
    mb.add(vs, fs, 1)
    return mb.mesh(f"Conifere{k}", [
        material("Ecorce", (.085, .062, .045)),
        haze(upright(material("Aiguilles", (.018, .045, .018), .6, 0, 2., 0, 1, (.045, .085, .03)), .35))], fix_normals=False)


def _flora(col, rng):
    """Fleurs des champs, herbes folles au bord du ballast, buissons, rochers."""
    petals = [("Marguerite", (.80, .78, .70)), ("Coquelicot", (.62, .035, .015)), ("Bleuet", (.10, .16, .55)),
              ("Bouton_or", (.78, .52, .03))]
    stem = haze(upright(material("Herbe0", (.055, .095, .018))))
    for k, (name, c) in enumerate(petals):
        mb = MeshBuilder()
        for _ in range(5):
            x, y, h = rng.normal(0, .12), rng.normal(0, .12), rng.uniform(.20, .42)
            top = Vector((x + rng.normal(0, .03), y + rng.normal(0, .03), h))
            mb.tube((x, y, 0), top, .0028, .0018, 0, 4, caps=False)
            r = rng.uniform(.016, .026)
            ring = [top + Vector((math.cos(a) * r, math.sin(a) * r, .006 + .004 * (i % 2)))
                    for i, a in enumerate(np.linspace(0, 6.28, 11)[:-1])]
            mb.add([top] + ring, [(0, 1 + i, 1 + (i + 1) % 10) for i in range(10)], 1)
            mb.ellipsoid(top + Vector((0, 0, .005)), (.006, .006, .004), 2, 6, 2)
        # les fleurs poussent par taches
        cen = np.column_stack([rng.uniform(-55, 70, 16), rng.uniform(-24, 24, 16)])
        p = cen[rng.integers(0, 16, 420)] + rng.normal(0, 2.4, (420, 2))
        d = distance_to_track(p)
        ok = (d > 3.2) & ~((p[:, 0] > -4.6) & (p[:, 0] < 1.4) & (p[:, 1] > -5.6) & (p[:, 1] < -2))
        p, d = p[ok], d[ok]
        me = mb.mesh(f"Fleur_{name}", [stem, upright(material(f"Fleur_{name}", c, .7), .5),
                                       material("Coeur_fleur", (.55, .35, .03), .8)], fix_normals=False)
        instancer(f"Fleurs{k}", col, me, np.column_stack([p, height(p, d) - .01]), rng.uniform(.8, 1.4, len(p)),
                  rng.uniform(0, 6.28, len(p)))
    # buissons
    for k in range(2):
        n = 5200
        a = rng.normal(0, 1, (n, 3))
        a /= np.linalg.norm(a, axis=1)[:, None]
        lump = 1 + .22 * np.sin(a[:, 0] * 5 + k) * np.cos(a[:, 1] * 4) + .12 * np.sin(a[:, 2] * 9)
        cpt = a * (lump * rng.uniform(.62, 1.0, n))[:, None] * (.95, .85, .70) + (0, 0, .55)
        cpt = cpt[cpt[:, 2] > .02]
        n = len(cpt)
        u = rng.normal(0, 1, (n, 3))
        u /= np.linalg.norm(u, axis=1)[:, None]
        w = np.cross(u, rng.normal(0, 1, (n, 3)))
        w /= np.linalg.norm(w, axis=1)[:, None]
        L = rng.uniform(.035, .060, n)[:, None]
        mb = MeshBuilder()
        mb.add(np.stack([cpt - u * L, cpt + w * L * .45, cpt + u * L, cpt - w * L * .45], 1).reshape(-1, 3).tolist(),
               [(4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 3) for i in range(n)], 0)
        me = mb.mesh(f"Buisson{k}", [haze(upright(material(f"Feuille{k}", (.05, .09, .016)), .35))], fix_normals=False)
        p = np.column_stack([rng.uniform(-70, 95, 90), rng.choice((-1, 1), 90) * rng.uniform(9, 40, 90)])
        d = distance_to_track(p)
        ok = (d > 8.5) & ~((p[:, 1] < 0) & (p[:, 0] > -66) & (p[:, 0] < 66) & (p[:, 1] > -30))
        p, d = p[ok], d[ok]
        instancer(f"Buissons{k}", col, me, np.column_stack([p, height(p, d) - .08]), rng.uniform(.6, 1.35, len(p)),
                  rng.uniform(0, 6.28, len(p)))
    # rochers affleurants
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=4, radius=.5)
    for v in bm.verts:
        q = v.co.normalized()
        v.co *= 1 + .55 * noise.noise(q * 1.7) + .20 * noise.noise(q * 4.) + .06 * noise.noise(q * 11.)
        v.co.z *= .62
    me = bpy.data.meshes.new(C.PREFIX + "Rocher")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material("Rocher", (.17, .165, .155), .9, 0, 3., .02, 12, (.33, .32, .29)))
    me.shade_smooth()
    p = np.column_stack([rng.uniform(-60, 85, 60), rng.uniform(-28, 34, 60)])
    d = distance_to_track(p)
    ok = (d > 5.5) & (np.hypot(p[:, 0] + 2, p[:, 1] + 4) > 5)
    p, d = p[ok], d[ok]
    instancer("Rochers", col, me, np.column_stack([p, height(p, d) - .05]), rng.uniform(.3, 1.1, len(p)),
              rng.uniform(0, 6.28, len(p)))


def _trees(col, rng):
    pos = []
    while len(pos) < C.TREE_COUNT:
        p = np.array([rng.uniform(-150, 190), rng.choice((-1, 1)) * (14 + abs(rng.normal(0, 38)))])
        x, y = p
        if -75 < x < 72 and -50 < y < 0:                 # champ des caméras dégagé
            continue
        if distance_to_track(p[None])[0] < 12 or (72 < x < 150 and abs(y) < 34):
            continue
        if pos and np.min(np.hypot(*(np.array(pos) - p).T)) < 3.6:
            continue
        pos.append(p)
    # un rideau d'arbres ferme l'horizon derrière les voies
    pos += [np.array([rng.uniform(140, 175), y + rng.normal(0, 1)]) for y in np.arange(-60, 60, 5)]
    pos += [np.array([rng.uniform(-215, -185), y + rng.normal(0, 1)]) for y in np.arange(-60, 60, 5)]
    pos = np.array(pos)
    p3 = np.column_stack([pos, height(pos, distance_to_track(pos)) - .1])
    makers = [_broadleaf, _broadleaf, _broadleaf, _conifer, _conifer]
    for k, make in enumerate(makers):
        q = slice(k, None, len(makers))
        m = len(p3[q])
        instancer(f"Arbres{k}", col, make(k, rng), p3[q], rng.uniform(.75, 1.25, m), rng.uniform(0, 6.28, m))
