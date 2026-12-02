# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pure three-way parameter merge, also embedded in Unreal payloads."""
import copy
import math

_S2U_KINDS = ("scalar", "vector", "texture")


def _s2u_equal(a, b):
    if isinstance(a, (float, int)) and isinstance(b, (float, int)):
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_s2u_equal(x, y) for x, y in zip(a, b))
    return a == b


def _s2u_state(snapshot, kind, name):
    if name not in snapshot.get(kind, {}):
        return None
    return (name in snapshot.get("overrides", {}).get(kind, []), snapshot[kind][name])


def _s2u_same(a, b):
    if a is None or b is None:
        return a is b
    return a[0] == b[0] and (not a[0] or _s2u_equal(a[1], b[1]))


def _s2u_merge(base, local, remote):
    """Inherited effective values refresh, but aren't treated as local edits.

    Return a merged snapshot and conflict names. Keep local values in conflicts;
    the caller must explicitly resolve conflicts before committing a new baseline.
    """
    merged = copy.deepcopy(remote)
    merged["overrides"] = {kind: [] for kind in _S2U_KINDS}
    conflicts = []
    for kind in _S2U_KINDS:
        merged[kind] = {}
        names = set(base.get(kind, {})) | set(local.get(kind, {})) | set(remote.get(kind, {}))
        for name in sorted(names):
            before, ours, theirs = (_s2u_state(s, kind, name) for s in (base, local, remote))
            if _s2u_same(ours, before):
                chosen = theirs
            elif _s2u_same(theirs, before) or _s2u_same(ours, theirs):
                chosen = ours
            else:
                conflicts.append(kind + ":" + name)
                chosen = ours
            if chosen is not None:
                # An inherited value always displays the latest known effective value.
                merged[kind][name] = chosen[1] if chosen[0] or theirs is None else theirs[1]
                if chosen[0]:
                    merged["overrides"][kind].append(name)
    return merged, conflicts


def _s2u_dirty(base, local):
    return any(not _s2u_same(_s2u_state(base, k, n), _s2u_state(local, k, n))
               for k in _S2U_KINDS for n in set(base.get(k, {})) | set(local.get(k, {})))


def _s2u_package(path):
    return path.split(".")[0].casefold()
