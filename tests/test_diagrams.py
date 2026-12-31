"""Tests of the architecture diagrams."""
from pathlib import Path

import pytest

from diagrams import boxes_of, draw_diagrams


@pytest.mark.parametrize(("architecture", "place"),
                         [("cloud", "Cloud service"), ("edge", "Edge gateway"), ("hybrid", "Edge gateway")])
def test_the_decision_is_marked_in_the_right_place(architecture: str, place: str) -> None:
    assert [box.title for box in boxes_of(architecture) if box.is_decision] == [place]


def test_edge_only_does_not_use_the_cloud() -> None:
    assert [box.title for box in boxes_of("edge") if not box.is_used] == [
        "Simulated network", "Cloud service", "Database"]


def test_three_diagrams_are_drawn(tmp_path: Path) -> None:
    names = draw_diagrams(tmp_path)
    assert len(names) == 3 and all((tmp_path / name).stat().st_size > 5000 for name in names)
