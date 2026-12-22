import io
import re

import matplotlib.pyplot as plt
from Bio import Phylo
from ete3 import NodeStyle, TextFace, Tree, TreeStyle

from ...renderer import NodeType, Renderer, StatisticResponse


# Phylogenetic Tree
@Renderer.register("bio_newick")
class RendererBioNewick(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "biopython": {
            "axis": "on",
            "show_confidence": True,
            "thick": 1,
            "style": "seaborn-v0_8-white",
            "term": "#000000",
            "int": "#000000",
            "label": "#000000",
        },
        "ete3": {
            "layout": "c",
            "show_scale": True,
            "line_color": "#000000",
            "line_width": 2,
            "dot_color": "#1ABC9C",
            "dot_size": 6,
            "label_color": "#000000",
        },
    }

    def preprocess_code(self):
        self._clean_code_lines("(")
        self._code = self._code.strip()

    def verify_code(self):
        # a complete Newick tree: starts with "(", is terminated by ";" and parses into a tree with at least two leaves
        if not self._code or self._code[0] != "(" or not self._code.rstrip().endswith(";"):
            return False
        if self._code.count("(") != self._code.count(")"):
            return False
        # a label with a blank has to be quoted; the parsers keep only its last word otherwise
        unquoted = re.sub(r"'[^']*'", "x", self._code)
        if re.search(r"[^\s(),:;\[\]]\s+[^\s(),:;\[\]]", unquoted):
            print("Newick tree refused: unquoted label with a blank")
            return False
        try:
            tree = Phylo.read(io.StringIO(self._code), "newick")
        except Exception:
            return False
        return tree.count_terminals() >= 2

    # branch lengths are written on the branches of trees up to this number of branches (more would be clutter)
    MAX_LENGTH_LABELS = 60

    def _has_branch_lengths(self) -> bool:
        return bool(re.search(r":\s*[-+]?\.?\d", re.sub(r"'[^']*'", "x", self._code)))

    @staticmethod
    def _number(value) -> str:
        return f"{value:g}"

    def _render_biopython(self):
        with plt.style.context(self.tool_config["style"]):
            tree = Phylo.read(self._filepath_code, "newick")

            for clade in tree.find_clades():
                if clade.is_terminal():
                    clade.color = self.tool_config["term"]
                    clade.width = self.tool_config["thick"]
                else:
                    clade.color = self.tool_config["int"]
                    clade.width = self.tool_config["thick"]

            show_confidence = self.tool_config["show_confidence"]

            def node_label(clade):
                # the support value of an inner node stands at the node, like its name would
                if clade.name:
                    return clade.name
                if show_confidence and not clade.is_terminal() and clade.confidence is not None:
                    return self._number(clade.confidence)
                return None

            clades = list(tree.find_clades())
            with_length = [clade for clade in clades if clade.branch_length]
            show_lengths = bool(with_length) and len(clades) <= self.MAX_LENGTH_LABELS

            def branch_label(clade):
                return self._number(clade.branch_length) if show_lengths and clade.branch_length else None

            labels = {node_label(clade) for clade in clades} - {None}
            label_color_map = {label: self.tool_config["label"] for label in labels}

            Phylo.draw(tree, do_show=False, label_func=node_label, branch_labels=branch_label, label_colors=label_color_map)

            if self.tool_config["axis"] == "off":
                plt.axis("off")

            # "tight": labels that reach beyond the axes stay in the image instead of being cut off at its border
            plt.savefig(f"{self.filepath_image}.png", bbox_inches="tight", pad_inches=0.15)
            plt.close()
            self._png_save(self.filepath_image)

    def _render_ete3(self):
        tree = Tree(self._filepath_code, format=1)

        ts = TreeStyle()
        ts.mode = self.tool_config["layout"]  # "c" or "r"
        ts.show_leaf_name = False
        # ete3 gives every branch the length 1 when the code has none: no lengths and no scale bar for such a tree
        has_lengths = self._has_branch_lengths()
        ts.show_scale = self.tool_config["show_scale"] and has_lengths
        nodes = list(tree.traverse())
        show_lengths = has_lengths and len(nodes) <= self.MAX_LENGTH_LABELS
        if self.tool_config["layout"] == "c":
            ts.arc_start = -180
            ts.arc_span = 360

        for n in tree.traverse():
            ns = NodeStyle()

            ns["vt_line_color"] = self.tool_config["line_color"]
            ns["hz_line_color"] = self.tool_config["line_color"]
            ns["vt_line_width"] = self.tool_config["line_width"]
            ns["hz_line_width"] = self.tool_config["line_width"]

            ns["shape"] = "circle"
            ns["fgcolor"] = self.tool_config["dot_color"]
            ns["size"] = self.tool_config["dot_size"]

            n.set_style(ns)

            if n.is_leaf():
                tf = TextFace(n.name.strip("'"), fsize=10, fgcolor=self.tool_config["label_color"])
                tf.margin_left = 5
                n.add_face(tf, column=0, position="branch-right")
            elif n.name:
                # name or support value of an inner node, below the branch that leads to it
                inner = TextFace(n.name, fsize=7, fgcolor=self.tool_config["label_color"])
                inner.margin_right = 3
                n.add_face(inner, column=0, position="branch-bottom")
            if show_lengths and not n.is_root():
                length = TextFace(self._number(n.dist), fsize=7, fgcolor=self.tool_config["label_color"])
                length.margin_right = 3
                n.add_face(length, column=0, position="branch-top")

        tree.render(f"{self.filepath_image}.png", w=800, tree_style=ts, dpi=300)
        self._png_save(self.filepath_image)

    def statistics(self) -> StatisticResponse:
        return StatisticResponse(node_types=[NodeType(type="leaf nodes", count=len(self._code.split(",")))])
