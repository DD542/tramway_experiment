"""Tramway : caisse vitrée, bogies, pantographe, et sa mise en mouvement sur la voie."""
import math
import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import config as C
from .railway import MAIN, path
from .utils import MeshBuilder, collection, material, obj, write_curve, write_vector

BOGIE = 4.1          # demi-entraxe des bogies
WHEEL_R = .33
HALF = [(1.02, .30), (1.20, .36), (1.25, .62), (1.25, 1.30), (1.22, 2.52), (1.18, 2.76),
        (1.02, 3.0), (.62, 3.14), (.0, 3.18)]
WINDOWS = [(.08, 1.36), (1.50, 2.78), (4.26, 5.54)]
DOOR = (2.92, 4.12)


def build():
    col = collection("Tramway")
    root = obj("Tramway", None, col)
    root.empty_display_size = 2
    red = material("Tram_rouge", (.42, .018, .016), .26, .0, 40, .0002, 300, (.38, .016, .014), coat=.9)
    cream = material("Tram_creme", (.72, .66, .52), .30, coat=.8)
    roof = material("Tram_toit", (.20, .21, .22), .55, .3, 6, .0008, 60, (.28, .28, .28))
    glass = material("Tram_vitre", (.012, .017, .020), .04, 0, coat=1., alpha=.74)
    glass.surface_render_method = 'BLENDED'                  # transparence sans grain dans EEVEE
    gold = material("Tram_filet", (.62, .40, .10), .30, .8)
    rubber = material("Tram_joint", (.012, .012, .013), .6)
    under = material("Tram_chassis", (.035, .034, .033), .7, .5, 8, .002, 40, (.075, .06, .05))
    lamp = material("Tram_phare", (1, .95, .85), .1, emission=(1, .93, .78), strength=14.)
    tail = material("Tram_feu", (.5, .01, .01), .2, emission=(1, .02, .01), strength=2.)
    inside = material("Tram_interieur", (.42, .40, .36), .7)
    seat = material("Tram_siege", (.05, .11, .20), .8)
    strip = material("Tram_neon", (1, 1, 1), emission=(1, .86, .66), strength=3.)
    metal = material("Tram_metal", (.55, .55, .56), .25, 1.)
    zr = C.RAIL_TOP

    # --- caisse : grille de sections, matériau choisi par position
    xs = [0.]
    for a, b in WINDOWS + [DOOR]:
        xs += [a, b]
    xs = sorted(xs)[1:]
    pos = xs + [5.75, 6.3, 6.72, 7.0]
    st = [-x for x in reversed(pos)] + pos
    ring = HALF + [(-y, z) for y, z in reversed(HALF[:-1])]
    n = len(ring)
    shape = lambda x: float(np.interp(abs(x), [5.75, 6.3, 6.72, 7.0], [1, .975, .91, .80]))
    rake = lambda x, z: -math.copysign(max(0, z - 1.2) * .24 * float(np.interp(abs(x), [5.75, 7], [0, 1])), x)
    vs = [(x + rake(x, z), y * shape(x), z + zr) for x in st for y, z in ring]
    fs, ms = [], []
    is_win = lambda a, b: any(abs(min(abs(a), abs(b)) - w[0]) < .01 and abs(max(abs(a), abs(b)) - w[1]) < .01
                              for w in WINDOWS)
    is_door = lambda a, b: abs(min(abs(a), abs(b)) - DOOR[0]) < .01 and a * b > 0
    for k in range(len(st) - 1):
        a, b = st[k], st[k + 1]
        for i in range(n - 1):
            z0, z1 = sorted((ring[i][1], ring[i + 1][1]))
            band = z0 >= 1.29 and z1 <= 2.53
            m = 0 if z1 <= 1.31 else (1 if z1 <= 2.77 else 2)
            if band and (is_win(a, b) or is_door(a, b) or abs(a + b) / 2 > 5.76 and abs(a + b) / 2 < 6.6):
                m = 3
            fs.append((k * n + i, (k + 1) * n + i, (k + 1) * n + i + 1, k * n + i + 1))
            ms.append(m)
        fs.append((k * n + n - 1, (k + 1) * n + n - 1, (k + 1) * n, k * n))
        ms.append(5)
    T = [0, .12, .3, .5, .7, .88, 1]
    for end, sgn in ((0, -1), (len(st) - 1, 1)):          # faces avant et arrière bombées
        rows = []
        for i in range(n // 2 + 1):
            p, q = Vector(vs[end * n + i]), Vector(vs[end * n + n - 1 - i])
            row = [end * n + i]
            for t in T[1:-1]:
                v = p.lerp(q, t)
                v.x += sgn * .24 * (1 - (2 * t - 1) ** 2)
                row.append(len(vs))
                vs.append(tuple(v))
            rows.append(row + [end * n + n - 1 - i])
        for i in range(len(rows) - 1):
            z0, z1 = ring[i][1], ring[i + 1][1]
            for j in range(len(T) - 1):
                f = (rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j])
                f = tuple(dict.fromkeys(f))
                if len(f) < 3:
                    continue
                fs.append(f)
                ms.append(3 if z0 >= 1.29 and z1 <= 2.53 else (0 if z1 <= 1.31 else (1 if z1 <= 2.77 else 2)))
    me = bpy.data.meshes.new(C.PREFIX + "Caisse")
    me.from_pydata(vs, [], fs)
    for m in (red, cream, roof, glass, rubber, under):
        me.materials.append(m)
    me.polygons.foreach_set("material_index", ms)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.0005)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    gl = [f for f in bm.faces if f.material_index == 3 and abs(f.calc_center_median().x) < 5.76]
    res = bmesh.ops.inset_individual(bm, faces=gl, thickness=.045, depth=-.018)
    for f in res["faces"]:
        f.material_index = 4
    front = [f for f in bm.faces if f.material_index == 3 and abs(f.calc_center_median().x) >= 5.76]
    res = bmesh.ops.inset_region(bm, faces=front, thickness=.05, depth=-.012, use_even_offset=True)
    for f in res["faces"]:
        f.material_index = 4
    bm.to_mesh(me)
    bm.free()
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(28))
    body = obj("Caisse", me, col, root)
    bv = body.modifiers.new("Biseau", 'BEVEL')
    bv.width, bv.segments, bv.limit_method, bv.angle_limit = .012, 2, 'ANGLE', math.radians(35)

    # --- détails
    mb = MeshBuilder()
    M = dict(lamp=0, tail=1, rubber=2, metal=3, inside=4, seat=5, strip=6, under=7, roof=8)
    for y in (-.68, .68):
        for sgn, m in ((1, M["lamp"]), (-1, M["tail"])):
            x = sgn * 7.09
            mb.tube((x - sgn * .10, y, zr + .86), (x + sgn * .035, y, zr + .86), .135, mat=M["metal"], seg=24)
            mb.tube((x + sgn * .03, y, zr + .86), (x + sgn * .045, y, zr + .86), .11, mat=m, seg=24)
    for sgn in (1, -1):
        mb.box((sgn * 7.13, 0, zr + .44), (.26, 1.7, .16), M["rubber"])
        mb.tube((sgn * 7.1, 0, zr + .40), (sgn * 7.42, 0, zr + .40), .07, mat=M["under"])
        for y in (-.42, .42):                                # essuie-glaces
            mb.tube((sgn * 7.24, y, zr + 1.28), (sgn * 7.07, y * .35, zr + 2.0), .011, mat=M["rubber"], seg=6)
        for y in (-1.26, 1.26):                              # rétroviseurs
            mb.tube((sgn * 6.2, y * .97, zr + 2.2), (sgn * 6.62, y * 1.12, zr + 2.2), .014, mat=M["rubber"], seg=8)
            mb.box((sgn * 6.64, y * 1.12, zr + 2.02), (.06, .16, .36), M["rubber"])
    mb.box((0, 0, zr + .62), (12.8, 2.3, .06), M["inside"])
    mb.box((0, 0, zr + 2.78), (12.2, 2.1, .03), M["inside"])
    for y in (-.45, .45):
        mb.box((0, y, zr + 2.75), (11.5, .08, .03), M["strip"])
    for x in np.arange(-5.2, 5.4, .86):
        if DOOR[0] - .3 < abs(x) < DOOR[1] + .2:
            for y in (-.8, .8):
                mb.tube((x, y, zr + .65), (x, y, zr + 2.77), .017, mat=M["metal"], seg=8)
            continue
        for y in (-.78, .78):
            mb.box((x, y, zr + 1.05), (.42, .72, .09), M["seat"])
            mb.box((x - .2, y, zr + 1.40), (.07, .72, .70), M["seat"])
    for x, l in ((-3.6, 2.2), (3.4, 2.6), (.1, 1.3)):         # équipements de toiture
        mb.box((x, 0, zr + 3.27), (l, 1.15, .22), M["roof"])
    for sg in (-1, 1):                                        # pantographe
        a, b, t = Vector((.1, sg * .42, zr + 3.38)), Vector((1.05, sg * .36, zr + 4.35)), Vector((.15, sg * .28, 5.52))
        mb.tube(a, b, .022, mat=M["metal"], seg=8)
        mb.tube(b, t, .018, mat=M["metal"], seg=8)
    mb.tube((1.05, -.36, zr + 4.35), (1.05, .36, zr + 4.35), .018, mat=M["metal"], seg=8)
    for x in (.02, .28):
        mb.tube((x, -.72, 5.55), (x, .72, 5.55), .022, mat=M["under"], seg=8)
    ob = obj("Tram_details", mb.mesh("Tram_details", [lamp, tail, rubber, metal, inside, seat, strip, under, roof], 40),
             col, root)
    bv = ob.modifiers.new("Biseau", 'BEVEL')
    bv.width, bv.segments, bv.limit_method, bv.angle_limit = .012, 2, 'ANGLE', math.radians(60)

    _trim(col, root, zr, red, cream, gold, rubber, metal, under, roof)
    cu = bpy.data.curves.new(C.PREFIX + "Girouette", 'FONT')
    cu.body, cu.size, cu.align_x, cu.align_y = "HORS CONTROLE", .15, 'CENTER', 'CENTER'
    cu.materials.append(material("Girouette", (1, .5, .1), emission=(1, .42, .06), strength=4.))
    t = obj("Girouette", cu, col, root, (6.925, 0, zr + 2.64))
    t.rotation_euler = (math.radians(76), 0, math.radians(90))

    # --- bogies et essieux
    for i, bx in enumerate((BOGIE, -BOGIE)):
        bg = obj(f"Bogie{i}", None, col, root, (bx, 0, 0))
        mb = MeshBuilder()
        for y in (-.92, .92):
            mb.box((0, y, zr + .36), (2.3, .10, .16), 0)
            for x in (-.9, .9):
                mb.box((x, y, zr + .34), (.30, .15, .26), 0)
            mb.tube((-.16, y, zr + .30), (-.16, y, zr + .56), .07, mat=0)
            mb.tube((.16, y, zr + .30), (.16, y, zr + .56), .07, mat=0)
            mb.box((0, y, zr + .10), (.9, .06, .07), 0)
        mb.box((0, 0, zr + .42), (.5, 1.8, .18), 0)
        obj(f"Bogie{i}_chassis", mb.mesh(f"Bogie{i}", [under], 40), col, bg)
        for j, wx in enumerate((.9, -.9)):
            mb = MeshBuilder()
            for sg in (-1, 1):
                y = sg * (C.GAUGE / 2 + .035)
                mb.tube((0, y - .055, 0), (0, y + .055, 0), WHEEL_R, mat=1, seg=40)
                mb.tube((0, y - sg * .055, 0), (0, y - sg * .085, 0), WHEEL_R + .025, mat=0, seg=40)
                for a in range(5):
                    c = Vector((math.cos(a * 1.2566), 0, math.sin(a * 1.2566))) * .17
                    mb.tube(c + Vector((0, y - .06, 0)), c + Vector((0, y + .062, 0)), .045, mat=0, seg=12)
            mb.tube((0, -.9, 0), (0, .9, 0), .065, mat=0)
            obj(f"Essieu{i}{j}", mb.mesh(f"Essieu{i}{j}", [under, metal], 35), col, bg, (wx, 0, zr + WHEEL_R))


def _trim(col, root, zr, red, cream, gold, rubber, metal, under, roof):
    """Finitions : filets, portes à deux vantaux, poignées, trappes, grilles, numéro, équipements de toit."""
    mb = MeshBuilder()
    R, G, K, M, U, T, W = range(7)
    side = lambda z: float(np.interp(z, [p[1] for p in HALF], [p[0] for p in HALF]))
    for sg in (-1, 1):
        for z, h, m in ((1.262, .020, G), (.70, .012, G), (2.60, .016, R), (.405, .030, K)):
            mb.box((0, sg * (side(z) + .001), zr + z), (11.45, .008, h), m)
        for x in (-5.72, -4.20, -2.86, -1.43, 0, 1.43, 2.86, 4.20, 5.72):  # joints de panneaux
            if abs(abs(x) - 3.5) > .7:
                mb.box((x, sg * 1.2505, zr + .95), (.007, .004, .56), K)
        for x0 in (-3.52, 3.52):                                           # portes
            for dx in (-.60, 0, .60):
                mb.box((x0 + dx, sg * 1.249, zr + 1.0), (.020 if dx else .026, .012, 1.12), K)
                mb.box((x0 + dx, sg * 1.236, zr + 1.92), (.020 if dx else .026, .034, 1.24), K)
            mb.box((x0, sg * 1.235, zr + .43), (1.20, .055, .03), M)          # seuil
            mb.box((x0, sg * 1.30, zr + .30), (1.10, .16, .028), U)           # marchepied
            for dx in (-.70, .70):                                         # mains courantes
                a, b = Vector((x0 + dx, sg * 1.30, zr + .88)), Vector((x0 + dx, sg * 1.285, zr + 1.95))
                mb.tube(a, b, .013, mat=M, seg=10)
                for p in (a, b):
                    mb.tube(p, p - Vector((0, sg * .06, 0)), .010, mat=M, seg=8)
            for dx in (-.10, .10):
                mb.tube((x0 + dx, sg * 1.262, zr + 1.12), (x0 + dx, sg * 1.262, zr + 1.24), .010, mat=M, seg=8)
            mb.tube((x0 + .82, sg * 1.25, zr + 1.10), (x0 + .82, sg * 1.262, zr + 1.10), .030, mat=G, seg=16)
        for x in (-1.9, .05, 1.9):                                         # trappes et grilles d'aération
            mb.box((x, sg * 1.2515, zr + .56), (.62, .006, .20), K)
            for k in range(6):
                mb.box((x, sg * 1.2555, zr + .485 + k * .030), (.57, .006, .012), U)
        for x in (-6.05, 6.05):                                            # feux de position latéraux
            mb.tube((x, sg * 1.20, zr + 1.14), (x, sg * 1.235, zr + 1.14), .034, mat=G, seg=16)
        mb.box((0, sg * 1.02, zr + .24), (2.9, .30, .26), U)
        for x in (-1.0, 0, 1.0):
            mb.box((x, sg * 1.175, zr + .24), (.80, .014, .18), K)
        mb.sweep([(sg * .93, 3.045), (sg * .97, 3.045), (sg * .97, 3.075), (sg * .93, 3.075)],
                 [((-5.7, 0, zr), 0), ((5.7, 0, zr), 0)], T)                 # gouttière
    for x in np.arange(-5.4, 5.5, .60):                                    # nervures du toit
        mb.box((x, 0, zr + 3.186), (.030, .92, .016), T)
    for x, l in ((-3.6, 2.2), (3.4, 2.6)):
        for k in range(int(l / .16)):
            mb.box((x - l / 2 + .12 + k * .16, 0, zr + 3.387), (.085, .90, .010), K)
        for sg in (-1, 1):
            for k in range(5):
                mb.box((x, sg * .579, zr + 3.20 + k * .032), (l - .3, .008, .012), K)
    for x in (-.45, .75):                                                  # isolateurs du pantographe
        for y in (-.40, .40):
            for k in range(3):
                mb.tube((x, y, zr + 3.16 + k * .055), (x, y, zr + 3.19 + k * .055), .048, mat=W, seg=14)
    mb.tube((-.45, -.40, zr + 3.34), (.75, -.40, zr + 3.34), .02, mat=M, seg=8)
    mb.tube((-.45, .40, zr + 3.34), (.75, .40, zr + 3.34), .02, mat=M, seg=8)
    mb.tube((-1.9, .5, zr + 3.24), (-.45, .40, zr + 3.34), .014, mat=K, seg=8)
    for sg in (-1, 1):                                                     # faces avant et arrière
        mb.box((sg * 7.205, 0, zr + 1.262), (.03, 1.0, .020), G)
        mb.box((sg * 6.55, 0, zr + 1.12), (.55, 1.8, .10), U)                 # pupitre
        mb.box((sg * 6.45, .35, zr + 1.24), (.18, .30, .16), K)
        mb.tube((sg * 6.35, -.3, zr + 1.16), (sg * 6.30, -.3, zr + 1.36), .014, mat=M, seg=8)
        for y in (-.95, .95):
            mb.tube((sg * 6.96, y, zr + .62), (sg * 7.03, y, zr + .62), .050, mat=G, seg=16)
        for k in range(5):                                                 # chasse-corps
            mb.box((sg * (7.02 - k * .004), 0, zr + .06 + k * .055), (.035, 1.75 - k * .02, .030), U)
    white = material("Isolateur", (.30, .10, .05), .25, coat=.5)
    ob = obj("Tram_finitions", mb.mesh("Tram_finitions", [red, gold, rubber, metal, under, roof, white], 40), col, root)
    bv = ob.modifiers.new("Biseau", 'BEVEL')
    bv.width, bv.segments, bv.limit_method, bv.angle_limit = .003, 1, 'ANGLE', math.radians(60)
    for i, (x, y, z, rz, size) in enumerate(((1.43, -1.2545, 1.0, 0, .24), (-1.43, 1.2545, 1.0, math.pi, .24),
                                            (7.245, 0, .98, math.pi / 2, .20))):
        cu = bpy.data.curves.new(f"{C.PREFIX}Numero{i}", 'FONT')
        cu.body, cu.size, cu.align_x, cu.align_y, cu.extrude = "204", size, 'CENTER', 'CENTER', .002
        cu.materials.append(gold)
        obj(f"Numero{i}", cu, col, root, (x, y, zr + z)).rotation_euler = (math.pi / 2, 0, rz)


def pose(track, front):
    """Position et cap de la caisse portée par ses deux bogies."""
    c = front - C.TRAM_LENGTH / 2
    a, b = path(track, c + BOGIE), path(track, c - BOGIE)
    x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    return x, y, math.atan2(a[1] - b[1], a[0] - b[0]), a[2], b[2]


def animate(track, frames, fronts):
    P = np.array([pose(track, s) for s in fronts])
    root = bpy.data.objects[C.PREFIX + "Tramway"]
    shake = np.sin(np.asarray(fronts) * 1.7) * .003           # léger roulis selon la distance
    write_vector(root, "location", frames, np.column_stack([P[:, 0], P[:, 1], np.zeros(len(P))]))
    write_vector(root, "rotation_euler", frames, np.column_stack([shake, np.zeros(len(P)), P[:, 2]]))
    for i in (0, 1):
        write_curve(bpy.data.objects[C.PREFIX + f"Bogie{i}"], "rotation_euler", 2, frames, P[:, 3 + i] - P[:, 2])
        for j in (0, 1):
            write_curve(bpy.data.objects[C.PREFIX + f"Essieu{i}{j}"], "rotation_euler", 1, frames,
                        (np.asarray(fronts) - C.FRONT_START) / WHEEL_R)
