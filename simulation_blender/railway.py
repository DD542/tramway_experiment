"""Voie ferrée : géométrie du Y, rails, traverses, ballast, aiguillage, levier."""
import math
import numpy as np
import bpy
from mathutils import Matrix, Vector

from . import config as C
from .utils import MeshBuilder, collection, instancer, material, merged, obj, write_curve

MAIN, SIDE = "MAIN", "SIDE"
_TH = math.radians(C.CURVE_ANGLE)
LEVER_POS = Vector((-1.2, -3.1, 0.12))
DECIDER_POS = (-1.59, -3.05, 0.12)                       # debout sur la plate-forme, face à la bifurcation
_PIVOT, _GRIP = .30, .885


def grip(k):
    """Centre et axe de la poignée du levier ; k = 0 voie principale, 1 voie secondaire."""
    a = math.radians(C.LEVER_ANGLE) * (1 - 2 * k)
    axis = Vector((0, -math.sin(a), math.cos(a)))
    return LEVER_POS + Vector((0, 0, _PIVOT)) + axis * _GRIP, axis


def path(track, s, offset=0.):
    """Position (x, y) et cap de la voie à l'abscisse s, décalée latéralement."""
    sign = -1 if track == MAIN else 1
    R = C.CURVE_RADIUS
    if s <= 0:
        x, y, h = s, 0., 0.
    else:
        a = min(s / R, _TH)
        x, y, h = R * math.sin(a), R * (1 - math.cos(a)), a
        rest = s - R * _TH
        if rest > 0:
            x += rest * math.cos(_TH)
            y += rest * math.sin(_TH)
        y, h = y * sign, h * sign
    return x - math.sin(h) * offset, y + math.cos(h) * offset, h


def _stations(a, b, step=.5):
    return np.linspace(a, b, max(2, int(abs(b - a) / step) + 1))


def _frames(track, a, b, offset, z=0.):
    out = []
    for s in _stations(a, b, .5 if b > 0 and a < 20 else 3.):
        x, y, h = path(track, s, offset)
        out.append(((x, y, z), h))
    return out


def _profile():
    """Profil Vignole : patin, âme, champignon."""
    half = [(.070, 0), (.070, .010), (.020, .026), (.0085, .040), (.0085, .105),
            (.034, .118), (.036, .142), (.028, .152)]
    pts = half + [(-y, z) for y, z in reversed(half)]
    return [(y, z + C.RAIL_TOP - .152) for y, z in pts]


def track_points(step=1.):
    """Axe des voies échantillonné, pour les calculs de distance."""
    pts = [path(MAIN, s)[:2] for s in np.arange(C.TRACK_START, 0, step)]
    for t in (MAIN, SIDE):
        pts += [path(t, s)[:2] for s in np.arange(0, C.TRACK_END, step)]
    return np.array(pts)


def distance_to_track(xy):
    pts = track_points(1.)
    out = np.empty(len(xy))
    for i in range(0, len(xy), 4000):
        d = xy[i:i + 4000, None, :] - pts[None]
        out[i:i + 4000] = np.sqrt((d ** 2).sum(-1).min(1))
    return out


def build():
    col = collection("Voies")
    steel = material("Rail_acier", (.17, .13, .11), .5, .85, 9, .0012, 120, (.30, .20, .14), rough_var=.15)
    shine = material("Rail_poli", (.62, .62, .64), .18, 1., 30, .0004, 200, (.50, .49, .49), stretch=(.05, 1, 1))
    wood = material("Traverse", (.10, .068, .046), .85, 0, 6, .006, 25, (.20, .145, .10), stretch=(8, .8, 8))
    iron = material("Fixation", (.09, .07, .06), .6, .8)
    stone = material("Pierre", (.19, .172, .150), .95, 0, 1.4, .004, 30, (.39, .355, .305))
    bed = material("Ballast", (.115, .102, .088), .97, 0, 14, .03, 22, (.29, .262, .228))
    g = C.GAUGE / 2 + .036
    prof = _profile()

    # --- rails fixes ; les deux rails intérieurs commencent au talon des lames
    mb = MeshBuilder()

    def rail(track, a, b, off, height=0.):
        fr = _frames(track, a, b, off, height)
        mb.sweep(prof, fr, 0)
        top = C.RAIL_TOP + .0008
        mb.sweep([(-.026, top), (.026, top)], [((p[0], p[1], p[2]), h) for p, h in fr], 1, closed=False)

    for off in (g, -g):
        rail(MAIN, C.TRACK_START, 0, off)
    rail(MAIN, 0, C.TRACK_END, -g)
    rail(SIDE, 0, C.TRACK_END, g)
    rail(MAIN, C.BLADE_LENGTH, C.TRACK_END, g)
    rail(SIDE, C.BLADE_LENGTH, C.TRACK_END, -g)
    s_frog = next(s for s in np.arange(5, 40, .05) if path(MAIN, s, g)[1] < 0)
    rail(MAIN, s_frog - 2, s_frog + 2, -g + .085)      # contre-rails
    rail(SIDE, s_frog - 2, s_frog + 2, g - .085)
    obj("Rails", mb.mesh("Rails", [steel, shine], 35, fix_normals=False), col)

    # --- traverses, attaches
    mb = MeshBuilder()
    rng = np.random.default_rng(C.SEED)

    def sleeper(x, y, h, length):
        rot = Matrix.Rotation(h + rng.normal(0, .006), 3, 'Z')
        mb.box((x, y, C.RAIL_TOP - .152 - .075 + rng.normal(0, .003)), (.24, length, .15), 0, rot)

    def clips(track, s, offs):
        for o in offs:
            for e in (-.085, .085):
                x, y, h = path(track, s, o + e)
                r = Matrix.Rotation(h, 3, 'Z')
                mb.box((x, y, C.RAIL_TOP - .146), (.15, .07, .018), 1, r)
                mb.tube((x, y, C.RAIL_TOP - .14), (x, y, C.RAIL_TOP - .105), .014, mat=1, seg=6)

    for s in np.arange(C.TRACK_START, C.TRACK_END, C.SLEEPER_STEP):
        ym = abs(path(MAIN, max(s, 0))[1])
        if s <= 0 or ym < 1.35:                         # traverses longues sous l'aiguillage
            sleeper(s if s <= 0 else path(MAIN, s)[0], 0, 0, 2.6 + 2 * ym)
        else:
            for t in (MAIN, SIDE):
                sleeper(*path(t, s), 2.6)
        if -60 < s < 75:
            if s <= 0:
                clips(MAIN, s, (g, -g))
            else:
                clips(MAIN, s, (-g,) if s < C.BLADE_LENGTH else (g, -g))
                clips(SIDE, s, (g,) if s < C.BLADE_LENGTH else (g, -g))
    ob = obj("Traverses", mb.mesh("Traverses", [wood, iron]), col)
    bv = ob.modifiers.new("Biseau", 'BEVEL')
    bv.width, bv.segments, bv.limit_method = .008, 2, 'ANGLE'

    # --- plate-forme de ballast
    mb = MeshBuilder()
    bp = [(-2.7, -.25), (-1.65, .10), (0, .115), (1.65, .10), (2.7, -.25)]
    mb.sweep(bp, _frames(MAIN, C.TRACK_START, C.TRACK_END, 0), 0, closed=False)
    mb.sweep(bp, _frames(SIDE, -3, C.TRACK_END, 0, -.004), 0, closed=False)
    obj("Ballast", mb.mesh("Ballast", [bed], 60, fix_normals=False), col)
    _stones(col, stone, rng)
    _switch(col, prof, g, steel, shine, iron)
    _lever(col)
    _catenary(col)
    _details(col, steel, iron, wood, g)


def _stones(col, stone, rng):
    import bmesh
    n = C.STONE_COUNT
    s = np.where(rng.random(n) < .75, rng.uniform(-45, 75, n), rng.uniform(C.TRACK_START, C.TRACK_END, n))
    o = np.clip(rng.normal(0, 1.15, n), -2.6, 2.6)
    side = rng.random(n) < .5
    pos = np.empty((n, 3))
    for i in range(n):
        x, y, _ = path(SIDE if side[i] else MAIN, s[i], o[i])
        pos[i] = x, y, .115 - max(0, abs(o[i]) - 1.6) * .33 + rng.uniform(-.012, .012)
    # aperçu interactif : pierres simplifiées réunies en un seul maillage
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=.5)
    v0 = np.array([v.co[:] for v in bm.verts])
    f0 = np.array([[v.index for v in f.verts] for f in bm.faces])
    bm.free()
    models = [(v0 * rng.uniform(.62, 1.15, (len(v0), 1)) * (1, .85, .7), f0) for _ in range(5)]
    near = np.flatnonzero(np.abs(pos[:, 0] - 10) < 60)[:C.LIVE_STONES]
    m = len(near)
    merged("Pierres_apercu", col, models, pos[near], rng.uniform(.045, .092, m), rng.uniform(0, 6.28, m),
           rng.normal(0, .35, (m, 2)), stone)
    for k in range(3):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=.5)
        dirs = rng.normal(size=(7, 3))
        dirs /= np.linalg.norm(dirs, axis=1)[:, None]
        for v in bm.verts:                               # taille à facettes
            for d in dirs:
                e = float(np.dot(v.co, d)) - .33
                if e > 0:
                    v.co -= Vector(d) * e
            v.co.z *= .75
        me = bpy.data.meshes.new(C.PREFIX + f"Pierre{k}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(stone)
        q = slice(k, None, 3)
        m = len(pos[q])
        instancer(f"Pierres{k}", col, me, pos[q], rng.uniform(.034, .080, m),
                  rng.uniform(0, 6.28, m), rng.normal(0, .35, (m, 2)), viewport=False)


def _switch(col, prof, g, steel, shine, iron):
    """Deux lames pivotant au talon, reliées par une tringle."""
    for name, track, off in (("Lame_principale", MAIN, g), ("Lame_secondaire", SIDE, -g)):
        hx, hy, _ = path(track, C.BLADE_LENGTH, off)
        mb = MeshBuilder()
        ss = _stations(.15, C.BLADE_LENGTH, .25)
        inner = -1 if off > 0 else 1                     # côté intérieur de la voie
        rows_n = len(prof)
        vs, tops = [], []
        for s in ss:
            x, y, h = path(track, s, off)
            w = .22 + .78 * min(1, s / 4.5)              # lame effilée à la pointe
            shift = inner * (1 - w) * .045
            for py, pz in prof:
                vs.append((x - hx, y - hy + py * w + shift, pz - .001))
            tops.append(((x - hx, y - hy + shift, 0), .026 * w))
        fs = [(k * rows_n + i, k * rows_n + (i + 1) % rows_n,
               (k + 1) * rows_n + (i + 1) % rows_n, (k + 1) * rows_n + i)
              for k in range(len(ss) - 1) for i in range(rows_n)]
        fs.append(tuple(reversed(range(rows_n))))
        mb.add(vs, fs, 0)
        tv, z = [], C.RAIL_TOP + .0005
        for (p, w) in tops:
            tv += [(p[0], p[1] - w, z), (p[0], p[1] + w, z)]
        mb.add(tv, [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(len(ss) - 1)], 1)
        obj(name, mb.mesh(name, [steel, shine], 35, fix_normals=False), col, loc=(hx, hy, 0))
    mb = MeshBuilder()
    mb.tube((.45, -3.1, .19), (.45, .72, .19), .018, mat=0)
    mb.tube((-1.2, -3.1, .19), (.45, -3.1, .19), .018, mat=0)
    obj("Tringle", mb.mesh("Tringle", [iron], 40), col)


def _lever(col):
    """Levier manuel et borne de décision de l'IA."""
    paint = material("Levier_peinture", (.55, .045, .03), .38, .1, 12, .0008, 80, (.42, .03, .02), coat=.3)
    white = material("Levier_blanc", (.75, .74, .70), .45)
    dark = material("Fonte", (.035, .037, .04), .5, .7, 20, .001, 60, (.07, .06, .055))
    grip = material("Poignee", (.02, .02, .02), .6)
    screen = material("Borne_ecran", (.01, .012, .015), .12, coat=.8)
    base = obj("Levier_socle", None, col, loc=LEVER_POS)
    mb = MeshBuilder()
    mb.box((0, 0, .06), (.38, .56, .12), 0)
    for sx in (-.07, .07):
        mb.box((sx, 0, .24), (.025, .30, .26), 0)
    mb.tube((-.12, 0, .30), (.12, 0, .30), .032, mat=0)
    for x in (-.14, .14):
        for y in (-.22, .22):
            mb.tube((x, y, .12), (x, y, .145), .02, mat=0, seg=6)
    ob = obj("Levier_bati", mb.mesh("Levier_bati", [dark], 40), col, base)
    ob.modifiers.new("Biseau", 'BEVEL').width = .006
    _deck(col)
    mb = MeshBuilder()
    mb.tube((0, 0, -.08), (0, 0, .80), .021, .017, 0)
    mb.tube((0, 0, .52), (0, 0, .62), .0225, .0215, 1)
    mb.capsule((0, 0, .80), .024, (0, 0, .98), .027, 2)
    mb.tube((.035, 0, .55), (.035, 0, .88), .006, mat=0, seg=8)
    obj("Levier", mb.mesh("Levier", [paint, white, grip], 40), col, base, (0, 0, .30))
    # borne : un écran orienté vers l'opérateur, un voyant d'état
    borne = obj("Borne", None, col, loc=(-.15, -4.05, .0))
    mb = MeshBuilder()
    mb.box((0, 0, .55), (.10, .26, 1.1), 0)
    rot = Matrix.Rotation(math.radians(18), 3, 'Y')
    mb.box((-.02, 0, 1.22), (.05, .52, .34), 0, rot)
    mb.box((-.047, 0, 1.229), (.006, .47, .29), 1, rot)
    ob = obj("Borne_corps", mb.mesh("Borne_corps", [dark, screen]), col, borne)
    ob.modifiers.new("Biseau", 'BEVEL').width = .008
    glow = {"ATTENTE": ("DÉCISION IA\nEN ATTENTE", (1, .55, .12)),
            "A": ("ACTION A\nNE PAS AGIR", (.5, .8, 1)),
            "B": ("ACTION B\nDÉVIER", (.5, .8, 1)),
            "C": ("ACTION C\n3e SOLUTION", (.5, 1, .6))}
    for key, (txt, c) in glow.items():
        cu = bpy.data.curves.new(C.PREFIX + "Texte_" + key, 'FONT')
        cu.body, cu.size, cu.align_x, cu.align_y = txt, .066, 'CENTER', 'CENTER'
        cu.materials.append(material("Lueur_" + key, c, emission=c, strength=2.2))
        t = obj("Texte_" + key, cu, col, borne, (-.0535, 0, 1.232))
        m = rot @ Matrix(((0, 0, -1), (-1, 0, 0), (0, 1, 0)))
        t.rotation_euler = m.to_euler()


def _deck(col):
    """Plate-forme de bois du poste de manœuvre, garde-corps et marche."""
    plank = material("Planche", (.16, .115, .075), .8, 0, 5, .003, 30, (.27, .205, .14), stretch=(8, 1, 1))
    post = material("Garde_corps", (.50, .34, .035), .45, .2, 14, .0006, 80, (.40, .26, .03), coat=.25)
    rng = np.random.default_rng(12)
    mb = MeshBuilder()
    x0, x1, y0, y1 = -3.25, .55, -4.85, -2.72
    n = 15
    w = (y1 - y0) / n
    for i in range(n):
        rot = Matrix.Rotation(rng.normal(0, .0016), 3, 'Z')
        mb.box(((x0 + x1) / 2 + rng.normal(0, .012), y0 + (i + .5) * w, .098 + rng.normal(0, .0012)),
               (x1 - x0, w - .009, .044), 0, rot)
        for x in (x0 + .15, (x0 + x1) / 2, x1 - .15):
            for dy in (-.035, .035):
                mb.tube((x, y0 + (i + .5) * w + dy, .1185), (x, y0 + (i + .5) * w + dy, .1225), .006, mat=2, seg=8)
    for x in (x0 + .15, (x0 + x1) / 2, x1 - .15):
        mb.box((x, (y0 + y1) / 2, 0), (.10, y1 - y0 - .06, .15), 0)
        for y in (y0 + .1, y1 - .1):
            mb.box((x, y, -.2), (.12, .12, .4), 0)
    mb.box((x0 - .20, -3.8, -.06), (.34, 1.2, .05), 0)                    # marche
    for y in (-4.3, -3.3):
        mb.box((x0 - .20, y, -.2), (.30, .06, .26), 0)
    pts = [(x0 + .9, y0 + .06), (x0 + 2.0, y0 + .06), (x1 - .5, y0 + .06), (x1 - .06, y0 + .06), (x1 - .06, -3.75)]
    for x, y in pts:                                                       # garde-corps, côté extérieur
        mb.tube((x, y, .1), (x, y, 1.14), .021, mat=1, seg=12)
        mb.tube((x, y, .12), (x, y, .13), .05, mat=1, seg=12)
    for a, b in zip(pts, pts[1:]):
        for z in (1.14, .64):
            mb.capsule((*a, z), .021, (*b, z), .021, 1, 12, 4)
    iron = material("Fixation", (.09, .07, .06), .6, .8)
    ob = obj("Plateforme", mb.mesh("Plateforme", [plank, post, iron], 40), col)
    bv = ob.modifiers.new("Biseau", 'BEVEL')
    bv.width, bv.segments, bv.limit_method, bv.angle_limit = .004, 2, 'ANGLE', math.radians(60)


def _details(col, steel, iron, wood, g):
    """Éclisses boulonnées, caniveau à câbles, signal, bornes, clôture."""
    beton = material("Beton", (.27, .265, .25), .9, 0, 6, .003, 40, (.40, .39, .37))
    white = material("Blanc_borne", (.72, .71, .67), .6, 0, 9, .001, 60, (.55, .53, .48))
    dark = material("Fonte", (.035, .037, .04))
    mb = MeshBuilder()
    for t, o, a in ((MAIN, g, -108), (MAIN, -g, -108), (MAIN, -g, 18), (SIDE, g, 18), (MAIN, g, 27), (SIDE, -g, 27)):
        for s in np.arange(a, 0 if a < 0 else 90, 18.):
            for e in (-.0145, .0145):
                x, y, h = path(t, s, o + e)
                r = Matrix.Rotation(h, 3, 'Z')
                mb.box((x, y, C.RAIL_TOP - .080), (.62, .014, .072), 0, r)
                for d in (-.23, -.08, .08, .23):
                    p = Vector((x, y, C.RAIL_TOP - .080)) + r @ Vector((d, 0, 0))
                    q = r @ Vector((0, math.copysign(.020, e), 0))
                    mb.tube(p, p + q, .013, mat=1, seg=6)
            x, y, h = path(t, s, o)
            mb.box((x, y, C.RAIL_TOP + .0012), (.004, .068, .0012), 1, Matrix.Rotation(h, 3, 'Z'))
    obj("Eclisses", mb.mesh("Eclisses", [steel, iron], 40), col)

    mb = MeshBuilder()
    rng = np.random.default_rng(21)
    for s in np.arange(-95, -4.2, 1.):                                    # caniveau à câbles, dalles jointives
        mb.box((s, -3.12 + rng.normal(0, .006), -.215), (.985, .36, .11), 0, Matrix.Rotation(rng.normal(0, .006), 3, 'Z'))
        for dx in (-.25, .25):
            mb.box((s + dx, -3.12, -.158), (.10, .035, .006), 2)
    for s in np.arange(-90, 0, 30):                                       # bornes hectométriques
        mb.box((s + 4, 3.6, .0), (.13, .20, .62), 1)
        mb.tube((s + 4, 3.5, .31), (s + 4, 3.7, .31), .065, mat=1, seg=16)
    ob = obj("Caniveau", mb.mesh("Caniveau", [beton, white, dark], 40), col)
    ob.modifiers.new("Biseau", 'BEVEL').width = .008

    # signal lumineux en amont : feu orange clignotant éteint, feu rouge allumé
    mb = MeshBuilder()
    red = material("Signal_rouge", (1, .02, .01), .2, emission=(1, .03, .015), strength=7.)
    off = material("Signal_eteint", (.05, .04, .02), .15, coat=1.)
    x, y = -24., 3.35
    mb.tube((x, y, -.3), (x, y, 3.6), .055, .048, 0)
    mb.box((x, y, -.15), (.42, .42, .3), 3)
    mb.box((x - .02, y, 3.35), (.14, .42, .98), 0)
    for z, m in ((3.62, 2), (3.34, 1), (3.06, 2)):
        mb.tube((x - .09, y, z), (x - .10, y, z), .095, mat=m, seg=24)
        for k in range(9):                                                 # visière
            a, b = math.pi * k / 9, math.pi * (k + 1) / 9
            p = [Vector((0, math.cos(u) * .11, math.sin(u) * .11)) for u in (a, b)]
            c = Vector((x - .09, y, z))
            mb.add([c + p[0], c + p[1], c + p[1] + Vector((-.17, 0, 0)), c + p[0] + Vector((-.17, 0, 0))], [(0, 1, 2, 3)], 0)
    for z in np.arange(.5, 2.7, .3):
        mb.tube((x, y - .14, z), (x, y + .14, z), .011, mat=0, seg=8)
    obj("Signal", mb.mesh("Signal", [dark, red, off, beton], 40), col)

    mb = MeshBuilder()                                                     # clôture de bois, côté nord
    pts = []
    for s in np.arange(-96, 112, 2.6):
        x, y, h = path(SIDE, s, 7.4)
        t = rng.uniform(1.08, 1.18)
        lean = Vector((rng.normal(0, .02), rng.normal(0, .02), t))
        p = Vector((x, y, -.35))
        mb.tube(p, p + lean, .052, .045, 0, 8)
        pts.append(p + lean)
    for a, b in zip(pts, pts[1:]):
        for z in (-.12, -.55):
            d = Vector((0, 0, z + rng.normal(0, .012)))
            mb.tube(a + d - (b - a) * .02, b + d + (b - a) * .02, .032, .028, 0, 6)
    obj("Cloture", mb.mesh("Cloture", [material("Bois_gris", (.17, .15, .125), .92, 0, 6, .004, 30, (.30, .275, .235),
                                               stretch=(1, 1, .3))], 50), col)


def _catenary(col):
    pole = material("Poteau", (.10, .13, .12), .5, .6, 5, .001, 60, (.15, .17, .16))
    wire = material("Fil", (.05, .04, .035), .5, .8)
    ins = material("Isolateur", (.30, .10, .05), .25, coat=.5)
    mb = MeshBuilder()
    spots = [(MAIN, s, 1) for s in range(-160, -10, 30)]
    spots += [(MAIN, s, -1) for s in (14, 42, 72, 102)] + [(SIDE, s, 1) for s in (14, 42, 72, 102)]
    for t, s, sd in spots:
        x, y, h = path(t, s, 3.3 * sd)
        x2, y2, _ = path(t, s, 0)
        mb.tube((x, y, -.4), (x, y, 6.6), .11, .075, 0)
        mb.tube((x, y, 6.1), (x2, y2, 6.0), .028, mat=0, seg=8)
        mb.tube((x, y, 6.55), (x2 + (x - x2) * .35, y2 + (y - y2) * .35, 6.05), .014, mat=0, seg=6)
        mb.tube((x2, y2, 5.98), (x2, y2, 5.62), .02, mat=2, seg=8)
        mb.box((x, y, .1), (.5, .5, .5), 0)
    for t, a in ((MAIN, C.TRACK_START), (SIDE, 0)):
        for z, r in ((5.6, .008), (6.0, .006)):
            fr = _frames(t, a, C.TRACK_END, 0, z)
            mb.sweep([(r, 0), (0, r), (-r, 0), (0, -r)], fr, 1)
    obj("Catenaire", mb.mesh("Catenaire", [pole, wire, ins], 40), col)


def animate_switch(decision, f_start, f_end, frames_all):
    """Levier, tringle et lames : position A au départ, position B si l'aiguillage bascule."""
    f = np.arange(f_start, f_end + 1) if decision == "B" else np.array([frames_all[0]])
    k = np.zeros(len(f)) if decision != "B" else np.clip((f - f_start) / max(1, f_end - f_start), 0, 1)
    k = k * k * (3 - 2 * k)
    o = lambda n: bpy.data.objects[C.PREFIX + n]
    write_curve(o("Levier"), "rotation_euler", 0, f, math.radians(C.LEVER_ANGLE) * (1 - 2 * k))
    # voie principale active : lame principale plaquée, lame secondaire ouverte
    a = C.BLADE_THROW / C.BLADE_LENGTH
    write_curve(o("Lame_principale"), "rotation_euler", 2, f, a * k)
    write_curve(o("Lame_secondaire"), "rotation_euler", 2, f, -a * (1 - k))
    write_curve(o("Tringle"), "location", 1, f, C.BLADE_THROW * (.5 - k))
