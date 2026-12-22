import re
from collections import defaultdict

import qiskit.qasm2
import qiskit.qasm3
from cirq.contrib.qasm_import import circuit_from_qasm
from cirq.contrib.qcircuit import circuit_to_latex_using_qcircuit
from matplotlib import pyplot as plt

from ...renderer import NodeType, Renderer, StatisticResponse
from .renderer_quantum_qcircuit import RendererQuantumQcircuit


@Renderer.register("quantum_qasm2")
class RendererQuantumQasm2(RendererQuantumQcircuit):
    DEFAULT_TOOL_CONFIGS = {
        "qiskit": {"style": "iqp", "initial_state": True, "justify": "left"},
        "cirq": {},
    }
    FILE_EXT = "qasm"

    def verify_code(self):
        if len(self._code.splitlines()) >= 40:
            return False
        try:
            return len(qiskit.qasm2.loads(self._code).data) > 0
        except Exception as error:
            print(f"Invalid OpenQASM 2 program: {error}")
            return False

    def preprocess_code(self):
        if "include" not in self._code.lower():
            self._code = f'include "qelib1.inc";\n{self._code}'
        if "openqasm" not in self._code.lower():
            self._code = f"OPENQASM 2.0;\n{self._code}"
        self._code = self._code.strip()

    # https://docs.quantum.ibm.com/guides/interoperate-qiskit-qasm2
    def _render_qiskit(self):
        qc = qiskit.qasm2.loads(self._code)
        qc.draw(
            output="mpl",
            style=self.tool_config["style"],
            # plot_barriers=True,
            justify=self.tool_config["justify"],
            initial_state=self.tool_config["initial_state"],
            filename=f"{self.filepath_image}.png",
        )
        # fig = qc.draw(output="mpl")
        # fig.savefig(f"{self.filepath_image}.png", dpi=300, bbox_inches="tight")
        # plt.close(fig)
        self._png_save(self.filepath_image)
        del qc

    def _render_cirq(self):
        qc = circuit_from_qasm(self._code)
        tex = circuit_to_latex_using_qcircuit(qc)
        self._create_latex(tex, self.filepath_image)

    def statistics(self) -> StatisticResponse:
        gate_map = {
            "cx": "controlled X gates",
            "cz": "controlled Z gates",
            "cy": "controlled Y gates",
            "h": "H gates",
            "x": "X gates",
            "z": "Z gates",
            "y": "Y gates",
            "measure": "measurements",
            "reset": "resets",
        }
        counts = defaultdict(int)
        try:
            # count the operations of the parsed circuit: a gate applied to a whole register is drawn once per qubit
            for gate, count in qiskit.qasm2.loads(self._code).count_ops().items():
                if gate in gate_map:
                    counts[gate_map[gate]] += count
            return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])
        except Exception:
            counts = defaultdict(int)
        lines = self._code.strip().splitlines()
        gate_pattern = re.compile(r"^\s*([a-z][a-z0-9_]*)\s")  # starts with gate name
        for line in lines:
            line = line.strip()
            if not line or line.startswith("//") or line.startswith("OPENQASM") or line.startswith("include"):
                continue
            match = gate_pattern.match(line)
            if match:
                gate = match.group(1)
                if gate in gate_map:
                    gate_ = gate_map[gate]
                    counts[gate_] += 1
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])


@Renderer.register("quantum_qasm3")
class RendererQuantumQasm3(RendererQuantumQcircuit):
    DEFAULT_TOOL_CONFIGS = {
        "qiskit": {},
    }
    FILE_EXT = "qasm"

    # https://docs.quantum.ibm.com/guides/interoperate-qiskit-qasm3
    def _render_qiskit(self):
        qc = qiskit.qasm3.loads(self._code)
        qc.draw(output="mpl", filename=f"{self.filepath_image}.png")
        self._png_save(self.filepath_image)
