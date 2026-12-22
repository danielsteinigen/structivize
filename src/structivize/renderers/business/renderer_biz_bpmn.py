import html
import os
import re
import textwrap
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

import pm4py

from ...renderer import NodeType, Renderer, StatisticResponse

# ----------------------------------------------------------------------------------------------------------------------
# BPMN vocabulary (local element names, independent of the namespace prefix)
# ----------------------------------------------------------------------------------------------------------------------

EVENT_KINDS = {"startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent"}
INTERMEDIATE_KINDS = {"intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent"}

# local name -> (type line shown in the task, statistics key)
TASK_KINDS = {
    "task": ("", None),
    "userTask": ("user", "user tasks"),
    "serviceTask": ("service", "service tasks"),
    "scriptTask": ("script", "script tasks"),
    "manualTask": ("manual", "manual tasks"),
    "sendTask": ("send", "send tasks"),
    "receiveTask": ("receive", "receive tasks"),
    "businessRuleTask": ("business rule", "business rule tasks"),
}

# local name -> type line
SUBPROCESS_KINDS = {"subProcess": "subprocess", "transaction": "transaction", "adHocSubProcess": "ad-hoc subprocess"}

# local name -> (marker inside the diamond, type line, statistics key)
GATEWAY_KINDS = {
    "exclusiveGateway": ("✕", "", "exclusive gateways"),
    "parallelGateway": ("✚", "", "parallel gateways"),
    "inclusiveGateway": ("◯", "", "inclusive gateways"),
    "eventBasedGateway": ("⬠", "event-based", "event-based gateways"),
    "complexGateway": ("✱", "complex", "complex gateways"),
}

DATA_KINDS = {"dataObject", "dataObjectReference", "dataStoreReference"}
ACTIVITY_KINDS = set(TASK_KINDS) | set(SUBPROCESS_KINDS) | {"callActivity"}
FLOW_NODE_KINDS = EVENT_KINDS | ACTIVITY_KINDS | set(GATEWAY_KINDS)
NODE_KINDS = FLOW_NODE_KINDS | DATA_KINDS | {"textAnnotation"}

# event definition -> marker glyph drawn inside the event circle (the type is additionally written out as text)
EVENT_MARKERS = {
    "timer": "◷",
    "message": "✉",
    "error": "⚡",
    "signal": "▲",
    "escalation": "⇧",
    "terminate": "●",
    "conditional": "▤",
    "link": "➡",
    "compensate": "◀◀",
    "cancel": "✖",
}
MULTIPLE_MARKER = "⬠"

# children that never contain flow elements
OPAQUE_TAGS = {"extensionElements", "documentation", "ioSpecification", "incoming", "outgoing", "flowNodeRef", "conditionExpression"}

AUTO_DIRECTION_MIN_SCALE = 0.62
MAX_CONDITION_CHARS = 60
MAX_NAME_CHARS = 120


def _local(tag) -> str:
    if not isinstance(tag, str):  # comments / processing instructions
        return ""
    return tag.rsplit("}", 1)[-1]


def _namespace(tag) -> str:
    return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _squash(text) -> str:
    return " ".join((text or "").split())


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _clean_expression(text) -> str:
    """Normalise a condition expression: drop CDATA and a single enclosing ${...} / #{...} wrapper."""
    text = _squash(text)
    match = re.fullmatch(r"<!\[CDATA\[(.*)\]\]>", text)
    if match:
        text = match.group(1).strip()
    match = re.fullmatch(r"[$#]\{(.*)\}", text)
    if match and not re.search(r"[{}]", match.group(1)):
        text = match.group(1).strip()
    return text


# ----------------------------------------------------------------------------------------------------------------------
# Model
# ----------------------------------------------------------------------------------------------------------------------


@dataclass(eq=False)
class _Lane:
    uid: str
    id: str
    name: str
    process: int
    parent: Optional["_Lane"]
    refs: list = field(default_factory=list)


@dataclass(eq=False)
class _Node:
    uid: str
    id: str
    kind: str
    name: str
    elem: ET.Element
    process: Optional[int]  # index of the owning process (None: collaboration level artifact)
    parent: Optional["_Node"] = None  # enclosing sub-process
    lane: Optional[_Lane] = None
    children: list = field(default_factory=list)  # nodes nested in a sub-process


@dataclass(eq=False)
class _Flow:
    id: str
    name: str
    source: str
    target: str
    condition: str = ""
    default: bool = False


class _BpmnModel:
    """Namespace-agnostic view on a BPMN 2.0 document. Raises ValueError if the document is not BPMN."""

    def __init__(self, code: str):
        root = ET.fromstring(code)
        namespace = _namespace(root.tag)
        if _local(root.tag) != "definitions" or (namespace and "bpmn" not in namespace.lower()):
            raise ValueError("Root element is not a BPMN definitions element.")
        process_elems = [elem for elem in root.iter() if _local(elem.tag) == "process"]
        if not process_elems:
            raise ValueError("No BPMN process found.")

        self.nodes: list[_Node] = []
        self.by_id: dict[str, _Node] = {}
        self.flows: list[_Flow] = []
        self.lanes: list[_Lane] = []
        self.processes: list[dict] = []
        self.participants: list[dict] = []
        self.message_flows: list[_Flow] = []
        self.associations: list[dict] = []  # textual artifacts: {"source", "target", "direction"}
        self.data_links: list[tuple[str, str]] = []  # (source id, target id) of data associations
        self.refs: dict[str, str] = {}  # id -> display text of messages, signals, errors, escalations, data stores
        self._default_flows: set[str] = set()

        for elem in root.iter():
            tag = _local(elem.tag)
            if tag in {"message", "signal", "error", "escalation", "dataStore"} and elem.get("id"):
                label = _squash(elem.get("name")) or _squash(elem.get("errorCode")) or _squash(elem.get("escalationCode"))
                if label:
                    self.refs[elem.get("id")] = label

        for index, elem in enumerate(process_elems):
            self.processes.append({"id": elem.get("id", ""), "name": _squash(elem.get("name"))})
            self._walk(elem, index, None, None)

        for collaboration in root.iter():
            if _local(collaboration.tag) != "collaboration":
                continue
            for child in collaboration:
                tag = _local(child.tag)
                if tag == "participant":
                    self.participants.append(
                        {"id": child.get("id", ""), "name": _squash(child.get("name")), "process": child.get("processRef", "")}
                    )
                elif tag == "messageFlow":
                    source, target = child.get("sourceRef", ""), child.get("targetRef", "")
                    if source and target:
                        self.message_flows.append(_Flow(child.get("id", ""), _squash(child.get("name")), source, target))
                elif tag == "textAnnotation":
                    self._add_node(child, tag, None, None, None)
                elif tag == "association":
                    self._add_association(child)

        # lane membership via flowNodeRef (inner lanes are visited later and therefore win over their parents)
        for lane in self.lanes:
            for ref in lane.refs:
                node = self.by_id.get(ref)
                if node is not None and node.parent is None and node.process == lane.process:
                    node.lane = lane
        for flow in self.flows:
            flow.default = bool(flow.id) and flow.id in self._default_flows

        # a dataObject is only drawn on its own if no dataObjectReference stands in for it
        self.alias: dict[str, _Node] = {}
        for node in self.nodes:
            if node.kind == "dataObjectReference" and node.elem.get("dataObjectRef"):
                self.alias.setdefault(node.elem.get("dataObjectRef"), node)
        hidden = {id(self.by_id[key]) for key in self.alias if key in self.by_id and self.by_id[key].kind == "dataObject"}
        if hidden:
            self.nodes = [node for node in self.nodes if id(node) not in hidden]
            for node in self.nodes:
                node.children = [child for child in node.children if id(child) not in hidden]
            for key, node in self.alias.items():
                if key in self.by_id and id(self.by_id[key]) in hidden:
                    self.by_id[key] = node

    # -- parsing -------------------------------------------------------------------------------------------------------

    def _add_node(self, elem, kind, process, parent, lane) -> _Node:
        name = _squash(elem.get("name"))
        if kind == "textAnnotation":
            name = next((_squash("".join(child.itertext())) for child in elem if _local(child.tag) == "text"), "") or name
        node = _Node(f"n{len(self.nodes)}", elem.get("id", ""), kind, name, elem, process, parent, lane)
        self.nodes.append(node)
        if node.id:
            self.by_id.setdefault(node.id, node)
        if parent is not None:
            parent.children.append(node)
        if elem.get("default"):
            self._default_flows.add(elem.get("default"))
        for child in elem:
            tag = _local(child.tag)
            if tag == "dataInputAssociation":
                for ref in child:
                    if _local(ref.tag) == "sourceRef" and _squash(ref.text) and node.id:
                        self.data_links.append((_squash(ref.text), node.id))
            elif tag == "dataOutputAssociation":
                for ref in child:
                    if _local(ref.tag) == "targetRef" and _squash(ref.text) and node.id:
                        self.data_links.append((node.id, _squash(ref.text)))
        return node

    def _add_association(self, elem):
        source, target = elem.get("sourceRef", ""), elem.get("targetRef", "")
        if source and target:
            self.associations.append({"source": source, "target": target, "direction": elem.get("associationDirection", "None")})

    def _walk(self, elem, process: int, parent: Optional[_Node], lane: Optional[_Lane]):
        for child in elem:
            tag = _local(child.tag)
            if tag in NODE_KINDS:
                node = self._add_node(child, tag, process, parent, lane)
                if tag in SUBPROCESS_KINDS:
                    self._walk(child, process, node, None)
            elif tag == "sequenceFlow":
                source, target = child.get("sourceRef", ""), child.get("targetRef", "")
                if source and target:
                    condition = next(
                        (_clean_expression("".join(c.itertext())) for c in child if _local(c.tag) == "conditionExpression"), ""
                    )
                    self.flows.append(_Flow(child.get("id", ""), _squash(child.get("name")), source, target, condition))
            elif tag == "association":
                self._add_association(child)
            elif tag == "lane":
                new_lane = _Lane(f"l{len(self.lanes)}", child.get("id", ""), _squash(child.get("name")), process, lane)
                new_lane.refs = [_squash(ref.text) for ref in child if _local(ref.tag) == "flowNodeRef" and _squash(ref.text)]
                self.lanes.append(new_lane)
                self._walk(child, process, parent, new_lane)
            elif tag and tag not in OPAQUE_TAGS and not tag.endswith("EventDefinition"):
                self._walk(child, process, parent, lane)  # laneSet, childLaneSet and unknown wrappers

    # -- queries -------------------------------------------------------------------------------------------------------

    @property
    def has_flow_nodes(self) -> bool:
        return any(node.kind in FLOW_NODE_KINDS and node.process is not None for node in self.nodes)

    def is_expanded(self, node: _Node) -> bool:
        return node.kind in SUBPROCESS_KINDS and bool(node.children)

    def host_of(self, node: _Node) -> Optional[_Node]:
        if node.kind != "boundaryEvent":
            return None
        host = self.by_id.get(node.elem.get("attachedToRef", ""))
        return host if host is not None and host is not node and host.kind != "boundaryEvent" else None

    def event_definitions(self, node: _Node) -> list[tuple[str, str]]:
        """Returns [(definition kind, detail text)] of an event, e.g. [("timer", "PT24H")]."""
        result = []
        for child in node.elem:
            tag = _local(child.tag)
            if not tag.endswith("EventDefinition"):
                continue
            kind = tag[: -len("EventDefinition")].lower()
            detail = ""
            if kind == "timer":
                detail = next(
                    (_squash("".join(c.itertext())) for c in child if _local(c.tag) in {"timeDate", "timeDuration", "timeCycle"}), ""
                )
            elif kind == "conditional":
                detail = next((_clean_expression("".join(c.itertext())) for c in child if _local(c.tag) == "condition"), "")
            elif kind == "link":
                detail = _squash(child.get("name"))
            elif child.get(f"{kind}Ref"):
                detail = self.refs.get(child.get(f"{kind}Ref"), child.get(f"{kind}Ref"))
            result.append((kind, _shorten(detail, 40)))
        return result

    def is_non_interrupting(self, node: _Node) -> bool:
        if node.kind == "boundaryEvent":
            return node.elem.get("cancelActivity", "true").strip().lower() == "false"
        if node.kind == "startEvent":
            return node.elem.get("isInterrupting", "true").strip().lower() == "false"
        return False

    def activity_flags(self, node: _Node) -> list[str]:
        flags = []
        for child in node.elem:
            tag = _local(child.tag)
            if tag == "standardLoopCharacteristics":
                flags.append("loop")
            elif tag == "multiInstanceLoopCharacteristics":
                sequential = child.get("isSequential", "false").strip().lower() == "true"
                flags.append("multi-instance sequential" if sequential else "multi-instance parallel")
        if node.elem.get("isForCompensation", "false").strip().lower() == "true":
            flags.append("compensation")
        return flags

    def display_name(self, node: _Node) -> str:
        name = node.name
        if not name and node.kind == "dataObjectReference":
            target = self.by_id.get(node.elem.get("dataObjectRef", ""))
            name = target.name if target is not None and target is not node else ""
        if not name and node.kind == "dataStoreReference":
            name = self.refs.get(node.elem.get("dataStoreRef", ""), "")
        return _shorten(name or node.id, MAX_NAME_CHARS)

    def pools(self) -> tuple[dict, list]:
        """Returns ({process index: pool label}, [black-box participants]) describing the pools that are drawn."""
        process_index = {process["id"]: index for index, process in enumerate(self.processes) if process["id"]}
        drawn, black_boxes = {}, []
        for participant in self.participants:
            index = process_index.get(participant["process"])
            if index is not None and index not in drawn:
                drawn[index] = participant["name"] or self.processes[index]["name"] or participant["id"] or self.processes[index]["id"]
            else:
                black_boxes.append(participant)
        if self.participants or len(self.processes) > 1:
            for index, process in enumerate(self.processes):
                drawn.setdefault(index, process["name"] or process["id"] or f"Process {index + 1}")
        return drawn, black_boxes


# ----------------------------------------------------------------------------------------------------------------------
# DOT generation
# ----------------------------------------------------------------------------------------------------------------------


# Options of the graphviz tool with their defaults (every key can be overridden via tool_configs={"graphviz": {...}})
GRAPHVIZ_DEFAULTS = {
    # layout
    # "LR" / "TB": fixed flow direction. "auto" (= "auto-LR") / "auto-TB": start with LR / TB and switch to the other
    # direction if the diagram would otherwise have to be shrunk so much that the labels get hard to read.
    "direction": "auto",
    # "spline", "polyline" or "ortho". ortho: graphviz' orthogonal router, always with inline edge labels and with
    # event / gateway names as external labels (less reliable: they may overlap other elements).
    "splines": "spline",
    "edge_labels": "inline",  # "inline": label sits on the flow line, "side": graphviz places it next to the line
    "nodesep": 0.3,
    "ranksep": 0.32,
    "wrap": 18,  # characters per line in node labels
    "dpi": 144,
    # typography
    "font": "Liberation Sans",
    "fontsize": 10,
    "fontcolor": "#1f2933",  # text outside of tasks: event / gateway names, pool and lane titles, annotations
    "bgcolor": "#ffffff",
    "penwidth": 1.2,
    # tasks, call activities, collapsed sub-processes
    "task_style": "rounded,filled",  # combination of "rounded" and "filled"
    "task_fill": "#eaf2fb",
    "task_border": "#3b6ea5",
    "task_fontcolor": "#12263a",
    # events (the border colour is also used for the marker inside the circle)
    "start_fill": "#e6f4ea",
    "start_border": "#2e7d32",
    "end_fill": "#fdecea",
    "end_border": "#c62828",
    "event_fill": "#fff4e0",  # intermediate and boundary events
    "event_border": "#b45f06",
    # gateways
    "gateway_fill": "#fff7d6",
    "gateway_border": "#a16207",
    # flows
    "edge_color": "#4b5563",
    "edge_fontcolor": "#1f2933",
    # pools, lanes, expanded sub-processes
    "pool_fill": "#f8fafc",
    "lane_fill": "#eef2f6",
    "subprocess_fill": "#f6f9fd",
    "cluster_border": "#7b8794",
    # data objects / data stores
    "data_fill": "#f4f5f7",
    "data_border": "#5f6b7a",
    "data_fontcolor": "#1f2933",
}


class _Html(str):
    """Marks a string as graphviz html-like label."""


def _esc(text: str) -> str:
    # graphviz expands escapes such as \N even inside html-like labels, hence the backslash is written as entity
    return html.escape(text, quote=False).replace("\\", "&#92;")


def _attrs(**attrs) -> str:
    parts = []
    for key, value in attrs.items():
        if value is None:
            continue
        if isinstance(value, _Html):
            parts.append(f"{key}=<{value}>")
        else:
            escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
            parts.append(f'{key}="{escaped}"')
    return "[" + ", ".join(parts) + "]"


class _DotBuilder:
    def __init__(self, model: _BpmnModel, config: dict, direction: str, safe: bool = False, size: Optional[tuple] = None):
        self.model = model
        self.cfg = {key: config.get(key, default) for key, default in GRAPHVIZ_DEFAULTS.items()}
        self.direction = direction
        self.safe = safe
        self.size = size
        get = self.cfg.get
        self.fontsize = float(get("fontsize"))
        self.small = max(6.0, round(self.fontsize * 0.85, 1))
        self.wrap = int(get("wrap"))
        self.splines = str(get("splines")).lower()
        if self.splines not in {"spline", "polyline", "ortho", "curved", "line"} or (safe and self.splines == "ortho"):
            self.splines = "spline"
        # graphviz drops labels of orthogonal edges, labels sitting on the line work with every router
        self.inline_labels = str(get("edge_labels")).lower() != "side" or self.splines == "ortho"
        self.compound = self.splines != "ortho"
        self.pen = float(get("penwidth"))

        self.root = {"key": None, "items": [], "children": [], "ranks": []}
        self.clusters: dict = {}
        self.cluster_meta: dict = {}
        self.edges: list[str] = []
        self.placeholders: dict[str, str] = {}
        self.flow_anchor: dict[str, str] = {}
        self.extra = 0
        self.pool_labels, self.black_boxes = model.pools()
        self.black_box_uid: dict[str, str] = {}
        self._paths: dict[str, tuple] = {}

    # -- cluster bookkeeping -------------------------------------------------------------------------------------------

    def _cluster(self, path: tuple) -> dict:
        current = self.root
        for key in path:
            cluster = self.clusters.get(key)
            if cluster is None:
                cluster = {"key": key, "items": [], "children": [], "ranks": [], "members": []}
                self.clusters[key] = cluster
                current["children"].append(cluster)
            current = cluster
        return current

    def _lane_path(self, lane: _Lane) -> tuple:
        chain = []
        while lane is not None:
            chain.append(("lane", lane.uid))
            lane = lane.parent
        return tuple(reversed(chain))

    def _base_path(self, process: Optional[int]) -> tuple:
        return (("pool", process),) if process in self.pool_labels else ()

    def _path(self, node: _Node, _depth: int = 0) -> tuple:
        """Clusters (outermost first) that contain the node."""
        if node.uid in self._paths:
            return self._paths[node.uid]
        host = self.model.host_of(node)
        if host is not None and _depth < 50:
            path = self._path(host, _depth + 1)
        elif node.parent is not None and _depth < 50:
            path = self._path(node.parent, _depth + 1) + (("sub", node.parent.uid),)
        else:
            path = self._base_path(node.process) + (self._lane_path(node.lane) if node.lane is not None else ())
        self._paths[node.uid] = path
        return path

    def _members(self, cluster: dict) -> list[str]:
        result = list(cluster["members"])
        for child in cluster["children"]:
            result.extend(self._members(child))
        return result

    def _add_item(self, path: tuple, uid: str, attrs: str, member: bool = True):
        cluster = self._cluster(path)
        cluster["items"].append(f"{uid} {attrs};")
        if member and path:
            cluster["members"].append(uid)

    def _new_uid(self, prefix: str) -> str:
        self.extra += 1
        return f"{prefix}{self.extra}"

    # -- labels --------------------------------------------------------------------------------------------------------

    def _small(self, text: str, centered: bool = True) -> str:
        # the blanks in the regular font size keep graphviz from squeezing consecutive small lines together
        strut = f'<FONT POINT-SIZE="{self.fontsize:g}"> </FONT>'
        return f'{strut if centered else ""}<FONT POINT-SIZE="{self.small:g}">{_esc(text)}</FONT>{strut}'

    def _type_rows(self, text: str, width: int, centered: bool = True) -> list[str]:
        if not text:
            return []
        return [self._small(line, centered) for line in textwrap.wrap(f"«{text}»", width=width, break_on_hyphens=False)]

    def _caption_rows(self, type_line: str, name: str) -> list[str]:
        """Caption of an event or gateway (left aligned next to the shape for top-down layouts, centred below it otherwise)."""
        centered = self.direction != "TB" or self.splines == "ortho"
        return self._type_rows(type_line, self.wrap + 4, centered) + self._name_rows(name, self.wrap)

    def _name_rows(self, text: str, width: int) -> list[str]:
        return [_esc(line) for line in textwrap.wrap(text, width=width, break_on_hyphens=False)]

    def _outside_label(self, marker: str, marker_color: str, marker_size: float, rows: list[str], shape_pt: float) -> dict:
        """Label attributes for a fixed-size shape: marker inside the shape, caption next to it (below for LR, right for TB).

        The caption is mirrored invisibly on the opposite side because graphviz centres a label on its node. The orthogonal
        router would attach the edges to that enlarged box, so the caption becomes an external label there."""
        if self.splines == "ortho":
            label = _Html(f'<FONT POINT-SIZE="{marker_size:g}" COLOR="{marker_color}">{_esc(marker) or " "}</FONT>')
            return {"label": label, "xlabel": _Html("<BR/>".join(rows)) if rows else None}
        return {"label": self._caption_table(marker, marker_color, marker_size, rows, shape_pt)}

    def _caption_table(self, marker: str, marker_color: str, marker_size: float, rows: list[str], shape_pt: float) -> _Html:
        cell = f'<TD PORT="m" FIXEDSIZE="TRUE" WIDTH="{shape_pt:g}" HEIGHT="{shape_pt:g}">'
        cell += f'<FONT POINT-SIZE="{marker_size:g}" COLOR="{marker_color}">{_esc(marker) or " "}</FONT></TD>'
        table = '<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="0">'
        if not rows:
            return _Html(f"{table}<TR>{cell}</TR></TABLE>")
        if self.direction == "TB":
            caption = "".join(f'{row}<BR ALIGN="LEFT"/>' for row in rows)
            ghost = f'<FONT COLOR="transparent">{caption}</FONT>'
            side = '<TD CELLPADDING="4" ALIGN="LEFT" BALIGN="LEFT">'
            return _Html(f"{table}<TR>{side}{ghost}</TD>{cell}{side}{caption}</TD></TR></TABLE>")
        caption = "<BR/>".join(rows)
        ghost = f'<FONT COLOR="transparent">{caption}</FONT>'
        side = '<TD CELLPADDING="3">'
        return _Html(f"{table}<TR>{side}{ghost}</TD></TR><TR>{cell}</TR><TR>{side}{caption}</TD></TR></TABLE>")

    # -- nodes ---------------------------------------------------------------------------------------------------------

    def _activity_type(self, node: _Node) -> str:
        if node.kind in TASK_KINDS:
            parts = [TASK_KINDS[node.kind][0]]
        elif node.kind == "callActivity":
            called = _shorten(_squash(node.elem.get("calledElement")), 40)
            parts = [f"call activity: {called}" if called else "call activity"]
        else:
            triggered = node.elem.get("triggeredByEvent", "false").strip().lower() == "true"
            parts = ["event subprocess" if triggered and node.kind == "subProcess" else SUBPROCESS_KINDS[node.kind]]
        return ", ".join(part for part in parts + self.model.activity_flags(node) if part)

    def _task_style(self, extra: str = "") -> str:
        tokens = {token.strip().lower() for token in str(self.cfg["task_style"]).split(",")}
        style = [token for token in ("rounded", "filled") if token in tokens]
        if extra:
            style.append(extra)
        return ",".join(style) or "solid"

    def _emit_activity(self, node: _Node):
        cfg = self.cfg
        rows = self._type_rows(self._activity_type(node), self.wrap + 6) + self._name_rows(self.model.display_name(node), self.wrap)
        if node.kind in SUBPROCESS_KINDS:
            rows.append("⊞")  # collapsed sub-process marker
        triggered = node.elem.get("triggeredByEvent", "false").strip().lower() == "true"
        attrs = _attrs(
            shape="box",
            style=self._task_style("dashed" if triggered else ""),
            fillcolor=cfg["task_fill"],
            color=cfg["task_border"],
            fontcolor=cfg["task_fontcolor"],
            penwidth=f"{self.pen * (2 if node.kind in {'callActivity', 'transaction'} else 1):g}",
            margin="0.11,0.06",
            label=_Html("<BR/>".join(rows) or " "),
        )
        self._add_item(self._path(node), node.uid, attrs)

    def _emit_event(self, node: _Node):
        cfg = self.cfg
        definitions = self.model.event_definitions(node)
        non_interrupting = self.model.is_non_interrupting(node)
        words = []
        if non_interrupting:
            words.append("non-interrupting")
        if node.kind == "boundaryEvent":
            words.append("boundary")
        words.append(" + ".join(kind for kind, _ in definitions))
        if node.kind == "intermediateThrowEvent" and definitions:
            words.append("throw")
        type_line = " ".join(word for word in words if word)
        details = "; ".join(detail for _, detail in definitions if detail)
        if details:
            type_line = f"{type_line}: {details}" if type_line else details
        if len(definitions) > 1:
            marker = MULTIPLE_MARKER
        else:
            marker = EVENT_MARKERS.get(definitions[0][0], "") if definitions else ""

        if node.kind == "startEvent":
            fill, border, pen, peripheries = cfg["start_fill"], cfg["start_border"], self.pen, 1
        elif node.kind == "endEvent":
            fill, border, pen, peripheries = cfg["end_fill"], cfg["end_border"], self.pen * 2.6, 1
        else:
            fill, border, pen, peripheries = cfg["event_fill"], cfg["event_border"], self.pen, 2
        size = 0.42 * self.fontsize / 10
        rows = self._caption_rows(type_line, self.model.display_name(node))
        attrs = _attrs(
            shape="circle",
            fixedsize="shape",
            width=f"{size:.3f}",
            height=f"{size:.3f}",
            style="filled,dashed" if non_interrupting else "filled",
            fillcolor=fill,
            color=border,
            fontcolor=cfg["fontcolor"],
            penwidth=f"{pen:g}",
            peripheries=peripheries,
            **self._outside_label(marker, border, self.fontsize * 1.15, rows, size * 72 + pen + (8 if peripheries == 2 else 0)),
        )
        self._add_item(self._path(node), node.uid, attrs)

    def _emit_gateway(self, node: _Node):
        cfg = self.cfg
        marker, type_line, _ = GATEWAY_KINDS[node.kind]
        border = cfg["gateway_border"]
        size = 0.56 * self.fontsize / 10
        rows = self._caption_rows(type_line, self.model.display_name(node))
        attrs = _attrs(
            shape="diamond",
            fixedsize="shape",
            width=f"{size:.3f}",
            height=f"{size:.3f}",
            style="filled",
            fillcolor=cfg["gateway_fill"],
            color=border,
            fontcolor=cfg["fontcolor"],
            penwidth=f"{self.pen:g}",
            **self._outside_label(marker, border, self.fontsize * 1.5, rows, size * 72 + self.pen),
        )
        self._add_item(self._path(node), node.uid, attrs)

    def _emit_data(self, node: _Node):
        cfg = self.cfg
        if node.kind == "textAnnotation":
            text = '<BR ALIGN="LEFT"/>'.join(self._name_rows(self.model.display_name(node), self.wrap + 8)) + '<BR ALIGN="LEFT"/>'
            color = cfg["fontcolor"]
            label = f'<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="4" COLOR="{color}"><TR><TD SIDES="L" ALIGN="LEFT" '
            label += f'BALIGN="LEFT"><FONT POINT-SIZE="{self.small + 1:g}">{text}</FONT></TD></TR></TABLE>'
            attrs = _attrs(shape="plain", fontcolor=color, label=_Html(label))
        else:
            store = node.kind == "dataStoreReference"
            rows = self._type_rows("data store" if store else "data object", self.wrap + 4)
            rows += self._name_rows(self.model.display_name(node), self.wrap)
            attrs = _attrs(
                shape="cylinder" if store else "note",
                style="filled",
                fillcolor=cfg["data_fill"],
                color=cfg["data_border"],
                fontcolor=cfg["data_fontcolor"],
                penwidth=f"{self.pen:g}",
                margin="0.09,0.05",
                label=_Html("<BR/>".join(rows) or " "),
            )
        self._add_item(self._path(node), node.uid, attrs)

    def _cluster_label(self, type_line: str, name: str, bold: bool = False) -> _Html:
        text = _esc(_shorten(name, MAX_NAME_CHARS))
        if bold:
            text = f"<B>{text}</B>"
        if type_line:
            text = f"{self._small(chr(171) + type_line + chr(187))} {text}"
        return _Html(text or " ")

    def _register_clusters(self):
        cfg = self.cfg
        border = cfg["cluster_border"]
        fontcolor = cfg["fontcolor"]
        for index, label in self.pool_labels.items():
            self._cluster((("pool", index),))
            self.cluster_meta[("pool", index)] = _attrs(
                label=self._cluster_label("", label, bold=True),
                style="filled",
                fillcolor=cfg["pool_fill"],
                color=border,
                fontcolor=fontcolor,
                penwidth=f"{self.pen:g}",
            )
        for lane in self.model.lanes:
            self._cluster(self._base_path(lane.process) + self._lane_path(lane))
            self.cluster_meta[("lane", lane.uid)] = _attrs(
                label=self._cluster_label("", lane.name or lane.id, bold=True),
                style="filled",
                fillcolor=cfg["lane_fill"],
                color=border,
                fontcolor=fontcolor,
                penwidth=f"{self.pen * 0.8:g}",
            )
        for node in self.model.nodes:
            if not self.model.is_expanded(node):
                continue
            self._cluster(self._path(node) + (("sub", node.uid),))
            triggered = node.elem.get("triggeredByEvent", "false").strip().lower() == "true"
            self.cluster_meta[("sub", node.uid)] = _attrs(
                label=self._cluster_label(self._activity_type(node), self.model.display_name(node)),
                style="rounded,filled,dashed" if triggered else "rounded,filled",
                fillcolor=cfg["subprocess_fill"],
                color=cfg["task_border"],
                fontcolor=fontcolor,
                penwidth=f"{self.pen * (2 if node.kind == 'transaction' else 1):g}",
            )

    # -- edges ---------------------------------------------------------------------------------------------------------

    def _placeholder(self, ref: str) -> str:
        """Unknown reference: draw a dashed box carrying the id instead of failing."""
        if ref not in self.placeholders:
            uid = self._new_uid("u")
            self.placeholders[ref] = uid
            color = self.cfg["fontcolor"]
            self._add_item((), uid, _attrs(shape="box", style="dashed", color=color, fontcolor=color, label=_Html(_esc(_shorten(ref, 60)))))
        return self.placeholders[ref]

    def _anchor(self, node: _Node, role: str) -> Optional[str]:
        """A drawn node inside an expanded sub-process to which cluster edges are tied."""
        wanted = "startEvent" if role == "head" else "endEvent"
        children = node.children if role == "head" else list(reversed(node.children))
        preferred = [child for child in children if child.kind == wanted] + [child for child in children if child.kind in FLOW_NODE_KINDS]
        for child in preferred + children:
            if not self.model.is_expanded(child):
                return child.uid
        for child in children:
            anchor = self._anchor(child, role)
            if anchor:
                return anchor
        return None

    def _endpoint(self, ref: str, role: str) -> dict:
        """Resolves a BPMN id to {"uid": graphviz node, "cluster": cluster key or None, "path": containing clusters}."""
        node = self.model.by_id.get(ref)
        if node is not None:
            if self.model.is_expanded(node):
                anchor = self._anchor(node, role)
                if anchor:
                    return {"uid": anchor, "cluster": ("sub", node.uid), "path": self._path(node)}
            return {"uid": node.uid, "cluster": None, "path": self._path(node)}
        if ref in self.black_box_uid:
            return {"uid": self.black_box_uid[ref], "cluster": None, "path": ()}
        for participant in self.model.participants:
            if participant["id"] == ref:
                for index, process in enumerate(self.model.processes):
                    if process["id"] == participant["process"] and ("pool", index) in self.clusters:
                        members = self._members(self.clusters[("pool", index)])
                        if members:
                            return {"uid": members[0 if role == "head" else -1], "cluster": ("pool", index), "path": ()}
        if ref in self.flow_anchor:
            return {"uid": self.flow_anchor[ref], "cluster": None, "path": ()}
        return {"uid": self._placeholder(ref), "cluster": None, "path": ()}

    def _cluster_attrs(self, source: dict, target: dict) -> dict:
        """ltail/lhead for edges that start or end at a cluster border."""
        attrs = {}
        if not self.compound or self.safe:
            return attrs
        if source["cluster"] and source["cluster"] not in target["path"] and source["cluster"] != target["cluster"]:
            attrs["ltail"] = self._cluster_name(source["cluster"])
        if target["cluster"] and target["cluster"] not in source["path"] and source["cluster"] != target["cluster"]:
            attrs["lhead"] = self._cluster_name(target["cluster"])
        return attrs

    @staticmethod
    def _cluster_name(key: tuple) -> str:
        return f"cluster_{key[0]}_{key[1]}"

    @staticmethod
    def _common_path(first: tuple, second: tuple) -> tuple:
        common = []
        for left, right in zip(first, second):
            if left != right:
                break
            common.append(left)
        return tuple(common)

    def _flow_label_rows(self, flow: _Flow) -> list[str]:
        rows = []
        name = _shorten(flow.name, MAX_CONDITION_CHARS)
        condition = _shorten(flow.condition, MAX_CONDITION_CHARS)
        if name and name.lower() != condition.lower():
            rows += [_esc(line) for line in textwrap.wrap(name, width=26, break_on_hyphens=False)]
        if condition:
            rows += [_esc(line) for line in textwrap.wrap(f"[{condition}]", width=28, break_on_hyphens=False)]
        if flow.default:
            rows.append("<I>(default)</I>")
        return rows

    def _edge_label_node(self, rows: list[str]) -> str:
        """Attributes of a text node that sits on a flow line and carries its label."""
        table = '<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="2"><TR><TD>'
        label = _Html(f"{table}{'<BR/>'.join(rows)}</TD></TR></TABLE>")
        return _attrs(shape="plain", fontsize=f"{self.fontsize - 1:g}", fontcolor=self.cfg["edge_fontcolor"], label=label)

    def _emit_sequence_flow(self, flow: _Flow, force_anchor: bool):
        cfg = self.cfg
        source, target = self._endpoint(flow.source, "tail"), self._endpoint(flow.target, "head")
        cluster_attrs = self._cluster_attrs(source, target)
        tail_marker = None
        source_node = self.model.by_id.get(flow.source)
        if flow.default:
            tail_marker = "nonetee"  # stand-in for the BPMN slash marker
        elif flow.condition and source_node is not None and source_node.kind in ACTIVITY_KINDS:
            tail_marker = "odiamond"  # BPMN conditional flow leaving an activity
        tail_attrs = {"dir": "both", "arrowtail": tail_marker} if tail_marker else {}
        tail = source["uid"]
        if self.direction == "LR" and self.splines != "ortho" and source["cluster"] is None and source_node is not None:
            if source_node.kind in EVENT_KINDS or source_node.kind in GATEWAY_KINDS:
                tail += ":m:e"  # leave towards the next rank instead of running through the caption below the shape
        rows = self._flow_label_rows(flow)
        if not rows and not force_anchor:
            self.edges.append(f"{tail} -> {target['uid']} {_attrs(**cluster_attrs, **tail_attrs)};")
            return
        if self.inline_labels or not rows:
            uid = self._new_uid("e")
            if rows:
                attrs = self._edge_label_node(rows)
            else:
                attrs = _attrs(shape="point", width="0.04", height="0.04", color=cfg["edge_color"], label="")
            self._add_item(self._common_path(source["path"], target["path"]), uid, attrs, member=False)
            if flow.id:
                self.flow_anchor.setdefault(flow.id, uid)
            first = {"arrowhead": "none", **tail_attrs}
            if "ltail" in cluster_attrs:
                first["ltail"] = cluster_attrs["ltail"]
            second = {"lhead": cluster_attrs["lhead"]} if "lhead" in cluster_attrs else {}
            self.edges.append(f"{tail} -> {uid} {_attrs(**first)};")
            self.edges.append(f"{uid} -> {target['uid']} {_attrs(**second)};")
        else:
            label = _Html("<BR/>".join(rows))
            self.edges.append(f"{tail} -> {target['uid']} {_attrs(label=label, **cluster_attrs, **tail_attrs)};")

    def _emit_edges(self):
        cfg = self.cfg
        model = self.model
        annotated = {ref for association in model.associations for ref in (association["source"], association["target"])}
        for flow in model.flows:
            needs_anchor = bool(flow.id) and flow.id in annotated and flow.id not in model.by_id
            self._emit_sequence_flow(flow, needs_anchor)

        # boundary events are tied to their activity by a short dotted line
        hosted: dict[str, list[str]] = {}
        hosted_path: dict[str, tuple] = {}
        for node in model.nodes:
            host = model.host_of(node)
            if host is None:
                continue
            source = self._endpoint(host.id, "tail")
            target = {"uid": node.uid, "cluster": None, "path": self._path(node)}
            attrs = {"style": "dotted", "arrowhead": "none", "color": cfg["event_border"], "penwidth": f"{self.pen * 1.3:g}"}
            attrs.update(self._cluster_attrs(source, target))
            self.edges.append(f"{source['uid']} -> {node.uid} {_attrs(**attrs)};")
            if not model.is_expanded(host) and not self.safe:
                hosted.setdefault(host.uid, []).append(node.uid)
                hosted_path[host.uid] = self._path(host)
        for host_uid, uids in hosted.items():
            self._cluster(hosted_path[host_uid])["ranks"].append("{rank=same; " + "; ".join([host_uid] + uids) + ";}")

        for flow in model.message_flows:
            source, target = self._endpoint(flow.source, "tail"), self._endpoint(flow.target, "head")
            attrs = {"style": "dashed", "dir": "both", "arrowtail": "odot", "arrowhead": "empty"}
            attrs.update(self._cluster_attrs(source, target))
            if flow.name:  # always next to the line: label nodes on message flows would tie the pools together
                rows = [_esc(line) for line in textwrap.wrap(_shorten(flow.name, MAX_CONDITION_CHARS), width=26, break_on_hyphens=False)]
                attrs["xlabel" if self.splines == "ortho" else "label"] = _Html("<BR/>".join(rows))
            self.edges.append(f"{source['uid']} -> {target['uid']} {_attrs(**attrs)};")

        for source_ref, target_ref in model.data_links:
            source, target = self._endpoint(source_ref, "tail"), self._endpoint(target_ref, "head")
            attrs = {"style": "dotted", "arrowhead": "vee", "color": cfg["data_border"], "penwidth": f"{self.pen * 1.2:g}"}
            self.edges.append(f"{source['uid']} -> {target['uid']} {_attrs(**attrs, **self._cluster_attrs(source, target))};")

        for association in model.associations:
            source, target = self._endpoint(association["source"], "tail"), self._endpoint(association["target"], "head")
            direction = association["direction"].strip().lower()
            attrs = {"style": "dotted", "arrowhead": "vee" if direction in {"one", "both"} else "none", "penwidth": f"{self.pen * 1.2:g}"}
            if direction == "both":
                attrs.update({"dir": "both", "arrowtail": "vee"})
            self.edges.append(f"{source['uid']} -> {target['uid']} {_attrs(**attrs, **self._cluster_attrs(source, target))};")

    # -- output --------------------------------------------------------------------------------------------------------

    def _write_cluster(self, cluster: dict, lines: list[str], indent: str):
        for item in cluster["items"]:
            lines.append(indent + item)
        for child in cluster["children"]:
            lines.append(f"{indent}subgraph {self._cluster_name(child['key'])} {{")
            lines.append(f"{indent}  graph {self.cluster_meta[child['key']]};")
            lines.append(f'{indent}  labeljust="l"; margin="10";')
            self._write_cluster(child, lines, indent + "  ")
            lines.append(indent + "}")
        for rank in cluster["ranks"]:
            lines.append(indent + rank)

    def source(self) -> str:
        cfg = self.cfg
        model = self.model
        font = cfg["font"]
        fontcolor = cfg["fontcolor"]
        self._register_clusters()

        for participant in self.black_boxes:  # pools without a process of their own
            uid = self._new_uid("p")
            if participant["id"]:
                self.black_box_uid.setdefault(participant["id"], uid)
            attrs = _attrs(
                shape="box",
                style="filled",
                fillcolor=cfg["pool_fill"],
                color=cfg["cluster_border"],
                fontcolor=fontcolor,
                penwidth=f"{self.pen:g}",
                margin="0.5,0.12",
                label=self._cluster_label("", participant["name"] or participant["id"] or "Pool", bold=True),
            )
            self._add_item((), uid, attrs)

        for node in model.nodes:
            if model.is_expanded(node):
                continue
            if node.kind in EVENT_KINDS:
                self._emit_event(node)
            elif node.kind in GATEWAY_KINDS:
                self._emit_gateway(node)
            elif node.kind in ACTIVITY_KINDS:
                self._emit_activity(node)
            else:
                self._emit_data(node)
        # empty lanes / pools need a member before edges can be tied to them
        for cluster in self.clusters.values():
            if not cluster["items"] and not cluster["children"]:
                uid = self._new_uid("x")
                cluster["items"].append(f'{uid} [shape="point", style="invis", width="0.3", height="0.3", label=""];')
                cluster["members"].append(uid)
        self._emit_edges()

        graph = {
            "rankdir": self.direction,
            "splines": self.splines,
            "bgcolor": cfg["bgcolor"],
            "fontname": font,
            "fontsize": f"{self.fontsize:g}",
            "fontcolor": fontcolor,
            "nodesep": f"{float(cfg['nodesep']):g}",
            "ranksep": f"{float(cfg['ranksep']):g}",
            "pad": "0.12",
            "dpi": f"{float(cfg['dpi']):g}",
            "compound": "true" if self.compound else None,
            "forcelabels": "true",
        }
        if self.size:
            graph["size"] = f"{self.size[0]:.3f},{self.size[1]:.3f}"
        if len(model.processes) == 1 and not self.pool_labels and model.processes[0]["name"]:
            graph.update({"label": _Html(f"<B>{_esc(_shorten(model.processes[0]['name'], MAX_NAME_CHARS))}</B>"), "labelloc": "t"})
        lines = ["digraph bpmn {", f"  graph {_attrs(**graph)};"]
        lines.append(f"  node {_attrs(fontname=font, fontsize=f'{self.fontsize:g}', fontcolor=fontcolor)};")
        edge_color = cfg["edge_color"]
        edge_defaults = _attrs(
            fontname=font,
            fontsize=f"{self.fontsize - 1:g}",
            color=edge_color,
            fontcolor=cfg["edge_fontcolor"],
            penwidth=f"{self.pen:g}",
            arrowsize="0.75",
        )
        lines.append(f"  edge {edge_defaults};")
        self._write_cluster(self.root, lines, "  ")
        lines.extend("  " + edge for edge in self.edges)
        lines.append("}")
        return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------------------------------------------------
# Renderer
# ----------------------------------------------------------------------------------------------------------------------


@Renderer.register("biz_bpmn")
class RendererBizBpmn(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "graphviz": dict(GRAPHVIZ_DEFAULTS),
        "pm4py": {},
    }
    FILE_EXT = "xml"

    def preprocess_code(self):
        self._clean_code_lines("<")
        self._code = self._code.strip()
        if ">" in self._code:  # drop trailing non-XML text such as a closing code fence
            self._code = self._code[: self._code.rfind(">") + 1]
        if not self._code.startswith("<?xml"):
            self._code = f'<?xml version="1.0" encoding="UTF-8"?>\n{self._code}'

    def _bpmn_model(self) -> _BpmnModel:
        if not hasattr(self, "_model_cache"):
            try:
                self._model_cache = _BpmnModel(self._code)
            except Exception as error:
                self._model_cache = error
        if isinstance(self._model_cache, Exception):
            raise self._model_cache
        return self._model_cache

    def verify_code(self):
        """Valid only if the code is well-formed XML with a BPMN definitions root and a process holding at least one flow node."""
        try:
            return self._bpmn_model().has_flow_nodes
        except Exception:
            return False

    # -- graphviz ------------------------------------------------------------------------------------------------------

    def _run_dot(self, model: _BpmnModel, direction: str, safe: bool, tag: str) -> tuple[Optional[str], float]:
        """Renders one layout. Returns (png path or None, scale factor graphviz applied to fit the image size)."""
        config = self.tool_config
        dpi = float(config.get("dpi", GRAPHVIZ_DEFAULTS["dpi"]))
        size = (max(self._max_width - 6, 64) / dpi, max(self._max_height - 6, 64) / dpi)
        base = f"{self.filepath_image}.{tag}"
        with open(f"{base}.gv", "w", encoding="utf-8") as file:
            file.write(_DotBuilder(model, config, direction, safe=safe, size=size).source())
        try:
            status, _, _ = self._execute_process(["dot", "-Tplain", "-o", f"{base}.plain", "-Tpng", "-o", f"{base}.png", f"{base}.gv"])
            if status != 0 or not os.path.isfile(f"{base}.png") or os.path.getsize(f"{base}.png") == 0:
                if os.path.isfile(f"{base}.png"):
                    os.remove(f"{base}.png")
                return None, 0.0
            scale = 1.0
            try:
                with open(f"{base}.plain", encoding="utf-8") as file:
                    scale = float(file.readline().split()[1])
            except (OSError, IndexError, ValueError):
                pass
            return f"{base}.png", scale
        finally:
            for ext in ("gv", "plain"):
                if os.path.isfile(f"{base}.{ext}"):
                    os.remove(f"{base}.{ext}")

    def _render_graphviz(self):
        model = self._bpmn_model()
        final = f"{self.filepath_image}.png"
        if os.path.isfile(final):
            os.remove(final)
        direction = str(self.tool_config.get("direction", GRAPHVIZ_DEFAULTS["direction"])).upper().replace("_", "-")
        first = "TB" if direction in {"TB", "AUTO-TB"} else "LR"
        second = "LR" if first == "TB" else "TB"
        candidates: dict[str, tuple[str, float]] = {}
        try:
            for safe in (False, True):  # second pass without the layout features graphviz occasionally chokes on
                path, scale = self._run_dot(model, first, safe, first)
                if path is None:
                    continue
                candidates[first] = (path, scale)
                # graphviz had to shrink the drawing a lot to fit the image: see whether the other direction keeps the text larger
                if direction.startswith("AUTO") and scale < AUTO_DIRECTION_MIN_SCALE:
                    path, scale = self._run_dot(model, second, safe, second)
                    if path is not None:
                        candidates[second] = (path, scale)
                break
            if not candidates:
                raise RuntimeError("graphviz could not lay out the BPMN diagram (see log).")
            chosen = max(candidates, key=lambda key: candidates[key][1] * (1.1 if key == first else 1.0))
            os.replace(candidates[chosen][0], final)
        finally:
            for path, _ in candidates.values():
                if os.path.isfile(path):
                    os.remove(path)
        self._png_save(self.filepath_image)

    def _render_pm4py(self):
        bpmn = pm4py.read_bpmn(self._filepath_code)
        pm4py.save_vis_bpmn(bpmn_graph=bpmn, file_path=f"{self.filepath_image}.pdf", rankdir="TB")
        self._pdf_save(self.filepath_image)

    # -- statistics ----------------------------------------------------------------------------------------------------

    def statistics(self) -> StatisticResponse:
        model = self._bpmn_model()
        always = ["start events", "end events", "tasks", "exclusive gateways", "parallel gateways", "flow lines", "conditional flow lines"]
        stats = Counter()
        for node in model.nodes:
            kind = node.kind
            if kind == "startEvent":
                stats["start events"] += 1
            elif kind == "endEvent":
                stats["end events"] += 1
            elif kind in INTERMEDIATE_KINDS:
                stats["intermediate events"] += 1
                if kind == "boundaryEvent":
                    stats["boundary events"] += 1
            elif kind in TASK_KINDS:
                stats["tasks"] += 1
                if TASK_KINDS[kind][1]:
                    stats[TASK_KINDS[kind][1]] += 1
            elif kind == "callActivity":
                stats["call activities"] += 1
            elif kind in SUBPROCESS_KINDS:
                stats["subprocesses"] += 1
            elif kind in GATEWAY_KINDS:
                stats[GATEWAY_KINDS[kind][2]] += 1
            elif kind == "dataStoreReference":
                stats["data stores"] += 1
            elif kind in DATA_KINDS:
                stats["data objects"] += 1
            elif kind == "textAnnotation":
                stats["text annotations"] += 1
        stats["flow lines"] = len(model.flows)
        stats["conditional flow lines"] = sum(1 for flow in model.flows if flow.condition)
        stats["default flow lines"] = sum(1 for flow in model.flows if flow.default)
        stats["message flows"] = len(model.message_flows)
        pools, black_boxes = model.pools()
        stats["pools"] = len(pools) + len(black_boxes)
        stats["lanes"] = len(model.lanes)
        order = [
            "start events",
            "end events",
            "intermediate events",
            "boundary events",
            "tasks",
            *[key for _, key in TASK_KINDS.values() if key],
            "call activities",
            "subprocesses",
            "exclusive gateways",
            "parallel gateways",
            "inclusive gateways",
            "event-based gateways",
            "complex gateways",
            "flow lines",
            "conditional flow lines",
            "default flow lines",
            "message flows",
            "pools",
            "lanes",
            "data objects",
            "data stores",
            "text annotations",
        ]
        return StatisticResponse(node_types=[NodeType(type=key, count=stats[key]) for key in order if stats[key] > 0 or key in always])
