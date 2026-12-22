"""Layout repairs of the renderers: properties that keep labels readable, checked without drawing an image."""
import plotly.graph_objects as go

import structivize.renderers  # noqa: F401  registers all renderers
from structivize.renderer import Renderer
from structivize.renderers.electronics.renderer_logic import _channels, _place, parse_logic_expression


def _instance(renderer: str, category: str, code: str, tmp_path, tool_configs=None):
    instance = Renderer.registry[renderer](code=code, output_base_path=str(tmp_path / "x"), category=category, tool_configs=tool_configs)
    instance._current_tool = instance.tools[0]
    return instance


def test_logic_inputs_get_one_row_each():
    rows = []
    root = _place(parse_logic_expression("(a and b) or (not c and d and e)"), 0, rows)
    assert rows == ["a", "b", "c", "d", "e"]
    heights = []

    def leaves(node):
        if not node["gate"]:
            heights.append(node["y"])
        for child in node["children"]:
            leaves(child)

    leaves(root)
    assert len(set(heights)) == 5 and heights == sorted(heights, reverse=True)


def test_logic_input_wires_of_a_gate_do_not_cross():
    # wires that come from above take their channel from the top, wires from below from the bottom
    assert _channels([0.4, 0.0, -0.4], [2.0, 1.0, -1.0]) == [0, 1, 0]
    assert _channels([0.0], [0.0]) == [None]


def test_newick_label_with_blank_is_refused_unless_quoted(tmp_path):
    assert not _instance("bio_newick", "tree", "((Northern Lights:0.1,Mass:0.2):0.05,Widow:0.1);", tmp_path).verify_code()
    assert _instance("bio_newick", "tree", "(('Northern Lights':0.1,Mass:0.2):0.05,Widow:0.1);", tmp_path).verify_code()


def test_fasta_residue_colours_stand_out_from_a_dark_background(tmp_path):
    renderer = _instance("bio_fasta", "dna", ">a\nATGC\n>b\nATGA\n", tmp_path)
    colours = renderer._residue_colors(["ATGC", "ATGA"], "colorblind_safe", "#1E1E1E", "#E0E0E0")
    background = renderer._luminance("#1E1E1E")
    assert all(abs(renderer._luminance(colour) - background) >= 0.25 for colour in colours.values())


def test_plotly_still_image_has_no_buttons_and_shows_all_table_rows():
    renderer = Renderer.registry["charts_plotly"]
    figure = go.Figure(
        data=[go.Table(header={"values": ["Name", "Value"]}, cells={"values": [[f"row {i}" for i in range(30)], list(range(30))]})],
        layout={"height": 300, "updatemenus": [{"type": "buttons", "buttons": [{"label": "Log", "method": "relayout", "args": [{}]}]}]},
    )
    renderer._static_layout(figure)
    assert not figure.layout.updatemenus
    assert figure.layout.height >= 30 * 20 + 28


def test_gantt_dates_are_slanted_and_the_today_line_is_hidden(tmp_path):
    renderer = _instance("model_mermaid", "gantt", "gantt\n    dateFormat YYYY-MM-DD\n    section A\n    Task :2024-01-01, 3d\n", tmp_path)
    css = renderer._theme_css("gantt")
    assert "rotate(" in css and ".today { display: none; }" in css


def test_table_image_is_trimmed_below_the_last_row_only(tmp_path):
    from PIL import Image, ImageDraw

    renderer = Renderer.registry["charts_plotly"]
    path = str(tmp_path / "table.png")
    image = Image.new("RGB", (400, 600), "#101418")
    ImageDraw.Draw(image).rectangle((20, 40, 380, 200), fill="#2a3f5f", outline="#ffffff")
    image.save(path)
    assert renderer.trim_table_image(path, padding=48)
    with Image.open(path) as trimmed:
        assert trimmed.size == (400, 201 + 48)
        assert trimmed.getpixel((30, 200)) != trimmed.getpixel((5, 240))  # the last row is still there
    assert not renderer.trim_table_image(path, padding=48)  # nothing left to cut

    # a table that reaches the bottom of the image is left alone
    full = str(tmp_path / "full.png")
    image = Image.new("RGB", (400, 300), "#ffffff")
    ImageDraw.Draw(image).rectangle((0, 40, 399, 299), fill="#2a3f5f")
    image.save(full)
    assert not renderer.trim_table_image(full)


def test_vienna_drawing_keeps_the_t_of_a_dna_sequence(tmp_path):
    """forgi turns T into U when it loads a sequence; the labels are set back to the letters of the code."""

    class Label:
        def __init__(self, text):
            self.text = text

        def get_text(self):
            return self.text

        def set_text(self, text):
            self.text = text

    class Axes:
        texts = [Label(letter) for letter in "GGUUACCU"] + [Label("s0"), Label("U")]

    instance = _instance("bio_vienna", "dna", ">hairpin\nGGTTACCU\n((....))", tmp_path)
    instance.preprocess_code()
    instance._restore_sequence_letters(Axes)
    assert "".join(label.text for label in Axes.texts[:8]) == "GGTTACCU"  # the U of the code stays a U
    assert [label.text for label in Axes.texts[8:]] == ["s0", "U"]
