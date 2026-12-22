import hashlib
import re
import textwrap
import xml.etree.ElementTree as ET
from collections import Counter

import graphviz
import matplotlib.pyplot as plt
import networkx as nx
import rdflib
from graphviz import Digraph
from rdflib.namespace import OWL, RDF, RDFS

from ...image_utils import get_png_size
from ...renderer import NodeType, Renderer, StatisticResponse

RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"

# rdf:type statements pointing to these meta classes only declare what kind of node the subject is;
# they are expressed through the node style instead of an edge.
SUPPRESS_TYPE_TARGETS = {
    OWL.Class,
    OWL.ObjectProperty,
    OWL.DatatypeProperty,
    OWL.AnnotationProperty,
    OWL.NamedIndividual,
    OWL.Ontology,
    RDFS.Class,
    RDF.Property,
    RDFS.Resource,
    RDFS.Literal,
}

KG_GRAPHVIZ_DEFAULTS = {
    "bgcolor": "#FFFFFF",
    "direction": "TB",
    "shape_class": "box",
    "style_class": "rounded,filled",
    "color_class": "#F37021",
    "color_class_fill": "#FFF0E0",
    "color_class_font": "#B34000",
    "shape_prop": "hexagon",
    "style_prop": "",
    "color_prop": "#005A9C",
    "color_prop_fill": "#FFFFFF",
    "color_prop_font": "#005A9C",
    "shape_ind": "ellipse",
    "style_ind": "filled",
    "color_ind": "#005A9C",
    "color_ind_fill": "#E6F2FF",
    "color_ind_font": "#003366",
    "shape_default": "ellipse",
    "style_default": "",
    "color_default": "#808080",
    "color_default_fill": "#FFFFFF",
    "color_default_font": "#333333",
    # literal values (datatype property values, labels, comments) are drawn as their own nodes
    "shape_lit": "box",
    "style_lit": "filled",
    "color_lit": "#9E9E9E",
    "color_lit_fill": "#F7F7F7",
    "color_lit_font": "#222222",
    "show_datatype": False,
    "engine": "auto",
    "fallback_engine": "neato",
    "max_aspect_ratio": 2.2,
    "stagger": 3,
    "stagger_min_nodes": 10,
    "line_type": "solid",
    "color_pred_type": "#F37021",
    "line_sub": "dashed",
    "color_pred_sub": "#005A9C",
    "line_eq": "dotted",
    "color_pred_eq": "#333333",
    "line_default": "solid",
    "color_pred_default": "#666666",
    "color_edge_font": "#000000",
}


class RendererKg(Renderer):
    RDF_FORMAT = "xml"
    LITERAL_WRAP = 28
    LITERAL_MAX_CHARS = 120

    def preprocess_code(self):
        self._clean_code_lines("<")
        self._code = self._code.strip()
        if not self._code.startswith("<?xml") and not self._code.startswith("@"):
            self._code = f'<?xml version="1.0" encoding="UTF-8"?>\n{self._code}'

    def _parse_kg(self, format=None) -> rdflib.Graph:
        if getattr(self, "_graph", None) is None:
            g = rdflib.Graph()
            g.parse(data=self._code, format=format or self.RDF_FORMAT)
            self._graph = g
        return self._graph

    def verify_code(self):
        # must be a real RDF document with at least one statement (arbitrary XML or prose must not render)
        try:
            if self.RDF_FORMAT == "xml":
                root = ET.fromstring(self._code.encode("utf-8"))
                if root.tag != f"{{{RDF_NS}}}RDF":
                    return False
            return len(self._parse_kg()) > 0
        except Exception:
            return False

    # ---------- labels ----------

    def _get_label(self, label) -> str:
        text = str(label).rstrip("/#")
        local = text.split("#")[-1] if "#" in text else text.split("/")[-1]
        return local or str(label)

    def _is_literal(self, node) -> bool:
        return isinstance(node, rdflib.term.Literal)

    def _literal_label(self, lit) -> str:
        text = " ".join(str(lit).split())
        if len(text) > self.LITERAL_MAX_CHARS:
            text = text[: self.LITERAL_MAX_CHARS - 1].rstrip() + "…"
        if lit.language:
            text = f'"{text}"@{lit.language}'
        elif self.tool_config.get("show_datatype", False) and lit.datatype is not None:
            text = f"{text} ({self._get_label(lit.datatype)})"
        return text if text != "" else '""'

    def _wrap(self, text: str) -> str:
        lines = textwrap.wrap(text, width=self.LITERAL_WRAP, break_long_words=True, break_on_hyphens=False) or [text]
        # backslashes must not be interpreted as graphviz escapes; lines are joined with graphviz line breaks
        return graphviz.nohtml("\\n".join(line.replace("\\", "\\\\") for line in lines))

    def _resource_labels(self, g: rdflib.Graph, terms, prefer_qname: bool = False) -> dict:
        """Local names; resources sharing a local name are disambiguated with their parent path segment
        (e.g. `patient/001` vs. `physician/001`), then with the prefixed name, then with the full IRI."""
        labels = {}
        for term in terms:
            labels[term] = "" if isinstance(term, rdflib.term.BNode) else self._get_label(term)

        def colliding():
            counts = Counter(label for label in labels.values() if label != "")
            return [term for term, label in labels.items() if label != "" and counts[label] > 1]

        for term in colliding():
            parts = [part for part in re.split(r"[/#]", str(term).rstrip("/#")) if part]
            if prefer_qname:  # relations: the prefixed name of the code (e.g. foaf:name) is the natural label
                try:
                    labels[term] = g.namespace_manager.qname(term)
                except Exception:
                    pass
            elif len(parts) >= 3:  # scheme, host, ..., parent, local
                labels[term] = "/".join(parts[-2:])
        for term in colliding():
            try:
                labels[term] = g.namespace_manager.qname(term)
            except Exception:
                labels[term] = str(term)
        for term in colliding():
            labels[term] = str(term)
        return labels

    # ---------- graph model shared by rendering and statistics ----------

    def _build_type_sets(self, g: rdflib.Graph):
        classes = set(g.subjects(RDF.type, OWL.Class)) | set(g.subjects(RDF.type, RDFS.Class))
        classes |= set(g.subjects(RDFS.subClassOf, None))
        classes |= set(o for o in g.objects(None, RDFS.subClassOf) if not self._is_literal(o))
        classes |= set(o for _, _, o in g.triples((None, RDF.type, None)) if isinstance(o, rdflib.term.URIRef))
        classes -= SUPPRESS_TYPE_TARGETS

        properties = (
            set(g.subjects(RDF.type, RDF.Property))
            | set(g.subjects(RDF.type, OWL.ObjectProperty))
            | set(g.subjects(RDF.type, OWL.DatatypeProperty))
            | set(g.subjects(RDF.type, OWL.AnnotationProperty))
        )
        properties |= set(g.subjects(RDFS.subPropertyOf, None))
        properties |= set(o for o in g.objects(None, RDFS.subPropertyOf) if not self._is_literal(o))
        properties |= set(p for _, p, _ in g)

        individuals = set(g.subjects(RDF.type, OWL.NamedIndividual))
        for s, _, o in g.triples((None, RDF.type, None)):
            if o in classes:
                individuals.add(s)
        for s, _, _ in g:
            if s not in classes and s not in properties:
                individuals.add(s)
        return classes, properties, individuals

    def _build_model(self, g: rdflib.Graph) -> dict:
        """Everything that is drawn: resource nodes, literal nodes and one edge per (non-declaration) triple."""
        triples = sorted(g, key=lambda t: (str(t[0]), str(t[1]), str(t[2]), "" if not self._is_literal(t[2]) else str(t[2].language or "")))
        resources = []
        seen = set()

        def add_resource(term):
            if term not in seen:
                seen.add(term)
                resources.append(term)

        edges = []  # (subject, predicate, object resource)
        literals = []  # (subject, predicate, literal)
        for s, p, o in triples:
            add_resource(s)
            if p == RDF.type and o in SUPPRESS_TYPE_TARGETS:
                continue
            if self._is_literal(o):
                literals.append((s, p, o))
            else:
                add_resource(o)
                edges.append((s, p, o))
        predicates = {p for _, p, _ in edges} | {p for _, p, _ in literals}
        return {
            "resources": resources,
            "edges": edges,
            "literals": literals,
            "resource_labels": self._resource_labels(g, resources),
            "predicate_labels": self._resource_labels(g, sorted(predicates, key=str), prefer_qname=True),
        }

    def _node_style(self, node, classes, properties, individuals):
        if node in classes:
            key = "class"
        elif node in properties:
            key = "prop"
        elif node in individuals:
            key = "ind"
        else:
            key = "default"
        return {
            "shape": self.tool_config[f"shape_{key}"],
            "style": self.tool_config[f"style_{key}"],
            "color": self.tool_config[f"color_{key}"],
            "fillcolor": self.tool_config[f"color_{key}_fill"],
            "fontcolor": self.tool_config[f"color_{key}_font"],
        }

    def _literal_style(self):
        return {
            "shape": self.tool_config.get("shape_lit", "box"),
            "style": self.tool_config.get("style_lit", "filled"),
            "color": self.tool_config.get("color_lit", "#9E9E9E"),
            "fillcolor": self.tool_config.get("color_lit_fill", "#F7F7F7"),
            "fontcolor": self.tool_config.get("color_lit_font", "#222222"),
        }

    def _edge_style(self, predicate):
        fontcolor = self.tool_config.get("color_edge_font", "#000000")
        if predicate in {RDF.type}:
            return {"style": self.tool_config["line_type"], "color": self.tool_config["color_pred_type"], "fontcolor": fontcolor}
        if predicate in {RDFS.subClassOf, RDFS.subPropertyOf}:
            return {"style": self.tool_config["line_sub"], "color": self.tool_config["color_pred_sub"], "fontcolor": fontcolor}
        if predicate in {OWL.equivalentClass, OWL.sameAs}:
            return {"style": self.tool_config["line_eq"], "color": self.tool_config["color_pred_eq"], "fontcolor": fontcolor}
        return {"style": self.tool_config["line_default"], "color": self.tool_config["color_pred_default"], "fontcolor": fontcolor}

    def _build_dot(self, g, model, engine: str) -> Digraph:
        classes, properties, individuals = self._build_type_sets(g)
        dot = Digraph(engine=engine)
        dot.attr("graph", bgcolor=self.tool_config.get("bgcolor", "#FFFFFF"))
        # 144 dpi: small graphs come out sharp, large ones are scaled down to the maximum image size anyway
        dot.attr("graph", rankdir=self.tool_config["direction"], fontsize="10", dpi=str(self.tool_config.get("dpi", 144)))
        if engine != "dot":  # force-directed layouts: keep nodes apart and route edges around them
            # vpsc: supported by every graphviz build (prism is not) and keeps the layout compact
            dot.attr("graph", overlap="vpsc", splines="true", sep="+26")
        dot.attr("node", fontsize="10")
        dot.attr("edge", fontsize="9")

        node_ids = {}
        for n in model["resources"]:
            nid = f"n_{hashlib.md5(str(n).encode('utf-8')).hexdigest()}"
            node_ids[n] = nid
            style = self._node_style(n, classes, properties, individuals)
            label = model["resource_labels"][n]
            if label == "":  # blank node
                dot.node(nid, label=" ", **{**style, "shape": "circle", "width": "0.25", "height": "0.25", "fixedsize": "true"})
            else:
                dot.node(nid, label=self._wrap(label), **style)

        for s, p, o in model["edges"]:
            dot.edge(node_ids[s], node_ids[o], label=self._wrap(model["predicate_labels"][p]), **self._edge_style(p))

        literal_style = self._literal_style()
        for idx, (s, p, lit) in enumerate(model["literals"]):
            lid = f"lit_{idx}"
            dot.node(lid, label=self._wrap(self._literal_label(lit)), **literal_style)
            dot.edge(node_ids[s], lid, label=self._wrap(model["predicate_labels"][p]), **self._edge_style(p))

        # wide, shallow hierarchical layouts (many leaf nodes on one rank): stagger the leaves
        n_nodes = len(model["resources"]) + len(model["literals"])
        stagger = self.tool_config.get("stagger", 3)
        if engine == "dot" and stagger and n_nodes > self.tool_config.get("stagger_min_nodes", 10):
            dot = dot.unflatten(stagger=int(stagger), fanout=True)
        return dot

    def _create_graph_graphviz(self, g):
        """engine: dot | neato | fdp | auto. `auto` draws the hierarchical layout and falls back to a force-directed
        one when the result is so elongated that labels become unreadable after scaling to the maximum image size."""
        model = self._build_model(g)
        engine = self.tool_config.get("engine", "auto")
        dot = self._build_dot(g, model, "dot" if engine == "auto" else engine)
        dot.render(self.filepath_image, format="png", cleanup=True)
        if engine == "auto":
            width, height = get_png_size(f"{self.filepath_image}.png")
            if max(width, height) > self.tool_config.get("max_aspect_ratio", 2.2) * min(width, height):
                dot = self._build_dot(g, model, self.tool_config.get("fallback_engine", "neato"))
                dot.render(self.filepath_image, format="png", cleanup=True)
        self._png_save(self.filepath_image)

    def _create_graph_networkx(self, graph):
        # Create a NetworkX graph
        G = nx.DiGraph()
        # Add triples
        for subj, pred, obj in graph:
            subj_ = self._get_label(subj)
            obj_ = self._get_label(obj)
            pred_ = self._get_label(pred)
            G.add_edge(subj_, obj_, label=pred_)

        # Draw the graph
        plt.figure(figsize=(10, 6))
        pos = nx.spring_layout(G, k=5, iterations=300, scale=2.0)  # Layout algorithm
        nx.draw(G, pos, with_labels=True, node_size=2000, node_color="lightblue", edge_color="gray", font_size=8)

        # Draw edge labels
        edge_labels = {(u, v): d["label"] for u, v, d in G.edges(data=True)}
        nx.draw_networkx_edge_labels(G, pos, edge_labels=edge_labels, font_size=6)

        plt.savefig(f"{self.filepath_image}.png", dpi=300, bbox_inches="tight")
        plt.close()
        self._png_save(self.filepath_image)

    def _render_graphviz(self):
        self._create_graph_graphviz(self._parse_kg())

    def _render_networkx(self):
        self._create_graph_networkx(self._parse_kg())

    def statistics(self) -> StatisticResponse:
        """Counts of what the graphviz image shows.

        nodes = resource nodes + literal values; edges = one per drawn statement. `details` holds the
        per-class and per-relation counts (instances of a class, relations of a type).
        """
        g = self._parse_kg()
        model = self._build_model(g)
        rlabel, plabel = model["resource_labels"], model["predicate_labels"]
        type_edges = [(s, o) for s, p, o in model["edges"] if p == RDF.type]
        sub_edges = [(s, o) for s, p, o in model["edges"] if p == RDFS.subClassOf]
        classes = {o for _, o in type_edges} | {s for s, _ in sub_edges} | {o for _, o in sub_edges}
        instances = {s for s, _ in type_edges}
        relation_counts = Counter(plabel[p] for _, p, _ in model["edges"]) + Counter(plabel[p] for _, p, _ in model["literals"])
        counts = {
            "nodes": len(model["resources"]) + len(model["literals"]),
            "resource nodes": len(model["resources"]),
            "literal values": len(model["literals"]),
            "edges": len(model["edges"]) + len(model["literals"]),
            "relation types": len(relation_counts),
            "classes": len(classes),
            "instances": len(instances),
        }
        details = {
            "instances_per_class": dict(sorted(Counter(rlabel[o] for _, o in type_edges if rlabel[o] != "").items())),
            "edges_per_relation_type": dict(sorted(relation_counts.items())),
            "literal_values_per_relation_type": dict(sorted(Counter(plabel[p] for _, p, _ in model["literals"]).items())),
        }
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()], details=details)


@Renderer.register("kg_xml")
class RendererKgXml(RendererKg):
    DEFAULT_TOOL_CONFIGS = {"graphviz": dict(KG_GRAPHVIZ_DEFAULTS), "networkx": {}}
    FILE_EXT = "xml"
    RDF_FORMAT = "xml"


@Renderer.register("kg_turtle")
class RendererKgTurtle(RendererKg):
    DEFAULT_TOOL_CONFIGS = {"graphviz": dict(KG_GRAPHVIZ_DEFAULTS), "networkx": {}}
    FILE_EXT = "ttl"
    RDF_FORMAT = "turtle"
