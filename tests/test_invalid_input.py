"""Renderers must reject input that is not valid code instead of drawing an empty or misleading image.

Every renderer used for dataset generation is fed text that is clearly not code of its language. The renderer must
refuse it: either when it is created (empty code) or by an unsuccessful render.
"""

import pytest

import structivize.renderers  # noqa: F401  registers all renderers
from structivize.renderer import Renderer

# renderer name -> category passed by the dataset pipeline
DATASET_RENDERERS = {
    "bio_fasta": "dna",
    "bio_newick": "tree",
    "bio_vienna": "dna",
    "biz_bpmn": "bpmn",
    "charts_plotly": "chart",
    "chem_smarts_reaction": "mol",
    "chem_smiles": "mol",
    "chess_fen": "chess",
    "circuit_spice": "circuit",
    "db_dbml": "sql",
    "hdl_verilog": "hdl",
    "kg_xml": "kg",
    "logic": "logic",
    "model_mermaid": "gantt",
    "model_plantuml": "class",
    "music_abc": "music",
    "nn_onnx": "neural",
    "quantum_qasm2": "quantum",
}

GARBAGE = {
    "empty": "",
    "whitespace": "  \n\t\n",
    "prose": "I'm sorry, but I cannot generate this diagram. Here is an explanation of the topic instead.",
    "symbols": "}{ <<>> ;; == @@ %% ]] [[ (( ** ##",
}

cases = [(name, category, key) for name, category in DATASET_RENDERERS.items() for key in GARBAGE]


@pytest.mark.parametrize("renderer_name,category,garbage", cases, ids=[f"{name}-{key}" for name, _, key in cases])
def test_renderer_rejects_garbage(renderer_name, category, garbage, tmp_path):
    try:
        renderer = Renderer.from_dict(
            renderer=renderer_name, code=GARBAGE[garbage], output_base_path=str(tmp_path / "out"), category=category
        )
    except ValueError:
        return  # empty code is refused when the renderer is created
    response = renderer.render()
    assert not response.success, f"{renderer_name} rendered {garbage!r} input"
