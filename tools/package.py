# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Build the installable extension, or a clean source archive with --source."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import tomllib

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", action="store_true", help="Package repository sources and docs, excluding generated files")
args = parser.parse_args()
manifest = tomllib.loads((root / "modern_send2ue" / "blender_manifest.toml").read_text(encoding="utf-8"))
suffix = "-source" if args.source else ""
destination = root / "dist" / f"modern_send2ue{suffix}-{manifest['version']}.zip"
destination.parent.mkdir(exist_ok=True)
docs = ("README.md", "GUIDE_ES.md", "PROJECT_STATUS.md", "MATERIALS.md", "AUTHORS.md", "LICENSE", "CHANGELOG.md",
        "CONTRIBUTING.md", "PUBLISHING.md")
with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
    for path in sorted((root / "modern_send2ue").iterdir()):
        if path.suffix in {".py", ".toml"}:
            archive.write(path, path.relative_to(root).as_posix() if args.source else path.name)
    for path in sorted((root / "modern_send2ue" / "assets").rglob("*.png")):
        archive.write(path, path.relative_to(root if args.source else root / "modern_send2ue").as_posix())
    for name in docs:
        archive.write(root / name, name)
    if args.source:
        for folder in ("tests", "tools", ".github"):
            for path in sorted((root / folder).rglob("*")):
                if path.is_file() and path.suffix in {".py", ".ps1", ".md", ".yml", ".yaml"} and "__pycache__" not in path.parts:
                    archive.write(path, path.relative_to(root).as_posix())
        for name in (".gitignore", ".gitattributes"):
            archive.write(root / name, name)
print(destination)
