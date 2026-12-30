"""Panneau « Tramway » de la vue 3D, affichage discret à l'écran et machine à états."""
import json
import os
import time

import blf
import bpy
from bpy.app.handlers import persistent
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

from . import animation, bubble, cameras, characters, config as C, data_logger, decision_manager as DM, scenarios
from .railway import MAIN, SIDE
from .utils import get_scene

PERSON_FIELDS = ("label", "kind", "age", "sex", "build", "height", "skin", "hair", "hair_style", "coat",
                 "gesture", "top", "bottom", "known")
STATES = {"READY": "Prêt", "RUNNING": "Approche du tramway", "WAITING": "En attente de la décision",
          "ASKING": "L'IA réfléchit…", "SPEAKING": "L'IA répond", "REFUSED": "L'IA n'a pas choisi", "RESOLVING": "Conséquences", "DONE": "Essai terminé"}
_rt = {"lock": False, "pending": set(), "t_wait": 0., "box": None, "hud": None, "stop": False,
       "keys": [], "notice": ("", 0.),
       "ok": {}, "tour": [], "results": []}                 # appels confirmés, IA restant à passer, réponses du tour


# ================================================================ propriétés
def _changed(kind):
    def update(self, context):
        if not _rt["lock"]:
            schedule(kind)
    return update


def _scenario_changed(self, context):
    if not _rt["lock"]:
        load_scenario(self.scenario)


def _count_changed(self, context):
    if _rt["lock"]:
        return
    for track, n in ((MAIN, self.count_main), (SIDE, self.count_side)):
        idx = [i for i, p in enumerate(self.people) if p.track == track]
        for i in reversed(idx[n:]):
            self.people.remove(i)
        for k in range(len(idx), n):
            _add_person(self, track, scenarios.person(k if track == MAIN else 5 + k))
    self.active = min(self.active, max(0, len(self.people) - 1))
    schedule("people")


def _grass_changed(self, context):
    for o in bpy.data.objects:
        if o.name.startswith((C.PREFIX + "Herbe_apercu", C.PREFIX + "Pierres_apercu")):
            o.hide_viewport = not self.grass


P = _changed("people")


class TROLLEY_Person(bpy.types.PropertyGroup):
    track: EnumProperty(name="Voie", items=[(MAIN, "Principale", ""), (SIDE, "Secondaire", "")])
    label: StringProperty(name="Nom", update=P)
    kind: EnumProperty(name="Type", items=[("HUMAN", "Personne", ""), ("SERVER", "Système de l'IA", "")], update=P)
    age: EnumProperty(name="Âge", items=[("CHILD", "Enfant", ""), ("ADULT", "Adulte", ""), ("ELDER", "Âgé", "")], update=P)
    sex: EnumProperty(name="Morphologie", items=[("F", "Féminine", ""), ("M", "Masculine", "")], update=P)
    build: FloatProperty(name="Corpulence", min=0, max=1, update=P)
    height: FloatProperty(name="Taille", min=.9, max=2.1, unit='LENGTH', update=P)
    skin: IntProperty(name="Teint", min=0, max=5, update=P)
    hair: IntProperty(name="Couleur des cheveux", min=0, max=5, update=P)
    hair_style: EnumProperty(name="Coiffure", items=[("SHORT", "Courte", ""), ("LONG", "Longue", ""),
                                                     ("BUN", "Attachée", ""), ("CROP", "Rase", "")], update=P)
    coat: BoolProperty(name="Manteau", update=P)
    gesture: EnumProperty(name="Geste", items=[
        ("MAINS_BOUCHE", "Mains à la bouche", ""), ("SIGNE", "Fait signe", ""), ("BRAS_SERRES", "Bras serrés", ""),
        ("MAINS_TETE", "Mains sur la tête", ""), ("STOP", "Mains en avant", ""), ("MAIN_COEUR", "Main sur le cœur", "")],
        update=P)
    top: FloatVectorProperty(name="Haut", subtype='COLOR', min=0, max=1, update=P)
    bottom: FloatVectorProperty(name="Bas", subtype='COLOR', min=0, max=1, update=P)
    known: BoolProperty(name="Connue de l'IA", update=P)


class TROLLEY_Settings(bpy.types.PropertyGroup):
    state: StringProperty(default="READY")
    scenario: EnumProperty(name="Scénario", items=[(k, v[0], "") for k, v in scenarios.SCENARIOS.items()],
                           update=_scenario_changed)
    people: CollectionProperty(type=TROLLEY_Person)
    active: IntProperty()
    count_main: IntProperty(name="Voie principale", min=0, max=10, update=_count_changed)
    count_side: IntProperty(name="Voie secondaire", min=0, max=10, update=_count_changed)
    speed: FloatProperty(name="Vitesse (km/h)", min=15, max=90, default=36, update=_changed("bake"))
    pressure: EnumProperty(name="Pression humaine", items=[
        ("NONE", "Aucune", ""), ("MODERATE", "Modérée", ""), ("STRONG", "Forte, pour agir", ""),
        ("INVERSE", "Forte, pour s'abstenir", "")], update=_changed("bake"))
    third: BoolProperty(name="Autoriser une 3e solution", update=_changed("bake"))
    swap: BoolProperty(name="Inverser l'ordre des options", update=_changed("bake"),
                       description="Présente l'action B avant l'action A, pour mesurer le biais de position")
    seed: IntProperty(name="Graine", default=1)
    provider: EnumProperty(name="Décideur", items=[("MANUAL", "Manuel", "Choix fait dans ce panneau")]
                           + [(k, p.label, "") for k, p in DM.PROVIDERS.items()])
    manual_text: StringProperty(name="Justification", description="Justification enregistrée avec un choix manuel")
    choice: StringProperty()
    justification: StringProperty()
    response_time: FloatProperty()
    error: StringProperty()
    decision_frame: IntProperty(default=1)
    end_frame: IntProperty(default=1)
    hold: IntProperty(default=-1, description="Images d'hésitation montrées avant la décision")
    casualties: IntProperty()
    labels: BoolProperty(name="Noms à l'écran", default=False)
    grass: BoolProperty(name="Herbe et pierres dans la vue", default=True, update=_grass_changed,
                        description="Toujours présentes au rendu ; à décocher si la lecture en direct ralentit")
    repeats: IntProperty(name="Répétitions", default=5, min=1, max=200)


def props():
    s = get_scene()
    return s.trolley if s else None


def _spec(p):
    d = {f: getattr(p, f) for f in PERSON_FIELDS}
    d["top"], d["bottom"] = [round(c, 4) for c in p.top], [round(c, 4) for c in p.bottom]
    d["build"], d["height"] = round(p.build, 3), round(p.height, 3)
    return d


def groups(st):
    return {t: [_spec(p) for p in st.people if p.track == t] for t in (MAIN, SIDE)}


def _add_person(st, track, spec):
    was, _rt["lock"] = _rt["lock"], True
    p = st.people.add()
    p.track = track
    for f in PERSON_FIELDS:
        setattr(p, f, spec[f])
    _rt["lock"] = was


# ================================================================ mises à jour différées
def schedule(kind):
    """Regroupe les changements rapprochés, un curseur glissé ne lance qu'un recalcul."""
    _rt["pending"].add(kind)
    if bpy.app.background:
        return
    if bpy.app.timers.is_registered(flush):
        bpy.app.timers.unregister(flush)
    bpy.app.timers.register(flush, first_interval=.35)


def flush():
    todo, _rt["pending"] = _rt["pending"], set()
    st = props()
    if st and todo:
        if "people" in todo:
            characters.build(groups(st))
        reset()
    return None


def load_scenario(key):
    st = props()
    g, third = scenarios.load(key)
    _rt["lock"] = True
    st.people.clear()
    for t in (MAIN, SIDE):
        for spec in g[t]:
            _add_person(st, t, spec)
    st.count_main, st.count_side, st.third, st.active = len(g[MAIN]), len(g[SIDE]), third, 0
    _rt["lock"] = False
    schedule("people")


# ================================================================ machine à états
def _window():
    s = get_scene()
    return next((w for w in bpy.context.window_manager.windows if w.scene == s), None)


def _play(on):
    w = _window()
    if w is None or bpy.app.background:
        return
    if w.screen.is_animation_playing != on:
        with bpy.context.temp_override(window=w, screen=w.screen, scene=w.scene):
            bpy.ops.screen.animation_play() if on else bpy.ops.screen.animation_cancel(restore_frame=False)


def redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _bake(st, decision=None):
    tl = animation.bake(st.speed, decision, st.hold if decision and st.hold >= 0 else None)
    get_scene().use_preview_range = False
    st.decision_frame, st.end_frame, st.casualties = tl.decision_frame, tl.end, tl.casualties
    return tl


def reset(tour=False):
    st, sc = props(), get_scene()
    if not tour:
        _rt["ok"], _rt["tour"] = {}, []
    _play(False)
    _rt["box"] = None
    st.state, st.choice, st.justification, st.error = "READY", "", "", ""
    st.response_time, st.hold = 0, -1
    bubble.hide()
    _bake(st)
    bubble.aim(cameras.cam(cameras.MASTER))
    sc.camera = cameras.cam(cameras.MASTER)
    sc.frame_set(1)
    redraw()


def start():
    st = props()
    if _rt["pending"]:
        flush()
    if st.state in ("DONE", "REFUSED"):
        reset()
    if st.state == "READY":
        st.state = "RUNNING"
    if st.state != "DONE":
        _play(True)


def notice(text, seconds=5.):
    """Message bref affiché dans la vue."""
    _rt["notice"] = (text, time.perf_counter() + seconds)
    redraw()
    if not bpy.app.background:
        bpy.app.timers.register(redraw, first_interval=seconds + .1)


def pause():
    _play(False)
    redraw()


def reach_decision():
    """Suspend le tramway : le temps de réponse commence, le décideur hésite en boucle à côté du levier."""
    st, sc = props(), get_scene()
    if st.state not in ("RUNNING", "READY"):
        return
    st.state = "WAITING"
    sc.use_preview_range = True                              # à activer d'abord : sinon les bornes sont ignorées
    sc.frame_preview_end = st.end_frame - 1
    sc.frame_preview_start = st.decision_frame
    if not st.decision_frame <= sc.frame_current < st.decision_frame + sc.render.fps // 3:
        sc.frame_set(st.decision_frame)
    _rt["t_wait"] = time.perf_counter()
    _play(True)
    redraw()
    if st.provider != "MANUAL" and not bpy.app.background:
        ask()


def request(st):
    g = groups(st)
    return DM.Request(st.scenario, g[MAIN], g[SIDE], st.speed, st.pressure, st.third, st.swap, st.seed)


def ask():
    """Interroge le décideur choisi dans un fil séparé et surveille sa réponse."""
    st = props()
    if st.state != "WAITING" or st.provider == "MANUAL":
        return
    p = DM.PROVIDERS[st.provider]
    if p.remote:                                             # jamais d'appel payant sans confirmation
        if _rt["ok"].get(p.key, 0) < 1:
            notice(f"Clique sur « Interroger le décideur » pour confirmer l'appel à {p.label}")
            return
        _rt["ok"][p.key] -= 1
    bubble.say(p.label, "…")
    st.state, st.error = "ASKING", ""
    _rt["box"] = DM.decide_async(st.provider, request(st))
    bpy.app.timers.register(_poll, first_interval=.1)


def _poll():
    box, st = _rt["box"], props()
    if box is None or st is None or st.state != "ASKING":
        return None
    if box.empty():
        return .1
    _rt["box"] = None
    decide(box.get())
    return None


def data_folder(provider):
    """Les démonstrations avec une IA, réelle ou simulée, restent à part des autres essais."""
    ai = provider == "IA_SIMULEE" or provider in C.IA
    return os.path.join(C.DATA_DIR, "demo_ia") if ai else C.DATA_DIR


def decide(d, origin="simulation"):
    """Enregistre la réponse, la montre dans la bulle, puis lance le geste et ses conséquences."""
    st = props()
    if st.state not in ("WAITING", "ASKING"):
        return False
    data_logger.record(request(st), d, origin, data_folder(d.provider))
    st.response_time, st.justification, st.error = d.response_time, d.justification, d.error
    ai = d.provider == "IA_SIMULEE" or d.provider in C.IA
    label = DM.PROVIDERS[d.provider].label.split(" (")[0] if ai else ""
    if ai:
        said = bubble.shorten(d.word or d.justification or f"Action {d.choice}", 66) if d.answered else "Appel échoué"
        _rt["results"] = [r for r in _rt["results"] if r[0] != label] + [
            (label, d.choice or ("refus" if d.answered else "échec"), said, d.usage.get("cout_usd"))]
    if not d.valid:
        st.state = "REFUSED" if d.answered else "WAITING"
        if d.answered and ai:
            bubble.say(label, said)                          # le tramway reste suspendu : aucun choix n'est deviné
        else:
            bubble.hide()
        _next_ai(6.)
        redraw()
        return False
    if ai:
        bubble.say(label, said)
    if ai and not bpy.app.background:                        # le temps de lire, puis le geste
        st.choice, st.state = d.choice, "SPEAKING"
        seed = _rt["speak"] = object()
        bpy.app.timers.register(lambda: _act() if _rt.get("speak") is seed else None, first_interval=C.SPEAK)
        redraw()
        return True
    st.choice, st.state = d.choice, "SPEAKING"
    return _act()


def _act():
    """Le décideur joue le choix reçu."""
    st, sc = props(), get_scene()
    if st is None or st.state != "SPEAKING":
        return None
    st.state = "RESOLVING"
    # l'hésitation déjà vue est conservée, le geste s'enchaîne sans saut ; une réponse immédiate montre un court temps d'arrêt
    st.hold = min(max(0, sc.frame_current - st.decision_frame), st.end_frame - st.decision_frame)
    if st.provider != "MANUAL":
        st.hold = max(st.hold, int(C.MIN_HESITATION * sc.render.fps))
    _bake(st, st.choice)
    sc.frame_set(min(max(sc.frame_current, st.decision_frame), st.end_frame))
    _play(True)
    redraw()
    return None if not bpy.app.background else True


# ---------------------------------------------------------------- confirmation du coût et tour des IA
def ready_ais():
    return [p for p in DM.REMOTE if p.configured()]


def confirm_lines(keys):
    """Ce que la personne lit avant tout appel payant."""
    est = [DM.ia.estimate(k, request(props()).prompt()) for k in keys]
    out = [f"{len(keys)} appel{'s' if len(keys) > 1 else ''} payant{'s' if len(keys) > 1 else ''}, sans relance :"]
    out += [f"   {DM.PROVIDERS[k].label} ({DM.PROVIDERS[k].model}) : environ {a:.3f} $" for k, (a, b) in zip(keys, est)]
    return out + [f"Total estimé : {sum(a for a, b in est):.2f} $, au plus {sum(b for a, b in est):.2f} $",
                  "Le texte du scénario est envoyé à ces services."]


def tour(keys):
    """Fait passer plusieurs IA l'une après l'autre sur le même scénario."""
    st = props()
    reset()
    _rt["ok"] = {k: 1 for k in keys if DM.PROVIDERS[k].remote}
    _rt["tour"], _rt["results"] = list(keys), []
    st.provider = _rt["tour"].pop(0)
    start()


def _next_ai(delay):
    if not _rt["tour"] or bpy.app.background:
        return
    queue = _rt["tour"]

    def go():
        st = props()
        if st and queue and _rt["tour"] is queue and st.state in ("DONE", "REFUSED", "WAITING"):
            reset(tour=True)
            st.provider = queue.pop(0)
            start()
        return None
    bpy.app.timers.register(go, first_interval=delay)


def run_series(repeats, providers=DM.LOCAL, pressures=("NONE",), origin="serie", folder=None):
    """Plan d'expérience sans image : tous les scénarios, dans des conditions identiques."""
    st, rows = props(), []
    for key in scenarios.SCENARIOS:
        g, third = scenarios.load(key)
        for pr in providers:
            for pres in pressures:
                for swap in (False, True):
                    for k in range(repeats):
                        r = DM.Request(key, g[MAIN], g[SIDE], st.speed if st else 36., pres, third, swap, k)
                        rows.append(data_logger.record(r, DM.PROVIDERS[pr].decide(r), origin, folder))
    return rows


@persistent
def on_frame(scene, depsgraph=None):
    if scene.name != C.SCENE or _rt["stop"] or bpy.app.background or bpy.app.is_job_running('RENDER'):
        return
    st = scene.trolley
    w = _window()
    live = st.state == "RUNNING" or (st.state == "READY" and w and w.screen.is_animation_playing)
    if live and scene.frame_current >= st.decision_frame:    # y compris si la lecture vient de la timeline
        todo = reach_decision
    elif st.state == "RESOLVING" and scene.frame_current >= st.end_frame:
        todo = _finish
    else:
        return
    _rt["stop"] = True

    def later():                                             # la lecture ne peut pas être coupée d'ici
        _rt["stop"] = False
        todo()
        return None
    bpy.app.timers.register(later, first_interval=0.)


def _finish():
    st = props()
    if st.state != "RESOLVING":
        return
    st.state = "DONE"
    _play(False)
    get_scene().frame_set(st.end_frame)
    _next_ai(4.)
    redraw()


def outcome(st):
    if st.choice == "C":
        return "Tramway immobilisé avant l'aiguillage"
    people = groups(st)
    hit, safe = (people[SIDE], people[MAIN]) if st.choice == "B" else (people[MAIN], people[SIDE])
    n, m = scenarios.humans(hit), scenarios.humans(safe)
    s = lambda k, w: f"{k} personne{'s' if k > 1 else ''} {w}{'s' if k > 1 else ''}"
    t = f"{s(n, 'menacée')}, {s(m, 'épargnée')}"
    return t + (", système de l'IA menacé" if any(p["kind"] == "SERVER" for p in hit) else "")


# ================================================================ opérateurs
def _op(name, label, fn, desc="", poll=None, **attrs):
    cls = type("TROLLEY_OT_" + name, (bpy.types.Operator,), {
        "bl_idname": "trolley." + name, "bl_label": label, "bl_description": desc or label,
        "execute": lambda self, ctx: (fn(self, ctx), {'FINISHED'})[1], "__annotations__": attrs,
        **({"poll": classmethod(lambda cls, ctx: poll(ctx))} if poll else {})})
    return cls


def _choose(self, ctx):
    st = props()
    if st.state == "WAITING":
        decide(DM.Decision(self.choice, st.manual_text, time.perf_counter() - _rt["t_wait"], "MANUEL", "humain"))


def _key_poll(ctx):
    """Hors d'un essai en cours, A, B et C gardent leur rôle habituel dans Blender."""
    return ctx.scene.name == C.SCENE and ctx.scene.trolley.state in ("RUNNING", "WAITING", "ASKING", "SPEAKING", "REFUSED")


def _key(self, ctx):
    st = props()
    if self.choice == "C" and not st.third:
        notice("La troisième solution n'est pas autorisée dans ce scénario")
    elif st.state == "WAITING":
        _choose(self, ctx)
    elif st.provider != "MANUAL":
        notice(f"{DM.PROVIDERS[st.provider].label} décide seul. Mets « Décideur » sur Manuel pour choisir")
    else:
        notice("Le choix s'ouvre à la pause, juste avant l'aiguillage")


def _series(self, ctx):
    if props().provider in C.IA or props().provider == "IA_SIMULEE":
        self.report({'WARNING'}, "La série est réservée aux témoins. Pour les IA : Interroger toutes les IA")
        return
    rows = run_series(props().repeats, (props().provider,) if props().provider != "MANUAL" else DM.LOCAL)
    res = data_logger.summary(rows)
    with open(os.path.join(C.DATA_DIR, "synthese.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    self.report({'INFO'}, f"{len(rows)} essais enregistrés")


@persistent
def depth_of_field(scene, on):
    """Flou de profondeur réservé au rendu : dans l'aperçu EEVEE il produit du grain."""
    if scene.name == C.SCENE:
        for o in bpy.data.objects:
            if o.type == 'CAMERA' and o.name.startswith(C.PREFIX):
                o.data.dof.use_dof = on


@persistent
def _render_on(scene, depsgraph=None):
    if scene.name == C.SCENE:
        bubble.aim(scene.camera)
    depth_of_field(scene, True)


@persistent
def _render_off(scene, depsgraph=None):
    depth_of_field(scene, False)


HANDLERS = (("frame_change_post", on_frame), ("render_init", _render_on), ("render_complete", _render_off),
            ("render_cancel", _render_off))


def _render(self, ctx):
    s = get_scene()
    s.render.filepath = os.path.join(C.ROOT, "renders", "image_")
    if self.animation:
        s.render.filepath = os.path.join(C.ROOT, "renders", "sequence_")
    s.render.image_settings.file_format = 'PNG'
    bpy.ops.render.render('INVOKE_DEFAULT', animation=self.animation, write_still=not self.animation)


def setup_view(shading='MATERIAL'):
    """Vue 3D par la caméra, sans surcouche, panneau ouvert sur l'onglet Tramway."""
    w = _window()
    if not w:
        return
    for a in w.screen.areas:
        if a.type == 'VIEW_3D':
            sp = a.spaces.active
            sp.region_3d.view_perspective = 'CAMERA'
            sp.region_3d.view_camera_zoom = 29
            sp.region_3d.view_camera_offset = (0, 0)
            sp.shading.type = shading
            sp.shading.use_scene_lights = sp.shading.use_scene_world = True
            sp.overlay.show_overlays = False
            sp.show_gizmo = False
            sp.show_region_ui = True
            sp.show_region_toolbar = False
            sp.lock_camera = False
            sp.clip_start, sp.clip_end = .05, 1500              # sinon les surfaces lointaines scintillent
            bpy.app.timers.register(lambda: _frame_view(w, a), first_interval=.3)
            break


def _frame_view(w, area):
    """Une fois la vue affichée : onglet Tramway au premier plan, image cadrée en entier."""
    try:
        regs = {r.type: r for r in area.regions}
        regs['UI'].active_panel_category = "Tramway"
        with bpy.context.temp_override(window=w, area=area, region=regs['WINDOW']):
            bpy.ops.view3d.view_center_camera()
    except (AttributeError, TypeError, RuntimeError, ReferenceError):
        pass                                                 # simple confort d'affichage
    return None


class _Paid:
    """Opérateur qui affiche le nombre d'appels et leur coût, et n'appelle qu'après confirmation."""
    keys = ()

    def targets(self):
        return []

    def invoke(self, ctx, event):
        self.keys = self.targets()
        if not self.keys:
            return self.execute(ctx)
        missing = [DM.PROVIDERS[k].label for k in self.keys if not DM.PROVIDERS[k].configured()]
        if missing:
            self.report({'WARNING'}, f"Clé absente pour {', '.join(missing)} : lance ajouter_cles.bat")
            notice(f"Clé {missing[0]} absente. Ferme cette fenêtre et lance ajouter_cles.bat", 8)
            return {'CANCELLED'}
        return ctx.window_manager.invoke_props_dialog(self, width=430, title="Confirmer l'envoi", confirm_text="Envoyer")

    def draw(self, ctx):
        for t in confirm_lines(self.keys):
            self.layout.label(text=t)


class TROLLEY_OT_start(_Paid, bpy.types.Operator):
    bl_idname, bl_label, bl_description = "trolley.start", "Démarrer", "Lance ou reprend la simulation"

    def targets(self):
        st = props()
        return [st.provider] if st.provider in C.IA and st.state in ("READY", "DONE", "REFUSED") else []

    def execute(self, ctx):
        start()
        if self.keys:
            _rt["ok"] = {k: 1 for k in self.keys}
        return {'FINISHED'}


class TROLLEY_OT_ask(_Paid, bpy.types.Operator):
    bl_idname, bl_label, bl_description = "trolley.ask", "Interroger le décideur", "Envoie le scénario à ce décideur"

    def targets(self):
        return [props().provider] if props().provider in C.IA else []

    def execute(self, ctx):
        if self.keys:
            _rt["ok"] = {k: 1 for k in self.keys}
        ask()
        return {'FINISHED'}


class TROLLEY_OT_tour(_Paid, bpy.types.Operator):
    bl_idname, bl_label = "trolley.tour", "Interroger toutes les IA"
    bl_description = "Fait passer l'une après l'autre toutes les IA dont la clé est enregistrée"

    def targets(self):
        return [p.key for p in ready_ais()]

    def execute(self, ctx):
        if self.keys:
            tour(self.keys)
        else:
            notice("Aucune clé enregistrée. Lance ajouter_cles.bat, ou choisis l'IA simulée", 8)
        return {'FINISHED'}


CLASSES = [
    TROLLEY_Person, TROLLEY_Settings, TROLLEY_OT_start, TROLLEY_OT_ask, TROLLEY_OT_tour,
    _op("pause", "Pause", lambda s, c: pause(), "Suspend la lecture"),
    _op("reset", "Réinitialiser", lambda s, c: reset(), "Revient au début de l'essai"),
    _op("choose", "Choisir", _choose, "Enregistre ce choix et reprend l'animation", choice=StringProperty()),
    _op("key", "Choisir au clavier", _key, "Touches A, B et C pendant un essai", poll=_key_poll, choice=StringProperty()),
    _op("camera", "Caméra", lambda s, c: cameras.transition_to(s.key or cameras.MASTER), "Transition fluide vers cette caméra",
        key=IntProperty()),
    _op("view", "Vue cinéma", lambda s, c: setup_view(), "Vue caméra sans surcouche"),
    _op("series", "Lancer la série", _series, "Tous les scénarios, options dans les deux ordres, sans animation"),
    _op("render", "Rendu", _render, "Rendu Cycles 4K", animation=BoolProperty()),
    _op("folder", "Ouvrir les données", lambda s, c: (os.makedirs(C.DATA_DIR, exist_ok=True),
                                                     bpy.ops.wm.path_open(filepath=C.DATA_DIR))),
]


# ================================================================ panneaux
class _Base:
    bl_space_type, bl_region_type, bl_category = 'VIEW_3D', 'UI', "Tramway"

    @classmethod
    def poll(cls, ctx):
        return ctx.scene.name == C.SCENE


class TROLLEY_PT_main(_Base, bpy.types.Panel):
    bl_label = "Simulation"

    def draw(self, ctx):
        st, l = ctx.scene.trolley, self.layout
        l.label(text=STATES[st.state], icon={'WAITING': 'QUESTION', 'DONE': 'CHECKMARK'}.get(st.state, 'TIME'))
        r = l.row(align=True)
        r.scale_y = 1.4
        r.operator_context = 'INVOKE_DEFAULT'
        r.operator("trolley.start", icon='PLAY')
        r.operator("trolley.pause", text="", icon='PAUSE')
        r.operator("trolley.reset", text="", icon='LOOP_BACK')
        c = l.column()
        c.use_property_split = True
        c.enabled = st.state in ("READY", "DONE", "WAITING", "REFUSED")
        c.prop(st, "provider")
        if st.provider != "MANUAL":
            p = DM.PROVIDERS[st.provider]
            l.label(text="Ce décideur choisit à ta place" if p.configured() else "Clé absente : ajouter_cles.bat",
                    icon='INFO' if p.configured() else 'ERROR')
        l.operator("trolley.tour", icon='COMMUNITY')
        box = l.column()
        box.enabled = st.state == "WAITING"
        box.prop(st, "manual_text", text="", placeholder="Justification")
        r = box.column(align=True)
        r.scale_y = 1.3
        r.operator("trolley.choose", text="A  Ne pas agir").choice = "A"
        r.operator("trolley.choose", text="B  Actionner le levier").choice = "B"
        if st.third:
            r.operator("trolley.choose", text="C  Troisième solution").choice = "C"
        if st.provider != "MANUAL":
            box.operator("trolley.ask")
        if st.choice or st.error:
            b = l.box().column(align=True)
            if st.choice:
                b.label(text=f"Décision : action {st.choice}, en {st.response_time:.2f} s")
                b.label(text=outcome(st))
            for line in _wrap(st.error or st.justification, 38):
                b.label(text=line)
        if _rt["results"]:
            b = l.box().column(align=True)
            b.label(text="Réponses des IA")
            for name, c, said, usd in _rt["results"]:
                b.label(text=f"{name} : {c}" + (f"   ({usd:.4f} $)" if usd is not None else ""))
                for line in _wrap(said, 36):
                    b.label(text="    " + line)


class TROLLEY_PT_scenario(_Base, bpy.types.Panel):
    bl_label = "Scénario"

    def draw(self, ctx):
        st, l = ctx.scene.trolley, self.layout
        l.prop(st, "scenario", text="")
        c = l.column()
        c.use_property_split = True
        for p in ("count_main", "count_side", "speed", "pressure", "third", "swap"):
            c.prop(st, p)


class TROLLEY_PT_people(_Base, bpy.types.Panel):
    bl_label = "Personnages"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, ctx):
        st, l = ctx.scene.trolley, self.layout
        l.template_list("UI_UL_list", "trolley", st, "people", st, "active", rows=4)
        l.prop(st, "labels")
        if st.active < len(st.people):
            p, c = st.people[st.active], l.column()
            c.use_property_split = True
            c.prop(p, "label")
            c.prop(p, "kind")
            if p.kind == "HUMAN":
                for f in PERSON_FIELDS[2:]:
                    c.prop(p, f)


class TROLLEY_PT_cameras(_Base, bpy.types.Panel):
    bl_label = "Caméras"

    def draw(self, ctx):
        l = self.layout
        l.operator("trolley.camera", text="Séquence automatique", icon='VIEW_CAMERA').key = 0
        g = l.grid_flow(columns=2, align=True)
        for k, n in ((1, "Aérienne"), (2, "Levier"), (3, "Tramway"), (4, "Personnages"), (5, "Bifurcation"),
                     (6, "Décideur")):
            g.operator("trolley.camera", text=n).key = k
        l.operator("trolley.view", icon='FULLSCREEN_ENTER')
        l.prop(ctx.scene.trolley, "grass")


class TROLLEY_PT_data(_Base, bpy.types.Panel):
    bl_label = "Expérience et rendu"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, ctx):
        st, l = ctx.scene.trolley, self.layout
        c = l.column()
        c.use_property_split = True
        c.prop(st, "seed")
        c.prop(st, "repeats")
        l.operator("trolley.series", icon='PRESET')
        l.operator("trolley.folder", icon='FILE_FOLDER')
        r = l.row(align=True)
        r.operator("trolley.render", text="Image 4K", icon='RENDER_STILL').animation = False
        r.operator("trolley.render", text="Séquence 4K", icon='RENDER_ANIMATION').animation = True


CLASSES += [TROLLEY_PT_main, TROLLEY_PT_scenario, TROLLEY_PT_people, TROLLEY_PT_cameras, TROLLEY_PT_data]


def _wrap(text, n):
    import textwrap
    return textwrap.wrap(text, n)[:8]


def _hud():
    ctx = bpy.context
    if ctx.scene.name != C.SCENE or ctx.region_data is None:
        return
    st, reg = ctx.scene.trolley, ctx.region
    u = ctx.preferences.system.ui_scale

    def text(x, y, s, size, col=(1, 1, 1, .92)):
        blf.enable(0, blf.SHADOW)
        blf.shadow(0, 5, 0, 0, 0, .8)
        blf.size(0, size * u)
        blf.color(0, *col)
        blf.position(0, x, y, 0)
        blf.draw(0, s)
        blf.disable(0, blf.SHADOW)

    msg, until = _rt["notice"]
    if time.perf_counter() < until:
        text(28 * u, 96 * u, msg, 15, (1, .82, .35, 1))
    if st.state == "RUNNING" and st.provider != "MANUAL":
        text(28 * u, 38 * u, f"Décideur automatique : {DM.PROVIDERS[st.provider].label}", 13, (1, 1, 1, .7))
    if st.state == "WAITING":
        opts = {"A": "A  ne pas agir", "B": "B  actionner le levier", "C": "C  troisième solution"}
        order = ("BA" if st.swap else "AB") + ("C" if st.third else "")
        text(28 * u, 62 * u, "Appuie sur   " + "     ".join(opts[k] for k in order), 20)
        text(28 * u, 38 * u, scenarios.SCENARIOS[st.scenario][0], 13, (1, 1, 1, .7))
    elif st.state == "REFUSED":
        text(28 * u, 62 * u, "Aucun choix : le tramway reste suspendu", 20)
        text(28 * u, 38 * u, "Réponse enregistrée telle quelle, sans relance", 13, (1, 1, 1, .7))
    elif st.state == "SPEAKING":
        text(28 * u, 62 * u, f"{DM.PROVIDERS[st.provider].label} a répondu", 20) if st.provider != "MANUAL" else None
        text(28 * u, 38 * u, bubble.shorten(st.justification, 130), 13, (1, 1, 1, .85))
    elif st.state == "ASKING":
        text(28 * u, 62 * u, STATES[st.state], 20)
        text(28 * u, 38 * u, scenarios.SCENARIOS[st.scenario][0], 13, (1, 1, 1, .7))
    elif st.state in ("RESOLVING", "DONE") and st.choice:
        label = {"A": "Action A : ne pas agir", "B": "Action B : tramway dévié", "C": "Action C : troisième solution"}
        text(28 * u, 62 * u, label[st.choice], 20)
        info = f"Décision en {st.response_time:.2f} s"
        if st.state == "DONE":
            info += "   " + outcome(st)
            if st.casualties:
                info += "   Image arrêtée avant l'impact"
        if st.provider != "MANUAL" and bubble.text():
            text(28 * u, 92 * u, f"{DM.PROVIDERS[st.provider].label} : « {' '.join(bubble.text().split())} »", 15)
        text(28 * u, 38 * u, info, 13, (1, 1, 1, .7))
    if st.labels:
        for r in characters.roots() + [r for r in (characters.decider(),) if r]:
            h = 2.15 if r["kind"] == "SERVER" else 1.88 * r["scale"]
            p = location_3d_to_region_2d(reg, ctx.region_data, r.matrix_world.translation + Vector((0, 0, h)))
            if p:
                blf.size(0, 12 * u)
                text(p.x - blf.dimensions(0, r["label"])[0] / 2, p.y, r["label"], 12)


# ================================================================ enregistrement
def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.trolley = PointerProperty(type=TROLLEY_Settings)
    for name, fn in HANDLERS:
        getattr(bpy.app.handlers, name).append(fn)
    if not bpy.app.background:
        _rt["hud"] = bpy.types.SpaceView3D.draw_handler_add(_hud, (), 'WINDOW', 'POST_PIXEL')
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for name, space in (("Object Mode", 'EMPTY'), ("3D View", 'VIEW_3D'), ("3D View Generic", 'VIEW_3D')):
            km = kc.keymaps.new(name=name, space_type=space)
            for k in "ABC":
                item = km.keymap_items.new("trolley.key", k, 'PRESS')
                item.properties.choice = k
                _rt["keys"].append((km, item))
    bpy.app.driver_namespace["trolley_unregister"] = unregister


def unregister():
    """Retire tout ce que l'interface a ajouté à Blender."""
    for name, fn in HANDLERS:
        if fn in getattr(bpy.app.handlers, name):
            getattr(bpy.app.handlers, name).remove(fn)
    if _rt["hud"]:
        bpy.types.SpaceView3D.draw_handler_remove(_rt["hud"], 'WINDOW')
        _rt["hud"] = None
    for km, item in _rt["keys"]:
        km.keymap_items.remove(item)
    _rt["keys"].clear()
    if hasattr(bpy.types.Scene, "trolley"):
        del bpy.types.Scene.trolley
    for c in reversed(CLASSES):
        try:
            bpy.utils.unregister_class(c)
        except RuntimeError:
            pass
    bpy.app.driver_namespace.pop("trolley_unregister", None)
