"""Tests of the summary, the check for missing runs, and the graphs."""
import math
from pathlib import Path

import pandas as pd
import pytest
from matplotlib.colors import to_hex

from analyze import (find_gaps, format_table, latency_per_second, make_tables, series_of_all_runs, summarize,
                     waiting_over_time)
from charts import COLORS, SCENARIOS, describe_runs, draw_all, latency_chart, latency_over_time_chart, network_chart
from experiment import RESULT_FILE, RunPlan
from metrics import largest_buffer

NAN = float("nan")


def make_runs() -> pd.DataFrame:
    """Three repetitions of S1. Latency of Cloud-only: 10, 20 and 30 ms."""
    return pd.DataFrame([
        {"scenario": "S1", "architecture": architecture, "seed": seed, "workload_sha256": f"data{seed}",
         "on_charger": True, "latency_mean_ms": latency, "recovery_s": NAN}
        for architecture, latencies in {"cloud": (10, 20, 30), "edge": (1, 1, 1)}.items()
        for seed, latency in zip((101, 102, 103), latencies)
    ])


PLANS = [RunPlan("S1", architecture, seed) for architecture in ("cloud", "edge") for seed in (101, 102, 103)]


def test_mean_and_standard_deviation() -> None:
    summary = summarize(make_runs()).set_index(["scenario", "architecture"])
    cloud = summary.loc[("S1", "cloud")]
    assert (cloud["runs"], cloud["latency_mean_ms_mean"], cloud["latency_mean_ms_std"]) == (3, 20, 10)
    assert math.isnan(cloud["recovery_s_mean"])


def test_complete_results_have_no_gaps() -> None:
    assert find_gaps(make_runs(), PLANS) == []


def test_missing_and_repeated_runs_are_reported() -> None:
    runs = make_runs()
    assert "S1_cloud_seed101" in " ".join(find_gaps(runs.iloc[1:], PLANS))
    assert find_gaps(pd.concat([runs, runs.iloc[:1]]), PLANS)


def test_different_data_in_one_repetition_is_reported() -> None:
    runs = make_runs()
    changed = runs.assign(workload_sha256=["other", *runs["workload_sha256"][1:]])
    assert "S1 seed 101" in " ".join(find_gaps(changed, PLANS))


def test_runs_on_battery_are_reported() -> None:
    assert find_gaps(make_runs().assign(on_charger=[False] + [True] * 5), PLANS)


def test_table_shows_mean_and_deviation() -> None:
    table = format_table(summarize(make_runs()), "Latency (ms)", "latency_mean_ms", decimals=1)
    assert "20.0 ± 10.0" in table and "Cloud-only" in table
    assert "n/a" in format_table(summarize(make_runs()), "Recovery (s)", "recovery_s", decimals=1)


def test_one_repetition_has_no_deviation() -> None:
    summary = summarize(make_runs().query("seed == 101"))
    assert "| 10.0 |" in format_table(summary, "Latency (ms)", "latency_mean_ms", decimals=1)


def test_table_says_when_an_average_is_incomplete() -> None:
    runs = make_runs()
    runs.loc[0, "latency_mean_ms"] = NAN
    assert "25.0 ± 7.1 (2 of 3 runs)" in format_table(summarize(runs), "Latency (ms)", "latency_mean_ms", decimals=1)


def test_problems_are_written_above_the_tables() -> None:
    text = make_tables(summarize(make_runs()), ["S1_cloud_seed104: missing"], tables=[("Latency", "latency_mean_ms", 1, 1)])
    assert text.index("S1_cloud_seed104: missing") < text.index("**Latency**")


def test_graphs_say_how_many_runs_they_show() -> None:
    spread = "Error bars: standard deviation"
    complete = pd.DataFrame([{"scenario": scenario, "architecture": architecture, "runs": 10}
                             for scenario in SCENARIOS for architecture in COLORS])
    one_run_missing = complete.assign(runs=[9] + [10] * 20)
    one_combination_missing = complete.iloc[1:]
    assert describe_runs(complete, spread) == f"Average of 10 runs. {spread}"
    assert describe_runs(one_run_missing, spread) == f"INCOMPLETE, some runs are missing. {spread}"
    assert describe_runs(one_combination_missing, spread) == f"INCOMPLETE, some runs are missing. {spread}"
    assert describe_runs(complete.assign(runs=1), spread) == "One run, only a rehearsal"  # there is no spread


def test_hidden_lines_are_explained() -> None:
    """Edge-only and Hybrid lie on top of each other at the bottom of the graph."""
    latency = pd.DataFrame([
        {"scenario": scenario, "architecture": architecture, "seed": "seed101", "time": second, "value": value}
        for scenario in ("S6", "S7") for second in range(60)
        for architecture, value in (("cloud", 12.0), ("edge", 0.0007), ("hybrid", 0.0018))
    ])
    for axis in latency_over_time_chart(latency, (20, 40), "").axes:
        assert "Edge-only and Hybrid\nstay below 2 ms" in [text.get_text() for text in axis.texts]


def test_bars_have_the_right_order_height_and_color() -> None:
    architectures = list(COLORS)
    summary = pd.DataFrame([
        {"scenario": scenario, "architecture": architecture, "runs": 10, "network_bytes_std": 0.0,
         "network_bytes_mean": 1000.0 * (10 * number + position)}
        for number, scenario in enumerate(SCENARIOS) for position, architecture in enumerate(architectures)
    ]).sample(frac=1, random_state=1)  # the order of the lines must not matter
    axis = network_chart(summary, "").axes[0]
    for position, architecture in enumerate(architectures):
        bars = [bar for bar in axis.patches if to_hex(bar.get_facecolor()) == COLORS[architecture]]
        assert [bar.get_height() for bar in sorted(bars, key=lambda bar: bar.get_x())] == [
            10 * number + position for number in range(7)]


def test_small_latencies_are_readable_on_the_logarithmic_axis() -> None:
    values = {"cloud": 23.0, "edge": 0.74, "hybrid": 1.16}
    summary = pd.DataFrame([
        {"scenario": scenario, "architecture": architecture, "latency_mean_ms_mean": value, "latency_mean_ms_std": 0.1}
        for scenario in ("S1", "S2") for architecture, value in values.items()
    ])
    axis = latency_chart(summary, "").axes[0]
    assert "Edge-only and Hybrid: 0.7 to 1.2 ms" in [text.get_text() for text in axis.texts]
    ends_of_error_bars = [ends for _, ends, _ in axis.containers]
    assert not any(ends_of_error_bars)  # the bars are shorter than the symbols, only their ends would stick out


def test_waiting_messages_are_counted_at_every_moment() -> None:
    # two messages wait until second 5, the third one is sent immediately
    messages = pd.DataFrame({"queued": [0.0, 1.0, 2.0], "sent": [5.0, 5.0, 2.0]})
    waiting = waiting_over_time(messages, times=[0, 1, 2, 5, 5.1])
    assert list(waiting) == [1, 2, 2, 2, 0]


def test_the_graph_shows_the_same_maximum_as_the_table() -> None:
    # like in S7: the messages leave one after the other, the first one exactly at the end of the outage
    messages = pd.DataFrame({"queued": [47.0, 48.0, 49.9], "sent": [50.0, 50.1, 50.2]})
    assert waiting_over_time(messages, times=[49.5, 50.0, 50.5]).max() == largest_buffer(messages) == 3


def test_latency_is_grouped_by_second() -> None:
    messages = pd.DataFrame({"generated": [-0.5, 0.1, 0.2, 0.3, 1.5], "decided": [0.0, 1.1, 2.2, 3.3, NAN]})
    latency = latency_per_second(messages, duration_s=2)
    assert latency.iloc[0] == pytest.approx(2.0)  # the middle one of 1, 2 and 3 seconds, without the warm-up
    assert math.isnan(latency.iloc[1])            # nothing was decided


def test_all_graphs_are_drawn(tmp_path: Path) -> None:
    metrics = ["latency_mean_ms", "throughput_msg_s", "delivery_ratio_pct", "network_bytes", "gateway_cpu_pct",
               "cloud_cpu_pct", "gateway_memory_mb", "cloud_memory_mb"]
    runs = pd.DataFrame([
        {"scenario": f"S{number}", "architecture": architecture, "seed": seed, "workload_sha256": "x",
         "on_charger": True, **{metric: number + seed / 100 for metric in metrics}}
        for number in range(1, 8) for architecture in ("cloud", "edge", "hybrid") for seed in (101, 102)
    ])
    line = pd.DataFrame({"scenario": "S7", "architecture": "cloud", "seed": 101, "time": [0, 1, 2], "value": [0, 5, 1]})
    names = draw_all(summarize(runs), waiting=line, latency=line, outage=(1, 2), folder=tmp_path)
    assert len(names) >= 6
    assert all((tmp_path / name).stat().st_size > 5000 for name in names)


def test_no_runs_of_a_scenario_gives_an_empty_line(tmp_path: Path) -> None:
    series = series_of_all_runs(tmp_path, ["S7"], [0, 1], lambda messages: messages["sent"])
    assert series.empty and "value" in series.columns


def test_lines_only_contain_finished_runs(tmp_path: Path) -> None:
    for name in ("S7_cloud_seed101", "S7_hybrid_seed101", "S1_cloud_seed101"):
        (tmp_path / name).mkdir()
        pd.DataFrame({"sent": [1.0, 2.0]}).to_csv(tmp_path / name / "messages.csv.gz", index=False)
    for name in ("S7_cloud_seed101", "S1_cloud_seed101"):
        (tmp_path / name / RESULT_FILE).touch()
    series = series_of_all_runs(tmp_path, ["S7"], [0, 1], lambda messages: messages["sent"])
    assert set(series["architecture"]) == {"cloud"} and set(series["scenario"]) == {"S7"}
    assert list(series["value"]) == [1.0, 2.0]


def test_a_message_without_a_decision_counts_as_infinitely_late() -> None:
    """Otherwise only the few lucky messages of an overloaded link would be drawn."""
    messages = pd.DataFrame({"generated": [0.0, 0.2, 0.4, 1.0, 1.2, 1.4], "decided": [1.0, 3.2, NAN, 2.0, NAN, NAN]})
    line = latency_per_second(messages, duration_s=2)
    assert line[0] == pytest.approx(3.0)  # the middle one of 1, 3 and never
    assert pd.isna(line[1])  # most messages of this second never received a decision
