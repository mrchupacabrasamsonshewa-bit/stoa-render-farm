"""COSMARA realism test: 4 stills. blender -b --factory-startup --python-exit-code 1 -P test_stills.py"""
import bpy, os, math, time, random, urllib.request
from mathutils import Vector, Matrix

OUT, TEX = os.path.abspath("out"), os.path.abspath("tex")
os.makedirs(OUT, exist_ok=True); os.makedirs(TEX, exist_ok=True)
BASE = "https://www.solarsystemscope.com/textures/download/"   # CC BY 4.0, credit "Solar System Scope"
MAPS = {"day": "earth_daymap.jpg", "night": "earth_nightmap.jpg", "clouds": "earth_clouds.jpg",
        "jupiter": "jupiter.jpg", "saturn": "saturn.jpg", "ring": "saturn_ring_alpha.png",
        "stars": "stars_milky_way.jpg"}

def fetch(name):
    """8K first, then 2K. A missing map STOPS the run: no silent fallback."""
    for res in ("8k_", "2k_"):
        path = os.path.join(TEX, res + MAPS[name])
        try:
            req = urllib.request.Request(BASE + res + MAPS[name], headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=120).read()
            if not data.startswith((b"\xff\xd8", b"\x89PNG")):
                raise ValueError("not an image")
            open(path, "wb").write(data)
            print("[TEX] ok", res + MAPS[name], flush=True)
            return path
        except Exception as e:
            print("[TEX] failed", res + MAPS[name], e, flush=True)
    raise SystemExit("Texture missing: " + name)

PATHS = {k: fetch(k) for k in MAPS}

def material(name):
    m = bpy.data.materials.new(name); m.use_nodes = True
    t = m.node_tree; t.nodes.clear()
    return m, t, t.nodes.new("ShaderNodeOutputMaterial")

def node(t, kind, **props):
    n = t.nodes.new(kind)
    for k, v in props.items():
        setattr(n, k, v)
    return n

def math_(t, op, a, b=None):
    n = node(t, "ShaderNodeMath", operation=op)
    for i, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, (int, float)): n.inputs[i].default_value = v
        else: t.links.new(v, n.inputs[i])
    return n.outputs[0]

def vec(t, op, a, b=None):
    n = node(t, "ShaderNodeVectorMath", operation=op)
    for i, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, (tuple, Vector)): n.inputs[i].default_value = v
        else: t.links.new(v, n.inputs[i])
    return n.outputs["Value"] if op in ("DOT_PRODUCT", "LENGTH") else n.outputs["Vector"]

def image(t, key, data=False):
    n = node(t, "ShaderNodeTexImage"); n.image = bpy.data.images.load(PATHS[key])
    if data: n.image.colorspace_settings.name = "Non-Color"
    return n

def sphere(r, loc, mat, seg=256):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, radius=r, location=loc)
    o = bpy.context.object
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    o.data.materials.append(mat)
    return o

def surface(key, sun=None, night=0.0):
    m, t, out = material(key)
    b = node(t, "ShaderNodeBsdfPrincipled")
    b.inputs["Roughness"].default_value = 0.85
    b.inputs["Specular IOR Level"].default_value = 0.15
    t.links.new(image(t, key).outputs["Color"], b.inputs["Base Color"])
    if night:
        geo = node(t, "ShaderNodeNewGeometry")
        dark = math_(t, "MULTIPLY", vec(t, "DOT_PRODUCT", geo.outputs["Normal"], sun), -6)
        dark = math_(t, "MINIMUM", math_(t, "MAXIMUM", dark, 0), 1)
        t.links.new(image(t, "night").outputs["Color"], b.inputs["Emission Color"])
        t.links.new(math_(t, "MULTIPLY", dark, night), b.inputs["Emission Strength"])
    t.links.new(b.outputs[0], out.inputs["Surface"])
    return m

def clouds():
    m, t, out = material("clouds")
    b = node(t, "ShaderNodeBsdfDiffuse"); b.inputs["Color"].default_value = (0.9, 0.9, 0.9, 1)
    tr = node(t, "ShaderNodeBsdfTransparent"); mix = node(t, "ShaderNodeMixShader")
    t.links.new(image(t, "clouds", data=True).outputs["Color"], mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1]); t.links.new(b.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    return m

def atmosphere(r, center, sun, strength=1.6):
    """Glow from how close each view ray passes to the planet: soft limb, no hard edge."""
    m, t, out = material("atmo")
    geo = node(t, "ShaderNodeNewGeometry")
    rel = vec(t, "SUBTRACT", geo.outputs["Position"], Vector(center))
    b = vec(t, "LENGTH", vec(t, "CROSS_PRODUCT", rel, geo.outputs["Incoming"]))
    inner = math_(t, "POWER", math_(t, "MINIMUM", math_(t, "DIVIDE", b, r), 1), 16)
    over = math_(t, "MAXIMUM", math_(t, "SUBTRACT", b, r), 0)
    dens = math_(t, "MULTIPLY", inner, math_(t, "POWER", 2.718, math_(t, "MULTIPLY", over, -1 / (r * 0.006))))
    dens = math_(t, "MULTIPLY", dens, math_(t, "SUBTRACT", 1, geo.outputs["Backfacing"]))
    lit = vec(t, "DOT_PRODUCT", vec(t, "NORMALIZE", rel), sun)
    ramp = node(t, "ShaderNodeValToRGB"); e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0.25, (0, 0, 0, 1)
    e[1].position, e[1].color = 0.46, (1.0, 0.22, 0.04, 1)
    ramp.color_ramp.elements.new(0.65).color = (0.08, 0.32, 1.0, 1)
    t.links.new(math_(t, "ADD", math_(t, "MULTIPLY", lit, 0.5), 0.5), ramp.inputs["Fac"])
    em = node(t, "ShaderNodeEmission")
    t.links.new(ramp.outputs["Color"], em.inputs["Color"])
    t.links.new(math_(t, "MULTIPLY", dens, strength), em.inputs["Strength"])
    tr = node(t, "ShaderNodeBsdfTransparent"); add = node(t, "ShaderNodeAddShader")
    t.links.new(tr.outputs[0], add.inputs[0]); t.links.new(em.outputs[0], add.inputs[1])
    t.links.new(add.outputs[0], out.inputs["Surface"])
    o = sphere(r * 1.035, center, m)
    o.visible_shadow = o.visible_diffuse = o.visible_glossy = False
    return o

def place(o, lat, lon, toward):
    """Turn the globe so (lat, lon) faces `toward`, north up. Reads the mesh UVs, so no seam guessing."""
    uv = o.data.uv_layers.active.data
    want = Vector(((lon + 180) / 360, (lat + 90) / 180))
    i = min(range(len(uv)), key=lambda k: (Vector(uv[k].uv) - want).length_squared)
    p = o.data.vertices[o.data.loops[i].vertex_index].co.normalized()
    def basis(f, up):
        north = (up - f * up.dot(f)).normalized()
        return Matrix((north.cross(f), north, f)).transposed()
    z = Vector((0, 0, 1)); d = Vector(toward).normalized()
    o.rotation_euler = (basis(d, z) @ basis(p, z).inverted()).to_euler()

def sunlight(d, power, color=(1.0, 0.96, 0.9)):
    l = bpy.data.lights.new("sun", "SUN"); l.energy = power; l.color = color; l.angle = math.radians(0.5)
    o = bpy.data.objects.new("sun", l); bpy.context.collection.objects.link(o)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()

def camera(loc, target, lens, focus=None, fstop=2.0):
    c = bpy.data.cameras.new("cam"); c.lens = lens; c.clip_end = 5000
    o = bpy.data.objects.new("cam", c); bpy.context.collection.objects.link(o)
    o.location = loc; o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    if focus:
        c.dof.use_dof = True; c.dof.focus_distance = focus; c.dof.aperture_fstop = fstop
    bpy.context.scene.camera = o

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples = 128; s.cycles.use_adaptive_sampling = True; s.cycles.adaptive_threshold = 0.015
    s.cycles.use_denoising = True; s.cycles.transparent_max_bounces = 32
    s.render.resolution_x, s.render.resolution_y = 720, 1280
    s.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("sky"); s.world = w; w.use_nodes = True
    t = w.node_tree; bg = t.nodes["Background"]
    env = node(t, "ShaderNodeTexEnvironment"); env.image = bpy.data.images.load(PATHS["stars"])
    lp = node(t, "ShaderNodeLightPath")
    t.links.new(env.outputs["Color"], bg.inputs["Color"])
    t.links.new(math_(t, "MULTIPLY", lp.outputs["Is Camera Ray"], 0.35), bg.inputs["Strength"])

def earth(r, loc, sun, night=0.0, air=1.6):
    g = sphere(r, loc, surface("day", sun, night))
    c = sphere(r * 1.004, loc, clouds())
    atmosphere(r, loc, sun, air)
    return g, c

def sunrise():
    el = math.radians(46.3); sun = Vector((0, math.cos(el), math.sin(el)))
    g, c = earth(10, (0, 0, 0), sun, night=3.0, air=3.0)
    for o in (g, c): place(o, 30, 20, (0, -0.8, 0.6))
    sunlight(sun, 5.0)
    m, t, out = material("disc"); em = node(t, "ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.75, 0.45, 1); em.inputs["Strength"].default_value = 40
    t.links.new(em.outputs[0], out.inputs["Surface"])
    pos = Vector((0, -14, 0))
    d = sphere(3.5, pos + sun * 500, m, 64); d.visible_diffuse = d.visible_glossy = False
    a = math.radians(50)
    camera(pos, pos + Vector((0, math.cos(a), math.sin(a))), 35)

def city_lights():
    sun = Vector((0.3, 0.9, 0.3)).normalized()
    g, c = earth(10, (0, 0, 0), sun, night=6.0)
    for o in (g, c): place(o, 32, 15, (0, -0.977, 0.212))
    sunlight(sun, 5.0); sunlight(Vector((-0.5, -0.7, 0.5)).normalized(), 0.04, (0.4, 0.55, 1.0))
    pos = Vector((0, -12.8, 0)); a = math.radians(35)
    camera(pos, pos + Vector((0, math.cos(a), math.sin(a))), 35)

def saturn_rings():
    random.seed(4)
    sun = Vector((0.7, -0.45, 0.32)).normalized()
    sphere(10, (0, 0, 0), surface("saturn")); sunlight(sun, 4.0)
    n, r0, r1 = 720, 12.4, 22.7
    verts = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0)
             for i in range(n) for r in (r0, r1)]
    faces = [(2 * i, 2 * i + 1, (2 * i + 3) % (2 * n), (2 * i + 2) % (2 * n)) for i in range(n)]
    me = bpy.data.meshes.new("ring"); me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new()
    for p in me.polygons:
        for li in p.loop_indices:
            v = me.loops[li].vertex_index
            uv.data[li].uv = (v % 2, 0.5)
    m, t, out = material("ring"); tex = image(t, "ring")
    b = node(t, "ShaderNodeBsdfDiffuse"); tr = node(t, "ShaderNodeBsdfTransparent"); mix = node(t, "ShaderNodeMixShader")
    t.links.new(tex.outputs["Color"], b.inputs["Color"])
    t.links.new(math_(t, "MULTIPLY", tex.outputs["Alpha"], 0.9), mix.inputs["Fac"])
    t.links.new(tr.outputs[0], mix.inputs[1]); t.links.new(b.outputs[0], mix.inputs[2])
    t.links.new(mix.outputs[0], out.inputs["Surface"])
    me.materials.append(m)
    bpy.context.collection.objects.link(bpy.data.objects.new("ring", me))
    ice, t, out = material("ice"); b = node(t, "ShaderNodeBsdfDiffuse")
    b.inputs["Color"].default_value = (0.45, 0.4, 0.33, 1); t.links.new(b.outputs[0], out.inputs["Surface"])
    rocks = []
    for k in range(6):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1)
        o = bpy.context.object
        for v in o.data.vertices: v.co *= random.uniform(0.65, 1.3)
        o.data.materials.append(ice); rocks.append(o.data); bpy.data.objects.remove(o)
    for _ in range(5000):
        o = bpy.data.objects.new("rock", random.choice(rocks)); bpy.context.collection.objects.link(o)
        r, a = random.uniform(15.0, 19.6), math.radians(-90 + random.gauss(0, 9))
        o.location = (r * math.cos(a), r * math.sin(a), random.gauss(0, 0.07))
        s = 0.006 + 0.07 * random.random() ** 5; o.scale = (s, s, s)
        o.rotation_euler = [random.uniform(0, 6.28) for _ in range(3)]
    camera((0, -21, 1.1), (3.0, -5, 1.6), 30, focus=3.5, fstop=0.4)

def jupiter_scale():
    """True size ratio: Jupiter is about 11.2 Earths wide. Both sit at the same distance."""
    sun = Vector((-0.7, -0.6, 0.3)).normalized()
    sphere(11.2, (1.5, 0, -4), surface("jupiter")); atmosphere(11.2, (1.5, 0, -4), sun, 0.5)
    g, c = earth(1.0, (-7, 0, 11), sun)
    for o in (g, c): place(o, 10, -40, (0, -1, 0))
    sunlight(sun, 4.0)
    camera((0, -120, 0), (0, 0, 0), 100)

report = []
for i, shot in enumerate((sunrise, city_lights, saturn_rings, jupiter_scale), 1):
    reset(); shot()
    s = bpy.context.scene; s.render.filepath = os.path.join(OUT, "%d_%s.png" % (i, shot.__name__))
    t0 = time.time(); bpy.ops.render.render(write_still=True)
    report.append("%s: %.0f s" % (shot.__name__, time.time() - t0)); print("[DONE]", report[-1], flush=True)
    open(os.path.join(OUT, "report.txt"), "w").write("\n".join(report) + "\n")
