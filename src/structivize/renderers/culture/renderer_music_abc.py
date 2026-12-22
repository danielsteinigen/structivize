import os
import re
import subprocess
import tempfile
from collections import defaultdict

from ...renderer import NodeType, Renderer, StatisticResponse
from ...utils import remove_files
from .renderer_music import RendererMusic


_VOICE = re.compile(r"(?m)^V:\s*([^\s%]+)|\[V:\s*([^\]\s]+)")
# messages of abc2ly after which a part of the tune is missing or wrong in the score
_LOST_CONTENT = ("Huh?  Don't understand", "ignoring unknown key")


def abc_voices(code: str) -> set:
    """Names of the voices an ABC tune declares or switches to."""
    return {first or second for first, second in _VOICE.findall(code)}


def abc_problems(code: str, path: str = None) -> list:
    """Reasons why the LilyPond conversion cannot draw the tune faithfully (empty list: fine).

    abc2ly has no real support for several voices: staves come out cut off after a few notes, bass clefs are drawn as
    treble clefs and the bars of the staves do not line up. Where it does not understand a piece of a line it drops
    the rest of that line without failing, and a key it does not know is drawn as C major."""
    problems = []
    if not re.match(r"X\s*:", code):
        problems.append("no X: field")
    if len(abc_voices(code)) > 1:
        problems.append("several voices")
    with tempfile.TemporaryDirectory() as folder:
        source = path
        if source is None or not os.path.isfile(source):
            source = os.path.join(folder, "tune.abc")
            with open(source, "w", encoding="utf-8") as file:
                file.write(code)
        try:
            result = subprocess.run(["abc2ly", "-o", os.path.join(folder, "tune.ly"), source], capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return problems  # without the converter only the rules above apply
    output = f"{result.stdout}\n{result.stderr}"
    problems.extend(f"abc2ly: {message}" for message in _LOST_CONTENT if message in output)
    return problems


@Renderer.register("music_abc")
class RendererMusicAbc(RendererMusic):
    DEFAULT_TOOL_CONFIGS = {
        "lilypond": {
            "note_color": "#000000",
            "staff_color": "#000000",
            "time_color": "#000000",
            "note_shape": "default",
            "thickness": 1.0,
            "staff_size": 20,
        },
        # "abcm2ps": {},
    }
    FILE_EXT = "abc"

    def preprocess_code(self):
        self._clean_code_lines(":")
        # code = ""
        # for line in self._code.split("\n"):
        #     line_str = line.strip()
        #     if not line_str.startswith("T:") and not line_str.startswith("C:") and not line_str.startswith("W:"):
        #         code += f"{line}\n"
        # self._code = code.strip()

    def verify_code(self):
        problems = abc_problems(self._code, self._filepath_code)
        if problems:
            print(f"ABC tune refused: {', '.join(problems)}")
        return not problems

    def _render_lilypond(self):
        self._conv_abc2ly(self._filepath_code, self.filepath_image)
        self._replace_tagline(f"{self.filepath_image}.ly")
        self._apply_styling(self.filepath_image, self.tool_config)
        self._conv_ly2svg(f"{self.filepath_image}.ly", self.filepath_image)
        remove_files(self.filepath_image, ["ly", "midi"])

    def _render_abcm2ps(self):
        self._execute_process(
            commands=[f"{self._tool_path}/abcm2ps/abcm2ps", "-g", self._filepath_code, "-O", f"{self.filepath_image}.svg"]
        )
        os.rename(f"{self.filepath_image}001.svg", f"{self.filepath_image}.svg")
        self._svg_save(self.filepath_image)

    def statistics(self) -> StatisticResponse:
        counts = defaultdict(int)
        code = re.sub(r"\[.*?\]", "", self._code)  # remove anything in square brackets
        code = re.sub(r'".*?"', "", code)  # remove anything in double quotes
        lines = code.strip().splitlines()
        for line in lines:
            if re.match(r"^[A-Za-z]:", line):  # metadata line like T:, X:, M:, etc.
                continue
            if line.strip().startswith("%"):
                continue
            notes = re.findall(r"[A-Ga-g]", line)
            for note in notes:
                counts[note.upper()] += 1
        return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])
