import re
from collections import Counter
from typing import Optional

import pyparsing
import schemdraw
from schemdraw import drawing_stack, elements, logic
from schemdraw.parsing.logic_parser import LogicTree

from ...renderer import NodeType, Renderer, StatisticResponse

GATES = ["and", "or", "xor", "nand", "xnor", "nor", "not"]
_OPERATOR_WORDS = re.compile(r"\b(NAND|XNOR|NOR|XOR|AND|OR|NOT)\b", flags=re.IGNORECASE)
_ASSIGNMENT = re.compile(r"^\s*([A-Za-z_$][\w$]*)\s*=(?![=>])\s*(.+)$", flags=re.DOTALL)
_SYMBOLS = {"&": "and", "∧": "and", "|": "or", "∨": "or", "+": "or", "⊕": "xor", "⊻": "xor", "~": "not", "¬": "not"}
_INVERTED = {"and": "nand", "or": "nor", "xor": "xnor", "nand": "and", "nor": "or", "xnor": "xor"}
_NON_ASSOCIATIVE = {"nand", "nor", "xnor"}


class LogicSyntaxError(ValueError):
    pass


def _grammar(xor_binds_tighter_than_or: bool):
    keywords = {name: pyparsing.Keyword(name) for name in ["and", "or", "nor", "nand", "xor", "xnor", "not", "true", "false"]}
    not_op = keywords["not"] | "~" | "¬"
    and_op = keywords["and"] | keywords["nand"] | "&" | "∧"
    xor_op = keywords["xor"] | keywords["xnor"] | "⊕" | "⊻"
    or_op = keywords["or"] | keywords["nor"] | "|" | "∨" | "+"
    reserved = pyparsing.MatchFirst(list(keywords.values()))
    identifier = ~reserved + pyparsing.Word("$" + pyparsing.alphas + "_", pyparsing.alphanums + "_" + "$")
    levels = [(not_op, 1, pyparsing.opAssoc.RIGHT), (and_op, 2, pyparsing.opAssoc.LEFT)]
    if xor_binds_tighter_than_or:
        levels += [(xor_op, 2, pyparsing.opAssoc.LEFT), (or_op, 2, pyparsing.opAssoc.LEFT)]
    else:
        levels += [(or_op, 2, pyparsing.opAssoc.LEFT), (xor_op, 2, pyparsing.opAssoc.LEFT)]
    return pyparsing.infixNotation(keywords["true"] | keywords["false"] | identifier, levels)


_GRAMMARS = {}


def _parse(expression: str, xor_binds_tighter_than_or: bool):
    if xor_binds_tighter_than_or not in _GRAMMARS:
        _GRAMMARS[xor_binds_tighter_than_or] = _grammar(xor_binds_tighter_than_or)
    try:
        # parse_all: the complete string has to be a logic expression, not only a prefix of it
        return _GRAMMARS[xor_binds_tighter_than_or].parseString(expression, parseAll=True)[0]
    except pyparsing.ParseBaseException as error:
        raise LogicSyntaxError(f"Not a valid logic expression: {error}") from error


def _to_tree(parsed) -> LogicTree:
    """Convert pyparsing output to a gate tree. Chains of one associative operator become one n-input gate,
    `not (<gate>)` becomes the inverted gate; ambiguous chains are rejected."""
    if isinstance(parsed, str):
        return LogicTree(parsed)
    parsed = list(parsed)
    if _SYMBOLS.get(parsed[0], parsed[0]) == "not" and len(parsed) == 2:
        inner = _to_tree(parsed[1])
        if inner.node in _INVERTED:
            return LogicTree(_INVERTED[inner.node], *inner.children)
        return LogicTree("not", inner)
    operators = [_SYMBOLS.get(op, op) for op in parsed[1::2]]
    operands = [_to_tree(item) for item in parsed[::2]]
    if len(set(operators)) > 1:
        raise LogicSyntaxError(f"Ambiguous chain of different operators without parentheses: {' '.join(operators)}")
    if operators[0] in _NON_ASSOCIATIVE and len(operands) > 2:
        raise LogicSyntaxError(f"Ambiguous chain of the non-associative operator '{operators[0]}' without parentheses")
    return LogicTree(operators[0], *operands)


def _signature(tree: LogicTree):
    return (tree.node, tuple(_signature(child) for child in tree.children))


def parse_logic_expression(expression: str) -> LogicTree:
    """Parse a boolean expression into a gate tree.

    Raises LogicSyntaxError if the text is not completely a logic expression, contains no gate at all, or if its
    meaning depends on the precedence convention of `xor` versus `or` (which differs between notations)."""
    tree = _to_tree(_parse(expression, xor_binds_tighter_than_or=False))
    if tree.node not in GATES:
        raise LogicSyntaxError("Expression contains no logic gate")
    if _signature(tree) != _signature(_to_tree(_parse(expression, xor_binds_tighter_than_or=True))):
        raise LogicSyntaxError("Ambiguous precedence of xor and or: use parentheses")
    return tree


def count_gates(tree: LogicTree, counts: Optional[Counter] = None) -> Counter:
    counts = Counter() if counts is None else counts
    if tree.node in GATES:
        counts[tree.node] += 1
    for child in tree.children:
        count_gates(child, counts)
    return counts


ROW_HEIGHT = 1.15  # distance of two input rows; a gate symbol is 1.0 high
GATE_LENGTH = 2.0
CHANNEL = 0.3  # distance of two vertical wire pieces in front of a gate
_ELEMENTS = {"and": logic.And, "or": logic.Or, "xor": logic.Xor, "nand": logic.Nand, "xnor": logic.Xnor, "nor": logic.Nor, "not": logic.Not}


def _place(tree: LogicTree, depth: int, rows: list) -> dict:
    """Give every input its own row and put every gate at the mean height of what feeds it."""
    if tree.node not in _ELEMENTS:
        rows.append(tree.node)
        return {"name": tree.node, "gate": False, "y": -(len(rows) - 1) * ROW_HEIGHT, "depth": depth, "children": []}
    children = [_place(child, depth + 1, rows) for child in tree.children]
    return {"name": tree.node, "gate": True, "y": sum(child["y"] for child in children) / len(children), "depth": depth, "children": children}


def _channels(pins: list, sources: list) -> list:
    """Channel of the vertical piece of every input wire (None: straight wire). Wires that run downwards take their
    channel from the top, wires that run upwards from the bottom; this way no two wires of a gate cross."""
    down = [i for i in range(len(pins)) if sources[i] > pins[i] + 1e-6]
    up = [i for i in range(len(pins)) if sources[i] < pins[i] - 1e-6]
    channel = [None] * len(pins)
    for rank, i in enumerate(down):
        channel[i] = rank
    for rank, i in enumerate(reversed(up)):
        channel[i] = rank
    return channel


def _pin_offsets(name: str, inputs: int) -> list:
    """Height of the input pins of a gate relative to its output."""
    if name == "not":
        return [0.0]
    paused, drawing_stack.pause = drawing_stack.pause, True  # keep the measuring gate out of the open drawing
    try:
        gate = _ELEMENTS[name](d="r", at=(0, 0), anchor="end", l=GATE_LENGTH, inputs=inputs)
        schemdraw.Drawing(show=False).add(gate)
    finally:
        drawing_stack.pause = paused
    return [float(gate.absanchors[f"in{i + 1}"][1]) for i in range(inputs)]


def draw_gate_tree(drawing, tree: LogicTree, out_label: Optional[str] = None):
    """Draw the gate tree from the inputs on the left to the output on the right.

    Every input name stands on a row of its own in front of its gate. schemdraw's own `drawlogic` writes the name at
    the gate pin, where the names of neighbouring pins and the gates of the column to the left run into each other.
    """
    drawing.unit = GATE_LENGTH
    root = _place(tree, 0, [])
    nodes, stack = [], [root]
    while stack:
        node = stack.pop()
        if node["gate"]:
            nodes.append(node)
            stack.extend(node["children"])
    for node in nodes:
        node["pins"] = [node["y"] + offset for offset in _pin_offsets(node["name"], len(node["children"]))]
        node["channel"] = _channels(node["pins"], [child["y"] for child in node["children"]])
    widest = max(max([c for c in node["channel"] if c is not None], default=-1) + 1 for node in nodes)
    column = GATE_LENGTH + 0.45 + widest * CHANNEL

    for node in nodes:
        x = -node["depth"] * column
        gate = _ELEMENTS[node["name"]](d="r", at=(x, node["y"]), anchor="end", l=GATE_LENGTH, inputs=len(node["children"]))
        if out_label and node is root:
            gate.label(out_label, loc="end")
        drawing.add(gate)
        used = max([c for c in node["channel"] if c is not None], default=-1) + 1
        for i, child in enumerate(node["children"]):
            pin = gate.absanchors["start" if node["name"] == "not" else f"in{i + 1}"]
            pin = (float(pin[0]), float(pin[1]))
            source = (x - column, child["y"]) if child["gate"] else (pin[0] - 0.3 - used * CHANNEL, child["y"])
            if node["channel"][i] is None:
                points = [source, pin]
            else:
                jog = pin[0] - 0.25 - node["channel"][i] * CHANNEL
                points = [source, (jog, source[1]), (jog, pin[1]), pin]
            for index, (start, end) in enumerate(zip(points, points[1:])):
                line = elements.Line().at(start).to(end)
                if index == 0 and not child["gate"]:
                    line.label(child["name"], loc="start", halign="right", valign="center", ofst=(-0.12, 0))
                drawing.add(line)


@Renderer.register("logic")
class RendererLogic(Renderer):
    # out_label: None = use the output name of the code (`Y = a and b`) if there is one, otherwise no label
    DEFAULT_TOOL_CONFIGS = {"schemdraw": {"bg_color": "white", "line_color": "black", "unit": 3, "out_label": None}}

    def preprocess_code(self) -> str:
        lines = [line for line in self._code.strip().split("\n") if not line.strip().startswith(("//", "#"))]
        code = "\n".join(lines).strip().rstrip(";").strip()
        self._output_name = None
        assignment = _ASSIGNMENT.match(code)
        if assignment:
            self._output_name, code = assignment.group(1), assignment.group(2).strip()
        # operators are case-insensitive keywords; identifiers (e.g. SENSOR, MOTOR) stay untouched
        self._code = _OPERATOR_WORDS.sub(lambda match: match.group(1).lower(), code)

    def _tree(self) -> LogicTree:
        if getattr(self, "_logic_tree", None) is None:
            self._logic_tree = parse_logic_expression(self._code)
        return self._logic_tree

    def verify_code(self):
        if not self._is_single_line():
            return False
        try:
            self._tree()
        except LogicSyntaxError as error:
            print(error)
            return False
        return True

    def _render_schemdraw(self):
        # schemdraw.theme(theme='solarizedd') # default, solarizedd, solarizedl, onedork, gruvboxl, grade3, chesterish
        schemdraw.config(
            unit=self.tool_config.get("unit", 3.0),
            fontsize=self.tool_config.get("font_size", 14.0),
            font=self.tool_config.get("font", "sans-serif"),
            color=self.tool_config.get("line_color", "black"),
            lw=self.tool_config.get("line_width", 2.0),
            ls=self.tool_config.get("line_style", "-"),  # '-', ':', '--', '-.'
            fill=self.tool_config.get("fill_color", None),
            bgcolor=self.tool_config.get("bg_color", "white"),
            margin=0.4,
        )
        out_label = self.tool_config.get("out_label") or self._output_name
        with schemdraw.Drawing(file=f"{self.filepath_image}.svg", show=False) as drawing:
            draw_gate_tree(drawing, self._tree(), out_label)
        self._svg_save(self.filepath_image, cropping=False)

    def statistics(self) -> StatisticResponse:
        counts = count_gates(self._tree())
        return StatisticResponse(node_types=[NodeType(type=name, count=counts.get(name, 0)) for name in GATES])
