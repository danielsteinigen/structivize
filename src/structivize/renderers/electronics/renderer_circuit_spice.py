import re
from collections import defaultdict
from pathlib import Path

from ...renderer import NodeType, Renderer, StatisticResponse
from .utils.spice2yosys import convert_spice_to_yosys_json


# netlistsvg analog skin extended by MOSFET symbols and model labels of transistors
ANALOG_SKIN = Path(__file__).parent / "utils" / "analog_skin.svg"


@Renderer.register("circuit_spice")
class RendererCircuitSpice(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "netlistsvg": {"bg_color": "#FFFFFF", "line_color": "#000000", "text_color": "#000000", "line_width": 1, "net_labels": "all"},
    }
    FILE_EXT = "net"

    # number of terminals per supported element type (name, nodes..., value/model)
    TERMINALS = {"R": 2, "C": 2, "L": 2, "D": 2, "V": 2, "I": 2, "Q": 3, "M": 4}
    _NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,5}$")
    _NODE = re.compile(r"^[A-Za-z0-9_+\-.#$]+$")

    def _elements(self):
        """Element lines as (name, nodes, rest); comments and dot commands are not part of the drawn circuit."""
        elements = []
        for line in self._code.strip().splitlines():
            line = line.strip()
            if not line or line.startswith(("*", ".", ";")):
                continue
            tokens = re.split(r"\s+", line)
            n_terminals = self.TERMINALS.get(tokens[0][0].upper())
            elements.append((tokens[0], tokens[1 : 1 + (n_terminals or 0)], tokens[1 + (n_terminals or 0) :], n_terminals))
        return elements

    def verify_code(self):
        problems = []
        lower_lines = [line.strip().lower() for line in self._code.splitlines()]
        if any(line.startswith(".subckt") for line in lower_lines):
            problems.append("subcircuit definitions are not supported")
        elements = self._elements()
        if len(elements) < 2:
            problems.append("a circuit needs at least two components")
        net_pins = defaultdict(int)
        names = set()
        for name, nodes, rest, n_terminals in elements:
            if n_terminals is None or not self._NAME.match(name) or name.lower().startswith(("lamp", "led", "fuse", "xor")):
                problems.append(f"unknown component {name}")
                continue
            if len(nodes) < n_terminals or not all(self._NODE.match(node) for node in nodes):
                problems.append(f"component {name} is not connected to {n_terminals} nodes")
                continue
            if name.upper() in names:
                problems.append(f"duplicate component name {name}")
            names.add(name.upper())
            for node in nodes:
                net_pins[node.lower()] += 1
        dangling = sorted(net for net, pins in net_pins.items() if pins < 2)
        if dangling:
            problems.append(f"nodes connected to a single terminal only: {', '.join(dangling)}")

        if problems:
            print(f"Invalid netlist: {'; '.join(problems)}")
        return not problems

    def _conv_netlist2svg(self, filepath_code, filepath_img):
        self._execute_process(
            commands=["netlistsvg", filepath_code, "-o", f"{filepath_img}.svg", "--skin", str(ANALOG_SKIN)]
        )
        with open(f"{filepath_img}.svg", "r") as f:
            content = f.read()

        line_color = self.tool_config.get("line_color", "#000000")
        text_color = self.tool_config.get("text_color", "#000000")
        width = self.tool_config.get("line_width", 1)

        css = f"""
        <style>
            path, line, rect, circle, polyline, polygon {{
                stroke: {line_color} !important;
                stroke-width: {width}px !important;
                fill-opacity: 0; /* Ensures components don't have random fills */
            }}
            text {{ 
                fill: {text_color} !important; 
                font-family: monospace; 
                fill-opacity: 1 !important; /* Force text to be visible */
                stroke: none !important;    /* Ensure text doesn't have an outline */
            }}
            .symbol path {{ fill: none; }} 
        </style>
        """

        if "</svg>" in content:
            content = content.replace("</svg>", f"{css}\n</svg>")

        with open(f"{filepath_img}.svg", "w") as f:
            content = f.write(content)

    def _render_netlistsvg(self):
        # convert Spice to Yosys and draw with netlistsvg
        convert_spice_to_yosys_json(self._filepath_code, f"{self.filepath_image}.json", net_labels=self.tool_config.get("net_labels", "all"))
        self._conv_netlist2svg(filepath_code=f"{self.filepath_image}.json", filepath_img=self.filepath_image)
        # crop to the drawing: netlistsvg sizes the canvas without the labels, which would cut them off
        self._svg_save(self.filepath_image, cropping=True, background=self.tool_config.get("bg_color", "#FFFFFF"))

    def statistics(self) -> StatisticResponse:
        component_map = {
            "R": "resistors",
            "C": "capacitors",
            "L": "inductors",
            "S": "switches",
            "D": "diodes",
            "V": "voltage sources",
            "I": "current sources",
            "Q": "transistors",
            "M": "transistors",
        }
        counts = defaultdict(int)
        for name, _, _, _ in self._elements():
            component = component_map.get(name[0].upper())
            if component:
                counts[component] += 1
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])
