import re
from collections import defaultdict

import logomaker
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from logomaker.src.colors import get_color_dict
from Bio import SeqIO, motifs

from ...renderer import NodeType, Renderer, StatisticResponse


NUCLEOTIDES = set("ACGTUNRYKMSWBDHV-")
AMINO_ACIDS = set("ACDEFGHIKLMNPQRSTVWYBXZJUO*-")
NAME_MAX_CHARS = 42
WRAP_COLUMNS = 60
WRAP_COLUMNS_FLAT = 16
MIN_CONTRAST = 0.25


# Sequence alignment view (names + residues, optional sequence logo) and plain sequence logos
@Renderer.register("bio_fasta")
class RendererBioFasta(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        # alignment: every sequence as a labelled row (the names of the FASTA headers are visible), logo on top
        "alignment": {
            "color_scheme": "classic",
            "show_logo": True,
            "cell_style": "text",  # "text": coloured letters, "block": letters on coloured cells
            "bg_color": "#FFFFFF",
            "text_color": "#222222",
            "font_size": 13,
            "show_ruler": True,
            "stack_order": "big_on_top",
        },
        "logomaker": {
            "color_scheme": "classic",
            "show_spines": True,
            "stack_order": "big_on_top",
        },  # "flip_below": True, "shade_below": True},
        "weblogo": {"color_scheme": "base pairing", "show_axis": "YES", "error_bars": "YES"},
    }

    def preprocess_code(self) -> str:
        cleaned_lines = []
        for line in self._code.strip().splitlines():
            stripped = line.strip()
            if not stripped:
                continue  # skip empty lines
            if stripped.startswith((";", "!", "#")):
                continue  # skip comment lines
            cleaned_lines.append(stripped)
        self._code = "\n".join(cleaned_lines).strip()
        # a bare sequence without header line is valid input; it gets a technical header that is never drawn
        self._has_header = self._code.startswith(">")
        if self._code and not self._has_header:
            self._code = f">Sequence0\n{self._code}"

    def _records(self):
        """List of (name, sequence); sequences may be wrapped over several lines."""
        records = []
        for line in self._code.splitlines():
            if line.startswith(">"):
                records.append([line[1:].strip(), ""])
            elif records:
                records[-1][1] += line.strip()
            else:
                raise ValueError("Sequence data before the first header")
        return [(name, sequence) for name, sequence in records]

    def _is_fasta(self):
        try:
            records = self._records()
        except ValueError:
            return False
        if not records:
            return False
        for name, sequence in records:
            if (self._has_header and name == "") or sequence == "":
                return False
            residues = set(sequence.upper())
            if not (residues <= NUCLEOTIDES or residues <= AMINO_ACIDS):
                return False
            if not residues <= NUCLEOTIDES and sequence != sequence.upper() and sequence != sequence.lower():
                return False  # mixed-case words are prose, not residues (soft-masked nucleotides are fine)
        if not self._has_header:
            # without header only an unambiguous nucleotide sequence is accepted (plain words are not sequences)
            return len(records) == 1 and set(records[0][1].upper()) <= set("ACGTUN-") and len(records[0][1]) >= 4
        return True

    def _read_fasta(self):
        return [sequence.upper() for _, sequence in self._records()]

    def verify_code(self):
        return self._is_fasta() and len(self._code) < 1000

    @staticmethod
    def _luminance(color):
        red, green, blue = to_rgb(color)
        return 0.299 * red + 0.587 * green + 0.114 * blue

    def _residue_colors(self, sequences, scheme, bg_color="#FFFFFF", text_color="#222222"):
        chars = sorted(set("".join(sequences).upper()) - {"-", "*"})
        try:
            colors = get_color_dict(scheme, chars)
        except Exception:
            colors = get_color_dict("classic" if set(chars) <= NUCLEOTIDES else "chemistry", chars)
        colors = {char: tuple(float(value) for value in rgb) for char, rgb in colors.items()}
        # a residue colour close to the background (black T on a dark theme) would make the letter disappear
        background = self._luminance(bg_color)
        fallback = to_rgb(text_color)
        return {char: fallback if abs(self._luminance(rgb) - background) < MIN_CONTRAST else rgb for char, rgb in colors.items()}

    def _render_alignment(self):
        cfg = self.tool_config
        records = self._records()
        names = [name if len(name) <= NAME_MAX_CHARS else name[: NAME_MAX_CHARS - 1] + "…" for name, _ in records]
        if not self._has_header:
            names = [""]
        sequences = [sequence for _, sequence in records]
        length = max(len(sequence) for sequence in sequences)
        equal_length = len({len(sequence) for sequence in sequences}) == 1
        show_logo = bool(cfg.get("show_logo", True)) and len(sequences) >= 2 and equal_length and length <= WRAP_COLUMNS
        # without a logo the rows are wrapped earlier, otherwise one or two long rows give an extremely flat image
        wrap = WRAP_COLUMNS if show_logo else (WRAP_COLUMNS_FLAT if len(sequences) <= 3 else 2 * WRAP_COLUMNS_FLAT)
        columns = min(length, wrap)
        n_blocks = (length + columns - 1) // columns
        bg_color, text_color = cfg.get("bg_color", "#FFFFFF"), cfg.get("text_color", "#222222")
        colors = self._residue_colors(sequences, cfg.get("color_scheme", "classic"), bg_color, text_color)
        font_size = cfg.get("font_size", 13)
        block_style = cfg.get("cell_style", "text") == "block"

        cell, row_h, ruler_h, gap_h = 0.30, 0.36, 0.34, 0.30  # inches
        name_w = 0.25 + 0.112 * max(len(name) for name in names) * font_size / 13
        logo_h = 1.6 if show_logo else 0.0
        rows_per_block = len(sequences)
        block_h = ruler_h + rows_per_block * row_h
        grid_h = n_blocks * block_h + (n_blocks - 1) * gap_h
        width = name_w + columns * cell + 0.35
        height = 0.2 + logo_h + (0.25 if show_logo else 0.0) + grid_h + 0.2
        fig = plt.figure(figsize=(width, height), facecolor=bg_color)

        ax = fig.add_axes([name_w / width, 0.2 / height, columns * cell / width, grid_h / height])
        ax.set_facecolor(bg_color)
        ax.set_xlim(0, columns)
        ax.set_ylim(grid_h, 0)
        ax.axis("off")
        for block in range(n_blocks):
            top = block * (block_h + gap_h)
            start = block * columns
            if cfg.get("show_ruler", True):
                for pos in range(start, min(start + columns, length)):
                    if pos == start or (pos + 1) % 5 == 0:
                        ax.text(pos - start + 0.5, top + ruler_h * 0.55, str(pos + 1), ha="center", va="center", fontsize=font_size * 0.62, color=text_color)
            for row, (name, sequence) in enumerate(zip(names, sequences)):
                y = top + ruler_h + (row + 0.5) * row_h
                ax.text(-0.35, y, name, ha="right", va="center", fontsize=font_size * 0.85, color=text_color, clip_on=False)
                for pos in range(start, min(start + columns, len(sequence))):
                    residue = sequence[pos]
                    color = colors.get(residue.upper(), text_color)
                    x = pos - start
                    if block_style and residue.upper() in colors:
                        ax.add_patch(plt.Rectangle((x + 0.04, y - row_h * 0.44), 0.92, row_h * 0.88, facecolor=color, edgecolor="none"))
                        luminance = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2] if not isinstance(color, str) else 0.0
                        letter_color = "#000000" if luminance > 0.6 else "#FFFFFF"
                    else:
                        letter_color = color
                    ax.text(x + 0.5, y, residue, ha="center", va="center", fontsize=font_size, family="monospace", fontweight="bold", color=letter_color)

        if show_logo:
            ax_logo = fig.add_axes([name_w / width, (0.2 + grid_h + 0.25) / height, columns * cell / width, logo_h / height])
            ax_logo.set_facecolor(bg_color)
            matrix = logomaker.alignment_to_matrix([sequence.upper() for sequence in sequences])
            logomaker.Logo(matrix, ax=ax_logo, color_scheme=colors, stack_order=cfg.get("stack_order", "big_on_top"))
            ax_logo.set_xlim(-0.5, columns - 0.5)
            ax_logo.set_xticks([])
            ax_logo.set_ylabel("count", fontsize=font_size * 0.7, color=text_color)
            ax_logo.tick_params(axis="y", labelsize=font_size * 0.62, colors=text_color)
            for side in ["top", "right", "bottom"]:
                ax_logo.spines[side].set_visible(False)
            ax_logo.spines["left"].set_color(text_color)

        plt.savefig(f"{self.filepath_image}.png", dpi=200, facecolor=bg_color)
        plt.close(fig)
        self._png_save(self.filepath_image)

    def _render_logomaker(self):
        # mat_df = logomaker.get_example_matrix('ww_information_matrix', print_description=False)
        # mat_df = logomaker.sequence_to_matrix(self._code)

        # https://logomaker.readthedocs.io/en/latest/implementation.html
        mat_df = logomaker.alignment_to_matrix(self._read_fasta())
        logo = logomaker.Logo(
            mat_df,
            color_scheme=self.tool_config["color_scheme"],
            show_spines=self.tool_config["show_spines"],
            stack_order=self.tool_config["stack_order"],
        )
        plt.savefig(f"{self.filepath_image}.png")
        plt.close()
        self._png_save(self.filepath_image)

    def _render_weblogo(self):
        # BioPython Motifs:
        # sequences = [record.seq for record in SeqIO.parse(self._filepath_code, "fasta")]
        # motif = motifs.create(sequences)
        # motif.weblogo(f"{self.filepath_image}.png") # uses Berkeley weblogo service

        self._execute_process(
            commands=[
                "weblogo",
                "--color-scheme",
                self.tool_config["color_scheme"],
                "--show-yaxis",
                self.tool_config["show_axis"],
                "--show-xaxis",
                self.tool_config["show_axis"],
                "--errorbars",
                self.tool_config["error_bars"],
                "--format",
                "PDF",
                "-s",
                "large",
                "-P",
                "",
                "-f",
                self._filepath_code,
                "-o",
                f"{self.filepath_image}.pdf",
            ]
        )  # https://weblogo.threeplusone.com/manual.html
        self._pdf_save(self.filepath_image)

    def _cnt_sequences(self, code):
        cnt = 0
        lines = code.strip().splitlines()
        for i, line in enumerate(lines):
            if line.startswith(">"):
                cnt += 1
        return cnt

    def statistics(self) -> StatisticResponse:
        counts = defaultdict(int)
        counts["sequences"] = self._cnt_sequences(self._code)
        sequence = ""
        lines = self._code.strip().splitlines()
        for line in lines:
            if line.startswith(">"):
                continue
            if re.fullmatch(r"[().]+", line.strip()):
                continue
            sequence += line.strip()
        for char in sequence:
            if char.isalpha():
                counts[char.upper()] += 1
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])
