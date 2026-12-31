"""Compares repeated runs with the saved runs of the report, message by message.

The sensor data and the lost messages come from the seed. So a repeated run must find the same
events, forward the same messages and lose the same ones. Only the times are different, because
they are measured.

python src/compare.py results/quick/S1_hybrid_seed101                 after a short run
python src/compare.py results/raw/* --saved results/raw_original      after your own full runs

There is one exception: Cloud-only in S6. Its slow network cannot send everything before the run
ends, so in a full run the last message can have another result. In a short run, this is true for
many messages.
"""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd

from experiment import RESULT_FILE
from settings import ROOT, load_config

QUESTIONS = {"event": "event or not", "forwarded": "forwarded or not", "arrived": "arrived in the cloud"}
SHOWN_MESSAGES = 5  # a list of all different messages could be very long


def read_answers(folder: Path) -> pd.DataFrame:
    """The answer to each question for every message of a run, including the warm-up."""
    messages = pd.read_csv(folder / "messages.csv.gz", index_col="message_id")
    return messages[["event", "forwarded"]].assign(arrived=messages["cloud"].notna())


def compare_runs(new: Path, saved: Path) -> pd.DataFrame:
    """One row per message of the new run, one column per question: is the answer the same?"""
    answers = read_answers(new)
    expected = read_answers(saved).reindex(answers.index)
    # Nobody decides about a message that Cloud-only lost. No answer in both runs is also the same answer.
    return (answers == expected) | (answers.isna() & expected.isna())


def sensor_data(folder: Path) -> str:
    """The fingerprint of the file with the sensor data."""
    return pd.read_csv(folder / RESULT_FILE, dtype=str)["workload_sha256"].iloc[0]


def find_obstacle(new: Path, saved: Path) -> str | None:
    """The reason why two runs cannot be compared, or None."""
    if new.resolve() == saved.resolve():
        return "because this is the saved run itself"
    for folder in (new, saved):
        if not (folder / RESULT_FILE).exists():
            return f"because {os.path.relpath(folder)} is missing or unfinished"
    if sensor_data(new) != sensor_data(saved):
        return "because the two runs used different sensor data"
    return None


def show_comparison(new: Path, saved: Path, is_only_run: bool) -> pd.Series | None:
    """Prints the comparison of one run. Returns for every message if all answers are the same."""
    if obstacle := find_obstacle(new, saved):
        print(f"{saved.name}: not compared, {obstacle}")
        return None
    same = compare_runs(new, saved)
    is_same = same.all(axis=1)
    saved_count = len(read_answers(saved))
    if is_same.all() and not is_only_run:
        print(f"{saved.name}: {len(same)} messages, {saved_count} in the saved run, all the same")
        return is_same
    print(f"{saved.name}: {len(same)} messages, compared with the {saved_count} messages in {os.path.relpath(saved)}")
    for question, text in QUESTIONS.items():
        print(f"    {text:22}{same[question].sum()} of {len(same)} the same")
    if different := list(is_same.index[~is_same]):
        more = f" and {len(different) - SHOWN_MESSAGES} more" if len(different) > SHOWN_MESSAGES else ""
        print(f"    Different: {', '.join(different[:SHOWN_MESSAGES])}{more}")
    return is_same


def parse_arguments(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare repeated runs with the saved ones, message by message")
    parser.add_argument("runs", nargs="+", type=Path, help="folders of the repeated runs")
    parser.add_argument("--saved", type=Path, default=ROOT / load_config()["results_folder"],
                        help="folder with the saved runs (default: the results of the report)")
    return parser.parse_args(arguments)


def main() -> int:
    options = parse_arguments()
    folders = [path for path in options.runs if not path.is_file()]  # results/raw also has a file about the computer
    results = [show_comparison(folder, options.saved / folder.resolve().name, len(folders) == 1) for folder in folders]
    compared = [is_same for is_same in results if is_same is not None]
    not_compared = len(results) - len(compared)
    messages, different = sum(map(len, compared)), sum(int((~is_same).sum()) for is_same in compared)
    if len(folders) != 1:
        print(f"Runs compared: {len(compared)}, not compared: {not_compared}. "
              f"Messages: {messages}, with another result: {different}")
    return 0 if messages and not different and not not_compared else 1


if __name__ == "__main__":
    sys.exit(main())
