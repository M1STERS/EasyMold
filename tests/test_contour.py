# SPDX-FileCopyrightText: 2026 Eddy Moncada Garcia
# SPDX-License-Identifier: GPL-3.0-or-later

"""Contour Box: an open box whose vertical walls follow the object's outline seen from above. The walls stay at the
silicone thickness, closed pieces, one outline always (trays, far apart too), every clamping method without piercing
the walls, less silicone than the box, same shape in the overlay, the layout and Generate; the numbers saved in .blend
files for the other mold types don't change."""
import sys, os, math, time
import bpy, bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
sys.stdout.reconfigure(line_buffering=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _env import EasyMold, OUT
EasyMold.register()
from EasyMold import utils
failures = []


def check(label, ok, msg):
    print(f"   {'ok  ' if ok else 'FAIL'} {label}: {msg}")
    if not ok:
        failures.append(f"{label}: {msg}")


def prism(name, polygon, z0=0.0, z1=20.0, at=(0, 0)):
    mesh = utils.prism_mesh(name, [(x + at[0], y + at[1]) for x, y in polygon], z0, z1)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def cylinder():
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=15, depth=30, location=(0, 0, 15))
    return [bpy.context.active_object]


def star():
    return [prism("Star", [((32 if k % 2 == 0 else 12) * math.cos(k * math.pi / 5),
                            (32 if k % 2 == 0 else 12) * math.sin(k * math.pi / 5)) for k in range(10)])]


def ell():
    return [prism("Ell", [(0, 0), (60, 0), (60, 12), (12, 12), (12, 60), (0, 60)])]


def slot():
    """A U whose gap (11 mm) leaves 1 mm between the silicone of its sides: too thin for a printed wall."""
    return [prism("Slot", [(0, 0), (35, 0), (35, 40), (23, 40), (23, 12), (12, 12), (12, 40), (0, 40)])]


def ring():
    bpy.ops.mesh.primitive_torus_add(major_radius=25, minor_radius=5, major_segments=64, location=(0, 0, 5))
    return [bpy.context.active_object]


def mushroom():
    """Wider on top than at its base: the walls clear the cap."""
    bm = bmesh.new()
    rows = [[bm.verts.new((r * math.cos(a), r * math.sin(a), z)) for a in (2 * math.pi * k / 48 for k in range(48))]
            for r, z in ((8, 0), (8, 20), (22, 24), (22, 30))]
    for lo, hi in zip(rows, rows[1:]):
        for k in range(48):
            bm.faces.new((lo[k], lo[(k + 1) % 48], hi[(k + 1) % 48], hi[k]))
    bm.faces.new(rows[0])
    bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new("Mushroom")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("Mushroom", mesh)
    bpy.context.scene.collection.objects.link(obj)
    return [obj]


SQUARE = [(0, 0), (20, 0), (20, 20), (0, 20)]


def pair(gap):
    return lambda: [prism("A", SQUARE), prism("B", SQUARE, at=(20 + gap, 0))]


def three():
    return cylinder() + [prism("B", SQUARE, at=(40, 0)), prism("C", [(0, 0), (12, 0), (0, 25)], at=(0, 50))]


def setup(make, **settings):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    objs = make()
    bpy.context.view_layer.update()  # objects linked by hand can be selected from now on
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objs)
    bpy.context.view_layer.objects.active = objs[0]
    p = bpy.context.scene.easymold_props
    p.mold_type, p.explode, p.clamp_method = 'SILICONE_CONTOUR', False, 'NONE'
    p.auto_orient = False  # the outline wanted is the one from above
    for k, v in settings.items():
        setattr(p, k, v)
    return objs, p


def generate(obj):
    """{suffix: object} of the result."""
    try:
        bpy.ops.object.easymold_generate()
    except RuntimeError as e:
        print("     ", str(e).strip())
        return None
    bpy.context.view_layer.update()
    coll = utils.find_result(obj)
    return {o.name[len(obj.name) + 1:]: o for o in coll.objects}


def above(mesh):
    """Function: distance of an XY point to a mesh seen from above, and the closest point."""
    co = utils._mesh_triangles(mesh).reshape(-1, 3).astype(float)
    co[:, 2] = 0
    bvh = BVHTree.FromPolygons(co.tolist(), np.arange(len(co)).reshape(-1, 3).tolist())
    return lambda q: bvh.find_nearest((q[0], q[1], 0))[::3]


def solid(obj):
    return BVHTree.FromPolygons([v.co for v in obj.data.vertices], [tuple(f.vertices) for f in obj.data.polygons])


def rim(silicone):
    """Points along the outside of the silicone block, where the walls start: (point, outward direction)."""
    out = []
    zs = [v.co.z for v in silicone.data.vertices]
    top = max(zs)
    verts = silicone.data.vertices
    for f in silicone.data.polygons:
        if abs(f.normal.z) > 0.5:
            continue
        up = [verts[k].co for k in f.vertices if abs(verts[k].co.z - top) < 1e-3]
        for a, b in zip(up, up[1:]):
            for t in (0.02, 0.5, 0.98):
                out.append((a.lerp(b, t), f.normal.copy()))
    return out


def islands(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = len(utils.face_islands(bm))
    bm.free()
    return n


def closed(label, parts):
    for name in ("Walls", "Base"):
        edges, n = utils.open_edges(parts[name].data), islands(parts[name])
        check(label, edges == 0 and n == 1, f"{name}: {edges} open edges, {n} island(s)")


# The numbers a .blend file stores for each type.
items = type(bpy.context.scene.easymold_props).bl_rna.properties["mold_type"].enum_items
numbers = {i.identifier: i.value for i in items}
check("saved numbers", [numbers[k] for k in ('SILICONE_BOX', 'SILICONE_SHELL', 'SILICONE_TWO_PART', 'DIRECT')] ==
      [0, 1, 2, 3], str(numbers))
if 'SILICONE_CONTOUR' not in numbers:
    print("FAILURES:", ["no SILICONE_CONTOUR mold type"])
    sys.exit()

CASES = [("cylinder", cylinder, {}), ("star", star, {}), ("ell", ell, {}), ("slot", slot, {}),
         ("ring", ring, dict(flat_base=False, fill_holes=False)), ("mushroom", mushroom, {}), ("row", pair(30), {}),
         ("grid", three, dict(tray_arrange='GRID')), ("close", pair(30), dict(tray_gap=1.0)),
         ("far apart", pair(120), dict(tray_arrange='KEEP')),
         ("thin silicone", star, dict(silicone_thickness=1.0, wall_thickness=1.2, lip_height=0.5)),
         ("loose tall lip", ell, dict(key_tolerance=0.6, lip_height=4.0))]
for label, make, settings in CASES:
    print(f"## {label}")
    objs, p = setup(make, **settings)
    s, w = p.silicone_thickness, p.wall_thickness
    t = time.perf_counter()
    parts = generate(objs[0])
    check(label, parts is not None, f"generated in {time.perf_counter() - t:.2f} s")
    if parts is None:
        continue
    closed(label, parts)
    walls, base, silicone = parts["Walls"], parts["Base"], parts["Silicone (preview)"]
    b = utils.MoldBuilder(objs[0], p, 'PLAN', objs[1:])  # the prepared master, where the mold was made
    b.prepare(use_layout=False)
    distance = above(b.target.data)
    top = b.bmax.z + s
    b.discard()
    check(label, islands(parts["Master"]) == len(objs), f"{islands(parts['Master'])} of {len(objs)} object(s) in it")
    edge = rim(silicone)
    dist = np.array([distance(q)[1] for q, _n in edge])
    check(label, len(dist) > 8 and dist.min() > s - 0.08, f"silicone at least {dist.min():.3f} (asked {s:g})")
    if len(objs) == 1:
        check(label, np.mean(np.abs(dist - s) < 0.1) > 0.6,
              f"{np.mean(np.abs(dist - s) < 0.1):.0%} of the rim right at the silicone thickness")
    slanted = [f for f in walls.data.polygons if f.area > 1e-2 and 0.01 < abs(f.normal.z) < 0.99]
    check(label, not slanted, f"vertical walls ({len(slanted)} slanted faces)")
    check(label, abs(max(v.co.z for v in walls.data.vertices) - top) < 1e-3, "walls end with the silicone, open")
    bvh = solid(walls)
    thick = []
    for q, n in edge:
        hit = bvh.ray_cast(Vector((q.x, q.y, top - 1)) + n * 0.05, n)
        thick.append(hit[3] + 0.05 if hit[0] is not None else 0.0)
    check(label, min(thick) > w - 0.1, f"walls at least {min(thick):.2f} thick (asked {w:g})")
    floor = min(v.co.z for v in silicone.data.vertices)
    lip = [v.co for v in base.data.vertices if abs(v.co.z - floor) < 1e-3
           and distance(v.co)[1] > s - p.key_tolerance - 0.2]
    gap = min((bvh.find_nearest(q)[3] for q in lip), default=0)
    check(label, abs(gap - p.key_tolerance) < 0.08, f"lip {gap:.3f} from the walls (tolerance {p.key_tolerance:g})")

print("## less silicone than the box")
for label, make in (("star", star), ("ell", ell)):
    ml = {}
    for kind in ('SILICONE_BOX', 'SILICONE_CONTOUR'):
        objs, p = setup(make, mold_type=kind)
        generate(objs[0])
        ml[kind] = utils.find_result(objs[0])["easymold_volume"] / 1000
    check(label, ml['SILICONE_CONTOUR'] < 0.8 * ml['SILICONE_BOX'],
          f"{ml['SILICONE_CONTOUR']:.0f} ml against {ml['SILICONE_BOX']:.0f} ml")

print("## clamping")
for make in (star, ell, cylinder, slot):
    objs, p = setup(make)
    plain_base = utils.mesh_volume(generate(objs[0])["Base"].data)
    plain_silicone = utils.find_result(objs[0])["easymold_volume"]
    for method in ('SCREW', 'CLIP', 'BAND'):
        label = f"{make.__name__} {method}"
        objs, p = setup(make, clamp_method=method)
        parts = generate(objs[0])
        check(label, parts is not None, "generated")
        if parts is None:
            continue
        closed(label, parts)
        volume = utils.find_result(objs[0])["easymold_volume"]
        check(label, abs(volume - plain_silicone) < 1, f"same silicone ({volume:.0f} / {plain_silicone:.0f})")
        grown = utils.mesh_volume(parts["Base"].data) - plain_base
        check(label, grown < 0 if method == 'BAND' else grown > 50, f"base changed by {grown:.0f} mm3")
        # Outward rays all along the walls, at several heights: they are never pierced (nor thinned by a nut).
        bvh = solid(parts["Walls"])
        low = min(v.co.z for v in parts["Silicone (preview)"].data.vertices)
        high = max(v.co.z for v in parts["Silicone (preview)"].data.vertices)
        thick = math.inf
        for q, n in rim(parts["Silicone (preview)"]):
            for z in np.linspace(low + 0.1, high - 2.0, 12):
                inner = bvh.ray_cast(Vector((q.x, q.y, z)) - n * 0.5, n)
                if inner[0] is None or inner[3] > 1.0:
                    thick = 0.0
                    continue
                outer = bvh.ray_cast(inner[0] + n * 0.01, n)
                thick = min(thick, outer[3] if outer[0] is not None else 0.0)
        check(label, thick > 1.5, f"walls at least {thick:.2f} thick")

print("## overlay, layout and Generate agree")
objs, p = setup(star)
b = utils.MoldBuilder(objs[0], p, 'PLAN')
t = time.perf_counter()
shapes = b.run_plan()
dt = time.perf_counter() - t
b.discard()
check("overlay", dt < 1.0, f"{dt:.2f} s")
bpy.ops.object.easymold_edit_layout(reset=True)
outline = next(o for o in utils.find_layout(objs[0]).objects if o.name.startswith("Star_Outline"))
overlay_box = np.array([tuple(q) for q in shapes['lines']['OUTLINE']])
layout_box = np.array([tuple(v.co) for v in outline.data.vertices])
walls_box = np.array([tuple(v.co) for v in generate(objs[0])["Walls"].data.vertices])
for label, co in (("overlay", overlay_box), ("layout", layout_box)):
    check(label, np.allclose(co.max(axis=0), walls_box.max(axis=0), atol=0.02)
          and np.allclose(co.min(axis=0)[:2], walls_box.min(axis=0)[:2], atol=0.02),
          f"{co.max(axis=0).round(2)} / walls {walls_box.max(axis=0).round(2)}")

print("## errors")
objs, p = setup(star, silicone_thickness=0.5, key_tolerance=0.6)
try:
    bpy.ops.object.easymold_generate()
    check("tolerance", False, "no error")
except RuntimeError as e:
    check("tolerance", "tolerance" in str(e).lower(), str(e).strip())

print("FAILURES:", failures if failures else "none")
