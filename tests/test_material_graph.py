# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Math semantics and generated UE scripts; no claim of a real shader compile."""
import copy
import json
import math
from contextlib import nullcontext, redirect_stdout
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_core import module
from test_payload import Object

graphs, ue_graph = module("material_graph"), module("ue_graph")


def evaluate(graph, ref):
    """Evaluate the subset under test in linear space, with scalar broadcasting."""
    cache = {}
    def components(fn, *values):
        width = max((len(v) for v in values if isinstance(v, tuple)), default=0)
        if width:
            return tuple(fn(*(v[i] if isinstance(v, tuple) else v for v in values)) for i in range(width))
        return fn(*values)

    def evaluate_node(index):
        if index in cache:
            return cache[index]
        node = graph.nodes[index]
        cls, props = node["class"], node["props"]
        args = {k: evaluate_node(v[0]) for k, v in node["inputs"].items()}
        binary = {"Add": lambda a, b: a+b, "Subtract": lambda a, b: a-b, "Multiply": lambda a, b: a*b,
                  "Divide": lambda a, b: a / math.copysign(max(abs(b), 1e-5), b), "Min": min, "Max": max}
        unary = {"Abs": abs, "Floor": math.floor, "Ceil": math.ceil, "Truncate": math.trunc,
                 "Frac": lambda a: a-math.floor(a), "SquareRoot": math.sqrt, "Saturate": lambda a: min(1, max(0, a)),
                 "Sign": lambda a: 1 if a > 0 else -1 if a < 0 else 0,
                 "Sine": lambda a: math.sin(a*2*math.pi/props["period"]),
                 "Cosine": lambda a: math.cos(a*2*math.pi/props["period"])}
        if cls == "Constant":
            result = props["r"]
        elif cls == "Constant3Vector":
            result = tuple(props["constant"]["color"][:3])
        elif cls in {"ScalarParameter", "VectorParameter"}:
            result = props["default_value"]
            if cls == "VectorParameter":
                result = tuple(result["color"][:3])
        elif cls == "If":
            result = args["A > B"] if args["A"] > args["B"] else args["A < B"] if args["A"] < args["B"] else args["A == B"]
        elif cls == "Power":
            result = components(lambda a, b: max(abs(a), 1e-6) ** b, args["Base"], args["Exp"])
        elif cls == "LinearInterpolate":
            result = components(lambda a, b, t: a*(1-t)+b*t, args["A"], args["B"], args["Alpha"])
        elif cls == "AppendVector":
            result = tuple(v for name in ("A", "B") for v in (args[name] if isinstance(args[name], tuple) else (args[name],)))
        elif cls == "ComponentMask":
            selected = tuple(v for c, v in zip("rgba", args[""]) if props[c])
            result = selected[0] if len(selected) == 1 else selected
        elif cls in binary:
            result = components(binary[cls], args["A"], args["B"])
        else:
            result = components(unary[cls], args[""])
        cache[index] = result
        return result

    return evaluate_node(ref[0])


class GraphMathTests(unittest.TestCase):
    def calculate(self, operation, *values):
        g = graphs.Graph()
        ref = g.math(operation, [g.constant(v) for v in values])
        return evaluate(g, ref)

    def test_arithmetic_and_safe_domain(self):
        cases = [("DIVIDE", (4, 2), 2), ("DIVIDE", (4, 0), 0), ("DIVIDE", (4, -2), -2),
                 ("POWER", (-2, 3), -8), ("POWER", (-2, 2), 4), ("POWER", (-2, 0.5), 0),
                 ("POWER", (0, 0), 1), ("POWER", (0, -1), 0), ("POWER", (0, 2), 0),
                 ("POWER", (-2, -3), -0.125), ("POWER", (4, 0.5), 2),
                 ("SQRT", (-1,), 0), ("INVERSE_SQRT", (0,), 0), ("INVERSE_SQRT", (4,), 0.5),
                 ("MULTIPLY_ADD", (2, 3, 4), 10)]
        for op, values, expected in cases:
            with self.subTest(operation=op, values=values):
                self.assertAlmostEqual(self.calculate(op, *values), expected)

    def test_rounding_comparison_radians_and_modulo(self):
        cases = [("ROUND", (-1.5,), -1), ("FRACT", (-1.25,), 0.75),
                 ("MODULO", (-3, 2), -1), ("FLOORED_MODULO", (-3, 2), 1), ("MODULO", (3, 0), 0),
                 ("SNAP", (-3, 2), -4), ("LESS_THAN", (2, 2), 0), ("GREATER_THAN", (3, 2), 1),
                 ("COMPARE", (0.5, 1, 0.5), 1), ("COMPARE", (0.5, 1, 0.4), 0),
                 ("SINE", (math.pi / 2,), 1), ("COSINE", (math.pi,), -1),
                 ("RADIANS", (180,), math.pi), ("DEGREES", (math.pi,), 180)]
        for op, values, expected in cases:
            with self.subTest(operation=op, values=values):
                self.assertAlmostEqual(self.calculate(op, *values), expected)

    def test_common_expressions_are_shared_and_unknown_ops_fail(self):
        g = graphs.Graph()
        a, b = g.constant(2), g.constant(3)
        first = g.math("MULTIPLY", [a, b])
        self.assertEqual(first, g.math("MULTIPLY", [g.constant(2), g.constant(3)]))
        self.assertEqual(len(g.nodes), 3)
        with self.assertRaisesRegex(graphs.GraphError, "Unsupported"):
            g.math("NOT_A_REAL_OPERATION", [a])

    def test_color_blends_use_factor_and_independent_channels(self):
        # RGB channels exercise both directions for min/max and HDR values.
        a, b = (0.2, 0.8, 1.5), (0.6, 0.1, 0.4)
        targets = {"SCREEN": (0.68, 0.82, 1.3), "DIFFERENCE": (0.4, 0.7, 1.1),
                   "DARKEN": (0.2, 0.1, 0.4), "LIGHTEN": (0.6, 0.8, 1.5)}
        for mode, target in targets.items():
            for factor in (-0.5, 0, 0.25, 1, 1.5):
                with self.subTest(mode=mode, factor=factor):
                    g = graphs.Graph()
                    result = evaluate(g, g.blend(mode, g.constant(a), g.constant(b), g.constant(factor)))
                    for actual, before, after in zip(result, a, target):
                        self.assertAlmostEqual(actual, before + factor*(after-before))
        g = graphs.Graph()
        result = g.blend("LIGHTEN", g.constant(a), g.constant(b), g.constant(2), clamp_factor=True, clamp_result=True)
        self.assertEqual(evaluate(g, result), (0.6, 0.8, 1))

    def test_invert_keeps_linked_factor_extrapolation(self):
        for factor, expected in ((0, 0.2), (0.25, 0.35), (1, 0.8), (2, 1.4), (-1, -0.4)):
            g = graphs.Graph()
            self.assertAlmostEqual(evaluate(g, g.invert(g.constant(0.2), g.constant(factor))), expected)

    def test_map_range_curves_bounds_and_degenerate_source(self):
        for mode, quarter in (("LINEAR", 0.25), ("SMOOTHSTEP", 0.15625), ("SMOOTHERSTEP", 0.103515625)):
            cases = [((0.25, 0, 1, 0, 1), False, quarter), ((0.75, 1, 0, 2, -2), False, 2-4*quarter),
                     ((1, 1, 1, 2, 4), False, 2), ((1, 1, 1, 2, 4), True, 2),
                     ((-1, 0, 1, 2, 4), True, 2), ((2, 0, 1, 2, 4), False, 6 if mode == "LINEAR" else 4)]
            for values, clamp, expected in cases:
                with self.subTest(mode=mode, values=values, clamp=clamp):
                    g = graphs.Graph()
                    result = g.map_range([g.constant(v) for v in values], mode, clamp)
                    self.assertAlmostEqual(evaluate(g, result), expected)

    def test_unsupported_extensions_are_still_rejected(self):
        g = graphs.Graph()
        zero = g.constant(0)
        with self.assertRaisesRegex(graphs.GraphError, "blend mode"):
            g.blend("OVERLAY", zero, zero, zero)
        with self.assertRaisesRegex(graphs.GraphError, "interpolation"):
            g.map_range([zero]*5, "STEPPED", True)


class Material(Object):
    def __init__(self, path=""):
        super().__init__(path, nodes=[], outputs={})


class Texture2D(Object):
    pass


class GraphCompilerTests(unittest.TestCase):
    def setUp(self):
        self.assets, self.saved, self.created = {}, [], []
        self.fail_pin = False
        self.master = Material("/Game/M_Test.M_Test")
        self.master.props["ModernSend2UE.GraphOwner"] = "Test"
        self.master.props["nodes"] = [Object(path="original node")]
        self.assets["/Game/M_Test"] = self.master
        texture = Texture2D("/Game/T_Test.T_Test")
        self.assets[texture.path] = texture
        self.u = SimpleNamespace(Material=Material, Texture2D=Texture2D, MaterialFactoryNew=Object,
                                 LinearColor=lambda *v: SimpleNamespace(**dict(zip("rgba", v))),
                                 load_asset=lambda path: self.assets.get(path),
                                 ScopedEditorTransaction=lambda text: nullcontext(), log_warning=lambda text: None,
                                 BlendMode=SimpleNamespace(BLEND_OPAQUE=0, BLEND_TRANSLUCENT=1),
                                 MaterialSamplerType=SimpleNamespace(COLOR=0, LINEAR_COLOR=1),
                                 MaterialProperty=SimpleNamespace(**{s: s for s in ("MP_BASE_COLOR", "MP_METALLIC", "MP_ROUGHNESS", "MP_OPACITY", "MP_EMISSIVE_COLOR")}))
        specs = {"Constant": (set(), {"r"}), "Constant3Vector": (set(), {"constant"}),
                 "ScalarParameter": (set(), {"default_value", "parameter_name", "group"}),
                 "VectorParameter": (set(), {"default_value", "parameter_name", "group"}),
                 "TextureCoordinate": (set(), {"coordinate_index"}),
                 "TextureSample": ({"UVs"}, {"texture", "sampler_type"}),
                 "TextureSampleParameter2D": ({"UVs"}, {"texture", "sampler_type", "parameter_name", "group"}),
                 "ComponentMask": ({""}, set("rgba")), "If": ({"A", "B", "A > B", "A == B", "A < B"}, {"equals_threshold"}),
                 "Power": ({"Base", "Exp"}, set()), "LinearInterpolate": ({"A", "B", "Alpha"}, set())}
        for name in ("Add", "Subtract", "Multiply", "Divide", "Min", "Max", "DotProduct", "CrossProduct", "AppendVector"):
            specs[name] = ({"A", "B"}, set())
        for name in ("Abs", "Floor", "Ceil", "Truncate", "Frac", "Sign", "SquareRoot", "Saturate", "Sine", "Cosine"):
            specs[name] = ({""}, {"period"} if name in {"Sine", "Cosine"} else set())
        for name, (pins, props) in specs.items():
            cls = type("MaterialExpression" + name, (Object,), {"pins": pins, "allowed_props": props})
            def setter(obj, key, value):
                if key not in obj.allowed_props:
                    raise ValueError("Invalid property: " + key)
                obj.props[key] = value
            cls.set_editor_property = setter
            cls.get_class = lambda obj: SimpleNamespace(get_name=lambda: type(obj).__name__)
            setattr(self.u, cls.__name__, cls)
        def create_expression(mat, cls, x, y):
            expression = cls()
            mat.props["nodes"].append(expression)
            return expression
        def connect(src, out, dst, pin):
            if self.fail_pin:
                return False
            self.assertIn(pin, dst.pins)
            return True
        def parameter_names(mat, kind):
            cls = getattr(self.u, "MaterialExpression" + {"scalar": "ScalarParameter", "vector": "VectorParameter", "texture": "TextureSampleParameter2D"}[kind])
            return [n.props["parameter_name"] for n in mat.props["nodes"] if isinstance(n, cls)]
        def default(mat, name, kind):
            return next(n.props["texture" if kind == "texture" else "default_value"] for n in mat.props["nodes"] if n.props.get("parameter_name") == name)
        lib = SimpleNamespace(create_material_expression=create_expression,
            get_material_expression_input_names=lambda node: sorted(node.pins), connect_material_expressions=connect,
            connect_material_property=lambda node, out, prop: True,
            delete_all_material_expressions=lambda mat: mat.props["nodes"].clear(),
            layout_material_expressions=lambda mat: None, recompile_material=lambda mat: None,
            get_static_switch_parameter_names=lambda mat: [])
        for kind in ("scalar", "vector", "texture"):
            setattr(lib, "get_" + kind + "_parameter_names", lambda mat, kind=kind: parameter_names(mat, kind))
            setattr(lib, "get_material_default_" + kind + "_parameter_value", lambda mat, name, kind=kind: default(mat, name, kind))
        self.u.MaterialEditingLibrary = lib
        self.u.Paths = SimpleNamespace(get_project_file_path=lambda: "C:/Test/Test.uproject")
        self.u.EditorAssetLibrary = SimpleNamespace(
            get_metadata_tag=lambda mat, tag: mat.props.get(tag, ""),
            set_metadata_tag=lambda mat, tag, value: mat.props.update({tag: value}),
            does_directory_exist=lambda path: True, make_directory=lambda path: True,
            save_loaded_asset=lambda mat, **kw: self.saved.append(mat) or True)
        def create(name, folder, cls, factory):
            mat = cls(folder + "/" + name + "." + name)
            self.assets[folder + "/" + name] = mat
            self.created.append(mat)
            return mat
        self.u.AssetToolsHelpers = SimpleNamespace(get_asset_tools=lambda: SimpleNamespace(create_asset=create))
        g = graphs.Graph()
        strength = g.emit("ScalarParameter", props={"parameter_name": "Strength", "default_value": 0.3, "group": "Blender"})
        result = g.math("POWER", [strength, g.constant(2)])
        self.graph = dict(nodes=g.nodes, properties={"MP_ROUGHNESS": list(result[:2])}, warnings=[], translucent=False)

    def run_graph(self, graph=None, path="/Game/M_Test", owner="Test"):
        output = io.StringIO()
        with patch.dict("sys.modules", {"unreal": self.u}), redirect_stdout(output):
            exec(ue_graph.build_graph_script(graph or self.graph, path, owner), {})
        return ue_graph.asset_path(path), output.getvalue()

    def test_owned_master_rebuilt_and_parameters_returned(self):
        _, output = self.run_graph()
        self.assertIn('"Strength": 0.3', output)
        self.assertEqual(self.saved, [self.master])
        self.assertEqual(len(self.master.props["nodes"]), len(self.graph["nodes"]))
        self.run_graph()
        self.assertEqual(len(self.master.props["nodes"]), len(self.graph["nodes"]))

    def test_failure_preflight_keeps_original_graph(self):
        original = list(self.master.props["nodes"])
        self.fail_pin = True
        with self.assertRaisesRegex(RuntimeError, "Cannot connect"):
            self.run_graph()
        self.assertEqual(self.master.props["nodes"], original)
        self.assertFalse(self.saved)

    def test_foreign_master_never_rebuilt(self):
        with self.assertRaisesRegex(RuntimeError, "Refusing"):
            self.run_graph(owner="Other material")
        self.assertEqual(len(self.master.props["nodes"]), 1)
        self.assertFalse(self.saved)

    def test_new_material_and_missing_texture(self):
        self.run_graph(path="/Game/NewMaster")
        self.assertEqual(len(self.created), 1)
        bad = copy.deepcopy(self.graph)
        bad["nodes"].append(dict(**{"class": "TextureSample", "props": {"texture": {"asset": "/Game/Missing"}}, "inputs": {}}))
        original = list(self.master.props["nodes"])
        with self.assertRaisesRegex(RuntimeError, "existing Texture2D"):
            self.run_graph(bad)
        self.assertEqual(self.master.props["nodes"], original)

    def test_real_blender_graph_when_available(self):
        path = Path(__file__).resolve().parents[1] / "test_cache" / "material_graph.json"
        if not path.exists():
            self.skipTest("Run tests/blender_material_graph.py first for real socket integration")
        self.run_graph(json.loads(path.read_text()))

    def test_render_verified_graphs_when_available(self):
        path = Path(__file__).resolve().parents[1] / "test_cache" / "material_graph_extended.json"
        if not path.exists():
            self.skipTest("Run tests/blender_material_graph_extended.py for rendered shader integration")
        for graph in json.loads(path.read_text()):
            with self.subTest(material=graph["source"]):
                self.run_graph(graph)


if __name__ == "__main__":
    unittest.main()
