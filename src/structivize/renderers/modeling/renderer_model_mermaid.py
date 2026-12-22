import json
import os
import re
from collections import Counter, defaultdict

from ...renderer import NodeType, Renderer, StatisticResponse


@Renderer.register("model_mermaid")
class RendererModelMermaid(Renderer):
    DEFAULT_TOOL_CONFIGS = {"mermaid": {"theme": "default", "background": "white"}}
    FILE_EXT = "mmd"

    # width a Gantt chart is laid out on (default: the 800 px page): room for the date labels of the axis
    GANTT_WIDTH = 1000
    # two branch colours of the dark theme are almost black: boxes and edges vanish on a dark background
    DARK_BRANCHES = {0: "#5b6f8f", 8: "#4a5278"}
    DARK_TEXT = "#e6e6e6"

    def _diagram_type(self) -> str:
        """The keyword that opens the diagram (`gantt`, `mindmap`, ...), ignoring comments and a front matter block."""
        code = re.sub(r"\A\s*---\n[\s\S]*?\n---\s*\n", "", self._code)
        for line in code.splitlines():
            line = line.strip()
            if line and not line.startswith("%%"):
                return line.split()[0].lower()
        return ""

    def _theme_css(self, diagram: str) -> str:
        """Corrections of the built-in themes where they draw text that cannot be read."""
        dark = self.tool_config.get("theme") == "dark"
        rules = []
        if diagram == "gantt":
            # the date labels of neighbouring ticks run into each other at the default size
            # (a chart can have twenty of them): smaller and slanted, each label ends at its tick
            rules.append(".grid .tick text { font-size: 9px; text-anchor: end !important; transform: rotate(-35deg) translate(-3px, 1px); }")
            # the "today" line depends on the day (or the time) of rendering and says nothing about the chart
            rules.append(".today { display: none; }")
            if dark:
                # labels next to (not inside) an active or done bar get the dark colour meant for light bars
                rules.append(f".taskTextOutsideLeft, .taskTextOutsideRight {{ fill: {self.DARK_TEXT} !important; }}")
        if diagram == "mindmap" and dark:
            for section, color in self.DARK_BRANCHES.items():
                shapes = ", ".join(f".section-{section} {shape}" for shape in ("rect", "path", "circle", "polygon"))
                rules.append(f"{shapes} {{ fill: {color} !important; }}")
                rules.append(f".section-edge-{section} {{ stroke: {color} !important; }}")
        return " ".join(rules)

    def _render_mermaid(self):
        diagram = self._diagram_type()
        commands = [
            "mmdc",
            "-i",
            self._filepath_code,
            "-s",
            "3",
            "--theme",
            self.tool_config.get("theme", "default"),
            "--backgroundColor",
            f"{'transparent' if self._image_transparent else self.tool_config.get('background', 'white')}",
            "-o",
            f"{self.filepath_image}.png",
        ]
        config = {}
        css = self._theme_css(diagram)
        if css:
            config["themeCSS"] = css
        if diagram == "gantt":
            config["gantt"] = {"useWidth": self.GANTT_WIDTH}
        config_path = f"{self.filepath_image}_config.json"
        if config:
            with open(config_path, "w", encoding="utf-8") as file:
                json.dump(config, file)
            commands.extend(["-c", config_path])
        # puppeteer config for mmdc, e.g. {"args": ["--no-sandbox"]} where the Chromium sandbox cannot start
        # (Ubuntu 23.10+ restricts unprivileged user namespaces; `make puppeteer-config` writes the file and the variable)
        puppeteer_config = os.getenv("MMDC_PUPPETEER_CONFIG")
        if puppeteer_config and os.path.isfile(puppeteer_config):
            commands.extend(["-p", puppeteer_config])
        self._execute_process(commands=commands)
        if os.path.isfile(config_path):
            os.remove(config_path)
        # Theme of the chart (choices: "default", "forest", "dark", "neutral", default: "default")
        self._png_save(self.filepath_image)

    def statistics(self) -> StatisticResponse:
        if self._category and self._category == "gantt":
            # a task line is `<name> : <metadata>`; configuration lines (dateFormat HH:mm, title, ...) are no tasks
            directives = (
                "gantt", "title", "dateformat", "axisformat", "tickinterval", "excludes", "includes", "todaymarker",
                "weekday", "weekend", "section", "click", "accdescr", "acctitle", "inclusiveenddates", "topaxis",
            )  # fmt: skip
            sections = bars = milestones = 0
            for line in self._code.splitlines():
                line = line.strip()
                if not line or line.startswith("%%"):
                    continue
                keyword = line.split()[0].lower().rstrip(":")
                if keyword == "section":
                    sections += 1
                elif keyword not in directives and ":" in line:
                    metadata = line.split(":", 1)[1].lower()
                    if re.search(r"(^|,)\s*milestone\s*(,|$)", metadata):
                        milestones += 1
                    else:
                        bars += 1
            node_types = [NodeType(type="sections", count=sections), NodeType(type="time bars", count=bars)]
            if milestones:
                node_types.append(NodeType(type="milestones", count=milestones))
            return StatisticResponse(node_types=node_types)

        elif self._category and self._category == "mind":
            # every line below the `mindmap` keyword is one node (the root included); icon/class lines decorate a node
            nodes = 0
            for line in self._code.splitlines():
                line = line.strip()
                if not line or line.startswith("%%") or line.lower() == "mindmap" or line.startswith("::"):
                    continue
                nodes += 1
            return StatisticResponse(node_types=[NodeType(type="nodes", count=nodes)])

        elif self._category and self._category in ["bpmn", "activity"]:
            counts = defaultdict(int)
            # Count square bracket nodes
            counts["nodes"] = len(re.findall(r"\[[^\[\]]+\]", self._code))
            # Count decision (curly bracket) nodes
            counts["decisions"] = len(re.findall(r"\{[^\{\}]+\}", self._code))
            return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in counts.items()])

        elif self._category and self._category == "sequence":
            lines = self._code.strip().splitlines()
            stats = Counter()
            message_pattern = re.compile(r"^\w+\s*[-]{1,2}>>?\s*\w+")
            for line in lines:
                line = line.strip()
                if message_pattern.match(line):
                    stats["messages"] += 1
                elif line.startswith("participant ") or line.startswith("actor "):
                    stats["participants"] += 1
                elif line.startswith("activate "):
                    stats["activations"] += 1
                elif line.startswith("deactivate "):
                    stats["deactivations"] += 1
            return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in stats.items()])

        elif self._category and self._category == "state":
            lines = self._code.strip().splitlines()
            stats = Counter()
            states = set()
            transition_pattern = re.compile(r"^\s*(.+?)\s*-->\s*(.+?)(?:\s*:\s*(.+))?$")
            for line in lines:
                match = transition_pattern.match(line)
                if match:
                    src, dst, label = match.groups()
                    stats["transitions"] += 1
                    if src.strip() == "[*]":
                        stats["start transitions"] += 1
                    else:
                        states.add(src.strip())
                    if dst.strip() == "[*]":
                        stats["end transitions"] += 1
                    else:
                        states.add(dst.strip())
                    if label:
                        stats["labeled transitions"] += 1

            stats["states"] = len(states)
            return StatisticResponse(node_types=[NodeType(type=name, count=count) for name, count in stats.items()])

        else:
            return StatisticResponse()

    # def _render_api(self):
    #     graphbytes = self._code.encode("utf8")
    #     base64_bytes = base64.urlsafe_b64encode(graphbytes)
    #     base64_string = base64_bytes.decode("ascii")
    #     img_url = "https://mermaid.ink/img/" + base64_string

    #     img_data = requests.get(img_url).content
    #     with open(f'{self.filepath_image}.png', 'wb') as handler:
    #         handler.write(img_data)
