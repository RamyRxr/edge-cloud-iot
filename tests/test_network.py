"""Tests of the simulated network between the gateway and the cloud."""
import time

import pytest

from network import DELIVERED, LOST, UNDELIVERED, Link, LinkPlanner, LinkSettings


def settings(delay_s: float = 0.02, loss: float = 0.0, bandwidth_bps: int = 1_000_000,
             outage: tuple[float, float] | None = None, seed: int = 101) -> LinkSettings:
    return LinkSettings(delay_s, loss, bandwidth_bps, outage, seed)


def test_message_arrives_after_sending_time_and_delay() -> None:
    transfer = LinkPlanner(settings(delay_s=0.2)).plan("m1", size_bytes=125, now=100.0)
    assert transfer.sent_at == 100.0
    assert transfer.arrives_at == pytest.approx(100.0 + 0.001 + 0.2)  # 1000 bits at 1 Mbps = 1 ms


def test_messages_wait_for_the_one_before() -> None:
    planner = LinkPlanner(settings(bandwidth_bps=8000))
    first, second = planner.plan("m1", 1000, now=5.0), planner.plan("m2", 1000, now=5.0)
    assert (first.sent_at, second.sent_at) == (5.0, 6.0)  # 8000 bits at 8000 bps = 1 second


def test_delay_is_counted_once_even_when_messages_queue() -> None:
    planner = LinkPlanner(settings(delay_s=10, bandwidth_bps=8000))
    transfers = [planner.plan(f"m{n}", 1000, now=0.0) for n in range(3)]
    assert [transfer.arrives_at for transfer in transfers] == [11.0, 12.0, 13.0]


def test_rate_never_exceeds_the_limit() -> None:
    planner = LinkPlanner(settings(bandwidth_bps=64_000))
    transfers = [planner.plan(f"m{n}", 160, now=n * 0.01) for n in range(1000)]  # 128 kbps offered
    sent_first_five_seconds = sum(t.size_bytes * 8 for t in transfers if t.sent_at < 5)
    assert sent_first_five_seconds <= 64_000 * 5 + 160 * 8


def test_loss_is_repeatable_and_close_to_the_probability() -> None:
    ids = [f"dev-{device:03d}-{seq:06d}" for device in range(1, 101) for seq in range(10, 70)]

    def lost(seed: int) -> list[str]:
        planner = LinkPlanner(settings(loss=0.05, seed=seed))
        return [message_id for message_id in ids if planner.plan(message_id, 150, now=0.0).lost]

    assert lost(101) == lost(101)
    assert lost(101) != lost(102)
    assert 240 <= len(lost(101)) <= 360  # 5% of 6000 is 300


def test_no_loss_when_the_probability_is_zero() -> None:
    planner = LinkPlanner(settings(loss=0.0))
    assert not any(planner.plan(f"m{n}", 150, now=0.0).lost for n in range(1000))


def test_outage_holds_messages_and_releases_them_in_order() -> None:
    planner = LinkPlanner(settings(bandwidth_bps=8000, outage=(10.0, 20.0)))
    before = planner.plan("m1", 100, now=9.0)
    during = [planner.plan(f"m{n}", 100, now=n) for n in (12.0, 15.0)]
    after = planner.plan("m9", 100, now=30.0)
    assert before.sent_at == 9.0
    assert [transfer.sent_at for transfer in during] == [20.0, 20.1]  # still limited by the bandwidth
    assert after.sent_at == 30.0


def run_link(link_settings: LinkSettings, count: int, stop_after_s: float) -> tuple[list[str], list]:
    delivered: list[str] = []
    records: list = []
    link = Link(link_settings, lambda payload: delivered.append(payload.decode()), records.append,
                stop_at=time.time() + stop_after_s)
    for number in range(count):
        link.send(f"m{number}", f"m{number}".encode(), size_bytes=100)
    link.close()
    return delivered, records


def test_link_really_delays_messages_and_keeps_their_order() -> None:
    delivered, records = run_link(settings(delay_s=0.05), count=20, stop_after_s=5)
    assert delivered == [f"m{number}" for number in range(20)]
    lateness = [record.delivered_at - record.transfer.arrives_at for record in records]
    assert min(lateness) >= 0 and max(lateness) < 0.02
    assert all(record.delivered_at - record.transfer.sent_at >= 0.05 for record in records)


def test_lost_messages_are_never_delivered() -> None:
    delivered, records = run_link(settings(loss=0.5, delay_s=0), count=200, stop_after_s=5)
    lost = {record.transfer.message_id for record in records if record.status == LOST}
    assert 0 < len(lost) < 200
    assert not lost & set(delivered)
    assert len(lost) + len(delivered) == 200


def test_messages_that_cannot_arrive_before_the_end_are_undelivered() -> None:
    # 100 bytes at 8000 bps = 0.1 s each, so only about 5 of 20 fit into half a second
    delivered, records = run_link(settings(delay_s=0, bandwidth_bps=8000), count=20, stop_after_s=0.55)
    statuses = [record.status for record in records]
    assert statuses.count(DELIVERED) == len(delivered) == 5
    assert statuses.count(UNDELIVERED) == 15
