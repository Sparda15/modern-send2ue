# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read a supported shader DAG once and lower it to public UE expressions.

No bpy imports, image reads, mesh traversal, graph mutation or arbitrary Python.
Socket types are explicit: ambiguous color/vector -> scalar casts are rejected.
"""
import json
import math
import re


class GraphError(ValueError):
    pass


class Graph:
    def __init__(self):
        self.nodes, self.interned, self.parameters, self.warnings = [], {}, {}, []

    def emit(self, cls, inputs=(), props=None, width=1, output=""):
        entry = {"class": cls, "inputs": {key: list(ref[:2]) for key, ref in inputs}, "props": props or {}}
        key = json.dumps(entry, sort_keys=True, allow_nan=False)
        if key not in self.interned:
            if len(self.nodes) >= 4096:
                raise GraphError("Material exceeds the 4096 generated expression limit")
            self.interned[key] = len(self.nodes)
            self.nodes.append(entry)
        return (self.interned[key], output, width)

    def constant(self, value):
        if isinstance(value, (int, float)):
            return self.emit("Constant", props={"r": float(value)})
        values = list(value)[:3]
        return self.emit("Constant3Vector", props={"constant": {"color": values + [1]}}, width=3)

    def unary(self, cls, a, **props):
        return self.emit(cls, [("", a)], props, a[2])

    def binary(self, cls, a, b, width=None):
        return self.emit(cls, [("A", a), ("B", b)], width=width or max(a[2], b[2]))

    def choose(self, a, b, greater, equal, less):
        return self.emit("If", [("A", a), ("B", b), ("A > B", greater),
                               ("A == B", equal), ("A < B", less)],
                         {"equals_threshold": 0.0}, max(greater[2], equal[2], less[2]))

    def component(self, ref, index):
        if ref[2] == 1:
            return ref
        return self.emit("ComponentMask", [("", ref)], {c: i == index for i, c in enumerate("rgba")})

    def combine(self, values):
        ab = self.binary("AppendVector", values[0], values[1], 2)
        return self.binary("AppendVector", ab, values[2], 3)

    def lerp(self, a, b, factor):
        return self.emit("LinearInterpolate", [("A", a), ("B", b), ("Alpha", factor)],
                         width=max(a[2], b[2], factor[2]))

    def blend(self, mode, a, b, factor, *, clamp_factor=False, clamp_result=False):
        if clamp_factor:
            factor = self.unary("Saturate", factor)
        if mode in {"MULTIPLY", "ADD", "SUBTRACT"}:
            b = self.math(mode, [a, b])
        elif mode in {"DARKEN", "LIGHTEN"}:
            b = self.binary("Min" if mode == "DARKEN" else "Max", a, b)
        elif mode == "DIFFERENCE":
            b = self.unary("Abs", self.binary("Subtract", a, b))
        elif mode == "SCREEN":
            one = self.constant(1)
            complement = self.binary("Multiply", self.binary("Subtract", one, a), self.binary("Subtract", one, b))
            b = self.binary("Subtract", one, complement)
        elif mode != "MIX":
            raise GraphError("Unsupported color blend mode: " + mode)
        result = self.lerp(a, b, factor)
        return self.unary("Saturate", result) if clamp_result else result

    def invert(self, color, factor):
        # Linked factors can extrapolate; the shader node does not clamp them.
        return self.lerp(color, self.binary("Subtract", self.constant(1), color), factor)

    def map_range(self, values, interpolation, clamp):
        if interpolation not in {"LINEAR", "SMOOTHSTEP", "SMOOTHERSTEP"}:
            raise GraphError("Unsupported scalar Map Range interpolation: " + interpolation)
        value, low, high, to_low, to_high = values
        span = self.binary("Subtract", high, low)
        t = self.divide(self.binary("Subtract", value, low), span)
        if interpolation != "LINEAR":
            # Smooth modes always clamp their normalized coordinate, even if the
            # node retains clamp=False from an earlier Linear configuration.
            t = self.unary("Saturate", t)
            square = self.binary("Multiply", t, t)
            if interpolation == "SMOOTHSTEP":
                curve = self.binary("Subtract", self.constant(3), self.binary("Multiply", self.constant(2), t))
                t = self.binary("Multiply", square, curve)
            else:
                curve = self.binary("Subtract", self.binary("Multiply", self.constant(6), t), self.constant(15))
                curve = self.binary("Add", self.binary("Multiply", t, curve), self.constant(10))
                t = self.binary("Multiply", self.binary("Multiply", square, t), curve)
        result = self.lerp(to_low, to_high, t)
        # The safe divide makes equal source bounds return To Min, matching
        # Blender 5.3's shader evaluation (older implementations differed).
        if interpolation == "LINEAR" and clamp:
            result = self.binary("Min", self.binary("Max", result, self.binary("Min", to_low, to_high)),
                                 self.binary("Max", to_low, to_high))
        return result

    def divide(self, a, b):
        # UE clamps small denominators. Zero is handled explicitly and safely.
        if max(a[2], b[2]) > 1:
            return self.combine([self.divide(self.component(a, i), self.component(b, i)) for i in range(3)])
        zero, one = self.constant(0), self.constant(1)
        safe = self.choose(b, zero, b, one, b)
        value = self.binary("Divide", a, safe)
        return self.choose(b, zero, value, zero, value)

    def power(self, a, b):
        # Blender's real-valued domain: negative bases require integer exponents.
        zero, one = self.constant(0), self.constant(1)
        magnitude = self.emit("Power", [("Base", self.unary("Abs", a)), ("Exp", b)])
        fraction = self.unary("Frac", b)
        half_fraction = self.unary("Frac", self.binary("Multiply", b, self.constant(0.5)))
        signed = self.choose(half_fraction, zero, self.binary("Multiply", magnitude, self.constant(-1)),
                             magnitude, magnitude)
        negative = self.choose(fraction, zero, zero, signed, zero)
        at_zero = self.choose(b, zero, zero, one, zero)
        return self.choose(a, zero, magnitude, at_zero, negative)

    def math(self, operation, args, vector=False):
        a = args[0]
        b = args[1] if len(args) > 1 else None
        c = args[2] if len(args) > 2 else None
        simple = {"ADD": "Add", "SUBTRACT": "Subtract", "MULTIPLY": "Multiply",
                  "MINIMUM": "Min", "MAXIMUM": "Max"}
        unary = {"ABSOLUTE": "Abs", "FLOOR": "Floor", "CEIL": "Ceil", "FRACT": "Frac",
                 "FRACTION": "Frac", "SIGN": "Sign", "TRUNC": "Truncate"}
        if operation in simple:
            return self.binary(simple[operation], a, b)
        if operation in unary:
            return self.unary(unary[operation], a)
        if operation in {"SINE", "COSINE"}:
            return self.unary("Sine" if operation == "SINE" else "Cosine", a, period=2 * math.pi)
        if operation == "TANGENT":
            self.warn("Tangent near its poles follows the UE GPU precision/denominator limits")
            return self.divide(self.math("SINE", [a]), self.math("COSINE", [a]))
        if operation == "ROUND":
            return self.unary("Floor", self.binary("Add", a, self.constant(0.5)))
        if operation == "MULTIPLY_ADD":
            return self.binary("Add", self.binary("Multiply", a, b), c)
        if operation == "DIVIDE":
            self.warn("Divide: zero returns zero; very small nonzero denominators follow Unreal's GPU clamp")
            return self.divide(a, b)
        if operation == "POWER":
            self.warn("Power: real-valued domain guarded; very small bases/extreme exponents may differ between GPUs")
            if vector:
                return self.combine([self.power(self.component(a, i), self.component(b, i)) for i in range(3)])
            return self.power(a, b)
        if operation == "SQRT":
            return self.unary("SquareRoot", self.binary("Max", a, self.constant(0)))
        if operation == "INVERSE_SQRT":
            return self.divide(self.constant(1), self.math("SQRT", [a]))
        if operation == "EXPONENT":
            return self.emit("Power", [("Base", self.constant(math.e)), ("Exp", a)], width=a[2])
        if operation in {"RADIANS", "DEGREES"}:
            return self.binary("Multiply", a, self.constant(math.pi / 180 if operation == "RADIANS" else 180 / math.pi))
        if operation in {"LESS_THAN", "GREATER_THAN", "COMPARE"} and not vector:
            zero, one = self.constant(0), self.constant(1)
            if operation == "COMPARE":
                delta = self.unary("Abs", self.binary("Subtract", a, b))
                return self.choose(delta, self.binary("Max", c, zero), zero, one, one)
            return self.choose(a, b, one if operation == "GREATER_THAN" else zero, zero,
                               one if operation == "LESS_THAN" else zero)
        if operation in {"MODULO", "FLOORED_MODULO", "SNAP"}:
            quotient = self.divide(a, b)
            rounded = self.unary("Truncate" if operation == "MODULO" else "Floor", quotient)
            multiple = self.binary("Multiply", b, rounded)
            if operation == "SNAP":
                return multiple
            value = self.binary("Subtract", a, multiple)
            if vector:
                return self.combine([self.choose(self.component(b, i), self.constant(0), self.component(value, i),
                                                self.constant(0), self.component(value, i)) for i in range(3)])
            return self.choose(b, self.constant(0), value, self.constant(0), value)
        if vector:
            if operation == "SCALE":
                return self.binary("Multiply", a, b)
            if operation == "DOT_PRODUCT":
                return self.binary("DotProduct", a, b, 1)
            if operation == "CROSS_PRODUCT":
                return self.binary("CrossProduct", a, b, 3)
            if operation in {"LENGTH", "DISTANCE", "NORMALIZE"}:
                delta = self.binary("Subtract", a, b) if operation == "DISTANCE" else a
                length = self.math("SQRT", [self.binary("DotProduct", delta, delta, 1)])
                return self.divide(a, length) if operation == "NORMALIZE" else length
        raise GraphError("Unsupported " + ("Vector Math" if vector else "Math") + " operation: " + operation)

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)


class Parser(Graph):
    def __init__(self, material):
        super().__init__()
        self.material = material
        self.links, self.cache, self.visiting = {}, {}, set()
        settings = getattr(material, "modern_send2ue", None)
        self.preview = json.loads(settings.preview_backup or "{}") if settings else {}
        if material.node_tree:
            # Index once. socket.links is otherwise O(total links) per access.
            self.links = {link.to_socket.as_pointer(): link.from_socket for link in material.node_tree.links
                          if link.is_valid and not getattr(link, "is_muted", False)}

    def source(self, socket):
        return self.links.get(socket.as_pointer())

    def default(self, socket):
        # A previewed instance override must not become a new master default on rebuild.
        from .material_sync import _s2u_equal
        key = [socket.node.name, "OUTPUT", socket.name] if socket.is_output else [socket.node.name, socket.name]
        backup = self.preview.get(json.dumps(key))
        value = socket.default_value
        if hasattr(value, "__len__"):
            value = list(value)
        return backup["before"] if backup and _s2u_equal(value, backup["applied"]) else value

    def input(self, socket, width=None):
        source = self.source(socket)
        if source:
            ref = self.output(source)
        elif hasattr(socket, "default_value"):
            ref = self.constant(self.default(socket))
        else:
            raise GraphError("Unconnected input: " + socket.name)
        if width == 1 and ref[2] != 1:
            raise GraphError("Use Separate Color/XYZ or Dot Product before scalar input: " + socket.node.name + "/" + socket.name)
        if width == 3 and ref[2] == 1:
            ref = self.combine([ref] * 3)
        return ref

    def output(self, socket):
        key = socket.as_pointer()
        if key in self.cache:
            return self.cache[key]
        if key in self.visiting:
            raise GraphError("Cycle in material at " + socket.node.name)
        self.visiting.add(key)
        try:
            ref = self.node(socket.node, socket)
            self.cache[key] = ref
            return ref
        except GraphError as exc:
            raise GraphError(socket.node.name + " [" + socket.node.bl_idname + "]: " + str(exc)) from exc
        finally:
            self.visiting.remove(key)

    def parameter(self, node, kind, value, props=None):
        settings = getattr(node, "modern_send2ue", None)
        name = settings.parameter.strip() if settings else ""
        if not name:
            return None
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name):
            raise GraphError("Parameter name: use up to 64 letters/digits/underscores; start with a letter")
        definition = (kind, value)
        old = self.parameters.get(name.casefold())
        if old is not None and old != definition:
            raise GraphError("Conflicting parameter name/default (Unreal names ignore case): " + name)
        self.parameters[name.casefold()] = definition
        props = dict(props or {}, parameter_name=name, group="Blender")
        cls = {"scalar": "ScalarParameter", "vector": "VectorParameter", "texture": "TextureSampleParameter2D"}[kind]
        if kind != "texture":
            props["default_value"] = value if kind == "scalar" else {"color": value}
        return self.emit(cls, props=props, width=1 if kind == "scalar" else 3)

    def node(self, node, socket):
        if node.mute:
            raise GraphError("Muted nodes are not translated; reconnect their intended bypass explicitly")
        kind = node.bl_idname
        if kind == "NodeReroute":
            return self.input(node.inputs[0])
        if kind in {"ShaderNodeValue", "ShaderNodeRGB"}:
            value = self.default(socket)
            return self.parameter(node, "scalar" if kind == "ShaderNodeValue" else "vector", value) or self.constant(value)
        if kind in {"ShaderNodeMath", "ShaderNodeVectorMath"}:
            vector = kind == "ShaderNodeVectorMath"
            # Enabled sockets are the active API inputs in Blender 5.3, including Scale.
            args = [self.input(s, 3 if vector and s.type == "VECTOR" else 1)
                    for s in node.inputs if s.enabled]
            ref = self.math(node.operation, args, vector)
            return self.unary("Saturate", ref) if getattr(node, "use_clamp", False) else ref
        if kind in {"ShaderNodeCombineColor", "ShaderNodeCombineXYZ", "ShaderNodeCombineRGB"}:
            if getattr(node, "mode", "RGB") != "RGB":
                raise GraphError("Only RGB Combine Color is supported")
            return self.combine([self.input(s, 1) for s in list(node.inputs)[:3]])
        if kind in {"ShaderNodeSeparateColor", "ShaderNodeSeparateXYZ", "ShaderNodeSeparateRGB"}:
            if getattr(node, "mode", "RGB") != "RGB" or socket.name == "Alpha":
                raise GraphError("Only RGB/XYZ component separation is supported")
            return self.component(self.input(node.inputs[0], 3), list(node.outputs).index(socket))
        if kind in {"ShaderNodeMix", "ShaderNodeMixRGB"}:
            if kind == "ShaderNodeMix":
                width = 1 if node.data_type == "FLOAT" else 3
                if node.data_type not in {"FLOAT", "VECTOR", "RGBA"}:
                    raise GraphError("Unsupported Mix type: " + node.data_type)
                active = [s for s in node.inputs if s.enabled]
                # Vector factor non-uniform is also an RGB-width lerp.
                factor = self.input(active[0], 3 if active[0].type == "VECTOR" else 1)
                a, b = (self.input(s, width) for s in active[-2:])
                clamp_factor = node.clamp_factor
                clamp_result = node.clamp_result if node.data_type == "RGBA" else False
                blend = node.blend_type if node.data_type == "RGBA" else "MIX"
            else:
                factor, a, b = self.input(node.inputs[0], 1), self.input(node.inputs[1], 3), self.input(node.inputs[2], 3)
                clamp_factor, clamp_result, blend = True, node.use_clamp, node.blend_type
                if node.use_alpha:
                    raise GraphError("MixRGB use_alpha is not supported")
            return self.blend(blend, a, b, factor, clamp_factor=clamp_factor, clamp_result=clamp_result)
        if kind == "ShaderNodeInvert":
            return self.invert(self.input(node.inputs["Color"], 3), self.input(node.inputs["Fac"], 1))
        if kind == "ShaderNodeClamp":
            value, low, high = (self.input(s, 1) for s in node.inputs)
            if node.clamp_type == "RANGE":
                low, high = self.binary("Min", low, high), self.binary("Max", low, high)
            return self.binary("Min", self.binary("Max", value, low), high)
        if kind == "ShaderNodeMapRange":
            if node.data_type != "FLOAT":
                raise GraphError("Only scalar Map Range is supported")
            return self.map_range([self.input(s, 1) for s in list(node.inputs)[:5]], node.interpolation_type, node.clamp)
        if kind == "ShaderNodeTexCoord" and socket.name == "UV":
            # glTF/UE flip UV origin; expose Blender-oriented UVs to upstream math.
            uv = self.emit("TextureCoordinate", props={"coordinate_index": 0}, width=2)
            return self.combine([self.component(uv, 0), self.binary("Subtract", self.constant(1), self.component(uv, 1)), self.constant(0)])
        if kind == "ShaderNodeMapping":
            rotation = node.inputs["Rotation"]
            if node.vector_type != "POINT" or self.source(rotation) or any(abs(v) > 1e-7 for v in rotation.default_value[:2]):
                raise GraphError("Mapping supports Point with constant Z rotation (X/Y rotation zero)")
            value = self.binary("Multiply", self.input(node.inputs["Vector"], 3), self.input(node.inputs["Scale"], 3))
            x, y, z = (self.component(value, i) for i in range(3))
            sine, cosine = self.constant(math.sin(rotation.default_value[2])), self.constant(math.cos(rotation.default_value[2]))
            rotated = self.combine([self.binary("Subtract", self.binary("Multiply", x, cosine), self.binary("Multiply", y, sine)),
                                    self.binary("Add", self.binary("Multiply", x, sine), self.binary("Multiply", y, cosine)), z])
            return self.binary("Add", rotated, self.input(node.inputs["Location"], 3))
        if kind == "ShaderNodeTexImage":
            from .ue_materials import asset_path
            settings = getattr(node, "modern_send2ue", None)
            if not settings or not settings.texture_path:
                raise GraphError("Set this image node's Unreal texture asset path in Shader Editor > Send2UE")
            if node.projection != "FLAT" or node.extension != "REPEAT" or node.interpolation != "Linear":
                raise GraphError("Graph textures currently require Flat / Repeat / Linear; UE asset supplies sampler settings")
            if settings.sampler == "NORMAL":
                raise GraphError("Normal-map reconstruction is not part of the basic graph translator yet")
            path = asset_path(settings.texture_path)
            props = {"texture": {"asset": path}, "sampler_type": {"enum": "MaterialSamplerType", "name": settings.sampler}}
            ref = self.parameter(node, "texture", path, props) or self.emit("TextureSample", props=props, width=3)
            uv = self.source(node.inputs[0])
            if uv:
                value = self.input(node.inputs[0], 3)
                xy = self.binary("AppendVector", self.component(value, 0),
                                 self.binary("Subtract", self.constant(1), self.component(value, 1)), 2)
                # Inputs participate in interning: never mutate a previously shared sample.
                entry = self.nodes[ref[0]]
                ref = self.emit(entry["class"], [("UVs", xy)], entry["props"], 3)
            return (ref[0], "A", 1) if socket.name == "Alpha" else (ref[0], "RGB", 3)
        raise GraphError("Unsupported node/output: " + kind + "/" + socket.name)

    def parse(self):
        tree = self.material.node_tree
        if not tree:
            raise GraphError("Material has no shader node tree")
        outputs = [n for n in tree.nodes if n.bl_idname == "ShaderNodeOutputMaterial" and n.is_active_output]
        outputs.sort(key=lambda n: (n.target != "ALL", n.name))
        if not outputs:
            raise GraphError("No active Material Output")
        surface = self.source(outputs[0].inputs["Surface"])
        while surface and surface.node.bl_idname == "NodeReroute":
            surface = self.source(surface.node.inputs[0])
        if not surface or surface.node.bl_idname != "ShaderNodeBsdfPrincipled" or surface.node.mute:
            raise GraphError("Connect one Principled BSDF to the active Material Output")
        bsdf = surface.node
        channels = {"Base Color": ("MP_BASE_COLOR", 3), "Metallic": ("MP_METALLIC", 1),
                    "Roughness": ("MP_ROUGHNESS", 1), "Alpha": ("MP_OPACITY", 1)}
        props = {prop: list(self.input(bsdf.inputs[name], width)[:2]) for name, (prop, width) in channels.items()}
        emission = self.binary("Multiply", self.input(bsdf.inputs["Emission Color"], 3), self.input(bsdf.inputs["Emission Strength"], 1))
        props["MP_EMISSIVE_COLOR"] = list(emission[:2])
        supported = set(channels) | {"Emission Color", "Emission Strength"}
        for socket in bsdf.inputs:
            if socket.name not in supported and self.source(socket):
                raise GraphError("Connected Principled input is not supported: " + socket.name)
        for name in ("Coat Weight", "Transmission Weight", "Subsurface Weight", "Sheen Weight", "Anisotropic IOR Level",
                     "Anisotropic", "Thin Film Thickness", "Diffuse Roughness"):
            socket = bsdf.inputs.get(name)
            if socket and socket.default_value != 0:
                raise GraphError("Nonzero Principled lobe is not supported: " + name)
        if any(self.source(outputs[0].inputs[name]) for name in ("Volume", "Displacement")):
            raise GraphError("Volume/Displacement translation is not supported")
        self.warn("Principled -> Default Lit approximates PBR: IOR/specular model and color management are not identical")
        alpha = bsdf.inputs["Alpha"]
        translucent = bool(self.source(alpha)) or self.default(alpha) < 1
        # Prune unused intermediate expressions (e.g. an image before UV inputs were known).
        reachable = set()
        def visit(index):
            if index not in reachable:
                reachable.add(index)
                for ref in self.nodes[index]["inputs"].values():
                    visit(ref[0])
        for ref in props.values():
            visit(ref[0])
        remap = {old: new for new, old in enumerate(sorted(reachable))}
        nodes = [self.nodes[i] for i in sorted(reachable)]
        for entry in nodes:
            for ref in entry["inputs"].values():
                ref[0] = remap[ref[0]]
        for ref in props.values():
            ref[0] = remap[ref[0]]
        return dict(nodes=nodes, properties=props, translucent=translucent,
                    warnings=self.warnings, source=self.material.name)


def parse_material(material):
    return Parser(material).parse()
