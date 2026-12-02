# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Integration check of real GLB contents; no Unreal simulation claims."""
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
from modern_send2ue.exporter import export_collection

cube = bpy.context.active_object
collection = bpy.data.collections.new("Export")
bpy.context.scene.collection.children.link(collection)
collection.objects.link(cube)
material = bpy.data.materials.new("PBR_Test")
material.use_nodes = True
bsdf = material.node_tree.nodes.get("Principled BSDF")
bsdf.inputs["Metallic"].default_value = 0.25
bsdf.inputs["Roughness"].default_value = 0.65
image = bpy.data.images.new("EmbeddedColor", width=2, height=2)
image.pixels[:] = [1.0, 0.2, 0.1, 1.0] * 4
image.pack()
texture = material.node_tree.nodes.new("ShaderNodeTexImage")
texture.image = image
coordinates = material.node_tree.nodes.new("ShaderNodeTexCoord")
mapping = material.node_tree.nodes.new("ShaderNodeMapping")
material.node_tree.links.new(coordinates.outputs["UV"], mapping.inputs["Vector"])
material.node_tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
material.node_tree.links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])
cube.data.materials.clear()
cube.data.materials.append(material)
selected = list(bpy.context.selected_objects)
active = bpy.context.view_layer.objects.active
result = export_collection(bpy.context, cache_root=Path(__file__).resolve().parents[1] / "test_cache")
try:
    raw = result.path.read_bytes()
    magic, version, total = struct.unpack_from("<III", raw)
    assert magic == 0x46546C67 and version == 2 and total == len(raw)
    length, kind = struct.unpack_from("<II", raw, 12)
    assert kind == 0x4E4F534A
    document = json.loads(raw[20:20 + length])
    material_index = document["meshes"][0]["primitives"][0]["material"]
    assert document["materials"][material_index]["name"] == "PBR_Test"
    pbr = next(m for m in document["materials"] if m["name"] == "PBR_Test")["pbrMetallicRoughness"]
    assert abs(pbr["metallicFactor"] - 0.25) < 0.001
    assert abs(pbr["roughnessFactor"] - 0.65) < 0.001
    tex = document["textures"][pbr["baseColorTexture"]["index"]]
    embedded = document["images"][tex["source"]]
    assert embedded["mimeType"] == "image/png"
    assert "bufferView" in embedded and "uri" not in embedded
    assert document["bufferViews"][embedded["bufferView"]]["byteLength"] > 0
    assert bpy.context.view_layer.objects.active == active
    assert list(bpy.context.selected_objects) == selected
    print("SEND2UE_MATERIAL_OK: embedded texture, PBR factors, material assignment, selection preserved")
finally:
    result.cleanup()

# Exercise external source formats, not only generated/packed images.
import tempfile
with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "test_cache") as folder:
    for file_format, suffix in (("JPEG", ".jpg"), ("PNG", ".png"), ("TARGA", ".tga")):
        source = Path(folder) / ("color" + suffix)
        image.filepath_raw = str(source)
        image.file_format = file_format
        image.save()
        original = source.read_bytes()
        loaded = bpy.data.images.load(str(source), check_existing=False)
        texture.image = loaded
        exported = export_collection(bpy.context, cache_root=Path(folder))
        try:
            raw = exported.path.read_bytes()
            size = struct.unpack_from("<I", raw, 12)[0]
            doc = json.loads(raw[20:20 + size])
            assert doc["images"][0]["mimeType"] in {"image/png", "image/jpeg"}
            if suffix == ".tga":
                assert doc["images"][0]["mimeType"] == "image/png"
            assert "bufferView" in doc["images"][0]
            assert source.read_bytes() == original
        finally:
            exported.cleanup()
            texture.image = image
            bpy.data.images.remove(loaded)
print("SEND2UE_TEXTURE_FORMATS_OK: JPG, PNG, TGA embedded; originals unchanged")
