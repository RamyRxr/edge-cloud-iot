"""The graphs of the report. Every architecture has the same color, position and marker everywhere."""
from pathlib import Path
from typing import Any

import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter

NAMES = {"cloud": "Cloud-only", "edge": "Edge-only", "hybrid": "Hybrid"}
COLORS = {"cloud": "#257de0", "edge": "#f47230", "hybrid": "#00b894"}  # also distinct for color-blind readers
MARKERS = {"cloud": "o", "edge": "s", "hybrid": "^"}
OFFSETS = {"cloud": -0.25, "edge": 0.0, "hybrid": 0.25}
SCENARIOS = {"S1": "S1\n10 devices", "S2": "S2\n50 devices", "S3": "S3\n100 devices", "S4": "S4\n200 ms delay",
             "S5": "S5\n5% loss", "S6": "S6\n64 kbps", "S7": "S7\noutage"}
TEXT, SOFT_TEXT, GRID, SHADE = "#191919", "#666666", "#e4e4e4", "#f1f1f1"
BAR_WIDTH = 0.23
ERROR_STYLE = {"ecolor": TEXT, "elinewidth": 1, "capsize": 2.5}
WIDE, TALL = (10, 4.8), (10, 7.4)
HEADER_INCHES = 0.8  # room for the title, the subtitle and the legend
FONTS = ["Helvetica Neue", "Arial", "DejaVu Sans"]
WHITE_BOX = {"facecolor": "white", "edgecolor": "none", "pad": 1}
SHADE_BOX = {**WHITE_BOX, "facecolor": SHADE}


def new_figure(title: str, subtitle: str, size: tuple[float, float], rows: int = 1, columns: int = 1) -> tuple:
    figure = Figure(figsize=size, layout="constrained", facecolor="white")
    figure.get_layout_engine().set(rect=(0, 0, 1, 1 - HEADER_INCHES / size[1]))
    axes = figure.subplots(rows, columns, squeeze=False)
    figure.text(0.01, 1 - 0.12 / size[1], title, va="top", fontsize=14, fontweight="bold", color=TEXT, family=FONTS)
    figure.text(0.01, 1 - 0.42 / size[1], subtitle, va="top", fontsize=10, color=SOFT_TEXT, family=FONTS)
    for axis in axes.flat:
        style(axis)
    return figure, axes


def style(axis: Axes) -> None:
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.spines["bottom"].set_color("#b5b5b5")
    axis.grid(axis="y", color=GRID, linewidth=0.8)
    axis.set_axisbelow(True)
    axis.tick_params(colors=SOFT_TEXT, labelsize=9, length=0, labelfontfamily=FONTS)
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.10g}"))


def label(axis: Axes, text: str) -> None:
    """The unit, written horizontally above the axis, where it is easy to read."""
    axis.set_title(text, loc="left", fontsize=10, color=SOFT_TEXT, family=FONTS)


def write(axis: Axes, text: str, point: tuple[float, float], offset: tuple[float, float], **style: Any) -> None:
    """A short text beside a point of the graph. The white box keeps it readable on top of a grid line."""
    axis.annotate(text, point, xytext=offset, textcoords="offset points",
                  **{"ha": "center", "fontsize": 9, "color": TEXT, "family": FONTS, "bbox": WHITE_BOX, **style})


def show_scenarios(axis: Axes, summary: pd.DataFrame) -> list[str]:
    scenarios = [name for name in SCENARIOS if name in set(summary["scenario"])]
    axis.set_xticks(range(len(scenarios)), [SCENARIOS[name] for name in scenarios])
    axis.set_xlim(-0.55, len(scenarios) - 0.45)
    return scenarios


def values_of(summary: pd.DataFrame, architecture: str, scenarios: list[str], metric: str) -> tuple:
    rows = summary[summary["architecture"] == architecture].set_index("scenario").reindex(scenarios)
    return rows[f"{metric}_mean"], rows[f"{metric}_std"]


def add_legend(figure: Figure, kind: str) -> None:
    """The names of the architectures beside a bar, a line or a point, whatever the graph uses."""
    marks = {
        "bar": lambda name: Patch(color=COLORS[name]),
        "line": lambda name: Line2D([], [], color=COLORS[name], linewidth=2),
        "point": lambda name: Line2D([], [], color=COLORS[name], marker=MARKERS[name], markersize=8.5, linestyle=""),
    }
    legend = figure.legend([marks[kind](name) for name in NAMES], NAMES.values(), loc="upper right", ncols=len(NAMES),
                           frameon=False, prop={"family": FONTS, "size": 10})
    for text in legend.get_texts():
        text.set_color(TEXT)


def draw_bars(axis: Axes, summary: pd.DataFrame, metric: str, divisor: float = 1) -> None:
    scenarios = show_scenarios(axis, summary)
    for architecture in NAMES:
        mean, deviation = values_of(summary, architecture, scenarios, metric)
        positions = [number + OFFSETS[architecture] for number in range(len(scenarios))]
        axis.bar(positions, mean / divisor, BAR_WIDTH, yerr=deviation / divisor, color=COLORS[architecture],
                 error_kw=ERROR_STYLE)
    axis.set_ylim(bottom=0)


def label_cloud_bars(axis: Axes, summary: pd.DataFrame, metric: str, form: str, divisor: float = 1) -> None:
    """Cloud-only is the architecture that reacts to the network, so its values are written out."""
    scenarios = [name for name in SCENARIOS if name in set(summary["scenario"])]
    mean, deviation = values_of(summary, "cloud", scenarios, metric)
    for number, (value, error) in enumerate(zip(mean / divisor, deviation.fillna(0) / divisor)):
        write(axis, form.format(value), (number + OFFSETS["cloud"], value + error), (0, 4))


def write_small_latencies(axis: Axes, summary: pd.DataFrame) -> None:
    """Nobody can read 0.7 ms from a logarithmic axis, so the range of Edge-only and Hybrid is written out."""
    values = summary[summary["architecture"] != "cloud"]["latency_mean_ms_mean"]
    if values.notna().any():
        write(axis, f"Edge-only and Hybrid: {values.min():.1f} to {values.max():.1f} ms", (0.5, 0), (0, 7),
              xycoords="axes fraction", va="bottom", color=SOFT_TEXT)


def latency_chart(summary: pd.DataFrame, note: str) -> Figure:
    """Points and not bars: on a logarithmic axis there is no zero where a bar could start."""
    figure, axes = new_figure("Latency: from the measurement to the decision", note, WIDE)
    axis = axes[0, 0]
    scenarios = show_scenarios(axis, summary)
    axis.set_yscale("log")
    for architecture in NAMES:
        mean, deviation = values_of(summary, architecture, scenarios, "latency_mean_ms")
        positions = [number + OFFSETS[architecture] * 0.8 for number in range(len(scenarios))]
        axis.errorbar(positions, mean, yerr=deviation, fmt=MARKERS[architecture], markersize=8.5,
                      color=COLORS[architecture], markeredgecolor="white", markeredgewidth=1,
                      **{**ERROR_STYLE, "capsize": 0})  # the ends would stick out behind the symbols
        if architecture == "cloud":
            for position, value in zip(positions, mean):
                write(axis, f"{value:,.0f}", (position, value), (0, 9))
    axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.10g}"))
    axis.minorticks_off()
    axis.margins(y=0.12)
    write_small_latencies(axis, summary)
    label(axis, "Milliseconds. Each line of the axis is 10 times the line below")
    add_legend(figure, "point")
    return figure


def throughput_chart(summary: pd.DataFrame, note: str) -> Figure:
    figure, axes = new_figure("Throughput: decisions made per second", note, WIDE)
    draw_bars(axes[0, 0], summary, "throughput_msg_s")
    label_cloud_bars(axes[0, 0], summary, "throughput_msg_s", "{:.0f}")
    label(axes[0, 0], "Messages per second. Generated: 10 in S1, 50 in S2, 100 in S3 to S7")
    add_legend(figure, "bar")
    return figure


def delivery_chart(summary: pd.DataFrame, note: str) -> Figure:
    figure, axes = new_figure("Delivery ratio: messages that received a decision", note, WIDE)
    draw_bars(axes[0, 0], summary, "delivery_ratio_pct")
    label_cloud_bars(axes[0, 0], summary, "delivery_ratio_pct", "{:.1f}")
    axes[0, 0].set_yticks(range(0, 101, 20))
    label(axes[0, 0], "% of all generated messages")
    add_legend(figure, "bar")
    return figure


def network_chart(summary: pd.DataFrame, note: str) -> Figure:
    figure, axes = new_figure("Network: data sent from the gateway to the cloud", note, WIDE)
    draw_bars(axes[0, 0], summary, "network_bytes", divisor=1000)
    label_cloud_bars(axes[0, 0], summary, "network_bytes", "{:,.0f}", divisor=1000)
    label(axes[0, 0], "kB in 60 seconds. Edge-only sends nothing")
    add_legend(figure, "bar")
    return figure


def resources_chart(summary: pd.DataFrame, note: str) -> Figure:
    figure, axes = new_figure("CPU and memory of the two programs", note, TALL, rows=2, columns=2)
    panels = [("gateway_cpu_pct", "Gateway: CPU in % of one core"), ("cloud_cpu_pct", "Cloud: CPU in % of one core. Not used by Edge-only"),
              ("gateway_memory_mb", "Gateway: memory in MB"), ("cloud_memory_mb", "Cloud: memory in MB. Not used by Edge-only")]
    for axis, (metric, title) in zip(axes.flat, panels):
        draw_bars(axis, summary, metric)
        axis.set_xticks(axis.get_xticks(), [text.get_text().split("\n")[0] for text in axis.get_xticklabels()])
        label(axis, title)
    for first, second in axes:  # the same scale on the left and on the right, so they can be compared
        top = max(first.get_ylim()[1], second.get_ylim()[1])
        first.set_ylim(0, top)
        second.set_ylim(0, top)
    add_legend(figure, "bar")
    return figure


def draw_line(axis: Axes, series: pd.DataFrame, architecture: str) -> pd.Series:
    """The average of all runs, with a band from the lowest to the highest run."""
    runs = series[series["architecture"] == architecture].groupby("time")["value"]
    if not runs.ngroups:
        return pd.Series(dtype=float)
    mean = runs.mean()
    axis.fill_between(mean.index, runs.min(), runs.max(), color=COLORS[architecture], alpha=0.18, linewidth=0)
    axis.plot(mean.index, mean, color=COLORS[architecture], linewidth=2, solid_capstyle="round")
    return mean


def mark_last_decision(axis: Axes, line: pd.Series) -> None:
    """A line that ends early needs an explanation: the later messages were still waiting."""
    known = line.dropna()
    if len(known) and known.index[-1] < line.index[-1]:
        write(axis, "later messages received\nno decision in time", (known.index[-1], known.iloc[-1]), (8, 2),
              ha="left", va="top", color=SOFT_TEXT)


def explain_hidden_lines(axis: Axes, series: pd.DataFrame) -> None:
    """Edge-only and Hybrid lie on top of each other at the bottom, so their value is written out."""
    slowest = series[series["architecture"] != "cloud"]["value"].max()
    if pd.notna(slowest):
        write(axis, f"Edge-only and Hybrid\nstay below {int(slowest * 1000) + 1} ms", (0, 0), (4, 7),
              xycoords="axes fraction", ha="left", va="bottom", color=SOFT_TEXT)


def shade_outage(axis: Axes, outage: tuple[float, float]) -> None:
    axis.axvspan(*outage, color=SHADE, zorder=0, linewidth=0)
    write(axis, "cloud not reachable", (sum(outage) / 2, 1), (0, -6), xycoords=("data", "axes fraction"), va="top",
          color=SOFT_TEXT, bbox=SHADE_BOX)


def buffer_chart(waiting: pd.DataFrame, outage: tuple[float, float], note: str) -> Figure:
    figure, axes = new_figure("Disconnection (S7): messages waiting in the gateway", note, WIDE)
    axis = axes[0, 0]
    shade_outage(axis, outage)
    for architecture in ("cloud", "hybrid"):
        mean = draw_line(axis, waiting, architecture)
        if len(mean):
            write(axis, f"{mean.max():,.0f}", (mean.idxmax(), mean.max()), (-6, 4), ha="right", fontsize=10,
                  bbox=SHADE_BOX)
    axis.margins(x=0.01, y=0.1)
    axis.set_ylim(bottom=0)
    axis.set_xlabel("Seconds since the start of the measurement", fontsize=10, color=SOFT_TEXT, family=FONTS)
    label(axis, "Messages. Edge-only never has to wait for the cloud")
    add_legend(figure, "line")
    return figure


def latency_over_time_chart(latency: pd.DataFrame, outage: tuple[float, float], note: str) -> Figure:
    """Shows why the averages of S6 and S7 are so high."""
    figure, axes = new_figure("How the latency develops in S6 and S7", note, WIDE, columns=2)
    titles = {"S6": "S6, 64 kbps: seconds until the decision", "S7": "S7, outage: seconds until the decision"}
    for axis, (scenario, title) in zip(axes.flat, titles.items()):
        if scenario == "S7":
            shade_outage(axis, outage)
        series = latency[latency["scenario"] == scenario]
        for architecture in NAMES:
            mark_last_decision(axis, draw_line(axis, series, architecture))
        explain_hidden_lines(axis, series)
        axis.set_ylim(bottom=0)
        axis.set_xlim(0, 60)
        axis.set_xlabel("Second in which the message was generated", fontsize=10, color=SOFT_TEXT, family=FONTS)
        label(axis, title)
    add_legend(figure, "line")
    return figure


def describe_runs(summary: pd.DataFrame, spread: str) -> str:
    """The line below the title: how many runs the graph shows, and how it shows their spread."""
    fewest, most = int(summary["runs"].min()), int(summary["runs"].max())
    if most == 1:
        return "One run, only a rehearsal"
    is_complete = fewest == most and len(summary) == len(SCENARIOS) * len(NAMES)
    return f"{f'Average of {most} runs' if is_complete else 'INCOMPLETE, some runs are missing'}. {spread}"


def draw_all(summary: pd.DataFrame, waiting: pd.DataFrame, latency: pd.DataFrame, outage: tuple[float, float],
             folder: Path) -> list[str]:
    """Draw every graph as a PNG file and return the file names."""
    bars = describe_runs(summary, "Error bars: standard deviation")
    symbols = describe_runs(summary, "Error bars: standard deviation, mostly hidden by the symbols")
    lines = describe_runs(summary, "Band: lowest and highest run")
    figures = {
        "latency.png": latency_chart(summary, f"{symbols}. Only messages with a decision"),
        "throughput.png": throughput_chart(summary, bars),
        "delivery.png": delivery_chart(summary, bars),
        "network.png": network_chart(summary, bars),
        "resources.png": resources_chart(summary, bars),
        "s7_buffer.png": buffer_chart(waiting, outage, lines),
        "latency_over_time.png": latency_over_time_chart(
            latency, outage, f"{lines}. Each point is the median of one second"),
    }
    folder.mkdir(parents=True, exist_ok=True)
    for name, figure in figures.items():
        figure.savefig(folder / name, dpi=200)
    return list(figures)
