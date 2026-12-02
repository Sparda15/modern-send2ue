# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Independent basis-vector checks of every signed axis pair and old angles."""
import math
import unittest
from test_core import module

orientation = module("orientation")


def rotate(vector, angles):
    # UE intrinsic yaw, pitch, roll: column vectors Rz(yaw) Ry(-pitch) Rx(-roll).
    # Apply elementary rotations in reverse order to the vector, independently
    # of the production axis-to-angle extraction.
    x, y, z = vector
    roll, pitch, yaw = map(math.radians, angles)
    y, z = math.cos(roll) * y + math.sin(roll) * z, -math.sin(roll) * y + math.cos(roll) * z
    x, z = math.cos(pitch) * x - math.sin(pitch) * z, math.sin(pitch) * x + math.cos(pitch) * z
    x, y = math.cos(yaw) * x - math.sin(yaw) * y, math.sin(yaw) * x + math.cos(yaw) * y
    return tuple(round(v, 7) for v in (x, y, z))


class OrientationTests(unittest.TestCase):
    def test_all_24_frames_map_forward_and_up_without_reflections(self):
        frames = set()
        for forward in orientation.AXES:
            for up in orientation.AXES:
                if forward[-1] == up[-1]:
                    continue
                angles = orientation.rotation_for_axes(forward, up)
                x, y, z = (rotate(v, angles) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
                self.assertEqual(x, orientation.vector(forward))
                self.assertEqual(z, orientation.vector(up))
                cross = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
                self.assertEqual(cross, z)  # determinant +1, never a mirrored skin
                frames.add((x, y, z))
                self.assertEqual(orientation.axes_for_rotation(angles), (forward, up))
        self.assertEqual(len(frames), 24)

    def test_known_artist_choices_and_zero_compatibility(self):
        self.assertEqual(orientation.rotation_for_axes("X", "Z"), (0, 0, 0))
        self.assertEqual(orientation.rotation_for_axes("Y", "Z"), (0, 0, 90))
        self.assertEqual(orientation.rotation_for_axes("-Y", "Z"), (0, 0, -90))
        self.assertEqual(orientation.rotation_for_axes("X", "-Y"), (-90, 0, 0))

    def test_parallel_unknown_axes_are_rejected(self):
        for f, u in (("X", "-X"), ("-Y", "Y"), ("Z", "Z"), ("W", "Z"), ("X", "")):
            with self.assertRaises(ValueError):
                orientation.rotation_for_axes(f, u)

    def test_migration_recognizes_equivalent_angles_without_snapping(self):
        for f in orientation.AXES:
            for u in orientation.AXES:
                if f[-1] != u[-1]:
                    angles = orientation.rotation_for_axes(f, u)
                    self.assertEqual(orientation.axes_for_rotation(tuple(a + 360 for a in angles)), (f, u))
        for angles in ((1, 0, 0), (0, 89.9, 0), (10, -20, 90), (float("nan"), 0, 0)):
            self.assertIsNone(orientation.axes_for_rotation(angles))
