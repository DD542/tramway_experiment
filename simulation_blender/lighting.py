"""Lumière de fin de journée, ciel physique, réglages Cycles et couleur."""
import math
import bpy
from mathutils import Vector

from . import config as C
from .utils import collection, get_scene, obj


def build():
    scene = get_scene()
    col = collection("Lumiere")
    el, az = math.radians(C.SUN_ELEVATION), math.radians(C.SUN_AZIMUTH)
    to_sun = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    sun = bpy.data.lights.new(C.PREFIX + "Soleil", 'SUN')
    sun.energy, sun.color, sun.angle = 6.5, (1, .80, .60), math.radians(.9)
    obj("Soleil", sun, col).rotation_euler = to_sun.to_track_quat('Z', 'Y').to_euler()

    # réflecteur doux sur le poste de manœuvre : le décideur est à contre-jour
    fill = bpy.data.lights.new(C.PREFIX + "Reflecteur", 'AREA')
    fill.shape, fill.size, fill.energy, fill.color = 'DISK', 2.2, 170., (1, .90, .78)
    p, aim = Vector((2.3, -4.6, 3.1)), Vector((-1.6, -3.05, 1.4))
    fob = obj("Reflecteur", fill, col, loc=p)
    fob.rotation_euler = (aim - p).to_track_quat('-Z', 'Y').to_euler()
    fob.visible_glossy = False

    world = bpy.data.worlds.get(C.PREFIX + "Ciel") or bpy.data.worlds.new(C.PREFIX + "Ciel")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out, bg = nt.nodes.new("ShaderNodeOutputWorld"), nt.nodes.new("ShaderNodeBackground")
    sky = nt.nodes.new("ShaderNodeTexSky")
    types = [e.identifier for e in sky.bl_rna.properties["sky_type"].enum_items]
    sky.sky_type = next(t for t in ("MULTIPLE_SCATTERING", "NISHITA", types[0]) if t in types)
    if hasattr(sky, "sun_disc"):
        sky.sun_disc = False
        sky.sun_elevation = el
        sky.sun_rotation = math.pi / 2 - az               # rotation comptée depuis +Y
    bg.inputs[1].default_value = .17
    nt.links.new(_clouds(nt, sky.outputs[0]), bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])


def _clouds(nt, sky):
    """Nuages d'altitude procéduraux, projetés sur un plan pour garder la perspective."""
    new, link = nt.nodes.new, nt.links.new
    tc, sp, dz = new("ShaderNodeTexCoord"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeMath")
    dz.operation = 'ADD'
    dz.inputs[1].default_value = .10
    link(tc.outputs["Generated"], sp.inputs[0])
    link(sp.outputs[2], dz.inputs[0])
    cb = new("ShaderNodeCombineXYZ")
    for i, k in enumerate((1., 1.9)):
        dv, mu = new("ShaderNodeMath"), new("ShaderNodeMath")
        dv.operation, mu.operation = 'DIVIDE', 'MULTIPLY'
        mu.inputs[1].default_value = k
        link(sp.outputs[i], dv.inputs[0])
        link(dz.outputs[0], dv.inputs[1])
        link(dv.outputs[0], mu.inputs[0])
        link(mu.outputs[0], cb.inputs[i])
    nz, rp = new("ShaderNodeTexNoise"), new("ShaderNodeValToRGB")
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = .85, 9
    nz.inputs["Roughness"].default_value, nz.inputs["Distortion"].default_value = .56, .35
    rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = .50, .78
    link(cb.outputs[0], nz.inputs["Vector"])
    link(nz.outputs[0], rp.inputs[0])
    hz = new("ShaderNodeMapRange")                            # les nuages s'effacent vers l'horizon
    hz.inputs["From Min"].default_value, hz.inputs["From Max"].default_value = .02, .22
    hz.inputs["To Max"].default_value = .75
    link(sp.outputs[2], hz.inputs["Value"])
    fac, mx = new("ShaderNodeMath"), new("ShaderNodeMix")
    fac.operation, mx.data_type = 'MULTIPLY', 'RGBA'
    link(rp.outputs[0], fac.inputs[0])
    link(hz.outputs[0], fac.inputs[1])
    link(fac.outputs[0], mx.inputs[0])
    link(sky, mx.inputs[6])
    mx.inputs[7].default_value = (6.2, 5.9, 5.7, 1)
    return mx.outputs[2]


def configure_render(scene):
    r = scene.render
    r.engine = 'CYCLES'
    r.resolution_x, r.resolution_y = C.RESOLUTION
    r.resolution_percentage = 100
    r.fps = C.FPS
    r.use_motion_blur = True
    r.motion_blur_shutter = .4
    ev = scene.eevee                                         # aperçu interactif : net et stable en mouvement
    for key, val in (("taa_samples", 24), ("taa_render_samples", 64), ("use_taa_reprojection", False),
                     ("shadow_ray_count", 2), ("shadow_step_count", 8), ("use_shadow_jitter_viewport", False)):
        if hasattr(ev, key):
            setattr(ev, key, val)
    cy = scene.cycles
    cy.samples, cy.preview_samples = C.CYCLES_SAMPLES, 32
    cy.use_adaptive_sampling, cy.adaptive_threshold = True, .02
    cy.use_denoising = True
    cy.max_bounces, cy.transparent_max_bounces = 8, 12
    cy.sample_clamp_indirect = 8
    enable_gpu(scene)
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.exposure = .42
    try:
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except TypeError:
        pass
    scene.unit_settings.system = 'METRIC'


def enable_gpu(scene):
    """GPU si disponible, sinon processeur (préférence non enregistrée sur le disque)."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                prefs.compute_device_type = kind
            except TypeError:
                continue
            prefs.get_devices()
            found = [d for d in prefs.devices if d.type == kind]
            if found:
                for d in prefs.devices:
                    d.use = d.type == kind
                scene.cycles.device = 'GPU'
                return kind
    except KeyError:
        pass
    scene.cycles.device = 'CPU'
    return "CPU"
