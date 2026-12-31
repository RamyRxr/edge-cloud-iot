"""Runs the experiments.

python src/run.py --scenario S1 --arch edge --reps 10
python src/run.py --pilot        every scenario and architecture once
python src/run.py --all          the full experiment: 7 scenarios x 3 architectures x 10 seeds
python src/run.py --scenario S1 --arch hybrid --reps 1 --quick --verbose      a short demo

Finished runs are skipped, so an interrupted experiment continues where it stopped.
"""
import argparse
import json
import platform
import signal
import subprocess
import sys
import time
import traceback
from importlib.metadata import version
from pathlib import Path
from typing import Any

import psutil

from broker import DEFAULT_PORT, find_broker, is_listening, running_broker
from experiment import RESULT_FILE, RunPlan, execute
from settings import ROOT, load_config
from workload import write_workloads

ATTEMPTS = 3  # a run that fails for a technical reason is repeated


def plan_runs(scenarios: list[str], architectures: list[str], seeds: list[int]) -> list[RunPlan]:
    """Repetition by repetition, and each time another architecture goes first.

    If the computer slowly gets warmer or busier, all architectures are affected equally.
    """
    plans = []
    for number, seed in enumerate(seeds):
        first = number % len(architectures)
        order = architectures[first:] + architectures[:first]
        plans += [RunPlan(scenario, architecture, seed) for scenario in scenarios for architecture in order]
    return plans


def quick_config(config: dict[str, Any]) -> dict[str, Any]:
    """The same scenarios with short times, to try things out. Never used as results."""
    quick = config["quick"]
    scenarios = {
        name: {**scenario, "outage_s": quick["outage_s"]} if "outage_s" in scenario else scenario
        for name, scenario in config["scenarios"].items()
    }
    return {**config, "run": quick["run"], "scenarios": scenarios, "results_folder": quick["results_folder"]}


def describe(metrics: dict[str, Any]) -> str:
    return (f"latency {metrics['latency_mean_ms']:9.1f} ms | throughput {metrics['throughput_msg_s']:5.1f} msg/s | "
            f"delivery {metrics['delivery_ratio_pct']:5.1f} % | sent {metrics['network_bytes'] / 1000:6.1f} kB | "
            f"CPU {metrics['total_cpu_pct']:4.1f} %")


def run_with_retries(config: dict[str, Any], plan: RunPlan, folder: Path, options: argparse.Namespace) -> bool:
    """Every attempt gets a fresh broker, so a broker that crashed cannot ruin the runs after it."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with running_broker(options.port):
                metrics = execute(config, plan, options.port, folder, options.verbose, options.keep_files)
        except Exception as error:  # whatever goes wrong, the other runs must continue
            print(f"    attempt {attempt} of {ATTEMPTS} failed: {error!r}", flush=True)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        else:
            (folder / "error.txt").unlink(missing_ok=True)
            print(f"    {describe(metrics)}", flush=True)
            return True
    return False


def run_all(config: dict[str, Any], plans: list[RunPlan], results: Path,
            options: argparse.Namespace) -> tuple[int, list[str]]:
    """Do every run that is not finished yet. Returns how many were skipped, and the names of failed runs."""
    skipped, failed = 0, []
    for number, plan in enumerate(plans, start=1):
        print(f"[{number}/{len(plans)}] {time.strftime('%H:%M:%S')} {plan.name}", flush=True)
        if (results / plan.name / RESULT_FILE).exists() and not options.force:
            print("    already finished, skipped", flush=True)
            skipped += 1
        elif not run_with_retries(config, plan, results / plan.name, options):
            failed.append(plan.name)
    return skipped, failed


def processor_name() -> str:
    if sys.platform != "darwin":
        return platform.processor()
    # Python only says "arm" on a Mac
    command = ["sysctl", "-n", "machdep.cpu.brand_string"]
    return subprocess.run(command, capture_output=True, text=True, check=False).stdout.strip()


def save_environment(folder: Path) -> None:
    """The computer and the versions, so readers know where the numbers come from."""
    broker = subprocess.run([find_broker(), "-h"], capture_output=True, text=True, check=False).stdout
    environment = {
        "system": platform.platform(), "processor": processor_name(), "cores": psutil.cpu_count(),
        "memory_gb": round(psutil.virtual_memory().total / 2**30), "python": platform.python_version(),
        "broker": broker.splitlines()[0] if broker else "unknown",
        "libraries": {name: version(name) for name in ("paho-mqtt", "psutil", "pandas")},
    }
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "environment.json").write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8")


def parse_arguments(config: dict[str, Any]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the experiments", epilog="See README.md for examples.")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--scenario", nargs="+", choices=list(config["scenarios"]))
    what.add_argument("--all", action="store_true", help="every scenario, architecture and seed")
    what.add_argument("--pilot", action="store_true", help="every scenario and architecture once")
    parser.add_argument("--arch", nargs="+", choices=config["architectures"], default=config["architectures"])
    parser.add_argument("--reps", type=int, default=len(config["seeds"]), help="repetitions, one seed each")
    parser.add_argument("--quick", action="store_true", help="short times, only to try things out")
    parser.add_argument("--force", action="store_true", help="repeat runs that are already finished")
    parser.add_argument("--keep-files", action="store_true", help="keep the logs and the database of the cloud")
    parser.add_argument("--verbose", action="store_true", help="show what the programs print")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    options = parser.parse_args()
    if not 1 <= options.reps <= len(config["seeds"]):
        parser.error(f"--reps must be between 1 and {len(config['seeds'])}, one for each seed in the config")
    return options


def stop_cleanly(signal_number: int, _frame: Any) -> None:
    """Stopping the runner must also stop the programs it started, so it exits the normal way."""
    sys.exit(128 + signal_number)


def handle_stop_signals() -> None:
    """Ctrl+C, a kill command and a closed terminal."""
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) != signal.SIG_IGN:  # "nohup" asks to survive a closed terminal
            signal.signal(number, stop_cleanly)


def main() -> int:
    handle_stop_signals()
    config = load_config()
    options = parse_arguments(config)
    write_workloads(config, config["seeds"])
    if options.quick:
        config = quick_config(config)
    scenarios = options.scenario or list(config["scenarios"])
    seeds = config["seeds"][:1 if options.pilot else options.reps]
    plans = plan_runs(scenarios, options.arch, seeds)
    results = ROOT / config["pilot_folder" if options.pilot else "results_folder"]
    save_environment(results)

    if is_listening(options.port):
        print(f"Note: port {options.port} is already in use. The runs use the broker that listens there, with its "
              f"settings. Add for example --port {options.port + 1} to start a separate one.", flush=True)
    started = time.time()
    try:
        skipped, failed = run_all(config, plans, results, options)
    except SystemExit:
        advice = "Without --force, the" if options.force else "The"
        print(f"Stopped. Finished runs are saved. {advice} same command continues with the others.", flush=True)
        raise
    minutes = (time.time() - started) / 60
    print(f"Done in {minutes:.0f} minutes: {len(plans) - skipped - len(failed)} finished, "
          f"{skipped} skipped, {len(failed)} failed {failed or ''}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
