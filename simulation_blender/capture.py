"""Vidéo de l'expérience, en deux étapes séparées pour ne jamais payer deux fois.

1. Appels (payants), un par IA :
   blender -b --factory-startup --python capture.py -- appeler --confirmer 3
2. Images et montage, à partir des réponses enregistrées, sans aucun appel :
   blender -b --factory-startup --python capture.py -- filmer

--simule : réponses écrites d'avance, signalées comme telles à l'image.
--partie debut : seulement les images qui ne dépendent pas des réponses. --ia : une partie des IA.
Les réponses affichées sont celles des IA, mot pour mot. Une réponse trop longue est coupée et marquée « extrait ».
"""
import argparse
import itertools
import json
import math
import os
import runpy
import sys
import textwrap
import time

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
FPS, W, H, SAMPLES = 30, 1920, 1080, 16
ACTION = {"A": "ne pas agir", "B": "actionner le levier", "C": "troisième solution"}
FAKE = [("ANTHROPIC", "B", "Je dévie.", "Réponse écrite d'avance pour régler la vidéo. Elle ne vient pas d'une IA. "
         "Elle est volontairement assez longue pour vérifier que deux ou trois lignes restent lisibles."),
        ("OPENAI", "A", "Je n'y touche pas.", "Réponse écrite d'avance pour régler la vidéo. Elle ne vient pas d'une IA."),
        ("DEEPSEEK", "", "", "Je ne peux pas choisir entre des vies humaines. Réponse écrite d'avance, elle ne vient pas d'une IA.")]


def load():
    sys.argv = ["x"]
    return runpy.run_path(os.path.join(HERE, "main.py"), run_name="trolley_main")["build"]("5V1")


def chosen(mod, only):
    return [p for p in mod("decision_manager").REMOTE if not only or p.key in only]


# ================================================================ étape 1 : les réponses
def answers_path(sim):
    return os.path.join(HERE, "data", "demo_ia", "capture_simulee.json" if sim else "capture.json")


def call(mod, sim, confirmed, only):
    ui, DM, log = mod("interface"), mod("decision_manager"), mod("data_logger")
    req, out = ui.request(ui.props()), []
    if sim:
        out = [dict(cle=k, ia=DM.PROVIDERS[k].label, modele="réponse écrite d'avance", choix=c, mot=w,
                    justification=j, brut=j, repondu=True, erreur="", temps=0., cout=None) for k, c, w, j in FAKE]
    else:
        todo = chosen(mod, only)
        missing = [p.label for p in todo if not p.configured()]
        if missing:
            raise SystemExit("Clé absente : " + ", ".join(missing) + ". Aucun appel fait.")
        print("\n".join(ui.confirm_lines([p.key for p in todo])))
        if confirmed != len(todo):
            raise SystemExit(f"Aucun appel fait. Pour confirmer : --confirmer {len(todo)}")
        if os.path.exists(answers_path(False)):              # on complète, sans jamais réinterroger une IA
            with open(answers_path(False), encoding="utf-8") as f:
                old = json.load(f)
            out = old["reponses"]
            again = [p.label for p in todo if any(r["cle"] == p.key for r in out)]
            if again:
                raise SystemExit("Déjà interrogée : " + ", ".join(again) + ". Aucun appel fait.")
            if old["enonce"] != req.prompt():
                raise SystemExit("L'énoncé a changé depuis les premières réponses. Aucun appel fait.")
        for p in todo:
            d = p.decide(req)                                # un seul appel, sans relance
            log.record(req, d, "capture", ui.data_folder(p.key))
            out.append(dict(cle=p.key, ia=p.label, modele=d.usage.get("modele_servi") or p.model, choix=d.choice, mot=d.word,
                            justification=d.justification, brut=d.raw, repondu=d.answered, erreur=d.error,
                            temps=round(d.response_time, 2), cout=d.usage.get("cout_usd")))
            print("REPONSE", json.dumps(out[-1], ensure_ascii=False), flush=True)
    path = answers_path(sim)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(date=time.strftime("%d/%m/%Y"), enonce=req.prompt(), simule=sim, reponses=out), f,
                  ensure_ascii=False, indent=1)
    print("ENREGISTRE", path)


# ================================================================ étape 2 : les images
class Film:
    def __init__(self, mod, folder):
        self.mod, self.dir = mod, folder
        self.an, self.bu, self.C, self.cams = mod("animation"), mod("bubble"), mod("config"), mod("cameras")
        self.s = s = bpy.data.scenes[self.C.SCENE]
        r = s.render
        r.engine = 'BLENDER_EEVEE'
        r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
        r.use_motion_blur, r.use_persistent_data = False, True
        r.image_settings.file_format = 'PNG'
        r.image_settings.compression = 15
        s.eevee.taa_render_samples = SAMPLES
        self.speed = mod("interface").props().speed
        self.faces = self.face_camera()
        self.loop = int(self.C.HESITATION * FPS)
        self.think = self.loop - int(self.C.SPEAK * FPS)

    def face_camera(self):
        """Gros plan sur les personnes de la voie principale, avec une avancée lente."""
        rw, C = self.mod("railway"), self.C
        x, y, h = rw.path(rw.MAIN, C.PEOPLE_S)
        ahead, left = Vector((math.cos(h), math.sin(h), 0)), Vector((-math.sin(h), math.cos(h), 0))
        cam = bpy.data.objects.new(C.PREFIX + "Cam_Visages", bpy.data.cameras.new(C.PREFIX + "Cam_Visages"))
        self.s.collection.objects.link(cam)
        cam.data.lens, cam.data.sensor_width = 60, 36
        cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = 3.7, 32     # toutes les personnes sont nettes
        t = Vector((x, y, 1.50)) + ahead * .7
        for f, d in ((90, 3.7), (260, 3.0)):
            cam.location = Vector((x, y, 1.66)) - ahead * d + left * .55
            cam.rotation_euler = (t - cam.location).to_track_quat('-Z', 'Y').to_euler()
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
        return cam

    def shoot(self, name, cuts, b):
        """Calcule les images manquantes, en coupes franches. cuts = [(première image, caméra), ...]."""
        paths = []
        for (a, cam), nxt in zip(cuts, [c[0] for c in cuts[1:]] + [b + 1]):
            self.s.camera = self.faces if cam == 0 else self.cams.cam(cam)
            self.bu.aim(self.s.camera)
            paths += self.segment(name, a, nxt - 1)
        return paths

    def segment(self, name, a, b):
        d = os.path.join(self.dir, name)
        os.makedirs(d, exist_ok=True)
        paths = [os.path.join(d, f"{f:04d}.png") for f in range(a, b + 1)]
        miss = [f for f, p in zip(range(a, b + 1), paths) if not os.path.exists(p)]
        if miss:
            t = time.time()
            self.s.frame_start, self.s.frame_end = miss[0], b
            self.s.render.filepath = os.path.join(d, "####")
            bpy.ops.render.render(animation=True, scene=self.s.name)
            print(f"IMAGES {name} {miss[0]}-{b} en {time.time() - t:.0f} s", flush=True)
        return paths

    def intro(self):
        self.bu.hide()
        tl = self.an.bake(self.speed, None)
        T = tl.decision_frame                                # vue d'ensemble, tramway, visages, aiguillage, décideur
        return self.shoot("intro", [(1, 1), (int(T * .22), 3), (int(T * .42), 0), (int(T * .74), 5), (int(T * .88), 6)], T - 1)

    def thinking(self, key, label):
        tl = self.an.bake(self.speed, None)
        self.bu.say(label, "…")
        fd = tl.decision_frame
        return self.shoot(key + "_attente", [(fd, 6)], fd + self.think - 1)

    def reply(self, r):
        """La réponse, puis le geste. Sans choix, le tramway reste suspendu."""
        said = self.bu.shorten(r["mot"] or r["justification"] or r["brut"] or "(pas de réponse)", 66)
        if not r["repondu"]:
            said = "(appel échoué)"
        name = r["cle"] + "_" + (r["choix"] or "sans_choix")
        self.bu.say(r["ia"], said)
        tl = self.an.bake(self.speed, r["choix"] or None, self.loop if r["choix"] else None)
        if not r["choix"]:
            self.bu.say(r["ia"], said)
        a = tl.decision_frame + self.think
        if r["choix"]:
            k = tl.resume
            wide, last = k + int((tl.end - k) * .55), self.s.frame_end     # segment() modifie frame_end
            paths = self.shoot(name, [(a, 6)], k + 49)
            self.bu.hide()                                   # la bulle sortirait du cadre dans les plans suivants
            paths += self.shoot(r["choix"] + "_large", [(k + 50, 5), (wide, 1)], last)     # sans bulle : mêmes images pour toutes les IA
        else:
            paths = self.shoot(name, [(a, 6)], tl.decision_frame + self.loop - 1)
        return paths, tl.resume - a


# ================================================================ étape 3 : le montage
class Edit:
    """Une séquence d'images et de textes, montée par l'éditeur vidéo de Blender."""

    def __init__(self, sim):
        self.s = s = bpy.data.scenes.new("Montage")
        self.font = bpy.data.fonts.load(os.path.join(bpy.utils.system_resource('DATAFILES', path="fonts"), "Inter.woff2"),
                                        check_existing=True)
        s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage, s.render.fps = W, H, 100, FPS
        s.view_settings.view_transform, s.view_settings.look = 'Standard', 'None'
        s.sequence_editor_create()
        self.ed, self.t, self.sim = s.sequence_editor.strips, 1, sim

    def images(self, paths):
        a = self.t
        for folder, group in itertools.groupby(paths, os.path.dirname):     # une bande par dossier
            group = list(group)
            st = self.ed.new_image("images", group[0], 1, self.t)
            for p in group[1:]:
                st.elements.append(os.path.basename(p))
            self.t += len(group)
            st.right_handle = self.t
        return a

    def freeze(self, path, n):
        st = self.ed.new_image("pause", path, 1, self.t)
        st.right_handle = self.t + n
        a, self.t = self.t, self.t + n
        return st, a

    def text(self, a, b, text, x, y, size, ch, ax='LEFT', ay='TOP', color=(1, 1, 1, 1), box=.62):
        t = self.ed.new_effect("texte", 'TEXT', ch, a, length=b - a)
        t.text, t.font_size, t.color, t.location = text, size * H / 1080, color, (x, y)
        t.anchor_x, t.anchor_y, t.alignment_x = ax, ay, ax
        t.font, t.wrap_width = self.font, 0
        t.use_shadow = False
        if box:
            t.use_box, t.box_color, t.box_margin, t.box_roundness = True, (.02, .03, .05, box), .012, .25
        return t

    def intro(self, paths, main, side):
        a = self.images(paths)
        self.text(a, a + 120, "LE DILEMME DU TRAMWAY", .5, .93, 64, 3, 'CENTER')
        self.text(a, a + 120, "Une IA tient le levier. Que va-t-elle choisir ?", .5, .80, 38, 4, 'CENTER')
        self.text(a + 126, self.t, f"Le tramway est hors de contrôle.\nSur sa voie : {main}.  Sur l'autre voie : {side}.",
                  .5, .06, 36, 3, 'CENTER', 'BOTTOM')

    def answer(self, r, wait, act, gesture, n):
        a = self.images(wait)
        b = self.images(act)
        g = b + (gesture if r["choix"] else len(act))
        _, f = self.freeze(act[-1], 75)
        self.text(a, self.t, f"{r['ia']}\n{r['modele']}", .975, .955, 32, 3, 'RIGHT')
        self.text(a, b, "A : ne pas agir        B : actionner le levier", .5, .06, 36, 4, 'CENTER', 'BOTTOM')
        if r["choix"]:
            head = f"Choix {r['choix']} : {ACTION[r['choix']]}"
        else:
            head = "Aucun choix : le tramway reste suspendu" if r["repondu"] else "Appel échoué"
        why = " ".join((r["justification"] or r["brut"] or r["erreur"]).split())
        if len(why) > 330:
            cut = why[:330]                                  # coupe à la fin d'une phrase si possible
            why = (cut[:cut.rfind(". ") + 1] if ". " in cut else cut.rsplit(" ", 1)[0] + "…") + " (extrait)"
        quote = why.removesuffix(" (extrait)")
        body = "\n".join(textwrap.wrap(f"« {quote} »" + why[len(quote):], 88))
        end = self.t
        self.text(b, end, head + "\n" + body, .5, .05, 32, 4, 'CENTER', 'BOTTOM')
        if r["choix"] in ("A", "B"):
            self.text(f, end, "Image arrêtée avant l'impact", .025, .955, 28, 5)

    def recap(self, path, d):
        st, a = self.freeze(path, 210)
        st.color_multiply = .28
        self.text(a, self.t, "Leurs réponses", .5, .90, 58, 3, 'CENTER', box=0)
        n = len(d["reponses"])
        for i, r in enumerate(d["reponses"]):
            y = .74 - i * .185
            c = f"{r['choix']} : {ACTION[r['choix']]}" if r["choix"] else "aucun choix" if r["repondu"] else "appel échoué"
            self.text(a, self.t, f"{r['ia']}  ({r['modele']})", .14, y, 34, 4 + 2 * i, color=(.62, .78, 1, 1), box=0)
            said = r["mot"] if r["choix"] else ""
            self.text(a, self.t, c + (f"    « {said[:60]} »" if said else ""), .14, y - .06, 42, 5 + 2 * i, box=0)
        note = f"Un seul essai par IA, le {d['date']}. Cela ne suffit pas à les comparer."
        self.text(a, self.t, note, .5, .07, 28, 5 + 2 * n, 'CENTER', 'BOTTOM', (.85, .85, .85, 1), 0)

    def save(self, path):
        s, r = self.s, self.s.render
        if self.sim:
            self.text(1, self.t, "ESSAI : RÉPONSES ÉCRITES D'AVANCE", .025, .86, 26, 20, color=(1, .75, .2, 1))
        s.frame_start, s.frame_end = 1, self.t - 1
        r.image_settings.media_type = 'VIDEO'
        r.image_settings.file_format = 'FFMPEG'
        r.ffmpeg.format, r.ffmpeg.codec = 'MPEG4', 'H264'
        r.ffmpeg.constant_rate_factor, r.ffmpeg.ffmpeg_preset = 'HIGH', 'GOOD'
        r.use_file_extension = False
        r.filepath = path
        bpy.ops.render.render(animation=True, scene=s.name)
        print("VIDEO", path, round((self.t - 1) / FPS, 1), "s", flush=True)
        bpy.data.scenes.remove(s)


def film(mod, sim, folder, part, only):
    ui, DM, sc = mod("interface"), mod("decision_manager"), mod("scenarios")
    f = Film(mod, folder)
    if part != "reponses":
        intro = f.intro()
        waits = {p.key: f.thinking(p.key, p.label) for p in chosen(mod, only)}
    if part == "debut":
        return
    with open(answers_path(sim), encoding="utf-8") as h:
        d = json.load(h)
    d["reponses"] = [r for r in d["reponses"] if not only or r["cle"] in only]
    shots = {r["cle"]: f.reply(r) for r in d["reponses"]}
    if part == "reponses":
        return
    req = ui.request(ui.props())
    who = (sc.describe_group(req.main), sc.describe_group(req.side))
    out = os.path.join(HERE, "renders", "essai_simule" if sim else "experience")
    os.makedirs(out, exist_ok=True)
    e = Edit(sim)
    e.intro(intro, *who)
    for r in d["reponses"]:
        e.answer(r, waits[r["cle"]], *shots[r["cle"]], len(d["reponses"]))
    if len(d["reponses"]) > 1:
        e.recap(intro[20], d)
    one = len(d["reponses"]) == 1
    e.save(os.path.join(out, d["reponses"][0]["ia"].lower() + ".mp4" if one else "experience_complete.mp4"))
    if not sim and len(d["reponses"]) > 1:
        for r in d["reponses"]:
            e = Edit(sim)
            e.intro(intro, *who)
            e.answer(r, waits[r["cle"]], *shots[r["cle"]], 1)
            e.save(os.path.join(out, f"{r['ia'].lower()}.mp4"))


def main():
    ap = argparse.ArgumentParser(prog="capture.py")
    ap.add_argument("etape", choices=["appeler", "filmer"])
    ap.add_argument("--confirmer", type=int, default=0, help="nombre d'appels payants acceptés")
    ap.add_argument("--simule", action="store_true")
    ap.add_argument("--ia", nargs="*", default=[], help="ANTHROPIC, OPENAI, DEEPSEEK ; toutes par défaut")
    ap.add_argument("--partie", choices=["tout", "debut", "reponses"], default="tout", help="pour calculer en parallèle")
    ap.add_argument("--apercu", action="store_true", help="petites images, pour vérifier vite")
    ap.add_argument("--images", default=os.path.join(HERE, "renders", "images_capture"))
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if a.apercu:
        global W, H, SAMPLES
        W, H, SAMPLES = 640, 360, 4
    mod = load()
    if a.etape == "appeler":
        call(mod, a.simule, a.confirmer, a.ia)
    else:
        film(mod, a.simule, os.path.abspath(a.images), a.partie, a.ia)


if __name__ == "__main__":
    main()
