import re

from ...renderer import NodeType, Renderer, StatisticResponse
from ...utils import remove_files

# Look of the diagrams produced by dbml-renderer itself (= rendering without any style option).
DBML_DEFAULT_STYLE = {
    # layout direction. Keep "LR": the relationship lines leave / enter the column rows on the right / left side,
    # with "TB" they have to loop around the tables.
    "rankdir": "LR",
    "bg_color": "#ffffff",  # page background
    "header_color": "#1d71b8",  # table title bar (a `headercolor` set in the DBML code always wins)
    "header_font_color": "#ffffff",
    "row_color": "#e7e2dd",  # column rows
    "row_alt_color": None,  # second row colour for zebra striping (None: off)
    "font_color": "#29235c",  # column names
    "type_color": None,  # column types (None: same as font_color)
    "border_color": "#29235c",  # table border and row separators
    "border_width": 2,
    "edge_color": "#29235c",  # relationship lines and their cardinality labels
    "edge_width": 3,
    "enum_header_color": "#29235c",  # title bar of enum boxes
    "enum_font_color": None,  # enum values (None: the blue of dbml-renderer on the default rows, else type_color)
    "group_color": "#dddddd",  # fill of TableGroup boxes
    "group_font_color": None,  # TableGroup label (None: black or white, whichever is readable)
    "font_name": "Nimbus Sans",  # Helvetica clone, the font the plain dbml-renderer output ends up with
    "font_size": 32,
    "cell_padding": 10,
    "compact": False,  # True: no invisible padding around the tables -> tighter layout, larger text
    # graphviz edge routing (None: curved splines). "polyline" / "ortho" are possible, but their lines may run
    # across tables and no longer end exactly at the column rows.
    "splines": None,
    "nodesep": None,  # graphviz spacing overrides (inches)
    "ranksep": None,
    "label_distance": None,  # distance / angle of the cardinality labels (1, *) from the line end (graphviz defaults: 1, -25)
    "label_angle": None,
    "pad": 0.3,  # margin around the diagram (inches)
}

_RE_TABLE_BLOCK = re.compile(r"(?im)^[ \t]*table\s+[^\s{}][^{}]*\{")
_RE_DBML_START = re.compile(r"^\s*(?:(?:Table|TableGroup|TablePartial|Ref|Enum|Project|Note)\b|//|/\*)", flags=re.IGNORECASE)
_RE_DOT_PREAMBLE = re.compile(r"rankdir=LR;\s*graph \[[^\]]*\];\s*node \[[^\]]*\];\s*edge \[[^\]]*\];")
_DOT_TABLE_OPEN = '<TABLE BORDER="2" COLOR="#29235c" CELLBORDER="1" CELLSPACING="0" CELLPADDING="10">'
_RE_DOT_NODE = re.compile(r"label=<" + re.escape(_DOT_TABLE_OPEN) + r".*?</TABLE>>\];", re.S)
_RE_DOT_HEADER = re.compile(r'<TR><TD PORT="f0" BGCOLOR="(#[0-9a-fA-F]{3,8})"><FONT COLOR="#ffffff"><B>')
_RE_DOT_ROW = re.compile(r'(<TR><TD (?:ALIGN="LEFT" )?PORT="f\d+" )BGCOLOR="#e7e2dd"')
_RE_DOT_ENUM_VALUE = re.compile(r'(BGCOLOR="[^"]*">)<FONT COLOR="#1d71b8"><I>')
_RE_DOT_EDGE = re.compile(r'\[((?:dir=\w+, )?)penwidth=3, color="#29235c"')
_RE_DOT_GROUP = re.compile(r'(subgraph [^{\n]*\{\s*label=(?:"(?:[^"\\]|\\.)*"|[^\n]*)\s*style=filled;\s*)color="#dddddd";')
_RE_CODE_HEADERCOLOR = re.compile(r"(?i)headercolor\s*:\s*(#[0-9a-f]{3,8})")


def _luminance(color: str) -> float:
    color = color.lstrip("#")
    if len(color) in (3, 4):
        color = "".join(ch * 2 for ch in color)
    channels = [int(color[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(color_a: str, color_b: str) -> float:
    lum_a, lum_b = _luminance(color_a), _luminance(color_b)
    return (max(lum_a, lum_b) + 0.05) / (min(lum_a, lum_b) + 0.05)


def _readable_on(background: str, preferred: str = "#ffffff") -> str:
    """Returns `preferred` if it is readable on `background`, else black or white."""
    try:
        if _contrast(preferred, background) >= 3:
            return preferred
        return "#000000" if _contrast("#000000", background) >= _contrast("#ffffff", background) else "#ffffff"
    except ValueError:  # colour names etc. cannot be checked
        return preferred


@Renderer.register("db_dbml")
class RendererDbDbml(Renderer):
    # Without options the SVG of dbml-renderer is used as is. As soon as one of the style options of
    # DBML_DEFAULT_STYLE is given, dbml-renderer only produces the graphviz source; its colours, fonts and
    # layout attributes are replaced and the diagram is laid out by the system `dot`. Only presentation
    # attributes are touched: table / column names, types, PK (bold) and note markers, relationships and
    # cardinality labels are taken over unchanged.
    DEFAULT_TOOL_CONFIGS = {
        "dbml_renderer": {},
    }
    FILE_EXT = "dbml"

    def preprocess_code(self):
        # drop text in front of the first DBML element (e.g. a code fence), but keep leading `Ref:` lines and comments
        lines = self._code.splitlines()
        for index, line in enumerate(lines[:10]):
            if _RE_DBML_START.match(line):
                lines = lines[index:]
                break
        self._code = "\n".join(lines).strip()

    def verify_code(self):
        # at least one `Table <name> {` block
        return _RE_TABLE_BLOCK.search(self._code) is not None

    def _theme_dot(self, dot: str, style: dict) -> str:
        font_color = style["font_color"]
        type_color = style["type_color"] or font_color
        enum_font_color = style["enum_font_color"]
        if enum_font_color is None:
            keep_blue = style["row_color"] == DBML_DEFAULT_STYLE["row_color"] and not style["row_alt_color"]
            enum_font_color = "#1d71b8" if keep_blue else type_color
        edge_color = style["edge_color"]
        # header colours that are set in the code (`headercolor: #...`) are never replaced
        code_header_colors = {c.lower() for c in _RE_CODE_HEADERCOLOR.findall(self._code)}

        def font_attrs(color):
            return f'fontname="{style["font_name"]}", fontsize={style["font_size"]}, fontcolor="{color}"'

        graph_attrs = [font_attrs(font_color), f'bgcolor="{style["bg_color"]}"', f'pad={style["pad"]}']
        graph_attrs += [f'{key}="{style[key]}"' for key in ("splines", "nodesep", "ranksep") if style[key] is not None]
        node_attrs = ["penwidth=0", "margin=0", font_attrs(font_color)] + (["shape=plain"] if style["compact"] else [])
        edge_attrs = [font_attrs(edge_color), f'color="{edge_color}"']
        if style["label_distance"] is not None:
            edge_attrs.append(f'labeldistance={style["label_distance"]}')
        if style["label_angle"] is not None:
            edge_attrs.append(f'labelangle={style["label_angle"]}')
        preamble = (
            f'rankdir={style["rankdir"]};\n'
            f'      graph [{", ".join(graph_attrs)}];\n'
            f'      node [{", ".join(node_attrs)}];\n'
            f'      edge [{", ".join(edge_attrs)}];'
        )
        dot, count = _RE_DOT_PREAMBLE.subn(lambda m: preamble, dot, count=1)
        if count != 1:
            raise ValueError("Unexpected graphviz source from dbml-renderer.")

        def theme_node(match):
            node = match.group(0)
            is_enum = "<TABLE CELLPADDING" not in node  # tables have one nested table per column
            node = node.replace(
                _DOT_TABLE_OPEN,
                f'<TABLE BORDER="{style["border_width"]}" COLOR="{style["border_color"]}" CELLBORDER="1" CELLSPACING="0"'
                f' CELLPADDING="{style["cell_padding"]}">',
                1,
            )

            def theme_header(m):
                color, font = m.group(1), style["header_font_color"]
                if is_enum:
                    color = style["enum_header_color"]
                elif color.lower() not in code_header_colors:
                    color = style["header_color"]
                else:  # colour from the code: keep it (and the white title, as long as that is readable)
                    font = "#ffffff"
                return f'<TR><TD PORT="f0" BGCOLOR="{color}"><FONT COLOR="{_readable_on(color, font)}"><B>'

            node = _RE_DOT_HEADER.sub(theme_header, node, count=1)

            rows = iter(range(10**6))

            def theme_row(m):
                alternate = next(rows) % 2 == 1 and style["row_alt_color"]
                return f'{m.group(1)}BGCOLOR="{style["row_alt_color"] if alternate else style["row_color"]}"'

            node = _RE_DOT_ROW.sub(theme_row, node)
            if is_enum:
                node = _RE_DOT_ENUM_VALUE.sub(lambda m: f'{m.group(1)}<FONT COLOR="{enum_font_color}"><I>', node)
            else:
                node = node.replace('<TD ALIGN="RIGHT"><FONT>', f'<TD ALIGN="RIGHT"><FONT COLOR="{type_color}">')
            return node

        dot = _RE_DOT_NODE.sub(theme_node, dot)
        dot = _RE_DOT_EDGE.sub(lambda m: f'[{m.group(1)}penwidth={style["edge_width"]}, color="{edge_color}"', dot)
        group_font_color = style["group_font_color"] or _readable_on(style["group_color"], "#000000")
        dot = _RE_DOT_GROUP.sub(lambda m: f'{m.group(1)}color="{style["group_color"]}"; fontcolor="{group_font_color}";', dot)
        return dot

    def _render_dbml(self, filepath_code, filepath_image):
        if not any(key in self.tool_config for key in DBML_DEFAULT_STYLE):
            self._execute_process(commands=["dbml-renderer", "-i", filepath_code, "-o", f"{filepath_image}.svg"])
            self._svg_save(path=filepath_image)
            return

        style = {**DBML_DEFAULT_STYLE, **{key: self.tool_config[key] for key in DBML_DEFAULT_STYLE if key in self.tool_config}}
        dot_path = f"{filepath_image}.dot"
        try:
            status, _, _ = self._execute_process(commands=["dbml-renderer", "-i", filepath_code, "-f", "dot", "-o", dot_path])
            if status != 0:
                return
            with open(dot_path, "r", encoding="utf-8") as f:
                dot = self._theme_dot(f.read(), style)
            with open(dot_path, "w", encoding="utf-8") as f:
                f.write(dot)
            # svg:cairo draws the text as outlines: what graphviz measured for the layout is exactly what is shown
            status, _, _ = self._execute_process(commands=["dot", "-Tsvg:cairo", dot_path, "-o", f"{filepath_image}.svg"])
            if status != 0:
                remove_files(filepath_image, ["svg"])
                return
            self._svg_save(path=filepath_image, cropping=False)
        finally:
            remove_files(dot_path)

    def _render_dbml_renderer(self):
        self._render_dbml(self._filepath_code, self.filepath_image)

    def statistics(self) -> StatisticResponse:
        code = re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", self._code, flags=re.DOTALL))
        tables = len(_RE_TABLE_BLOCK.findall(code))
        # relationships: `Ref: a.x > b.y`, lines of a `Ref name { ... }` block and inline `[ref: > b.y]` column settings
        blocks = re.findall(r"(?im)^[ \t]*ref\b[^:{\n]*\{(.*?)\}", code, flags=re.DOTALL | re.IGNORECASE | re.MULTILINE)
        in_blocks = sum(1 for block in blocks for line in block.splitlines() if re.search(r"<>|[<>-]", line))
        standalone = len(re.findall(r"(?im)^[ \t]*ref\b[^:{\n]*:[ \t]*[^\s<>\-]", code))
        inline = len(re.findall(r"(?i)\bref[ \t]*:[ \t]*(?:<>|[<>\-])", code))
        enums = len(re.findall(r"(?im)^[ \t]*enum\s+[^\s{]+\s*\{", code))
        node_types = [NodeType(type="tables", count=tables), NodeType(type="references", count=in_blocks + standalone + inline)]
        if enums:
            node_types.append(NodeType(type="enums", count=enums))
        return StatisticResponse(node_types=node_types)
