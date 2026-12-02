# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small bundled axis diagrams; no scene data, draw handlers or network access."""
from pathlib import Path
import bpy
import bpy.utils.previews
from .orientation import axes_for_rotation, import_rotation, label

_previews = None


def _icon(name):
    global _previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    if name not in _previews:
        path = Path(__file__).parent / "assets" / "orientation" / (name + ".png")
        _previews.load(name, str(path), "IMAGE")
    return _previews[name].icon_id


def clear():
    global _previews
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews = None


def draw_guide(layout, settings):
    if bpy.app.background:
        return
    axes = axes_for_rotation(import_rotation(settings))
    row = layout.row(align=True)
    row.alignment = "CENTER"
    cards = [
        ("Blender example", "blender", "Facing -Y | Up +Z", "Right-handed"),
        ("Unreal reference", "ue_X_Z", "Facing +X | Up +Z", "Left-handed"),
    ]
    if axes:
        forward, up = axes
        name = "ue_" + forward.replace("-", "neg") + "_" + up.replace("-", "neg")
        cards.append(("Result in Unreal", name, "Imported +X -> " + label(forward),
                      "Imported +Z -> " + label(up)))
    for title, name, first, second in cards:
        card = row.box().column(align=True)
        card.alignment = "CENTER"
        card.label(text=title)
        card.template_icon(icon_value=_icon(name), scale=9.0)
        card.label(text=first)
        card.label(text=second)
    layout.label(text="White arrow = facing     |     Gold arrow = up     |     XYZ = reference axes")
    layout.label(text="Blender -Y is an example, not a required modeling direction.")
    layout.label(text="The offset rotates the imported Unreal axes; it does not auto-map Blender -Y to Unreal +X.")
    if not axes:
        layout.label(text="Custom angles: reference diagrams only; no snapped result is shown.")
