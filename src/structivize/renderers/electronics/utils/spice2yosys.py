import json
import re
import sys

from PySpice.Spice.Parser import SpiceParser

from ....utils import load_text


def parse_spice_line(line):
    line = line.strip()
    if line.startswith(("*", ".", ";")) or not line:
        return None
    tokens = re.split(r"\s+", line)
    print(tokens)
    return tokens


def parse_pyspice(code):
    code = f"* X\n{code}"
    parser = SpiceParser(source=code)
    circuit = parser.build_circuit()
    elements = []
    for element in circuit.elements:
        name = element.name
        pins = element.node_names
        value = str(element.format_spice_parameters())
        elements.append([name] + pins + [value if value else ""])

    return elements


def transistor_info(code):
    """Polarity and model name of the transistors: {NAME: ("npn" | "pnp" | "nmos" | "pmos", model)}.

    The polarity comes from the `.model` card of the model, otherwise from the model name."""
    models = {m.group(1).lower(): m.group(2).lower() for m in re.finditer(r"(?im)^\s*\.model\s+(\S+)\s+([A-Za-z]+)", code)}
    info = {}
    for line in code.splitlines():
        tokens = line.split()
        if not tokens or tokens[0][0].upper() not in "QM":
            continue
        kind = tokens[0][0].upper()
        rest = tokens[1 + (3 if kind == "Q" else 4) :]
        if kind == "Q" and len(rest) >= 2 and "=" not in rest[1] and (rest[0].isdigit() or rest[1].lower() in models):
            rest = rest[1:]  # four-node form: the substrate node precedes the model name
        model = rest[0] if rest and "=" not in rest[0] else ""
        model_type = models.get(model.lower(), "")
        if kind == "Q":
            polarity = "pnp" if model_type == "pnp" or (not model_type and "pnp" in model.lower()) else "npn"
        else:
            is_p = model_type.startswith("p") if model_type else bool(re.search(r"pmos|pch|pfet|^p", model.lower()))
            polarity = "pmos" if is_p else "nmos"
        info[tokens[0].upper()] = (polarity, model)
    return info


GROUND_NETS = {"0", "gnd"}


def convert_spice_to_yosys_json(spice_file, json_file, net_labels="all"):
    """net_labels: "all" = name flag at every net, "named" = only at nets with a non-numeric name, "none".
    The ground net always gets a ground symbol."""
    # with open(spice_file, 'r') as f:
    #     lines = f.readlines()

    cells = {}
    nets_found = set()

    code = load_text(spice_file)
    transistors = transistor_info(code)
    spyce_parse = parse_pyspice(code)
    for tokens in spyce_parse:
        # for line in lines:
        # tokens = parse_spice_line(line)
        if tokens is None:
            continue
        device = tokens[0]
        dev_type = device[0].upper()
        name = device

        if dev_type == "R":
            conns = {"A": tokens[1], "B": tokens[2]}
            cells[name] = {
                "type": "r_v",
                "connections": {},
                "port_directions": {"A": "input", "B": "output"},
                "attributes": {"value": tokens[3] if len(tokens) > 3 else ""},
            }
        elif dev_type == "C":
            conns = {"A": tokens[1], "B": tokens[2]}
            cells[name] = {
                "type": "c_v",
                "connections": {},
                "port_directions": {"A": "input", "B": "output"},
                "attributes": {"value": tokens[3] if len(tokens) > 3 else ""},
            }
        elif dev_type == "L" and tokens[0] != "LAMP":
            conns = {"A": tokens[1], "B": tokens[2]}
            cells[name] = {
                "type": "l_v",
                "connections": {},
                "port_directions": {"A": "input", "B": "output"},
                "attributes": {"value": tokens[3] if len(tokens) > 3 else ""},
            }
        elif dev_type == "D":
            conns = {"+": tokens[1], "-": tokens[2]}
            cells[name] = {
                "type": "d_v",
                "connections": {},
                "port_directions": {"+": "input", "-": "output"},
                "attributes": {"value": tokens[3] if len(tokens) > 3 else ""},
            }
        elif dev_type == "V":
            conns = {"+": tokens[1], "-": tokens[2]}
            cells[name] = {
                "type": "v",
                "connections": {},
                "attributes": {"value": f"{tokens[3] if len(tokens) > 3 else ''} {tokens[4] if len(tokens) > 4 else ''}"},
            }
        elif dev_type == "I":
            conns = {"+": tokens[1], "-": tokens[2]}
            cells[name] = {
                "type": "i",
                "connections": {},
                "attributes": {"value": f"{tokens[3] if len(tokens) > 3 else ''} {tokens[4] if len(tokens) > 4 else ''}"},
            }
        elif dev_type == "Q":
            polarity, model = transistors.get(name.upper(), ("npn", ""))
            if polarity == "pnp":
                # the pnp symbol has its emitter (arrow) on top
                conns = {"C": tokens[3], "B": tokens[2], "E": tokens[1]}
            else:
                conns = {"C": tokens[1], "B": tokens[2], "E": tokens[3]}
            cells[name] = {
                "type": f"q_{polarity}",
                "connections": {},
                "port_directions": {"C": "input", "B": "input", "E": "output"},
                "attributes": {"value": model},
            }
        elif dev_type == "M":
            polarity, model = transistors.get(name.upper(), ("nmos", ""))
            conns = {"D": tokens[1], "G": tokens[2], "S": tokens[3]}
            directions = {"D": "input", "G": "input", "S": "output"} if polarity == "nmos" else {"S": "input", "G": "input", "D": "output"}
            cells[name] = {"type": f"m_{polarity}", "connections": {}, "port_directions": directions, "attributes": {"value": model}}
        # TODO: add S

        else:
            # print(f"Type not found: {dev_type}")
            conns = {"in0": tokens[1], "out0": tokens[2]}  # in0, in1, out0, out1 TODO: check if this component has more pins
            cells[name] = {"type": "generic", "connections": {}, "port_directions": {"in0": "input", "out0": "output"}}

        for net in conns.values():
            nets_found.add(net)
        cells[name]["connections"] = conns

    # ground symbol and net name flags (netlistsvg itself does not draw net names)
    used = {name.lower() for name in cells}
    for net in sorted(nets_found):
        if net.lower() in GROUND_NETS:
            cell = {"type": "gnd", "connections": {"A": net}, "port_directions": {"A": "input"}, "attributes": {"name": net}}
        elif net_labels == "all" or (net_labels == "named" and not net.isdigit()):
            cell = {"type": "netlabel", "connections": {"A": net}, "port_directions": {"A": "input"}, "attributes": {"name": net}}
        else:
            continue
        key = f"net_{net}"
        while key.lower() in used:
            key += "_"
        used.add(key.lower())
        cells[key] = cell

    nets_found = sorted(nets_found)
    net_to_id = {net: idx for idx, net in enumerate(nets_found)}

    for cell in cells.values():
        for pin, netname in cell["connections"].items():
            cell["connections"][pin] = [net_to_id[netname]]

    yosys_json = {"modules": {"top": {"cells": cells, "netnames": {net: {"bits": [idx]} for net, idx in net_to_id.items()}}}}

    with open(json_file, "w") as f:
        json.dump(yosys_json, f, indent=2)

    print(f"✅ JSON saved to {json_file}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python spice2yosysjson.py <input.spice> <output.json>")
        sys.exit(1)
    convert_spice_to_yosys_json(sys.argv[1], sys.argv[2])
