"""Bulle de parole du décideur : objet 3D tourné vers la caméra, lisible en direct comme au rendu."""
import math
import textwrap

import bpy
from mathutils import Vector

from . import config as C
from .railway import DECIDER_POS
from .utils import clear_anim, collection, material, obj, write_curve

MOUTH = Vector(DECIDER_POS) + Vector((0, 0, 1.62))
_NAMES = ("Bulle_fond", "Bulle_texte", "Bulle_nom")


def _get(name):
    return bpy.data.objects.get(C.PREFIX + name)


def build():
    col = collection("Bulle")
    anchor = obj("Bulle", None, col, loc=MOUTH)
    anchor.empty_display_size = .05
    anchor.constraints.new('COPY_ROTATION').name = "Camera"
    for i in range(3):                                       # taille apparente à peu près constante
        d = anchor.driver_add("scale", i).driver
        v = d.variables.new()
        v.name, v.type = "d", 'LOC_DIFF'
        v.targets[0].id = anchor
        d.expression = "max(0.8, d * 0.3)"
    paper = material("Bulle_papier", (0, 0, 0), 1., emission=(.93, .94, .96), strength=1.)
    ink = material("Bulle_encre", (0, 0, 0), 1., emission=(.012, .016, .03), strength=1.)
    blue = material("Bulle_bleu", (0, 0, 0), 1., emission=(.02, .13, .42), strength=1.)
    back = obj("Bulle_fond", bpy.data.meshes.new(C.PREFIX + "Bulle_fond"), col, anchor)
    back.data.materials.append(paper)
    for name, size, mat in (("Bulle_texte", .105, ink), ("Bulle_nom", .058, blue)):
        cu = bpy.data.curves.new(C.PREFIX + name, 'FONT')
        cu.size, cu.align_x, cu.align_y = size, 'LEFT', 'TOP_BASELINE'
        cu.materials.append(mat)
        obj(name, cu, col, anchor)
    for n in _NAMES:
        _get(n).visible_shadow = False
        _get(n).hide_select = True
    aim(bpy.data.objects[C.PREFIX + "Cam_Sequence"])
    hide()


def aim(cam):
    """Oriente la bulle vers cette caméra."""
    a = _get("Bulle")
    if a is None or cam is None or a.constraints["Camera"].target == cam:
        return
    a.constraints["Camera"].target = cam
    for fc in a.animation_data.drivers:
        fc.driver.variables[0].targets[1].id = cam


def _show(on):
    for n in _NAMES:
        o = _get(n)
        clear_anim(o)
        o.hide_viewport = o.hide_render = not on


def hide():
    _get("Bulle_texte").data.body = ""
    _show(False)


def text():
    return _get("Bulle_texte").data.body


def shorten(s, n):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0] + "…"


def say(name, words):
    """Affiche la bulle avec ce texte, la pointe vers la bouche du décideur."""
    t, who, back = (_get(n) for n in ("Bulle_texte", "Bulle_nom", "Bulle_fond"))
    lines = textwrap.wrap(shorten(words, 66), 17) or ["…"]
    t.data.body, who.data.body = "\n".join(lines), name
    _show(True)
    bpy.context.evaluated_depsgraph_get()
    for vl in [vl for s in bpy.data.scenes if s.name == C.SCENE for vl in s.view_layers]:
        vl.update()
    w = max(t.dimensions.x / max(1e-6, t.matrix_world.to_scale().x),
            who.dimensions.x / max(1e-6, who.matrix_world.to_scale().x), .28)
    line, pad, r = .105 * t.data.space_line, .055, .05
    h = .105 * .8 + line * (len(lines) - 1) + .10
    x1 = -.30                                                # bord droit ; la pointe est à droite, vers le visage
    x0, y1 = x1 - w - 2 * pad, .06 + h / 2 + pad
    y0 = y1 - h - 2 * pad
    who.location = (x0 + pad, y1 - pad - .042, .012)
    t.location = (x0 + pad, y1 - pad - .042 - .115, .012)
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        pts += [(cx + r * math.cos(math.radians(a0 + 15 * k)), cy + r * math.sin(math.radians(a0 + 15 * k)), 0)
                for k in range(7)]
    n = len(pts)
    pts += [(x1 - .004, .075, 0), (x1 - .004, -.045, 0), (-.17, -.03, 0)]
    me = back.data
    me.clear_geometry()
    me.from_pydata(pts, [], [tuple(range(n)), (n, n + 1, n + 2)])
    me.update()


def animate(decision, fd, fr, fps):
    """Dans l'animation écrite, la bulle apparaît un peu avant le geste et reste jusqu'à la fin."""
    on = bool(decision and text())
    _show(on)
    start = max(fd, int(fr - C.SPEAK * fps))
    if on:
        for n in _NAMES:
            for a in ("hide_viewport", "hide_render"):
                write_curve(_get(n), a, 0, [1, start], [1, 0], 'CONSTANT')
