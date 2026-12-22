import os
import re
import socket
from collections import Counter

from ...image_utils import get_png_size
from ...renderer import NodeType, Renderer, StatisticResponse


_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|[{}:]|[^\s{}:"\']+')


def parse_textproto(text: str) -> dict:
    """Minimal protobuf text format reader: {field: [values]}, a value is a string or a nested dict."""
    tokens = _TOKEN.findall(re.sub(r"#[^\n]*", "", text))
    position = 0

    def block(closing: bool) -> dict:
        nonlocal position
        fields = {}
        while position < len(tokens):
            token = tokens[position]
            if token == "}":
                if not closing:
                    raise ValueError("unbalanced '}'")
                position += 1
                return fields
            name = token
            position += 1
            if position < len(tokens) and tokens[position] == ":":
                position += 1
            if position >= len(tokens):
                raise ValueError(f"field '{name}' without value")
            if tokens[position] == "{":
                position += 1
                value = block(True)
            elif tokens[position] == "}":
                raise ValueError(f"field '{name}' without value")
            elif tokens[position].startswith("["):  # list in short notation: [1, 2, 3]
                start = position
                while position < len(tokens) and not tokens[position].endswith("]"):
                    position += 1
                position += 1
                value = " ".join(tokens[start:position])
            else:
                value = tokens[position].strip("\"'")
                position += 1
            fields.setdefault(name, []).append(value)
        if closing:
            raise ValueError("missing '}'")
        return fields

    return block(False)


def graph_problems(text: str) -> list:
    """Reasons why the model is no single data flow from its inputs to its outputs (empty list: fine).

    netron draws such models with boxes that float next to the graph: declared inputs that no node reads, nodes whose
    result nobody uses, or several pieces without a connection. Weight tensors that are read but never declared are
    tolerated, netron does not draw them.
    """
    try:
        model = parse_textproto(text)
    except ValueError as error:
        return [f"syntax: {error}"]
    graphs = [g for g in model.get("graph", []) if isinstance(g, dict)]
    if len(graphs) != 1:
        return ["no graph"]
    graph = graphs[0]
    nodes = [n for n in graph.get("node", []) if isinstance(n, dict)]
    if not nodes:
        return ["no nodes"]
    names = lambda key: [v["name"][0] for v in graph.get(key, []) if isinstance(v, dict) and v.get("name")]
    inputs, outputs, initializers = names("input"), names("output"), set(names("initializer"))
    produced, consumed = Counter(), set()
    problems = []
    for node in nodes:
        if not node.get("op_type"):
            problems.append("node without op_type")
        for name in node.get("output", []):
            if name:
                produced[name] += 1
        consumed.update(name for name in node.get("input", []) if name)
    if any(count > 1 for count in produced.values()):
        problems.append("tensor produced twice")
    if any(name not in consumed and name not in outputs for name in inputs if name not in initializers):
        problems.append("unused graph input")
    if any(name not in produced and name not in inputs for name in outputs):
        problems.append("graph output from nowhere")
    if not outputs:
        problems.append("no graph output")
    if not [name for name in inputs if name not in initializers]:
        problems.append("no graph input")
    # every node has to lead to a graph output or feed another node, and the drawing has to be one piece
    parent = {}

    def find(item):
        parent.setdefault(item, item)
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for index, node in enumerate(nodes):
        for name in list(node.get("input", [])) + list(node.get("output", [])):
            if name and name not in initializers:
                parent[find(("n", index))] = find(("t", name))
        find(("n", index))
    visible = {find(("n", index)) for index in range(len(nodes))} | {find(("t", name)) for name in inputs if name not in initializers} | {find(("t", name)) for name in outputs}
    if len(visible) > 1:
        problems.append("unconnected parts")
    if any(not any(name in consumed or name in outputs for name in node.get("output", [])) for node in nodes):
        problems.append("dead-end node")
    return problems


LABEL_FONT = "Liberation Sans, FreeSans, Arial, Helvetica, sans-serif"


@Renderer.register("nn_onnx")
class RendererNnOnnx(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "netron": {"horizontal": False},
    }
    FILE_EXT = "onnx"
    MAX_HORIZONTAL_ASPECT = 14

    def verify_code(self):
        problems = graph_problems(self._code)
        if problems:
            print(f"ONNX model refused: {', '.join(problems)}")
        return not problems

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]

    def _export_netron(self, horizontal: bool):
        svg_path = f"{self.filepath_image}.svg"
        for attempt in range(3):
            # every call gets its own port: with the fixed default port of netron_export, renderings that run in
            # parallel would talk to each other's netron server
            cmd = ["netron_export", "--port", str(self._free_port()), "--timeout", str(20000 * (attempt + 1))]
            if horizontal:
                cmd.extend(["--horizontal"])
            cmd.extend(["--output", svg_path, self._filepath_code])
            self._execute_process(commands=cmd)
            if os.path.isfile(svg_path) and os.path.getsize(svg_path) > 0:
                break
        self._fit_label_font(svg_path)
        self._svg_save(self.filepath_image)

    @staticmethod
    def _fit_label_font(svg_path: str):
        """netron sizes the boxes with the font of the browser; the SVG converter falls back to a wider font and the
        labels run over the box border. A font with narrower letters keeps every label inside its box."""
        if not os.path.isfile(svg_path):
            return
        with open(svg_path, "r", encoding="utf-8") as file:
            svg = file.read()
        fitted = re.sub(r"font-family:[^;\"]*(?:&quot;[^;\"]*)*;", f"font-family: {LABEL_FONT};", svg)
        if fitted != svg:
            with open(svg_path, "w", encoding="utf-8") as file:
                file.write(fitted)

    def _render_netron(self):
        horizontal = bool(self.tool_config.get("horizontal"))
        self._export_netron(horizontal)
        png_path = f"{self.filepath_image}.png"
        if horizontal and os.path.isfile(png_path):
            # a long chain drawn from left to right is scaled down to the image width until the labels are
            # unreadable: draw it from top to bottom instead
            width, height = get_png_size(png_path)
            if width > self.MAX_HORIZONTAL_ASPECT * height:
                os.remove(png_path)
                self._export_netron(False)

    def statistics(self) -> StatisticResponse:
        node_blocks = re.findall(r"\bnode\s*{(.*?)}", self._code, flags=re.DOTALL)
        op_types = Counter()

        for block in node_blocks:
            match = re.search(r'op_type:\s*["\'](.*?)["\']', block)
            if match:
                op_type = match.group(1)
                op_types[op_type] += 1

        return StatisticResponse(
            node_types=[NodeType(type=name, count=count) for name, count in op_types.items()]
        )  # "num_nodes": len(node_blocks)
