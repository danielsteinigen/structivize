import colorsys
import json
import re
import textwrap
import time

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
from matplotlib import colors as mcolors
from PIL import Image

from ...renderer import NodeType, Renderer, StatisticResponse

# Style options of the "plotly" tool. Without any of them the figure is rendered exactly as it is written.
#   template                   name of a plotly template: "plotly" (the plotly default), "plotly_white", "simple_white",
#                              "ggplot2", "seaborn", "presentation", "gridon", "plotly_dark", ... or a combination "a+b"
#   colorway                   list of colours for traces without own colours
#   font_family, font_color    global font
#   paper_bgcolor, plot_bgcolor
#   gridcolor                  grid lines of cartesian and polar axes
#   table_header_fill, table_header_font_color, table_cell_fill, table_cell_font_color, table_line_color
#                              defaults for table traces (go.Table), where a template has hardly any effect
# All of them are only defaults: they are attached to the figure as a plotly template, so whatever the code sets
# itself (layout.template, colours, fonts, marker / line colours, table fills, ...) always wins. If a colour from
# the code and a colour from the style would end up as unreadable text or invisible data (e.g. a dark title colour
# from the code on a dark page from the style), the style is dropped and the figure is rendered as without options.
PLOTLY_STYLE_KEYS = (
    "template",
    "colorway",
    "font_family",
    "font_color",
    "paper_bgcolor",
    "plot_bgcolor",
    "gridcolor",
    "table_header_fill",
    "table_header_font_color",
    "table_cell_fill",
    "table_cell_font_color",
    "table_line_color",
)

MIN_TEXT_CONTRAST = 3.0  # WCAG contrast ratio that text of a chart needs against its background
MIN_TABLE_CONTRAST = 4.5  # ... and (small) text in table cells
MIN_DATA_CONTRAST = 1.5  # bars / lines / markers below this ratio are hardly visible

# trace attributes that hold the data to draw (as opposed to styling)
_CONTENT_KEYS = (
    "x y z r theta a b c u v w i j k values labels parents lat lon locations open high low close dimensions measure"
).split()
_CONTENT_SUBKEYS = {"cells": ("values",), "header": ("values",), "node": ("label", "x", "y"), "link": ("source", "value")}
_PAPER_ONLY_TRACES = {"pie", "sunburst", "treemap", "icicle", "funnelarea", "table", "sankey", "indicator"}
_RE_FUNCTIONAL_COLOR = re.compile(r"(rgba?|hsla?)\(([^)]*)\)")


def _parse_color(color):
    """CSS colour string -> (r, g, b, a) floats in 0..1, None if it is not a single parseable colour."""
    if not isinstance(color, str):
        return None
    color = color.strip().lower()
    match = _RE_FUNCTIONAL_COLOR.fullmatch(color)
    try:
        if match:
            parts = [part.strip() for part in match.group(2).replace("/", ",").split(",")]
            alpha = float(parts[3]) if len(parts) > 3 else 1.0
            if match.group(1).startswith("rgb"):
                rgb = [float(p[:-1]) / 100.0 if p.endswith("%") else float(p) / 255.0 for p in parts[:3]]
            else:
                hue, sat, light = float(parts[0].replace("deg", "")), float(parts[1].rstrip("%")), float(parts[2].rstrip("%"))
                rgb = colorsys.hls_to_rgb((hue % 360) / 360.0, light / 100.0, sat / 100.0)
            return (*[min(max(c, 0.0), 1.0) for c in rgb], min(max(alpha, 0.0), 1.0))
        return mcolors.to_rgba(color.replace(" ", ""))
    except (ValueError, IndexError):
        return None


def _blend(color, background):
    """Puts a (possibly translucent) colour on an opaque background."""
    alpha = color[3]
    return tuple(color[i] * alpha + background[i] * (1 - alpha) for i in range(3)) + (1.0,)


def _contrast(color_a, color_b):
    """WCAG contrast ratio (1..21) of two opaque colours."""

    def luminance(color):
        channels = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in color[:3]]
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    lum_a, lum_b = luminance(color_a), luminance(color_b)
    return (max(lum_a, lum_b) + 0.05) / (min(lum_a, lum_b) + 0.05)


def _flatten_colors(value):
    """All colour strings in a colour attribute, which may be a string or a (nested) list (per column / cell / point)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [color for item in value for color in _flatten_colors(item)]
    return []


def _get(obj, *path):
    for key in path:
        obj = obj.get(key) if isinstance(obj, dict) else None
    return obj


def _collect(obj, wanted, path=()):
    """(path, value) of every attribute in a nested dict / list structure whose key satisfies wanted(key, path)."""
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if wanted(key, path):
                found.append((path + (key,), value))
            found.extend(_collect(value, wanted, path + (key,)))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_collect(item, wanted, path))
    return found


@Renderer.register("charts_plotly")
class RendererChartsPlotly(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "plotly": {},
    }
    FILE_EXT = "json"

    def _load_figure(self):
        """The code as dict, None if it is no JSON object."""
        try:
            figure = json.loads(self._code)
        except ValueError:
            return None
        return figure if isinstance(figure, dict) else None

    def preprocess_code(self) -> str:
        self._clean_code_lines("{")
        self._code = self._code.replace(": False", ": false").replace(": True", ": true")
        code = self._load_figure()
        if code is None:  # rejected by verify_code()
            return
        data = code.get("data", [])
        if isinstance(data, list) and data and isinstance(data[0], dict) and str(data[0].get("type", "")).lower() == "table":
            values = _get(data[0], "cells", "values")
            if isinstance(values, list) and values and isinstance(values[0], list) and len(values[0]) > 10:
                if not isinstance(code.get("layout"), dict):
                    code["layout"] = {}
                code["layout"]["margin"] = {"l": 10, "r": 10, "t": 40, "b": 10}
                self._code = json.dumps(code, indent=4, ensure_ascii=False)

    @staticmethod
    def _trace_has_content(trace) -> bool:
        def has_values(value):  # non-empty list or typed array ({"dtype": ..., "bdata": ...})
            return (isinstance(value, list) and len(value) > 0) or (isinstance(value, dict) and "bdata" in value)

        if not isinstance(trace.get("type", "scatter"), str):
            return False
        if any(has_values(trace.get(key)) for key in _CONTENT_KEYS):
            return True
        if any(has_values(_get(trace, key, subkey)) for key, subkeys in _CONTENT_SUBKEYS.items() for subkey in subkeys):
            return True
        # single values: indicator (value), image (source), choropleth (geojson)
        return isinstance(trace.get("value"), (int, float)) or any(isinstance(trace.get(key), str) for key in ("source", "geojson"))

    def verify_code(self):
        # a JSON object with a non-empty list of traces, at least one of them with something to draw
        figure = self._load_figure()
        if figure is None or not isinstance(figure.get("layout", {}), dict):
            return False
        data = figure.get("data")
        if not isinstance(data, list) or not data or not all(isinstance(trace, dict) for trace in data):
            return False
        if any(self._table_columns_mismatch(trace) for trace in data):
            print("figure refused: a table has a different number of header cells and of columns")
            return False
        return any(self._trace_has_content(trace) for trace in data)

    @staticmethod
    def _table_columns_mismatch(trace) -> bool:
        """`cells.values` holds one list per column. Code that lists the rows instead is drawn with the records running
        downwards under headers they do not belong to."""
        if trace.get("type") != "table":
            return False
        header, cells = _get(trace, "header", "values"), _get(trace, "cells", "values")
        if not isinstance(header, list) or not isinstance(cells, list) or not header or not cells:
            return False
        return len(header) != len(cells)

    # ------------------------------------------------------------------ styling

    def _style_template(self):
        """The style options as plotly template (= defaults for everything that the code leaves open)."""
        cfg = self.tool_config
        template = go.layout.Template(pio.templates[cfg.get("template") or pio.templates.default])
        layout = template.layout
        if cfg.get("colorway"):
            layout.colorway = list(cfg["colorway"])
        if cfg.get("font_family"):
            layout.font.family = cfg["font_family"]
        if cfg.get("font_color"):
            layout.font.color = cfg["font_color"]
        for key in ("paper_bgcolor", "plot_bgcolor"):
            if cfg.get(key):
                layout[key] = cfg[key]
        if cfg.get("plot_bgcolor"):
            layout.polar.bgcolor = cfg["plot_bgcolor"]
            layout.ternary.bgcolor = cfg["plot_bgcolor"]
        if cfg.get("gridcolor"):
            for axis in (layout.xaxis, layout.yaxis, layout.polar.angularaxis, layout.polar.radialaxis):
                axis.gridcolor = cfg["gridcolor"]

        table = go.Table(template.data.table[0]) if template.data.table else go.Table()
        if cfg.get("table_header_fill"):
            table.header.fill.color = cfg["table_header_fill"]
        if cfg.get("table_header_font_color"):
            table.header.font.color = cfg["table_header_font_color"]
        if cfg.get("table_cell_fill"):
            table.cells.fill.color = cfg["table_cell_fill"]
        if cfg.get("table_cell_font_color"):
            table.cells.font.color = cfg["table_cell_font_color"]
        if cfg.get("table_line_color"):
            table.header.line.color = cfg["table_line_color"]
            table.cells.line.color = cfg["table_line_color"]
        template.data.table = [table]
        return template

    @staticmethod
    def _style_conflict(figure: dict, template, default_template):
        """Reason (str) why the style must not be combined with the colours of the code, None if it is fine.

        Only pairs of one colour from the code and one colour from the style are checked: pairs from the code alone
        look as the author wrote them, pairs from the style alone are the responsibility of the style.
        """
        white = (1.0, 1.0, 1.0, 1.0)
        layout = figure.get("layout") if isinstance(figure.get("layout"), dict) else {}
        traces = [trace for trace in figure.get("data", []) if isinstance(trace, dict)]

        def backgrounds(tpl):
            """(paper, plot) as drawn; values of the code win over the template, translucent ones are blended."""
            paper = _parse_color(layout.get("paper_bgcolor") or tpl.layout.paper_bgcolor or "#fff") or white
            paper = _blend(paper, white)
            plot = _parse_color(layout.get("plot_bgcolor") or tpl.layout.plot_bgcolor or "#fff") or white
            return paper, _blend(plot, paper)

        paper, plot = backgrounds(template)
        default_paper, default_plot = backgrounds(default_template)
        style_surfaces = []  # surfaces whose colour comes from the style
        if "paper_bgcolor" not in layout:
            style_surfaces.append(("paper", paper))
        if "plot_bgcolor" not in layout:
            style_surfaces.append(("plot", plot))

        # 1) text coloured by the style on backgrounds from the code
        if _get(layout, "font", "color") is None:
            font = _parse_color(template.layout.font.color or "#444")
            code_backgrounds = _collect(
                layout, lambda key, path: key in ("bgcolor", "paper_bgcolor", "plot_bgcolor") and "hoverlabel" not in path
            )
            for path, value in code_backgrounds:
                background = _parse_color(value)
                if font is None or background is None:
                    continue
                background = _blend(background, paper)
                if _contrast(_blend(font, background), background) < MIN_TEXT_CONTRAST:
                    return f"text colour of the style is unreadable on layout.{'.'.join(path)}={value}"

        # 2) text coloured by the code on backgrounds from the style
        code_fonts = _collect(
            layout, lambda key, path: key == "color" and bool(path) and path[-1].endswith("font") and "hoverlabel" not in path
        )
        for trace in traces:
            if str(trace.get("type", "scatter")).lower() == "table":
                continue  # handled per table part in _fix_table_contrast()
            for key in ("textfont", "outsidetextfont"):
                code_fonts += [((key, "color"), color) for color in _flatten_colors(_get(trace, key, "color"))]
        for path, value in code_fonts:
            # titles, tick labels and legends are placed on the paper; everything else may be anywhere
            on_paper = path[0] in ("title", "legend") or re.match(r"[xy]axis\d*$", path[0]) is not None
            if path[0] == "legend" and _get(layout, "legend", "bgcolor") is not None:
                continue
            for name, surface in style_surfaces:
                font = _parse_color(value)
                if font is None or (on_paper and name != "paper"):
                    continue
                if _contrast(_blend(font, surface), surface) < MIN_TEXT_CONTRAST:
                    return f"{'.'.join(path)}={value} of the code is unreadable on the {name} background of the style"

        # 3) data coloured by the code on backgrounds from the style: must not become (more) invisible than before
        for trace in traces:
            trace_type = str(trace.get("type", "scatter")).lower()
            if trace_type == "table":
                continue
            colors = _flatten_colors(_get(trace, "marker", "color")) + _flatten_colors(_get(trace, "marker", "colors"))
            colors += _flatten_colors(_get(trace, "line", "color"))
            for name, surface in style_surfaces:
                if (name == "plot") == (trace_type in _PAPER_ONLY_TRACES):
                    continue
                default_surface = default_paper if name == "paper" else default_plot
                for value in colors:
                    color = _parse_color(value)
                    if color is None:
                        continue
                    contrast = _contrast(_blend(color, surface), surface)
                    if contrast < MIN_DATA_CONTRAST and contrast < _contrast(_blend(color, default_surface), default_surface) - 0.05:
                        return f"data colour {value} of the code is hardly visible on the {name} background of the style"

        # 4) default trace colours of the style on backgrounds from the code
        if "colorway" not in layout and ("paper_bgcolor" in layout or "plot_bgcolor" in layout):
            for value in template.layout.colorway or ():
                color = _parse_color(value)
                for name, surface in (("paper", paper), ("plot", plot)):
                    if f"{name}_bgcolor" in layout and color is not None and _contrast(_blend(color, surface), surface) < 1.3:
                        return f"colorway colour {value} of the style is hardly visible on layout.{name}_bgcolor of the code"
        return None

    @staticmethod
    def _fix_table_contrast(figure: dict, template):
        """Keeps the text of tables readable where fill and font colour come from different sources (code / style).

        Only attributes that the code leaves open are set: next to a font colour from the code the fill falls back
        to the plotly default look, next to a fill from the code the font colour becomes dark or white.
        """
        style_table = template.data.table[0]
        global_font = _get(figure, "layout", "font", "color") or template.layout.font.color or "#444"
        fallback_fills = {"header": ["#C8D4E3", "#ffffff", "#000000"], "cells": ["#EBF0F8", "#ffffff", "#000000"]}
        fallback_fonts = ["#2a3f5f", "#000000", "#ffffff"]

        def worst_contrast(fonts, fills):
            ratios = []
            for font in map(_parse_color, fonts):
                for fill in map(_parse_color, fills):
                    if font and fill:
                        fill = _blend(fill, (1, 1, 1, 1))
                        ratios.append(_contrast(_blend(font, fill), fill))
            return min(ratios) if ratios else 21.0

        for trace in figure.get("data", []):
            if not isinstance(trace, dict) or str(trace.get("type", "")).lower() != "table":
                continue
            for part in ("header", "cells"):
                code_fill = _flatten_colors(_get(trace, part, "fill", "color"))
                code_font = _flatten_colors(_get(trace, part, "font", "color"))
                if code_fill and code_font:
                    continue  # as written by the author
                fills = code_fill or _flatten_colors(style_table[part].fill.color) or ["#ffffff"]
                fonts = code_font or _flatten_colors(style_table[part].font.color) or [global_font]
                if worst_contrast(fonts, fills) >= MIN_TABLE_CONTRAST:
                    continue
                if not isinstance(trace.get(part), dict):
                    trace[part] = {}
                # font colour from the code (or the style) -> choose the fill; fill from the code -> choose the font colour
                key, candidates = ("font", fallback_fonts) if code_fill else ("fill", fallback_fills[part])

                def ratio(candidate):
                    return worst_contrast([candidate], fills) if code_fill else worst_contrast(fonts, [candidate])

                best = next((candidate for candidate in candidates if ratio(candidate) >= MIN_TABLE_CONTRAST), None)
                if best is None:
                    best = max(candidates, key=ratio)
                attr = trace[part].get(key) if isinstance(trace[part].get(key), dict) else {}
                trace[part][key] = {**attr, "color": best}

    def _styled_figure(self):
        """Figure with the style options applied, None if the code has to be rendered as it is."""
        figure = self._load_figure()
        layout = figure.get("layout")
        if isinstance(layout, dict) and layout.get("template") is not None:
            print("Style options skipped: the code sets its own template.")
            return None
        template = self._style_template()
        conflict = self._style_conflict(figure, template, pio.templates[pio.templates.default])
        if conflict:
            print(f"Style options skipped: {conflict}.")
            return None
        self._fix_table_contrast(figure, template)
        fig = pio.from_json(json.dumps(figure))
        fig.update_layout(template=template)
        return fig

    def _render_plotly(self):
        fig = self._styled_figure() if any(self.tool_config.get(key) for key in PLOTLY_STYLE_KEYS) else None
        if fig is None:
            fig = pio.from_json(self._code)
            self._write_image(fig)
            self._svg_save(self.filepath_image)
        else:
            self._write_image(fig)
            # no cropping: the page background has to reach the border of the image
            self._svg_save(self.filepath_image, cropping=False)
        if self._is_single_table(fig):
            self.trim_table_image(f"{self.filepath_image}.png")

    @staticmethod
    def _is_single_table(fig) -> bool:
        return len(fig.data) == 1 and fig.data[0].type == "table"

    @staticmethod
    def trim_table_image(path: str, padding: int = 48, tolerance: int = 12) -> bool:
        """Cut the empty area below a table image, leaving `padding` pixels under the last row.

        The height of a table figure is estimated generously so that no row is ever cut off (`_static_layout`); what is
        left over below the table is page background only. Returns True if the image was cropped.
        """
        try:
            with Image.open(path) as image:
                image.load()
        except (FileNotFoundError, OSError):
            return False
        pixels = np.asarray(image.convert("RGBA")).astype(np.int16)
        background = np.median(pixels[-1], axis=0)
        # only when the bottom row really is page background: one colour, the same as in the top left corner
        if np.abs(pixels[-1] - background).max() > tolerance or np.abs(pixels[0, 0] - background).max() > tolerance:
            return False
        used = (np.abs(pixels - background).max(axis=2) > tolerance).any(axis=1)
        rows = np.flatnonzero(used)
        if not len(rows):
            return False
        bottom = int(rows[-1]) + 1 + padding
        if bottom >= image.height - 8:
            return False
        image.crop((0, 0, image.width, bottom)).save(path)
        return True

    @staticmethod
    def _static_layout(fig):
        """Adapt the figure to a still image: no buttons or sliders, and a table gets the height its rows need (not less, not much more)."""
        fig.layout.updatemenus = ()
        fig.layout.sliders = ()
        if not RendererChartsPlotly._is_single_table(fig):
            return
        table = fig.data[0]
        columns = [list(column) if isinstance(column, (list, tuple)) else [column] for column in (table.cells.values or [])]
        if not columns:
            return
        layout = fig.layout
        margin = {side: getattr(layout.margin, side) for side in "lrtb"}
        defaults = {"l": 80, "r": 80, "t": 100, "b": 80}
        margin = {side: defaults[side] if value is None else value for side, value in margin.items()}
        width = layout.width or 700
        column_width = max((width - margin["l"] - margin["r"]) / len(columns), 20)

        def font_size(part, default=12):
            size = part.font.size
            return size if isinstance(size, (int, float)) else default

        def row_height(texts, size, minimum):
            per_line = max(int((column_width - 10) / (0.62 * size)), 1)
            lines = max(sum(max(len(textwrap.wrap(line, per_line)), 1) for line in re.split(r"<br\s*/?>|\n", str(text))) for text in texts)
            return max(minimum, lines * size * 1.4 + 12)

        cell_size, header_size = font_size(table.cells), font_size(table.header)
        cell_min = table.cells.height if isinstance(table.cells.height, (int, float)) else 20
        header_min = table.header.height if isinstance(table.header.height, (int, float)) else 28
        rows = max(len(column) for column in columns)
        needed = row_height(list(table.header.values or [""]), header_size, header_min)
        for row in range(rows):
            needed += row_height([column[row] for column in columns if row < len(column)], cell_size, cell_min)
        # a little air, because the estimate must never cut a row; a short table does not keep the default height either,
        # which would leave most of the image empty
        needed = int((needed + margin["t"] + margin["b"]) * 1.04 + 24)
        current = layout.height or 500
        if needed > current or needed < current - 60:
            layout.height = needed

    def _write_image(self, fig, attempts: int = 3):
        self._static_layout(fig)
        # kaleido occasionally fails to start its browser under load; that is not a property of the figure
        for attempt in range(attempts):
            try:
                fig.write_image(f"{self.filepath_image}.svg")
                return
            except Exception as error:
                if attempt == attempts - 1 or "browser" not in str(error).lower():
                    raise
                time.sleep(1 + attempt)

    def statistics(self) -> StatisticResponse:
        node_types = {}
        code = json.loads(self._code)
        data = [trace for trace in code.get("data", []) if isinstance(trace, dict)]
        kinds = [str(trace.get("type") or "scatter").lower() for trace in data]
        if data and kinds[0] == "table":
            cells = data[0].get("cells", {})
            values = cells.get("values", [])
            if values:
                node_types["columns"] = len(values)
                node_types["rows"] = len(values[0])
            return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in node_types.items()])

        # traces that are switched off are not drawn
        shown = [(kind, trace) for kind, trace in zip(kinds, data) if trace.get("visible", True) is True]
        kinds, data = [kind for kind, _ in shown], [trace for _, trace in shown]
        kind = kinds[0] if len(set(kinds)) == 1 else "mixed"

        def size(value) -> int:
            return len(value) if isinstance(value, (list, tuple)) else 0

        def categories(traces) -> int:
            """Number of different positions on the category axis over all traces."""
            seen = []
            for trace in traces:
                axis = "y" if str(trace.get("orientation", "v")).lower() == "h" else "x"
                for value in trace.get(axis) or []:
                    if not isinstance(value, (list, dict)) and value not in seen:
                        seen.append(value)
            return len(seen)

        if kind == "bar" and len(data) == 1:
            node_types["bars"] = size(data[0].get("x"))
        elif kind == "bar":
            # grouped or stacked bars: the series of the legend and the groups on the axis
            node_types["series"] = len(data)
            node_types["categories"] = categories(data)
        elif kind == "pie" and len(data) == 1:
            node_types["slices"] = size(data[0].get("values"))
        elif kind == "scatterpolar":
            node_types["series"] = len(data)
        elif kind in ("scatter", "scatter3d", "scattergl"):
            modes = [str(trace.get("mode") or "") for trace in data]
            if kind == "scatter" and all("lines" in mode for mode in modes):
                node_types["series"] = len(data)
            elif len(data) == 1 and "markers" in modes[0] and "lines" not in modes[0]:
                node_types["points"] = max(size(data[0].get("x")), size(data[0].get("y")))
            elif all(mode and mode != "none" for mode in modes):
                node_types["series"] = len(data)
        elif kind in ("box", "violin"):
            # one trace can hold several boxes (one per category), otherwise one box per trace
            grouped = categories(data) if len(data) == 1 else 0
            node_types["boxes" if kind == "box" else "violins"] = grouped or len(data)
        elif kind in ("treemap", "sunburst") and len(data) == 1:
            node_types["fields"] = size(data[0].get("labels"))  # nodes (root, leaf)
        elif kind in ("funnel", "waterfall") and len(data) == 1:
            node_types["stages" if kind == "funnel" else "bars"] = max(size(data[0].get("x")), size(data[0].get("y")))
        elif kind == "heatmap" and len(data) == 1:
            rows = data[0].get("z") or []
            if rows and all(isinstance(row, list) for row in rows):
                node_types["rows"] = len(rows)
                node_types["columns"] = len(rows[0])
        elif kind == "sankey" and len(data) == 1:
            node_types["nodes"] = size((data[0].get("node") or {}).get("label"))
            node_types["links"] = size((data[0].get("link") or {}).get("source"))
        elif kind == "mixed" and set(kinds) <= {"bar", "scatter"}:
            # bars combined with lines or markers
            node_types["series"] = len(data)

        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in node_types.items() if count > 0])
