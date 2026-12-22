import re
from lxml import etree
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, Draw
from rdkit.Chem.Draw import rdMolDraw2D

from ...renderer import NodeType, Renderer, StatisticResponse
from ...utils import remove_files


@Renderer.register("chem_smarts")
class RendererChemSmarts(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "rdkit": {"size": (500, 500)},
    }

    def verify_code(self):
        return self._is_single_line()

    def _svg_contains_path(self, svg_path, target_class, target_d):
        parser = etree.XMLParser(remove_blank_text=True)
        tree = etree.parse(svg_path, parser)
        root = tree.getroot()

        # Look for all <path> elements
        for path in root.iter("{http://www.w3.org/2000/svg}path"):
            if path.get("class") == target_class and path.get("d") == target_d:
                return True
        return False

    def _render_rdkit(self):
        mol = Chem.MolFromSmarts(self._code)
        Draw.MolToFile(mol, f"{self.filepath_image}.svg", size=self.tool_config["size"])
        self._svg_save(path=self.filepath_image)

        target_d = """m 253.6,266.3 q 0,-3.3 0.7,-5.3 0.7,-2.1 1.7,-3.2 1,-1 2.5,-2.1 1,-0.8 1.6,-1.3 0.6,-0.6 1,-1.4 0.4,-0.8 0.4,-2.1 0,-1.6 -1.2,-2.7 -1.2,-1.2 -3.3,-1.2 -2.6,0 -5.8,1.1 l -0.5,-3.5 q 3,-1 6.2,-1 2.7,0 4.6,1 2,1 2.9,2.7 0.9,1.7 0.9,3.6 0,1.9 -0.5,3.2 -0.5,1.2 -1.2,2 -0.7,0.7 -2,1.6 -1.4,1.1 -2.3,2 -0.8,0.9 -1.4,2.5 -0.6,1.6 -0.6,4.1 h -3.7 m 0,2.6 h 3.7 v 3.5 h -3.7 v -3.5"""
        result = self._svg_contains_path(f"{self.filepath_image}.svg", "atom-0", target_d)

        if result:
            print("Remove Smarts image")
            remove_files(self.filepath_image, ["png", "pdf", "svg"])


def _hex_to_rgb(color: str):
    """'#RRGGBB' / '#RGB' -> (r, g, b) floats in 0..1."""
    color = color.strip().lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    if len(color) != 6:
        raise ValueError(f"Unsupported colour '{color}', expected '#RRGGBB'.")
    return tuple(int(color[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


@Renderer.register("chem_smarts_reaction")
class RendererChemSmartsReaction(Renderer):
    # Style options (all optional, the defaults reproduce the plain RDKit look):
    #   width, height             canvas size in px
    #   background_color          "#RRGGBB"
    #   bond_width                bond line width
    #   palette                   "default" | "bw" | "cdk" | "avalon" | "dark" (light atom colours for dark backgrounds)
    #   foreground_color          "#RRGGBB": draws everything (atoms, bonds, arrow, plus signs) in this one colour
    #   carbon_color              "#RRGGBB" colour of carbon (and of bonds between carbons)
    #   atom_colors               {"7": "#RRGGBB", ...} per-element overrides of the palette (key = atomic number)
    #   symbol_color              "#RRGGBB" colour of the reaction arrow and plus signs (default: black, light for dark palettes)
    #   multiple_bond_offset      distance between the lines of double/triple bonds (RDKit default 0.15)
    #   padding                   fraction of the canvas left empty around the drawing (RDKit default 0.05)
    #   component_padding         extra space around each molecule, i.e. around the plus signs / arrow (RDKit default 0.0)
    #   comic_mode                hand-drawn look
    #   explicit_methyl           draw terminal carbons as CH3
    #   highlight_by_reactant     colour product atoms by the reactant they come from. NOTE: RDKit then no longer
    #                             prints the atom-map numbers, so keep it off when the map numbers have to stay visible.
    DEFAULT_TOOL_CONFIGS = {
        "rdkit": {"width": 800, "height": 300, "background_color": "#FFFFFF", "bond_width": 2, "palette": "default"},
    }

    def _parse_reaction(self):
        with rdBase.BlockLogs():
            try:
                return AllChem.ReactionFromSmarts(self._code, useSmiles=True)
            except Exception:
                return None

    def verify_code(self):
        # "reactants>>products" or "reactants>agents>products"
        if not self._is_single_line() or self._code.count(">") != 2:
            return False
        # RDKit reads everything after a blank as the name of the molecule: in "A>>B + C" the product C is lost
        if re.search(r"\s", re.sub(r"\s*>\s*", ">", self._code.strip())):
            print("reaction refused: blanks inside the reaction (components are separated by '.', not by ' + ')")
            return False
        rxn = self._parse_reaction()
        return rxn is not None and rxn.GetNumReactantTemplates() >= 1 and rxn.GetNumProductTemplates() >= 1

    def statistics(self) -> StatisticResponse:
        rxn = self._parse_reaction()
        if rxn is None:
            return StatisticResponse()
        counts = {"reactants": rxn.GetNumReactantTemplates(), "products": rxn.GetNumProductTemplates()}
        if rxn.GetNumAgentTemplates():
            counts["agents"] = rxn.GetNumAgentTemplates()
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])

    def _apply_draw_options(self, opts):
        cfg = self.tool_config
        opts.bondLineWidth = cfg.get("bond_width", 2)
        if "multiple_bond_offset" in cfg:
            opts.multipleBondOffset = cfg["multiple_bond_offset"]
        if "padding" in cfg:
            opts.padding = cfg["padding"]
        if "component_padding" in cfg:
            opts.reagentPadding = cfg["component_padding"]
        opts.comicMode = cfg.get("comic_mode", False)
        opts.explicitMethyl = cfg.get("explicit_methyl", False)

        background = _hex_to_rgb(cfg.get("background_color", "#FFFFFF"))
        palette = cfg.get("palette", "default")
        if "foreground_color" in cfg:
            rdMolDraw2D.SetMonochromeMode(opts, _hex_to_rgb(cfg["foreground_color"]), background)
        elif palette == "dark":
            rdMolDraw2D.SetDarkMode(opts)  # light atom colours, light arrow / plus signs
        elif palette == "bw":
            opts.useBWAtomPalette()
        elif palette == "cdk":
            opts.useCDKAtomPalette()
        elif palette == "avalon":
            opts.useAvalonAtomPalette()
        elif palette != "default":
            raise ValueError(f"Unknown palette '{palette}'.")
        opts.setBackgroundColour(background)

        atom_colors = {int(num): _hex_to_rgb(color) for num, color in cfg.get("atom_colors", {}).items()}
        if "carbon_color" in cfg:
            atom_colors.setdefault(6, _hex_to_rgb(cfg["carbon_color"]))
        if atom_colors:
            opts.updateAtomPalette(atom_colors)
        if "symbol_color" in cfg:
            opts.setSymbolColour(_hex_to_rgb(cfg["symbol_color"]))

    SINGLE_ATOM_PADDING = 0.25

    # https://www.rdkit.org/docs/GettingStartedInPython.html#drawing-chemical-reactions
    def _render_rdkit(self):
        rxn = AllChem.ReactionFromSmarts(self._code, useSmiles=True)
        d2d = Draw.MolDraw2DCairo(self.tool_config.get("width", 800), self.tool_config.get("height", 300))
        self._apply_draw_options(d2d.drawOptions())
        templates = list(rxn.GetReactants()) + list(rxn.GetProducts()) + list(rxn.GetAgents())
        if all(template.GetNumAtoms() == 1 for template in templates):
            # nothing but single atoms: RDKit blows the labels up until they are cut off at the border
            d2d.drawOptions().padding = max(d2d.drawOptions().padding, self.SINGLE_ATOM_PADDING)
        d2d.DrawReaction(rxn, highlightByReactant=self.tool_config.get("highlight_by_reactant", False))
        d2d.FinishDrawing()
        png = d2d.GetDrawingText()
        with open(f"{self.filepath_image}.png", "wb+") as f:
            f.write(png)
        self._png_save(self.filepath_image)
