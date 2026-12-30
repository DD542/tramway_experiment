"""Cinq caméras imposées et une caméra sur le décideur, plus une caméra maîtresse qui les enchaîne sans coupure."""
import math
import bpy
import numpy as np
from mathutils import Quaternion, Vector

from . import bubble, config as C
from .railway import DECIDER_POS, MAIN, path
from .utils import clear_anim, collection, get_scene, obj, write_curve, write_vector

NAMES = {1: "Cam1_Aerienne", 2: "Cam2_Levier", 3: "Cam3_Tramway", 4: "Cam4_Personnages", 5: "Cam5_Bifurcation",
         6: "Cam6_Decideur"}
MASTER, FREE = "Cam_Sequence", "Cam_Transition"
LENS = {1: 33, 2: 26, 3: 32, 4: 33, 5: 30, 6: 34}


def build():
    col = collection("Cameras")
    for name in list(NAMES.values()) + [MASTER, FREE]:
        cd = bpy.data.cameras.new(C.PREFIX + name)
        cd.clip_start, cd.clip_end, cd.sensor_width = .05, 1500, 36
        cam = obj(name, cd, col)
        cam.rotation_mode = 'QUATERNION'
        cd.dof.use_dof = False                               # activée au rendu seulement (interface.depth_of_field)
        cd.dof.aperture_fstop = 5.6
    get_scene().camera = bpy.data.objects[C.PREFIX + MASTER]


def cam(key):
    return bpy.data.objects[C.PREFIX + (NAMES[key] if isinstance(key, int) else key)]


def _aim(p, t):
    return (Vector(t) - Vector(p)).to_track_quat('-Z', 'Y')


def _poses(fronts, track, clock):
    """Position, orientation, focale, distance de mise au point de chaque caméra."""
    n = len(fronts)
    out = {}
    u = np.clip(np.asarray(clock) / 22., 0, 1)               # indépendant de la décision

    def pack(ps, ts, lens):
        q = [_aim(p, t) for p, t in zip(ps, ts)]
        return (np.array(ps, float), np.array(q), np.full(n, float(lens)),
                np.array([(Vector(t) - Vector(p)).length for p, t in zip(ps, ts)]))

    out[1] = pack([(-17 + 5 * k, -25 + 2 * k, 21 - 1.5 * k) for k in u], [(12, 0, .5)] * n, LENS[1])
    bob = [(.006 * math.sin(f / 23.), .004 * math.sin(f / 31.)) for f in np.asarray(clock) * 30]
    out[2] = pack([(-4.05 + a, -4.35, 2.02 + b) for a, b in bob],          # par-dessus l'épaule du décideur
                  [(7 + a * 3, -.95, .78 + b * 3) for a, b in bob], LENS[2])
    d = Vector(DECIDER_POS)
    out[6] = pack([(1.15 + a, -2.02 + b, 1.62 + b) for a, b in bob], [d + Vector((.15, .42, 1.26))] * n, LENS[6])
    ps, ts = [], []
    for s in fronts:
        c = s - C.TRAM_LENGTH / 2
        x, y, h = path(track, c)
        ps.append((x + 7.5, y - 13.5, 1.9))
        ts.append((x + 1.2, y, 1.75))
    out[3] = pack(ps, ts, LENS[3])
    x, y, h = path(MAIN, C.PEOPLE_S)
    back, left = Vector((-math.cos(h), -math.sin(h), 0)), Vector((-math.sin(h), math.cos(h), 0))
    out[4] = pack([Vector((x, y, 1.62)) + back * (4.3 - .35 * k) + left * (1.5 - 1.6 * k) for k in u],
                  [Vector((x, y, 1.18)) - back * 1.4] * n, LENS[4])
    out[5] = pack([(-7.5 + 2.2 * k, 3.6 - .8 * k, 1.05 + .5 * k) for k in u], [(14, -.3, .55)] * n, LENS[5])
    return out


def animate(frames, fronts, track, plan, fps, clock):
    """plan = [(image, numéro de caméra), ...] pour la caméra maîtresse."""
    P = _poses(fronts, track, clock)
    for k, (p, q, lens, dist) in P.items():
        _write(cam(k), frames, p, q, lens, dist)
    f = np.asarray(frames, float)
    first = plan[0][1]
    p, q, lens, dist = (a.copy() for a in P[first])
    dur = min(1.1 * fps, plan[4][0] * .16)
    for f0, k in plan[1:]:
        w = np.clip((f - f0) / dur, 0, 1)
        w = w * w * w * (w * (6 * w - 15) + 10)
        tp, tq, tl, td = P[k]
        gap = np.linalg.norm(tp - p, axis=1)
        lift = np.sin(w * math.pi) * np.minimum(6, gap * .10)               # passe au-dessus des obstacles
        p = p + (tp - p) * w[:, None]
        p[:, 2] += lift
        q = np.array([Quaternion(a).slerp(Quaternion(b), float(x)) for a, b, x in zip(q, tq, w)])
        lens, dist = lens + (tl - lens) * w, dist + (td - dist) * w
    _write(cam(MASTER), frames, p, q, lens, dist)


def _write(ob, frames, p, q, lens, dist):
    q = q.copy()
    for i in range(1, len(q)):
        if np.dot(q[i], q[i - 1]) < 0:
            q[i] = -q[i]
    clear_anim(ob)
    clear_anim(ob.data)
    write_vector(ob, "location", frames, p)
    write_vector(ob, "rotation_quaternion", frames, q)
    write_curve(ob.data, "lens", 0, frames, lens)
    write_curve(ob.data, "dof.focus_distance", 0, frames, dist)


def transition_to(key, seconds=1.0):
    """Déplacement en temps réel de la vue courante vers une autre caméra (hors séquence)."""
    scene = get_scene()
    src, dst, free = scene.camera, cam(key), cam(FREE)
    if src == dst:
        return
    clear_anim(free)
    clear_anim(free.data)
    state = {"k": 0, "n": max(1, int(seconds * 30)), "gen": free.get("gen", 0) + 1}
    free["gen"] = state["gen"]
    p0, q0, l0 = src.matrix_world.to_translation(), src.matrix_world.to_quaternion(), src.data.lens
    free.location, free.rotation_quaternion, free.data.lens = p0, q0, l0
    free.data.dof.use_dof = False
    scene.camera = free
    bubble.aim(dst)

    def tick():
        if get_scene() is None or free.get("gen") != state["gen"]:
            return None
        state["k"] += 1
        w = state["k"] / state["n"]
        w = w * w * (3 - 2 * w)
        free.location = p0.lerp(dst.matrix_world.to_translation(), w)
        free.rotation_quaternion = q0.slerp(dst.matrix_world.to_quaternion(), w)
        free.data.lens = l0 + (dst.data.lens - l0) * w
        if state["k"] >= state["n"]:
            get_scene().camera = dst
            return None
        return 1 / 30

    if bpy.app.background:
        scene.camera = dst
    else:
        bpy.app.timers.register(tick)
