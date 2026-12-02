# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stable asset names. The export planner rejects normalization collisions."""
import re
import unicodedata


def asset_name(base, prefix):
    base = base.strip()
    if not base or not re.fullmatch(r"[A-Za-z0-9_]+", base):
        raise ValueError("Asset base name: use letters A-Z, digits and underscores")
    if not re.fullmatch(r"[A-Za-z0-9_]*", prefix):
        raise ValueError("Asset prefix: use letters A-Z, digits and underscores")
    name = base if prefix and base.casefold().startswith(prefix.casefold()) else prefix + base
    if len(name) > 100:
        raise ValueError("Asset name must be at most 100 characters")
    if name.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                         *(f"LPT{i}" for i in range(1, 10))}:
        raise ValueError("Asset name is reserved by Windows")
    return name


def source_name(name):
    """Stable ASCII name for Blender's spaces, accents and .001 suffixes."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_]", "_", text).strip("_")
