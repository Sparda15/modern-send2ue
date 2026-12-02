# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Signed axis presets for the existing Unreal import rotation, without bpy.

Axes describe destinations of the imported asset's +X and +Z basis vectors,
after Interchange's glTF conversion. This is a proper rotation, not a mirror
or a rewrite of individual bones' local coordinate systems.
"""
import math

AXES = ("X", "Y", "Z", "-X", "-Y", "-Z")
AXIS_ITEMS = tuple((axis, axis if axis.startswith("-") else "+" + axis,
                   "Eje " + (axis if axis.startswith("-") else "+" + axis) + " en Unreal", index)
                  for index, axis in enumerate(AXES))


def vector(axis):
    if axis not in AXES:
        raise ValueError("Choose a signed X, Y or Z axis")
    return tuple((-1 if axis.startswith("-") else 1) if letter == axis[-1] else 0 for letter in "XYZ")


def rotation_for_axes(forward, up):
    """Return UE (roll, pitch, yaw), using its mixed-sign intrinsic convention."""
    f, u = vector(forward), vector(up)
    if forward[-1] == up[-1]:
        raise ValueError("Forward and Up must use different axes")
    r = (u[1] * f[2] - u[2] * f[1], u[2] * f[0] - u[0] * f[2], u[0] * f[1] - u[1] * f[0])
    pitch = math.asin(f[2])
    if f[2]:
        # At a vertical forward direction, yaw carries the remaining orientation.
        yaw, roll = math.atan2(-r[0], r[1]), 0.0
    else:
        yaw, roll = math.atan2(f[1], f[0]), math.atan2(-r[2], u[2])
    return tuple(float(round(math.degrees(angle))) or 0.0 for angle in (roll, pitch, yaw))


def axes_for_rotation(rotation):
    """Recognize old cardinal angles by their basis, never round an arbitrary turn."""
    if len(rotation) != 3 or any(not math.isfinite(angle) for angle in rotation):
        return None
    roll, pitch, yaw = map(math.radians, rotation)
    sr, cr, sp, cp, sy, cy = math.sin(roll), math.cos(roll), math.sin(pitch), math.cos(pitch), math.sin(yaw), math.cos(yaw)
    f = (cp * cy, cp * sy, sp)
    u = (-cr * sp * cy - sr * sy, -cr * sp * sy + sr * cy, cr * cp)
    def match(value):
        return next((axis for axis in AXES if all(abs(a - b) < 1e-7 for a, b in zip(vector(axis), value))), None)
    forward, up = match(f), match(u)
    return (forward, up) if forward and up and forward[-1] != up[-1] else None


def import_rotation(settings):
    if settings.orientation_mode == "AXES":
        return rotation_for_axes(settings.axis_forward, settings.axis_up)
    return settings.roll, settings.pitch, settings.yaw


def label(axis):
    return axis if axis.startswith("-") else "+" + axis
