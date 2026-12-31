"""Turns the log files of one run into one table with every message and one set of metrics.

All times in the table are seconds counted from the start of the measured window, so warm-up
messages have negative times.

Latency        decided - generated, for measured messages that were decided (ms)
Throughput     decisions finished inside the measured window / length of the window (msg/s)
Delivery ratio unique measured messages decided / generated (%), loss ratio = 100 - delivery ratio
Network bytes  payload + topic of every message sent on the link inside the window, lost ones too
Recovery time  end of the outage until the last message that waited has reached the cloud (s)
CPU, memory    average of one sample per second inside the window (psutil)
"""
import json
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from network import LOST
from settings import RunSettings

NOT_AVAILABLE = float("nan")
MESSAGE_COLUMNS = ["message_id", "device_id", "seq", "generated", "gateway", "decided", "event", "forwarded",
                   "queued", "sent", "cloud", "status", "size_bytes"]


def measured_messages(messages: pd.DataFrame, warmup_s: float) -> pd.DataFrame:
    """The unique messages generated inside the measured window."""
    return messages[messages["seq"] >= warmup_s].drop_duplicates("message_id")


def latency_metrics(measured: pd.DataFrame) -> dict[str, float]:
    latency = (measured["decided"] - measured["generated"]).dropna() * 1000
    return {
        "latency_mean_ms": latency.mean(), "latency_median_ms": latency.median(),
        "latency_p95_ms": latency.quantile(0.95), "latency_max_ms": latency.max(),
    }


def throughput(messages: pd.DataFrame, duration_s: float) -> float:
    """Every decision finished inside the window counts, also for a message from the warm-up."""
    decided = messages.drop_duplicates("message_id")["decided"]
    return float(((decided >= 0) & (decided < duration_s)).sum() / duration_s)


def delivery_metrics(measured: pd.DataFrame) -> dict[str, float]:
    unique = measured.drop_duplicates("message_id")
    ratio = 100 * unique["decided"].notna().mean()
    return {"generated": len(unique), "delivery_ratio_pct": ratio, "loss_ratio_pct": 100 - ratio}


def forwarding_metrics(measured: pd.DataFrame) -> dict[str, float]:
    """What was sent to the cloud, how much arrived, and how old it was on arrival."""
    forwarded = measured[measured["forwarded"] == 1]
    arrived = forwarded["cloud"].notna()
    return {
        "forwarded": len(forwarded),
        # Edge-only forwards nothing at all, so there is no filter to count
        "filtered": len(measured) - len(forwarded) if len(forwarded) else NOT_AVAILABLE,
        "forwarded_delivery_pct": 100 * arrived.mean() if len(forwarded) else NOT_AVAILABLE,
        "cloud_arrival_mean_ms": ((forwarded["cloud"] - forwarded["generated"]) * 1000).mean(),
    }


def network_bytes(link: pd.DataFrame, duration_s: float) -> int:
    in_window = (link["sent"] >= 0) & (link["sent"] < duration_s)
    return int(link.loc[in_window, "size_bytes"].sum())


def largest_buffer(link: pd.DataFrame) -> int:
    """The most messages that waited in the gateway at the same moment, without the warm-up.

    The warm-up needs this care: in its first second all devices send their first value, and Hybrid forwards all of them.
    """
    waited = link[link["sent"] > link["queued"]]
    changes = pd.concat([pd.Series(1, index=waited["queued"]), pd.Series(-1, index=waited["sent"])])
    waiting = changes.groupby(level=0).sum().sort_index().cumsum()
    waiting_at_start = waiting[waiting.index < 0].iloc[-1:]
    measured = pd.concat([waiting_at_start, waiting[waiting.index >= 0]])
    return int(measured.max()) if len(measured) else 0


def recovery_time(link: pd.DataFrame, outage: tuple[float, float] | None) -> float:
    """Not available without an outage, without waiting messages, or if some never arrived."""
    if outage is None:
        return NOT_AVAILABLE
    begin, end = outage
    waiting = link[(link["queued"] >= begin) & (link["queued"] < end) & (link["status"] != LOST)]
    if waiting.empty or waiting["cloud"].isna().any():
        return NOT_AVAILABLE
    return float(waiting["cloud"].max() - end)


def resource_metrics(samples: pd.DataFrame) -> dict[str, float]:
    """Average CPU and memory. A program that does not run in this architecture uses nothing."""
    result = {}
    for program in ("gateway", "cloud"):
        cpu, memory = samples[f"{program}_cpu_pct"].fillna(0), samples[f"{program}_memory_mb"].fillna(0)
        result |= {f"{program}_cpu_pct": cpu.mean(), f"{program}_memory_mb": memory.mean(),
                   f"{program}_memory_peak_mb": memory.max()}
    return result | {
        "total_cpu_pct": result["gateway_cpu_pct"] + result["cloud_cpu_pct"],
        "total_memory_mb": result["gateway_memory_mb"] + result["cloud_memory_mb"],
    }


def read_link(folder: Path, settings: RunSettings, cloud: pd.DataFrame) -> pd.DataFrame:
    """The log of the simulated network, with the arrival time in the cloud added."""
    link = pd.read_csv(folder / "link.csv").rename(columns={"queued_at": "queued", "sent_at": "sent"})
    link[["queued", "sent"]] -= settings.measure_from
    return link[["message_id", "queued", "sent", "status", "size_bytes"]].merge(
        cloud[["message_id", "cloud"]], on="message_id", how="left")


def read_cloud(folder: Path, settings: RunSettings) -> pd.DataFrame:
    """Arrival and decision times saved by the cloud. Empty for Edge-only."""
    if settings.architecture == "edge":
        return pd.DataFrame({"message_id": pd.Series(dtype=str), "cloud": pd.Series(dtype=float),
                             "decided": pd.Series(dtype=float), "event": pd.Series(dtype=float)})
    with sqlite3.connect(folder / "cloud.db") as connection:
        cloud = pd.read_sql("SELECT message_id, received_at AS cloud, decided_at AS decided, event FROM messages",
                            connection, dtype={"decided": float})
    cloud[["cloud", "decided"]] -= settings.measure_from
    return cloud


def build_message_table(folder: Path, settings: RunSettings, link: pd.DataFrame, cloud: pd.DataFrame) -> pd.DataFrame:
    """One line per generated message, with everything that happened to it."""
    devices = pd.read_csv(folder / "devices.csv").rename(columns={"generated_at": "generated"})
    gateway = pd.read_csv(folder / "gateway.csv").rename(
        columns={"gateway_at": "gateway", "decided_at": "decided"}).drop_duplicates("message_id")
    devices["generated"] -= settings.measure_from
    gateway[["gateway", "decided"]] -= settings.measure_from
    if settings.architecture == "cloud":  # the decision was made in the cloud, not in the gateway
        gateway = gateway.drop(columns=["decided", "event"]).merge(
            cloud[["message_id", "decided", "event"]], on="message_id", how="left")
    table = devices.merge(gateway, on="message_id", how="left").merge(
        link.drop_duplicates("message_id"), on="message_id", how="left")
    return table[MESSAGE_COLUMNS].round(6)


def compute_metrics(messages: pd.DataFrame, link: pd.DataFrame, samples: pd.DataFrame,
                    settings: RunSettings, duplicates: int) -> dict[str, Any]:
    measured = measured_messages(messages, settings.warmup_s)
    return {
        **latency_metrics(measured),
        "throughput_msg_s": throughput(messages, settings.duration_s),
        **delivery_metrics(measured),
        "duplicates": duplicates,
        "events": int(measured["event"].sum()),
        **forwarding_metrics(measured),
        "network_bytes": network_bytes(link, settings.duration_s),
        "largest_buffer": largest_buffer(link),
        "recovery_s": recovery_time(link, settings.outage_s),
        **resource_metrics(samples),
    }


def read_counts(folder: Path, program: str) -> dict[str, int]:
    return json.loads((folder / f"{program}_counts.json").read_text(encoding="utf-8"))
