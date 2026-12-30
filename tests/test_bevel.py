# SPDX-FileCopyrightText: 2026 Eddy Moncada Garcia
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bevel of the block of a direct mold: on by default (30 % of the margin); off, the block keeps its sharp corners
(more contact with the print bed). The outline of the layout shows the same block."""
import sys, os, itertools
import bpy
from mathutils import Vector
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


def scene(bevel, **settings):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=15, depth=30, location=(0, 0, 15))
    obj = bpy.context.active_object
    obj.name = "Cup"
    p = bpy.context.scene.easymold_props
    p.mold_type, p.explode = 'DIRECT', False
    for k, v in settings.items():
        setattr(p, k, v)
    if bevel is not None:  # None: the default
        p.outside_bevel = bevel
    return obj, p


def block_corners(p):
    m = p.margin
    top = 30.0 if p.mold_parts == '1' else 30.0 + m
    return [Vector(c) for c in itertools.product((-15 - m, 15 + m), (-15 - m, 15 + m), (-m, top))]


def nearest(points, corner):
    return min((q - corner).length for q in points)


def points_of(objects):
    return [o.matrix_world @ v.co for o in objects for v in o.data.vertices]


CASES = [("1 part", dict(mold_parts='1')),
         ("2 parts", dict(mold_parts='2', split_axis='X')),
         ("2 parts, clips", dict(mold_parts='2', split_axis='X', clamp_method='CLIP')),
         ("2 parts Z", dict(mold_parts='2', split_axis='Z')),
         ("4 parts", dict(mold_parts='4', split_axis='X'))]

for name, settings in CASES:
    for bevel in (None, True, False):
        label = f"{name}, bevel {'default' if bevel is None else bevel}"
        obj, p = scene(bevel, **settings)
        result = bpy.ops.object.easymold_generate()
        check(label, result == {'FINISHED'}, str(result))
        bpy.context.view_layer.update()
        pieces = [o for o in utils.find_result(obj).objects if o.name.startswith("Cup_Mold")]
        check(label, len(pieces) == int(p.mold_parts), f"{len(pieces)} piece(s)")
        opened = {o.name: utils.open_edges(o.data) for o in pieces}
        check(label, not any(opened.values()), f"closed {opened}")
        gaps = [nearest(points_of(pieces), c) for c in block_corners(p)]
        if bevel is False:
            check(label, max(gaps) < 0.02, f"sharp corners (farthest {max(gaps):.3f})")
        else:
            check(label, 1.0 < min(gaps) and max(gaps) < p.margin * 0.3 * 1.8,
                  f"rounded corners ({min(gaps):.2f} to {max(gaps):.2f} away)")

for bevel in (True, False):
    label = f"layout outline, bevel {bevel}"
    obj, p = scene(bevel, mold_parts='2', split_axis='X')
    bpy.ops.object.easymold_edit_layout(reset=True)
    bpy.context.view_layer.update()
    outline = next(o for o in utils.find_layout(obj).objects if o.name.startswith("Cup_Outline"))
    gaps = [nearest(points_of([outline]), c) for c in block_corners(p)]
    check(label, min(gaps) > 1.0 if bevel else max(gaps) < 0.02, f"corners {min(gaps):.2f} to {max(gaps):.2f} away")

print("FAILURES:", failures if failures else "none")
