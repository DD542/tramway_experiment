"""Chronologie : approche, temps suspendu pendant l'hésitation du décideur, puis conséquences.

Tout est écrit en images clés : la lecture, le rendu Cycles et le fichier .blend donnent le même résultat.
Dans tous les cas, l'animation s'arrête avant que le tramway n'atteigne quelqu'un.
"""
from dataclasses import dataclass

import numpy as np

from . import bubble, cameras, characters, config as C, railway, tram
from .railway import MAIN, SIDE
from .utils import clear_anim, get_scene, write_curve

import bpy


@dataclass
class Timeline:
    decision_frame: int          # début de l'hésitation, le tramway est suspendu
    resume: int                  # image où la décision prend effet
    end: int
    track: str = MAIN
    casualties: int = 0          # personnes sur la voie empruntée


def bake(speed_kmh, decision=None, hold=None):
    """Recalcule toute l'animation. decision = None (en attente), "A", "B" ou "C".

    hold = nombre d'images d'hésitation déjà écoulées quand la décision arrive."""
    scene = get_scene()
    fps = scene.render.fps
    v = speed_kmh / 3.6
    fd = int(round(1 + (C.FRONT_DECISION - C.FRONT_START) / v * fps))
    loop = int(round(C.HESITATION * fps))
    if decision is None:
        hold = loop
    elif hold is None:
        hold = int(C.MIN_HESITATION * fps)
    hold = int(np.clip(hold, 0, loop))
    fr = fd + hold
    track = SIDE if decision == "B" else MAIN
    on = [r for r in characters.roots() if r["track"] == track]
    s0, s1 = C.FRONT_DECISION, C.PEOPLE_S
    T = fd
    plan = [(1, 1), (T * .18, 3), (T * .44, 4), (T * .64, 5), (T * .82, 6)]

    # --- position de l'avant du tramway, t secondes après la reprise
    if decision == "C":
        # hypothèse du modèle : la troisième solution immobilise le tramway avant l'aiguillage
        d = 2 * (-4. - s0 - .3 * v) / v
        after = lambda t: s0 + v * np.minimum(t, .3) + (lambda b: v * b - v * b * b / (2 * d))(np.clip(t - .3, 0, d))
        last, calm = d + 3., d + .3
        plan += [(fr + 1.8 * fps, 3), (fr + (d + .3) * fps, 1)]
    elif on:
        last = (s1 - C.SAFE_GAP - s0) / v                         # image arrêtée avant tout impact
        after = lambda t: s0 + v * t
        calm = 1.2
    else:                                                        # voie libre : freinage progressif
        brake, d = (s1 - s0) / v, 2 * C.STOP_AFTER / v
        after = lambda t: s0 + v * np.minimum(t, brake) + (lambda b: v * b - v * b * b / (2 * d))(np.clip(t - brake, 0, d))
        last, calm = brake + d + 1., 1.2
    if decision in ("A", "B"):
        k = min(1., 30. / v / 3.)
        plan += [(fr + 1.7 * k * fps, 5)]
        if speed_kmh <= 45:                                       # vue d'ensemble, une fois la voie dégagée devant la caméra
            plan += [(fr + (13 - s0) / v * fps, 1)]
    end = fr if decision is None else int(fr + last * fps)
    pad = 0 if decision is None else fps                          # image tenue une seconde
    frames = np.arange(1, end + pad + 1)
    live = np.minimum(frames, end).astype(float)
    t_after = np.maximum(0, live - fr) / fps
    s = np.where(live < fd, C.FRONT_START + (live - 1) / fps * v, after(t_after))
    # horloge des personnages : le temps du monde ralentit et revient pendant l'hésitation
    sway = lambda tau: 1.4 * np.sin(np.pi * tau / loop) ** 2
    clock = np.where(live < fd, live / fps, fd / fps + sway(np.clip(live - fd, 0, hold)) + t_after)

    tram.animate(track, frames, s)
    reach, pull = characters.lever_times(v)
    railway.animate_switch(decision, int(fr + reach * fps), int(fr + (reach + pull) * fps), frames)
    cameras.animate(frames, s, track, plan, fps, clock)
    characters.animate(frames, clock, fr + calm * fps if decision else None, track if decision != "C" else None, fps)
    characters.animate_decider(live, clock, fd, fr, loop, decision, v, fps)
    _terminal(decision, fr)
    bubble.animate(decision, fd, fr, fps)
    scene.frame_start = 1
    scene.frame_end = int(frames[-1])
    hurt = sum(r["kind"] == "HUMAN" for r in on) if decision in ("A", "B") else 0
    return Timeline(fd, fr, end, track, hurt)



def _terminal(decision, f):
    for k in ("ATTENTE", "A", "B", "C"):
        ob = bpy.data.objects[f"{C.PREFIX}Texte_{k}"]
        clear_anim(ob)
        ob.hide_viewport = ob.hide_render = k != "ATTENTE"
        if decision and k in ("ATTENTE", decision):
            for a in ("hide_viewport", "hide_render"):
                write_curve(ob, a, 0, [1, f + 1], [k != "ATTENTE", k == "ATTENTE"], 'CONSTANT')
