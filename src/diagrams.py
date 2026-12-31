"""Draws the three architectures: who decides, and where the network effects are.

python src/diagrams.py
"""
import sys
from dataclasses import dataclass
from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch

from charts import FONTS, NAMES, SOFT_TEXT, TEXT
from settings import ROOT

ACCENT, ACCENT_FILL = "#257de0", "#e6f0fc"
BOX_FILL, BOX_EDGE, UNUSED = "#ffffff", "#666666", "#959595"
WIDTH, HEIGHT = 16.8, 4.0
BOX_BOTTOM, BOX_HEIGHT = 0.55, 2.1
DECISION = "event if temperature > 35 °C\nor humidity > 80%"


@dataclass(frozen=True)
class Box:
    title: str
    text: str
    left: float
    width: float
    is_decision: bool = False
    is_used: bool = True
    is_network: bool = False


@dataclass(frozen=True)
class Mode:
    headline: str
    gateway: str
    cloud: str
    sent: str  # what crosses the network


MODES = {
    "cloud": Mode("The gateway passes on every message, the cloud decides.",
                  "passes on every message\nunchanged", DECISION, "every\nmessage"),
    "edge": Mode("The gateway decides. The cloud is not needed.",
                 f"{DECISION}\nsaves the result locally", "not used", "nothing"),
    "hybrid": Mode("The gateway decides. The cloud receives a selection for storage and statistics.",
                   DECISION, "stores the selection\nstatistics per device", "events and\nchanges"),
}


def boxes_of(architecture: str) -> list[Box]:
    mode = MODES[architecture]
    uses_cloud = architecture != "edge"
    decides_in_cloud = architecture == "cloud"
    return [
        Box("Devices", "10, 50 or 100\n1 message per second", 0.1, 2.5),
        Box("Edge gateway", mode.gateway, 3.9, 3.2, is_decision=not decides_in_cloud),
        Box("Simulated network", "delay, loss,\nbandwidth, outage", 8.4, 2.6, is_used=uses_cloud, is_network=True),
        Box("Cloud service", mode.cloud, 11.7, 2.8, is_decision=decides_in_cloud, is_used=uses_cloud),
        Box("Database", "SQLite" if uses_cloud else "not used", 15.2, 1.5, is_used=uses_cloud),
    ]


def draw_box(axis: Axes, box: Box) -> None:
    edge = ACCENT if box.is_decision else BOX_EDGE if box.is_used else UNUSED
    axis.add_patch(FancyBboxPatch(
        (box.left, BOX_BOTTOM), box.width, BOX_HEIGHT, boxstyle="round,pad=0,rounding_size=0.12",
        facecolor=ACCENT_FILL if box.is_decision else BOX_FILL, edgecolor=edge,
        linewidth=2.2 if box.is_decision else 1.2,
        linestyle=(0, (5, 3)) if box.is_network or not box.is_used else "solid"))
    middle = box.left + box.width / 2
    axis.text(middle, BOX_BOTTOM + BOX_HEIGHT - 0.42, box.title, ha="center", va="center", fontsize=12,
              fontweight="bold", color=TEXT if box.is_used else UNUSED, family=FONTS)
    axis.text(middle, BOX_BOTTOM + 0.8, box.text, ha="center", va="center", fontsize=9.5, linespacing=1.5,
              color=SOFT_TEXT if box.is_used else UNUSED, family=FONTS)
    if box.is_decision:
        axis.text(middle, BOX_BOTTOM + BOX_HEIGHT, "DECISION MADE HERE", ha="center", va="center", fontsize=9,
                  fontweight="bold", color="white", family=FONTS,
                  bbox={"boxstyle": "round,pad=0.4", "facecolor": ACCENT, "edgecolor": "none"})


def draw_arrow(axis: Axes, start: Box, end: Box, text: str) -> None:
    is_used = end.is_used
    begin, finish, height = start.left + start.width + 0.08, end.left - 0.08, BOX_BOTTOM + BOX_HEIGHT / 2
    axis.annotate("", (finish, height), (begin, height), arrowprops={
        "arrowstyle": "-|>", "color": TEXT if is_used else UNUSED, "linewidth": 1.5,
        "linestyle": "solid" if is_used else (0, (5, 3)), "shrinkA": 0, "shrinkB": 0})
    axis.text((begin + finish) / 2, height + 0.12, text, ha="center", va="bottom", fontsize=9,
              color=SOFT_TEXT if is_used else UNUSED, family=FONTS)


def draw_diagram(architecture: str) -> Figure:
    figure = Figure(figsize=(WIDTH * 0.8, HEIGHT * 0.8), facecolor="white")
    axis = figure.add_axes((0.01, 0, 0.98, 1))
    axis.set(xlim=(0, WIDTH), ylim=(0, HEIGHT))
    axis.axis("off")
    axis.text(0.1, 3.75, NAMES[architecture], fontsize=16, fontweight="bold", va="center", color=TEXT, family=FONTS)
    axis.text(0.1, 3.3, MODES[architecture].headline, fontsize=11, va="center", color=SOFT_TEXT, family=FONTS)
    boxes = boxes_of(architecture)
    for box in boxes:
        draw_box(axis, box)
    for (start, end), text in zip(zip(boxes, boxes[1:]), ("MQTT", MODES[architecture].sent, "", "")):
        draw_arrow(axis, start, end, text)
    return figure


def draw_diagrams(folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    names = [f"architecture_{architecture}.png" for architecture in MODES]
    for name, architecture in zip(names, MODES):
        draw_diagram(architecture).savefig(folder / name, dpi=200)
    return names


if __name__ == "__main__":
    print(f"Saved in {ROOT / 'graphs'}: {', '.join(draw_diagrams(ROOT / 'graphs'))}")
    sys.exit(0)
