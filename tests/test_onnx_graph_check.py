"""The ONNX renderer refuses models that netron would draw with floating or unconnected boxes."""

from structivize.renderers.modeling.renderer_nn_onnx import graph_problems

CHAIN = """
ir_version: 7
graph {
  node { input: "x" input: "w" output: "h" name: "fc" op_type: "Gemm" }
  node { input: "h" output: "y" op_type: "Relu" }
  input { name: "x" type { tensor_type { elem_type: 1 shape { dim { dim_value: 1 } dim { dim_value: 4 } } } } }
  %s
  output { name: "y" }
}
"""


def test_connected_chain_is_accepted():
    # "w" is read but never declared: netron does not draw it, so it is tolerated
    assert graph_problems(CHAIN % "") == []


def test_initializer_is_not_an_unused_input():
    weights = 'initializer { name: "w" dims: 2 data_type: 1 float_data: [0.5, 0.5] }'
    assert graph_problems(CHAIN % weights) == []


def test_unused_graph_input_is_refused():
    problems = graph_problems(CHAIN % 'input { name: "bias" }')
    assert "unused graph input" in problems


def test_unconnected_nodes_are_refused():
    code = CHAIN % 'node { input: "elsewhere" output: "z" op_type: "Relu" }'
    problems = graph_problems(code)
    assert "unconnected parts" in problems and "dead-end node" in problems


def test_missing_output_and_broken_syntax_are_refused():
    assert "no graph output" in graph_problems(CHAIN.replace('output { name: "y" }', "") % "")
    assert graph_problems("graph { node { op_type: ")[0].startswith("syntax")
    assert graph_problems("just some text")
    assert graph_problems("ir_version: 7") == ["no graph"]
