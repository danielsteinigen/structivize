# Structivize

A modular Python rendering toolkit for generating structured visualizations from code in specific formal representation languages (FRL), comprising several tools in multiple domains.

## Features
- 🧩 Multiple domain renderers (biology, chemistry, electronics, business, and more)
- 🌐 Structured diagrams from domain-specific code in 40+ formal representation languages (FRLs)
- 🧰 Large toolset with 50+ rendering backends and utilities
- 🛠️ Pluggable tools per renderer with configurable settings
- 📊 Node/component statistics per rendered diagram
- 🖼️ Output formats: PNG, SVG, and PDF
- 🚀 CLI for single-file rendering and quick experimentation
- 🧪 Python API for programmatic rendering and integration

## Installation

### Installation with Setup Script
ℹ️ **Note: Please review the setup script before running** 

This script will install system packages, configure tools, and modify your environment. It's recommended to examine setup scripts before executing them, particularly when working in sensitive or production setups. Use responsibly and adjust commands as needed for your system.

```bash
chmod +x setup.sh && ./setup.sh
```

### Manual installation
#### Create virtual Python environment e.g. using uv
```
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv --python 3.11
source .venv/bin/activate
```

#### Install NVM and Node.js (v22.14.0)
```
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.2/install.sh | bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh"
nvm install 22
```

#### Run make script
ℹ️ **Note: Please review the Makefile before running** 

This script will install system packages, configure tools, and modify your environment. It's recommended to examine setup scripts before executing them, particularly when working in sensitive or production setups. Use responsibly and adjust commands as needed for your system.

```bash
make setup
```

`make setup` can be run again after an interrupted or partial run: lines are added to `~/.bashrc` only once and repositories that are already cloned are kept. Open a new shell afterwards (or `source ~/.bashrc`) so that `TOOL_PATH` and the other variables are set.

On Ubuntu 23.10 and newer, unprivileged user namespaces are restricted, and the headless Chromium that Mermaid CLI starts fails with a sandbox error. `make setup` detects this and writes a Puppeteer configuration that starts Chromium without its sandbox (`make puppeteer-config` does only this step). The Mermaid renderer uses the file named by the environment variable `MMDC_PUPPETEER_CONFIG`.

### Install structivize package only (not recommended)

This will install the package with all additional Python libraries. Please note that many renderers require additional JavaScript or CLI-Tools, that are only installed when executing the Makefile (see above).

```bash
uv pip install -e ".[all]"
```

Install from local repo:
```bash
uv pip install -r requirements.txt
```

### using docker
#### install docker
Official install docs: https://docs.docker.com/get-docker/

Ubuntu/Debian quick install:
```
sudo apt-get install docker.io
sudo usermod -aG docker ${USER}
```
#### build docker image
```bash
docker build -t structivize:latest -f dockerfile .
docker run -it --rm -v $(pwd):/workspace structivize:latest
```

The image includes the system and rendering tool dependencies from the setup script and Makefile, so you do not need to run `setup.sh` or `make setup` inside the container.

## Usage

### CLI
Render a single file with a specific renderer:
```bash
structivize --renderer bio_fasta --code examples/code/biology/bio_fasta/sample_bio_fasta.txt
```

Choose output settings:
```bash
structivize --renderer bio_fasta --code examples/code/biology/bio_fasta/sample_bio_fasta.txt --format png --output output/plc_example
```

Choose a specific tool (for renderers that offer multiple tools):
```bash
structivize --renderer bio_fasta --code examples/code/biology/bio_fasta/sample_bio_fasta.txt --tool logomaker
```

Override tool settings (JSON values supported):
```bash
structivize --renderer bio_fasta --code examples/code/biology/bio_fasta/sample_bio_fasta.txt \
  --tool logomaker \
  --tool-config logomaker.color_scheme="classic" \
  --tool-config logomaker.show_spines=true
```

### Python API
Import a renderer directly:
```python
from structivize.renderers.biology.renderer_bio_fasta import RendererBioFasta

renderer = RendererBioFasta(code_path="examples/code/biology/bio_fasta/sample_bio_fasta.txt")
result = renderer.render(tool="logomaker")
print(result.success, result.path_image)
```

Use the registry:
```python
from structivize.renderer import Renderer

renderer = Renderer.from_dict(
    renderer="bio_fasta",
    code_path="examples/code/biology/bio_fasta/sample_bio_fasta.txt",
    output_base_path="output/bio_fasta_example",
    output_format="png",
    tool_configs={"logomaker": {"color_scheme": "classic", "show_spines": True}},
)
result = renderer.render(tool="logomaker")
print(result.success, result.path_image)
```
## Diagram Categories & FRLs
### Overview
Domains covered by the Dataset with image categories and the corresponding [FRLs] in square brackets.
<table>
  <thead>
    <tr>
      <th><strong>Domain</strong></th>
      <th><strong>Image Categories [with FRLs]</strong></th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Electrical &amp; Computer Engineering</td>
      <td>Electrical Circuit [SPICE Netlist, CircuiTikZ]; Digital Hardware Design [Very High Speed Integrated Circuit Hardware Description Language (VHDL), Verilog, Yosys]; Programmable Logic Controller (PLC) [Instruction List]; Quantum Circuit [Open Quantum Assembly Language (OpenQASM) 2, Quirk]; Propositional Logic [Boolean expressions, Logical symbols]</td>
    </tr>
    <tr>
      <td>Computer Science &amp; AI</td>
      <td>Deep Learning Architecture [Open Neural Network Exchange (ONNX) Graph, Keras Configuration, Protocol Buffers (ProtoBuf)]; Graph [GraphML, Graph Modeling Language (GML)]; Knowledge Graph [Resource Description Framework (RDF), Web Ontology Language (OWL), both in XML, Turtle format]</td>
    </tr>
    <tr>
      <td>Software Engineering &amp; System Modeling</td>
      <td>Unified Modeling Language (UML) &amp; Systems Modeling Lang. (SysML): Class Diagram, Sequence Diagram, Activity Diagram, Component Diagram, Use Case Diagram [PlantUML, Mermaid]; State Chart [State Chart XML (SCXML)]; Entity-Relationship (ER) Model [Database Markup Language (DBML), Prisma Schema Language (PSL), Data Definition Language (DDL)]</td>
    </tr>
    <tr>
      <td>Biology</td>
      <td>DNA Sequence [FASTA, Vienna RNA dot-bracket notation]; Phylogenetic Tree [Newick, PhyloXML]; Metabolic Pathway Diagram [Systems Biology Markup Language (SBML), Biological Pathway Exchange (BioPax)]</td>
    </tr>
    <tr>
      <td>Chemistry</td>
      <td>Chemical Structures &amp; Molecules [Simplified Molecular Input Line Entry System (SMILES), SMILES arbitrary target specification (SMARTS), SMARTS Reactions, Protein Data Bank (PDB) format, Chemical Markup Language (CML)]</td>
    </tr>
    <tr>
      <td>Business &amp; Process Management</td>
      <td>Business Process Model [Business Process Model and Notation (BPMN), PlantUML, Mermaid, DOT, D2]; Gantt Diagram [PlantUML, Mermaid]; Mind Map [Mermaid, PlantUML, Markmap]; Charts &amp; Tables [Plotly json]</td>
    </tr>
    <tr>
      <td>Games &amp; Music</td>
      <td>Chess Board [Forsyth-Edwards-Notation (FEN), Portable Game Notation (PGN)]; Musical Notation [ABC, LilyPond, MusicXML]</td>
    </tr>
    <tr>
      <td>Geography</td>
      <td>Geographical map [GeoJSON]</td>
    </tr>
  </tbody>
</table>

### Examples

<table style="width: 100%; table-layout: fixed;">
  <colgroup>
    <col style="width: 220px;" />
    <col style="width: 320px;" />
    <col style="width: auto;" />
  </colgroup>
  <thead>
    <tr>
      <th>Diagram type &amp; FRL</th>
      <th style="width: 320px;">Image</th>
      <th>Code</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Molecular structure<br>FRL: SMILES (Open Babel)</td>
      <td><img src="examples/images/chemistry/sample_chem_smiles_obabel.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>CN1C=NC2=C1C(=O)N(C(=O)N2C)C</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>RNA secondary structure<br>FRL: Vienna (forgi)</td>
      <td><img src="examples/images/biology/bio_vienna_forgi.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>&gt;synthetic_gene
      ATGCGTACGTTGACGTTAGCGTACGTAGCTAGCTAGCGT
      (((.....(((...))).....(((...))).....)))</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Sequence logo<br>FRL: FASTA (logomaker)</td>
      <td><img src="examples/images/biology/bio_fasta_logomaker.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>&gt;CRISPR_TARGET_0001
      GAGTCCGAGCAGAAGAAGAAG
      &gt;CRISPR_TARGET_0002
      TGGCTCGTACGATCGAGGTTG
      &gt;CRISPR_TARGET_0003
      CTTCTTCTTCTGCTCGGACTC
      &gt;CRISPR_TARGET_0004
      CAACCTCGATCGTACGAGCCA</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Phylogenetic tree<br>FRL: Newick</td>
      <td><img src="examples/images/biology/sample_bio_newick_biopython.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>((Theropoda:150,(Sauropodomorpha:135,((Stegosauria:100,Ankylosauria:95):80,(Ceratopsia:90,Hadrosauridae:85):75):70):120):160,((Pterosauria:200,((Crocodylomorpha:180,Ornithischia:140):110):100):170,((Ichthyosauria:250,Plesiosauria:245):220,Testudines:210):200):180):250;</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Circuit schematic<br>FRL: SPICE (netlistsvg)</td>
      <td><img src="examples/images/electronics/sample_circuit_spice_netlistsvg.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>* Bandpass Filter
      Vin 1 0 AC 1
      C1 1 2 0.0001m
      L1 2 3 1
      R1 3 0 100</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>HDL circuit<br>FRL: Verilog (Yosys)</td>
      <td><img src="examples/images/electronics/sample_hdl_verilog_yosys.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>module up_counter_4bit(
      input clk,
      input rst,
      input en,
      output reg [3:0] count
    );
      always @(posedge clk) begin
        if (rst)
          count <= 4'b0000;
        else if (en)
          count <= count + 1;
      end
    endmodule</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Quantum circuit<br>FRL: OpenQASM 2 (Qiskit)</td>
      <td><img src="examples/images/electronics/sample_quantum_qasm_2_qiskit.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>OPENQASM 2.0;
      include "qelib1.inc";
      qreg q[2];
      creg c[2];
      h q[0];
      cx q[0],q[1];
      measure q[0] -> c[0];
      measure q[1] -> c[1];</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Logic expression<br>FRL: Boolean (schemdraw)</td>
      <td><img src="examples/images/electronics/sample_logic_bool_schemdraw.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>(((A and B) and (not C)) or (D xor E)) and (not F)</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Musical notation<br>FRL: ABC (LilyPond)</td>
      <td><img src="examples/images/culture/sample_music_abc_lilypond.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>X:1
      T:12 Bar Blues in C
      M:4/4
      L:1/4
      K:C
      | C E G A | C E G A | C E G A | C E G A |
      | F A C D | F A C D | C E G A | C E G A |
      | G B D E | F A C D | C E G A | G B D E |</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Chess position<br>FRL: FEN</td>
      <td><img src="examples/images/culture/sample_chess_fen_chess.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>2rq1rk1/1b2b1pp/p3p3/1p1pPp2/3P1P2/2NBB3/PPP3PP/2KR3R w - - 0 1</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Activity diagram<br>FRL: Mermaid</td>
      <td><img src="examples/images/modeling/sample_mermaid_activity_mermaid.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>flowchart TD
      A[Receive Customer Order] --> B[Check Inventory]
      B -->|In Stock| C[Process Payment]
      B -->|Out of Stock| D[Notify Customer &amp; Backorder]
      D --> E[Wait for Inventory]
      E --> B
      C --> F{Payment Successful?}
      F -->|Yes| G[Prepare Order for Shipping]
      F -->|No| H[Notify Customer of Payment Failure]
      G --> I[Ship Order]
      I --> J[Order Complete]</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Database schema<br>FRL: DBML</td>
      <td><img src="examples/images/datastructure/sample_db_dbml_dbml_renderer.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>Table SensorType {
      id int [pk, increment]
      name varchar(100)
      unit varchar(50)
      description varchar(255)
    }
    Table Location {
      id int [pk, increment]
      name varchar(100)
      latitude decimal(9,6)
      longitude decimal(9,6)
      description varchar(255)
    }
    Table Sensor {
      id int [pk, increment]
      sensor_type_id int [ref: &gt; SensorType.id]
      location_id int [ref: &gt; Location.id]
      serial_number varchar(100)
      install_date date
      status varchar(50)
    }
    Table Measurement {
      id int [pk, increment]
      sensor_id int [ref: &gt; Sensor.id]
      measured_at datetime
      value decimal(12,4)
    }</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Class diagram<br>FRL: PlantUML</td>
      <td><img src="examples/images/modeling/sample_plantuml_class.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>@startuml class_44_4_1
    class Patient {
      +patientId: String
      +name: String
      +dateOfBirth: Date
    }
    class Doctor {
      +doctorId: String
      +name: String
      +specialty: String
    }
    class Appointment {
      +appointmentId: String
      +date: Date
      +time: String
    }
    class Prescription {
      +prescriptionId: String
      +medication: String
      +dosage: String
      +instructions: String
    }
    Patient "1" -- "0..*" Appointment : books >
    Appointment "1" -- "1" Doctor : with >
    Appointment "1" *-- "0..*" Prescription : results in >
    @enduml</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Sequence diagram<br>FRL: PlantUML</td>
      <td><img src="examples/images/modeling/sample_plantuml_sequence.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>@startuml sequence_602_4_1
      skinparam dpi 300
      actor Ecologist
      participant SensorDevice
      participant MonitoringSystem
      participant DataRepository
      SensorDevice -> MonitoringSystem: detectChange(event)
      MonitoringSystem -> DataRepository: storeEvent(event)
      DataRepository --> MonitoringSystem: eventStored(confirmation)
      MonitoringSystem -> Ecologist: sendAlert(event)
      Ecologist --> MonitoringSystem: acknowledgeAlert()
      @enduml</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Mindmap<br>FRL: Mermaid</td>
      <td><img src="examples/images/modeling/sample_mermaid_mindmap_mermaid.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>mindmap
  root((Sustainable Ecosystems))
    Ecosystem Components
      Producers
      Consumers
      Decomposers
      Abiotic Factors
    Biodiversity
      Genetic Diversity
      Species Diversity
      Ecosystem Diversity
      Importance of Biodiversity
    Human Impact
      Pollution
      Habitat Destruction
      Overexploitation
      Climate Change
    Conservation Strategies
      Protected Areas
      Restoration Ecology
      Legislation &amp; Policy
      Community Involvement
    Sustainable Practices
      Renewable Energy
      Sustainable Agriculture
      Waste Reduction
      Water Conservation</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Component diagram<br>FRL: PlantUML</td>
      <td><img src="examples/images/modeling/sample_plantuml_component.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>@startuml component_1823_4_1
skinparam dpi 300
package "Healthcare Management System" {
  [Patient Management] as PM
  [Appointment Scheduling] as AS
  [Authentication Service] as Auth
  [Medical Record Service] as MRS
  [Database] as DB
  PM --> Auth : "Verify Identity"
  PM --> MRS : "Request Medical Records"
  PM --> AS : "Schedule Appointment"
  AS --> Auth : "Validate User"
  AS --> DB : "Store Appointment Data"
  MRS --> Auth : "Check Access Rights"
  MRS --> DB : "Read/Write Medical Records"
  Auth --> DB : "User Credentials"
}
@enduml</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>State machine<br>FRL: SCXML</td>
      <td><img src="examples/images/modeling/sample_state_scxml_smcat_dot.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>&lt;?xml version="1.0" encoding="UTF-8"?&gt;
&lt;scxml xmlns="http://www.w3.org/2005/07/scxml" version="1.0" initial="document_submission"&gt;
  &lt;state id="document_submission"&gt;
    &lt;transition event="submit_documents" target="verification"/&gt;
  &lt;/state&gt;
  &lt;state id="verification"&gt;
    &lt;transition event="verification_passed" target="orientation_scheduling"/&gt;
    &lt;transition event="verification_failed" target="verification_failed"/&gt;
  &lt;/state&gt;
  &lt;state id="verification_failed"&gt;
    &lt;transition event="resubmit_documents" target="document_submission"/&gt;
    &lt;transition event="reject_candidate" target="rejected"/&gt;
  &lt;/state&gt;
  &lt;state id="orientation_scheduling"&gt;
    &lt;transition event="schedule_orientation" target="orientation"/&gt;
  &lt;/state&gt;
  &lt;state id="orientation"&gt;
    &lt;transition event="attend_orientation" target="confirmation"/&gt;
  &lt;/state&gt;
  &lt;state id="confirmation"&gt;
    &lt;transition event="confirm_onboarding" target="onboarded"/&gt;
  &lt;/state&gt;
  &lt;final id="onboarded"/&gt;
  &lt;final id="rejected"/&gt;
&lt;/scxml&gt;</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Gantt chart<br>FRL: Mermaid</td>
      <td><img src="examples/images/modeling/sample_mermaid_gantt_mermaid.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>gantt
      title Resource Allocation Software Implementation Schedule
      dateFormat  YYYY-MM-DD
      section Planning
      Requirements Gathering      :done,    req, 2024-07-01, 7d
      Process Mapping             :done,    map, after req, 4d
      section Design
      System Design               :active,  des, after map, 6d
      Resource Plan Development   :         rpd, after des, 5d
      section Implementation
      Software Development        :         dev, after rpd, 10d
      User Training               :         train, after dev, 4d
      section Testing &amp; Launch
      System Testing              :         test, after dev, 5d
      Go-Live                     :         golive, after test, 2d</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Knowledge graph<br>FRL: RDF/Turtle (Graphviz)</td>
      <td><img src="examples/images/datastructure/sample_kg_rdf_ttl_graphviz.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>@prefix ex: &lt;http://example.org/ecology#&gt; .
    @prefix rdf: &lt;http://www.w3.org/1999/02/22-rdf-syntax-ns#&gt; .
    @prefix rdfs: &lt;http://www.w3.org/2000/01/rdf-schema#&gt; .
    ex:Species a rdfs:Class .
    ex:Habitat a rdfs:Class .
    ex:livesIn a rdf:Property ;
      rdfs:domain ex:Species ;
      rdfs:range ex:Habitat .
    ex:isEndangered a rdf:Property ;
      rdfs:domain ex:Species ;
      rdfs:range rdf:boolean .</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Charting<br>FRL: Plotly JSON</td>
      <td><img src="examples/images/charts/sample_charts_plotly_plotly.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>{
  "data": [
    {
      "type": "scatterpolar",
      "r": [
        75,
        60,
        45,
        80,
        65
      ],
      "theta": [
        "Carbon Footprint",
        "Water Usage",
        "Biodiversity Impact",
        "Waste Generation",
        "Energy Efficiency"
      ],
      "fill": "toself",
      "name": "Manufacturing",
      "line": {
        "color": "rgb(255, 0, 0)",
        "width": 2
      },
      "marker": {
        "size": 8
      }
    },
    {
      "type": "scatterpolar",
      "r": [
        45,
        80,
        70,
        50,
        90
      ],
      "theta": [
        "Carbon Footprint",
        "Water Usage",
        "Biodiversity Impact",
        "Waste Generation",
        "Energy Efficiency"
      ],
      "fill": "toself",
      "name": "Agriculture",
      "line": {
        "color": "rgb(0, 255, 0)",
        "width": 2
      },
      "marker": {
        "size": 8
      }
    },
    {
      "type": "scatterpolar",
      "r": [
        60,
        70,
        85,
        65,
        75
      ],
      "theta": [
        "Carbon Footprint",
        "Water Usage",
        "Biodiversity Impact",
        "Waste Generation",
        "Energy Efficiency"
      ],
      "fill": "toself",
      "name": "Technology",
      "line": {
        "color": "rgb(0, 0, 255)",
        "width": 2
      },
      "marker": {
        "size": 8
      }
    }
  ],
  "layout": {
    "polar": {
      "radialaxis": {
        "visible": true,
        "range": [
          0,
          100
        ],
        "tickmode": "linear",
        "tick0": 0,
        "dtick": 20
      },
      "angularaxis": {
        "direction": "clockwise",
        "period": 5
      }
    },
    "showlegend": true,
    "title": "Environmental Impact Assessment by Sector"
  }
}</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Table chart<br>FRL: Plotly JSON (Table)</td>
      <td><img src="examples/images/charts/sample_charts_plotly_table_plotly.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>{
  "data": [
    {
      "type": "table",
      "header": {
        "values": [
          "Route ID",
          "Vehicle Type",
          "Distance (km)",
          "Fuel Consumed (L)",
          "Fuel Efficiency (km/L)",
          "Driver Experience (years)",
          "Traffic Conditions"
        ],
        "align": "center",
        "line": {
          "width": 1,
          "color": "black"
        },
        "fill": {
          "color": "lightgrey"
        },
        "font": {
          "family": "Arial",
          "size": 12,
          "color": "black"
        }
      },
      "cells": {
        "values": [
          [
            "R001",
            "R002",
            "R003",
            "R004",
            "R005",
            "R006",
            "R007"
          ],
          [
            "Truck",
            "Van",
            "Truck",
            "Car",
            "Truck",
            "Van",
            "Car"
          ],
          [
            150,
            85,
            220,
            65,
            180,
            95,
            75
          ],
          [
            120,
            51,
            198,
            39,
            162,
            67,
            45
          ],
          [
            1.25,
            1.67,
            1.11,
            1.67,
            1.11,
            1.42,
            1.67
          ],
          [
            3,
            1,
            5,
            2,
            7,
            1,
            4
          ],
          [
            "Heavy",
            "Light",
            "Heavy",
            "Moderate",
            "Heavy",
            "Moderate",
            "Light"
          ]
        ],
        "align": "center",
        "line": {
          "color": "black",
          "width": 1
        },
        "font": {
          "family": "Arial",
          "size": 11,
          "color": [
            "black"
          ]
        }
      }
    }
  ],
  "layout": {
    "title": {
      "text": "Transportation Route Fuel Efficiency Analysis"
    },
    "margin": {
      "l": 50,
      "r": 50,
      "b": 50,
      "t": 50
    }
  }
}</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Neural network<br>FRL: Keras JSON</td>
      <td><img src="examples/images/modeling/sample_nn_keras_keras.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>{
      "module": "keras.src",
      "class_name": "Sequential",
      "config": {
        "name": "sequential",
        "trainable": true,
        "dtype": {
          "module": "keras",
          "class_name": "DTypePolicy",
          "config": {
            "name": "float32"
          },
          "registered_name": null
        },
        "layers": [
          {
            "module": "keras.layers",
            "class_name": "InputLayer",
            "config": {
              "batch_shape": [
                null,
                28,
                28,
                1
              ],
              "dtype": "float32",
              "sparse": false,
              "ragged": false,
              "name": "input_layer"
            },
            "registered_name": null
          },
          {
            "module": "keras.layers",
            "class_name": "Conv2D",
            "config": {
              "name": "conv2d",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "filters": 32,
              "kernel_size": [
                3,
                3
              ],
              "strides": [
                1,
                1
              ],
              "padding": "valid",
              "data_format": "channels_last",
              "dilation_rate": [
                1,
                1
              ],
              "groups": 1,
              "activation": "relu",
              "use_bias": true,
              "kernel_initializer": {
                "module": "keras.initializers",
                "class_name": "GlorotUniform",
                "config": {
                  "seed": null
                },
                "registered_name": null
              },
              "bias_initializer": {
                "module": "keras.initializers",
                "class_name": "Zeros",
                "config": {},
                "registered_name": null
              },
              "kernel_regularizer": null,
              "bias_regularizer": null,
              "activity_regularizer": null,
              "kernel_constraint": null,
              "bias_constraint": null
            },
            "registered_name": null,
            "build_config": {
              "input_shape": [
                null,
                28,
                28,
                1
              ]
            }
          },
          {
            "module": "keras.layers",
            "class_name": "MaxPooling2D",
            "config": {
              "name": "max_pooling2d",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "pool_size": [
                2,
                2
              ],
              "padding": "valid",
              "strides": [
                2,
                2
              ],
              "data_format": "channels_last"
            },
            "registered_name": null
          },
          {
            "module": "keras.layers",
            "class_name": "Dropout",
            "config": {
              "name": "dropout",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "rate": 0.25,
              "seed": null,
              "noise_shape": null
            },
            "registered_name": null
          },
          {
            "module": "keras.layers",
            "class_name": "Conv2D",
            "config": {
              "name": "conv2d_1",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "filters": 64,
              "kernel_size": [
                3,
                3
              ],
              "strides": [
                1,
                1
              ],
              "padding": "valid",
              "data_format": "channels_last",
              "dilation_rate": [
                1,
                1
              ],
              "groups": 1,
              "activation": "relu",
              "use_bias": true,
              "kernel_initializer": {
                "module": "keras.initializers",
                "class_name": "GlorotUniform",
                "config": {
                  "seed": null
                },
                "registered_name": null
              },
              "bias_initializer": {
                "module": "keras.initializers",
                "class_name": "Zeros",
                "config": {},
                "registered_name": null
              },
              "kernel_regularizer": null,
              "bias_regularizer": null,
              "activity_regularizer": null,
              "kernel_constraint": null,
              "bias_constraint": null
            },
            "registered_name": null,
            "build_config": {
              "input_shape": [
                null,
                13,
                13,
                32
              ]
            }
          },
          {
            "module": "keras.layers",
            "class_name": "MaxPooling2D",
            "config": {
              "name": "max_pooling2d_1",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "pool_size": [
                2,
                2
              ],
              "padding": "valid",
              "strides": [
                2,
                2
              ],
              "data_format": "channels_last"
            },
            "registered_name": null
          },
          {
            "module": "keras.layers",
            "class_name": "Dropout",
            "config": {
              "name": "dropout_1",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "rate": 0.25,
              "seed": null,
              "noise_shape": null
            },
            "registered_name": null
          },
          {
            "module": "keras.layers",
            "class_name": "Flatten",
            "config": {
              "name": "flatten",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "data_format": "channels_last"
            },
            "registered_name": null,
            "build_config": {
              "input_shape": [
                null,
                5,
                5,
                64
              ]
            }
          },
          {
            "module": "keras.layers",
            "class_name": "Dense",
            "config": {
              "name": "dense",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "units": 256,
              "activation": "relu",
              "use_bias": true,
              "kernel_initializer": {
                "module": "keras.initializers",
                "class_name": "GlorotUniform",
                "config": {
                  "seed": null
                },
                "registered_name": null
              },
              "bias_initializer": {
                "module": "keras.initializers",
                "class_name": "Zeros",
                "config": {},
                "registered_name": null
              },
              "kernel_regularizer": null,
              "bias_regularizer": null,
              "activity_regularizer": null,
              "kernel_constraint": null,
              "bias_constraint": null
            },
            "registered_name": null,
            "build_config": {
              "input_shape": [
                null,
                1600
              ]
            }
          },
          {
            "module": "keras.layers",
            "class_name": "Dense",
            "config": {
              "name": "dense_1",
              "trainable": true,
              "dtype": {
                "module": "keras",
                "class_name": "DTypePolicy",
                "config": {
                  "name": "float32"
                },
                "registered_name": null
              },
              "units": 10,
              "activation": "softmax",
              "use_bias": true,
              "kernel_initializer": {
                "module": "keras.initializers",
                "class_name": "GlorotUniform",
                "config": {
                  "seed": null
                },
                "registered_name": null
              },
              "bias_initializer": {
                "module": "keras.initializers",
                "class_name": "Zeros",
                "config": {},
                "registered_name": null
              },
              "kernel_regularizer": null,
              "bias_regularizer": null,
              "kernel_constraint": null,
              "bias_constraint": null
            },
            "registered_name": null,
            "build_config": {
              "input_shape": [
                null,
                256
              ]
            }
          }
        ],
        "build_input_shape": [
          null,
          28,
          28,
          1
        ]
      },
      "registered_name": null,
      "build_config": {
        "input_shape": [
          null,
          28,
          28,
          1
        ]
      }
    }</code></pre></details>
      </td>
    </tr>
    <tr>
      <td>Geospatial polygon<br>FRL: GeoJSON (GeoPandas)</td>
      <td><img src="examples/images/charts/sample_charts_geojson_geopandas.png" width="360" /></td>
      <td>
        <details><summary>Code</summary><pre style="width: 100%; max-height: 220px; font-family: monospace; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word; overflow: auto; margin: 0;"><code>{ "type": "MultiPolygon", "coordinates": [ [ [ [ 7.194591, 53.245022 ], 
      [ 7.197472, 53.216624 ], 
      [ 7.198506, 53.200578 ], 
      [ 7.195405, 53.184998 ], 
      [ 7.188584, 53.167789 ], 
      [ 7.174425, 53.145775 ], 
      [ 7.171944, 53.137714 ], 
      [ 7.172668, 53.125751 ], 
      [ 7.176492, 53.119394 ], 
      [ 7.181349, 53.114175 ], 
      [ 7.18507, 53.105442 ], 
      [ 7.194372, 53.033844 ], 
      [ 7.192821, 52.998006 ], 
      [ 7.183623, 52.966122 ], 
      [ 7.161919, 52.932636 ], 
      [ 7.079857, 52.854424 ], 
      [ 7.072151, 52.841317 ], 
      [ 7.061977, 52.824012 ], 
      [ 7.053295, 52.790577 ], 
      [ 7.043993, 52.682625 ] ] ] ] }
      ...</code></pre></details>
  </tbody>
</table>


## Licensing and Third-Party Tools

This repository and toolkit are licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

**External Tools and Libraries**

This toolkit integrates and relies on several external tools and libraries. Please note:

  * These external tools and libraries (dependencies) are **used as-is** and are **not modified** by this toolkit.
  * Users must download and install these dependencies themselves.
  * **Each dependency has its own license** that applies independently.
  * **No warranty** is provided for the use of these external tools or libraries.

For a complete list of external tools and libraries, along with their licenses and links, see [Tools & Libraries License Information](tools_licenses.md).
