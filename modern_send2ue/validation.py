# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only checks on source rigs; never repair or rename user data."""


def transform_warnings(meshes, tolerance=1e-4):
    """Conservative review hints, not proof of a broken bind pose.

    Ignore translations: different mesh origins are valid. Inspect full 3x3
    matrices so parent scale, shear, mirrored axes and delta transforms count.
    """
    from mathutils import Matrix
    identity = Matrix.Identity(3)
    def changed(matrix):
        return any(abs(matrix[r][c] - identity[r][c]) > tolerance
                   for r in range(3) for c in range(3))
    warnings = []
    checked = set()
    for mesh in sorted(meshes, key=lambda obj: obj.name):
        if mesh.type != "MESH":
            continue
        rigs = {m.object for m in mesh.modifiers if m.type == "ARMATURE" and m.object}
        for rig in sorted(rigs, key=lambda obj: obj.name):
            if rig.name not in checked:
                checked.add(rig.name)
                if changed(rig.matrix_world.to_3x3()):
                    warnings.append(f"{rig.name}: world rotation/scale is not identity (includes parents)")
            if changed(mesh.matrix_basis.to_3x3()):
                warnings.append(f"{mesh.name}: local rotation/scale is not applied")
            if abs(rig.matrix_world.determinant()) < 1e-12:
                warnings.append(f"{rig.name}: zero scale; cannot compare mesh/rig transforms")
                continue
            relative = rig.matrix_world.inverted() @ mesh.matrix_world
            if changed(relative.to_3x3()):
                warnings.append(f"{mesh.name}: rotation/scale differs from armature {rig.name}")
    return list(dict.fromkeys(warnings))


def validate_rigs(meshes, *, allow_weight_reduction=False):
    import math
    warnings = []
    checked = set()
    for mesh in sorted(meshes, key=lambda obj: obj.name):
        rig = mesh.find_armature()
        if rig is None:
            continue
        deform = {bone.name for bone in rig.data.bones if bone.use_deform}
        if not deform:
            raise ValueError(f"{rig.name}: no deform bones enabled")
        if rig.name not in checked:
            checked.add(rig.name)
            roots = [bone for bone in rig.data.bones if bone.parent is None]
            if len(roots) > 1:
                warnings.append(f"{rig.name}: {len(roots)} root bones; Unreal may add a helper root")
            if any(abs(value - 1.0) > 0.0001 for value in rig.scale):
                warnings.append(f"{rig.name}: non-unit object scale; verify bind pose in Unreal")
        modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE" and m.object == rig]
        if not modifiers:
            warnings.append(f"{mesh.name}: armature parent without Armature modifier; verify skin")
            continue
        if len(modifiers) > 1:
            warnings.append(f"{mesh.name}: multiple Armature modifiers; verify exported deformation")
        modifier = modifiers[0]
        if not modifier.show_viewport:
            raise ValueError(f"{mesh.name}: Armature modifier is disabled in viewport")
        if modifier.use_bone_envelopes or not modifier.use_vertex_groups:
            warnings.append(f"{mesh.name}: envelope binding; vertex-weight validation skipped")
            continue
        indices = {g.index for g in mesh.vertex_groups if g.name in deform}
        weights = [[g.weight for g in v.groups if g.group in indices and g.weight != 0]
                   for v in mesh.data.vertices]
        if any(not math.isfinite(weight) or weight < 0 for row in weights for weight in row):
            raise ValueError(f"{mesh.name}: invalid deform weights (negative or non-finite)")
        counts = [len(row) for row in weights]
        if not counts or not any(counts):
            raise ValueError(f"{mesh.name}: no positive vertex weights for deform bones")
        missing = counts.count(0)
        if missing:
            warnings.append(f"{mesh.name}: {missing} source vertices without deform weights")
        over_limit = sum(count > 4 for count in counts)
        if over_limit:
            maximum_loss = max(sum(sorted(row, reverse=True)[4:]) / sum(row)
                               for row in weights if len(row) > 4)
            message = (f"{mesh.name}: {over_limit} vertices exceed 4 influences; "
                       f"largest discarded weight share: {maximum_loss:.1%}")
            if not allow_weight_reduction:
                raise ValueError(message + ". Review weights or enable Allow reduction to 4 in Settings > Export")
            warnings.append(message + "; export will reduce and normalize weights")
        unnormalized = sum(bool(row) and abs(sum(row) - 1.0) > 0.001 for row in weights)
        if unnormalized:
            warnings.append(f"{mesh.name}: {unnormalized} vertices have weights not summing to 1; export normalizes them")
    return warnings
