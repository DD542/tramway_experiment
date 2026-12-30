"""Point d'entrée. Construit la scène et ouvre l'interface.

  blender --python main.py
  blender --background --python main.py -- --decision B --save scene.blend --frame 300 --out image.png
"""
import argparse
import importlib
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(bpy.path.abspath(__file__)))
PACKAGE = os.path.basename(HERE)


def load_package():
    """(Re)charge les modules, pour prendre en compte toute modification du code."""
    if os.path.dirname(HERE) not in sys.path:
        sys.path.insert(0, os.path.dirname(HERE))
    old = bpy.app.driver_namespace.get("trolley_unregister")
    if old:
        old()
    for name in [n for n in sys.modules if n == PACKAGE or n.startswith(PACKAGE + ".")]:
        del sys.modules[name]
    importlib.import_module(PACKAGE)
    return lambda n: importlib.import_module(f"{PACKAGE}.{n}")


def build(scenario="5V1"):
    """Crée la scène dédiée, sans toucher aux autres scènes du fichier ouvert."""
    mod = load_package()
    C, U, ui = mod("config"), mod("utils"), mod("interface")
    ui.register()
    scene = bpy.data.scenes.get(C.SCENE)
    if scene:
        U.clear_collection(scene.collection)
        for m in [m for m in bpy.data.materials if m.name.startswith(C.PREFIX)]:
            bpy.data.materials.remove(m)
    else:
        scene = bpy.data.scenes.new(C.SCENE)
    for w in bpy.context.window_manager.windows:
        w.scene = scene
        break
    mod("lighting").configure_render(scene)
    for name in ("environment", "railway", "tram", "lighting", "cameras", "bubble"):
        mod(name).build()
    mod("characters").build_decider()
    scene.sync_mode = 'FRAME_DROP'
    ui._rt["lock"] = True
    scene.trolley.scenario = scenario
    scene.trolley.provider = "MANUAL"                        # réglage conservé par la scène d'un lancement à l'autre
    ui._rt["lock"] = False
    ui.load_scenario(scenario)
    ui.flush()
    ui.setup_view()
    return mod


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="main.py")
    ap.add_argument("--scenario", default="5V1")
    ap.add_argument("--decision", choices=["A", "B", "C"], help="fige la suite de la séquence")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--camera", type=int, choices=range(7), default=0, help="0 = séquence automatique")
    ap.add_argument("--frame", type=int, help="image à rendre")
    ap.add_argument("--animation", action="store_true", help="rend toute la séquence")
    ap.add_argument("--out", help="fichier ou préfixe de sortie")
    ap.add_argument("--scale", type=int, default=100, help="pourcentage de la 4K")
    ap.add_argument("--samples", type=int)
    ap.add_argument("--save", help="enregistre le fichier .blend")
    a = ap.parse_args(argv)
    mod = build(a.scenario)
    ui, cams, C = mod("interface"), mod("cameras"), mod("config")
    scene, st = bpy.data.scenes[C.SCENE], ui.props()
    if a.speed:
        st.speed = a.speed
        ui.flush()
    if a.decision:
        st.choice, st.state = a.decision, "DONE"
        ui._bake(st, a.decision)
    scene.camera = cams.cam(a.camera or cams.MASTER)
    if a.samples:
        scene.cycles.samples = a.samples
    scene.render.resolution_percentage = a.scale
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.save))
    if a.frame or a.animation:
        scene.frame_set(a.frame or 1)
        scene.render.filepath = os.path.abspath(a.out) if a.out else os.path.join(C.ROOT, "renders", "sequence_")
        bpy.ops.render.render(animation=a.animation, write_still=not a.animation, scene=scene.name)


if __name__ == "__main__":
    main()
