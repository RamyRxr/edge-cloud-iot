"""Tests of the metrics, on an example small enough to check by hand.

One device, 1 s warm-up, 4 s measured. Times count from the start of the measured window.
"""
import math
import random

import pandas as pd
import pytest

from metrics import (delivery_metrics, largest_buffer, latency_metrics, measured_messages, network_bytes,
                     recovery_time, resource_metrics, throughput)
from verify import most_waiting

NONE = float("nan")
WARMUP_S, DURATION_S = 1, 4


@pytest.fixture
def messages() -> pd.DataFrame:
    return pd.DataFrame({
        "message_id": [f"m{seq}" for seq in range(5)],
        "seq": [0, 1, 2, 3, 4],
        "generated": [-0.5, 0.5, 1.5, 2.5, 3.5],
        "decided": [0.2, 0.6, 1.7, NONE, 4.5],  # m0 is warm-up, m3 never arrived, m4 finished after the window
        "forwarded": [1, 1, 1, 1, 1],
        "queued": [-0.5, 0.5, 1.5, 2.5, 3.5],
        "sent": [-0.4, 0.5, 1.5, 2.5, 4.2],
        "cloud": [0.2, 0.6, 1.7, NONE, 4.5],
    })


@pytest.fixture
def link() -> pd.DataFrame:
    return pd.DataFrame({
        "queued": [-0.5, 0.5, 1.5, 2.5, 3.5],
        "sent": [-0.4, 0.5, 1.5, 2.5, 4.2],
        "size_bytes": [100, 100, 100, 100, 100],
        "status": ["delivered", "delivered", "delivered", "lost", "delivered"],
    })


def test_warm_up_messages_are_not_measured(messages: pd.DataFrame) -> None:
    assert list(measured_messages(messages, WARMUP_S)["seq"]) == [1, 2, 3, 4]


def test_latency_is_decision_minus_generation(messages: pd.DataFrame) -> None:
    result = latency_metrics(measured_messages(messages, WARMUP_S))
    assert result["latency_mean_ms"] == pytest.approx((100 + 200 + 1000) / 3)
    assert result["latency_median_ms"] == pytest.approx(200)
    assert result["latency_max_ms"] == pytest.approx(1000)


def test_throughput_counts_only_what_finished_inside_the_window(messages: pd.DataFrame) -> None:
    # m0, m1 and m2 finished between 0 and 4 s. m4 finished at 4.5 s, too late.
    assert throughput(messages, DURATION_S) == pytest.approx(3 / 4)


def test_delivery_and_loss_add_up_to_100_percent(messages: pd.DataFrame) -> None:
    result = delivery_metrics(measured_messages(messages, WARMUP_S))
    assert result["generated"] == 4
    assert result["delivery_ratio_pct"] == pytest.approx(75)
    assert result["loss_ratio_pct"] == pytest.approx(25)


def test_a_repeated_message_never_counts_twice(messages: pd.DataFrame) -> None:
    twice = pd.concat([messages, messages.iloc[[1]]])
    result = delivery_metrics(measured_messages(twice, WARMUP_S))
    assert (result["generated"], result["delivery_ratio_pct"]) == (4, pytest.approx(75))


def test_network_bytes_include_lost_messages_but_not_the_warm_up(link: pd.DataFrame) -> None:
    assert network_bytes(link, DURATION_S) == 300


def test_recovery_ends_when_the_last_waiting_message_reaches_the_cloud() -> None:
    link = pd.DataFrame({
        "queued": [0.5, 1.2, 1.5, 2.1], "sent": [0.5, 2.0, 2.1, 2.2], "cloud": [0.6, 2.3, 2.6, 9.0],
        "status": ["delivered"] * 4,
    })
    assert recovery_time(link, outage=(1.0, 2.0)) == pytest.approx(0.6)  # 2.6 - 2.0, the 4th never waited
    assert largest_buffer(link) == 2


def test_messages_that_waited_only_in_the_warm_up_do_not_count() -> None:
    # The measurement starts at second 0. In the first second of the warm-up, all devices send their first value.
    link = pd.DataFrame({"queued": [-9.0, -8.9, -8.8, 1.0], "sent": [-8.0, -7.0, -6.0, 1.5]})
    assert largest_buffer(link) == 1


def test_messages_that_already_wait_when_the_measurement_starts_do_count() -> None:
    link = pd.DataFrame({"queued": [-2.0, -1.0, 5.0], "sent": [1.0, 2.0, 5.5]})
    assert largest_buffer(link) == 2


def test_the_independent_check_counts_the_same_waiting_messages() -> None:
    dice = random.Random(1)
    for _ in range(200):
        starts = [dice.randint(-10, 20) for _ in range(dice.randint(0, 12))]
        rows = [{"queued": start, "sent": start + dice.randint(0, 8)} for start in starts]
        assert largest_buffer(pd.DataFrame(rows, columns=["queued", "sent"])) == most_waiting(rows)


def test_recovery_is_unknown_without_an_outage_or_when_messages_never_arrived() -> None:
    link = pd.DataFrame({"queued": [1.2], "sent": [2.0], "cloud": [NONE], "status": ["undelivered"]})
    assert math.isnan(recovery_time(link, outage=None))
    assert math.isnan(recovery_time(link, outage=(1.0, 2.0)))
    assert math.isnan(recovery_time(link.iloc[:0], outage=(1.0, 2.0)))


def test_a_lost_message_does_not_block_the_recovery() -> None:
    link = pd.DataFrame({"queued": [1.2, 1.4], "sent": [2.0, 2.1], "cloud": [2.4, NONE],
                         "status": ["delivered", "lost"]})
    assert recovery_time(link, outage=(1.0, 2.0)) == pytest.approx(0.4)


def test_resources_of_a_program_that_did_not_run_are_zero() -> None:
    samples = pd.DataFrame({"gateway_cpu_pct": [2.0, 4.0], "gateway_memory_mb": [30.0, 32.0],
                            "cloud_cpu_pct": [NONE, NONE], "cloud_memory_mb": [NONE, NONE]})
    result = resource_metrics(samples)
    assert result["gateway_cpu_pct"] == pytest.approx(3)
    assert (result["gateway_memory_mb"], result["gateway_memory_peak_mb"]) == (pytest.approx(31), 32)
    assert (result["cloud_cpu_pct"], result["cloud_memory_mb"]) == (0, 0)
    assert result["total_cpu_pct"] == pytest.approx(3)
