import re
from collections import defaultdict
from html import escape

import chess
import chess.svg

from ...renderer import NodeType, Renderer, StatisticResponse


@Renderer.register("chess_fen")
class RendererChessFen(Renderer):
    DEFAULT_TOOL_CONFIGS = {
        "chess": {
            "flipped": False,
            "coordinates": True,
            "square_light": "#ffce9e",
            "square_dark": "#d18b47",
            "margin_color": "#212121",
            "coord_color": "#e5e5e5",
            # caption below the board with the game state of the FEN that the board itself does not show:
            # "full" = side to move, move number, halfmove clock, castling rights, en passant square; "turn"; "none"
            "show_state": "full",
        }
    }

    def preprocess_code(self):
        self._clean_code_lines("/")
        self._code = self._code.strip()

    # position defects that make the drawn board meaningless; castling/en-passant/check flags are not visible and tolerated
    INVALID_STATUS = (
        chess.STATUS_EMPTY
        | chess.STATUS_NO_WHITE_KING
        | chess.STATUS_NO_BLACK_KING
        | chess.STATUS_TOO_MANY_KINGS
        | chess.STATUS_TOO_MANY_WHITE_PAWNS
        | chess.STATUS_TOO_MANY_BLACK_PAWNS
        | chess.STATUS_PAWNS_ON_BACKRANK
        | chess.STATUS_TOO_MANY_WHITE_PIECES
        | chess.STATUS_TOO_MANY_BLACK_PIECES
    )

    def verify_code(self):
        if not (self._is_single_line() and "/" in self._code):
            return False
        try:
            board = chess.Board(self._code)
        except ValueError:
            return False
        return not (board.status() & self.INVALID_STATUS)

    def _render_chess(self):
        board = chess.Board(self._code)
        custom_colors = {
            "square light": self.tool_config["square_light"],
            "square dark": self.tool_config["square_dark"],
            "margin": self.tool_config.get("margin_color", "#FFFFFF"),
            "coord": self.tool_config.get("coord_color", "#000000"),
        }
        svg_code = chess.svg.board(
            board,
            colors=custom_colors,
            coordinates=self.tool_config.get("coordinates", True),
            # flipped: the board is seen from Black's side (rank 8 at the bottom)
            orientation=chess.BLACK if self.tool_config.get("flipped", False) else chess.WHITE,
        )
        svg_code = self._add_state_caption(svg_code)
        self._svg_save(path=self.filepath_image, svg_code=svg_code)

    def _state_lines(self) -> list:
        """Caption lines for the FEN fields after the piece placement. Only fields that are in the code are shown."""
        mode = self.tool_config.get("show_state", "full")
        fields = self._code.split()
        if mode == "none" or len(fields) < 2 or fields[1] not in ("w", "b"):
            return []
        first = ["White to move" if fields[1] == "w" else "Black to move"]
        if mode == "turn":
            return [first[0]]
        if len(fields) >= 6 and fields[5].isdigit():
            first.append(f"Move {fields[5]}")
        if len(fields) >= 5 and fields[4].isdigit():
            first.append(f"Halfmove clock {fields[4]}")
        second = []
        if len(fields) >= 3:
            rights = fields[2]
            sides = []
            for name, king, queen in (("White", "K", "Q"), ("Black", "k", "q")):
                wings = [wing for wing, flag in (("kingside", king), ("queenside", queen)) if flag in rights]
                sides.append(f"{name} {' and '.join(wings) if wings else 'none'}")
            second.append("Castling rights: none" if rights == "-" else f"Castling rights: {', '.join(sides)}")
        if len(fields) >= 4 and fields[3] != "-":
            second.append(f"En passant: {fields[3]}")
        return [" \u00b7 ".join(first)] + ([" \u00b7 ".join(second)] if second else [])

    def _add_state_caption(self, svg_code: str) -> str:
        lines = self._state_lines()
        view_box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg_code)
        if not lines or not view_box:
            return svg_code
        width, height = float(view_box.group(1)), float(view_box.group(2))
        background = self.tool_config.get("margin_color", "#FFFFFF") if self.tool_config.get("coordinates", True) else "#FFFFFF"
        red, green, blue = (int(background.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)) if re.fullmatch(r"#[0-9a-fA-F]{6}", background) else (255, 255, 255)
        text_color = "#000000" if (0.299 * red + 0.587 * green + 0.114 * blue) > 140 else "#FFFFFF"
        line_height, font_size = 13.0, 10.0
        extra = line_height * len(lines) + 6
        caption = f'<rect x="0" y="{height}" width="{width}" height="{extra}" fill="{background}"/>'
        for index, line in enumerate(lines):
            caption += (
                f'<text x="{width / 2}" y="{height + 11 + index * line_height}" text-anchor="middle" font-family="DejaVu Sans, sans-serif" '
                f'font-size="{font_size if len(line) < 68 else 8.5}" fill="{text_color}">{escape(line)}</text>'
            )
        svg_code = svg_code.replace(view_box.group(0), f'viewBox="0 0 {width:g} {height + extra:g}"', 1)
        return svg_code.replace("</svg>", f"{caption}</svg>")

    def statistics(self) -> StatisticResponse:
        piece_map = {"p": "pawns", "r": "rooks", "n": "knights", "b": "bishops", "q": "queens", "k": "kings"}
        piece_counts = defaultdict(int)
        board = self._code.strip().split()[0]
        for char in board:
            if char.lower() in piece_map:
                piece = piece_map[char.lower()]
                piece_counts[piece] += 1
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in piece_counts.items()])
