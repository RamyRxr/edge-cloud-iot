# Edge–Cloud Intelligence for IoT

**Where should sensor data be processed: in the cloud, at the edge, or in both places?**

This project simulates up to 100 IoT devices in Python, sends their readings through MQTT, and measures three
architectures in the same seven scenarios, from a normal network to a slow, lossy, overloaded or disconnected one.
Every number comes from a run that anybody can repeat.

**Full report:** [PDF](report/report.pdf) or [Markdown](report/report.md). The first page is a summary.

**Short version:** 12 slides as [PDF](presentation/slides.pdf) or [PowerPoint](presentation/slides.pptx) with speaker notes.

**Demo:** a [video](presentation/demo.mp4) of 32 seconds repeats an experiment and compares it with the original.

![Cloud-only: the gateway passes on every message, the cloud decides](graphs/architecture_cloud.png)
![Edge-only: the gateway decides, the cloud is not needed](graphs/architecture_edge.png)
![Hybrid: the gateway decides and sends a selection to the cloud](graphs/architecture_hybrid.png)

## Results

**A decision that must not wait for the network belongs at the edge.** Averages of 10 runs with 100 devices:

| | Cloud-only | Edge-only | Hybrid |
|---|---|---|---|
| Time until the decision, normal network (S3) | 23 ms | 0.8 ms | 0.8 ms |
| Time until the decision, 200 ms delay (S4) | 203 ms | 0.8 ms | 0.8 ms |
| Time until the decision, outage of 30 s (S7) | 8.6 s | 0.7 ms | 0.7 ms |
| Readings that received a decision, 5% loss (S5) | 95% | 100% | 100% |
| Readings that received a decision, only 64 kbps (S6) | 55% | 100% | 100% |
| Data sent to the cloud in 60 s (S3) | 949 kB | 0 kB | 215 kB |

- **Cloud-only** is fast enough while the network works. During an outage, it notices events up to 30 seconds late. On
  a slow line, 46% of the events are still undetected when the run ends.
- **Edge-only** decides at once in every scenario, but the cloud learns nothing.
- **Hybrid** decides as quickly as Edge-only and informs the cloud with 23% of the data. In return, it needs logic in
  two places, and the records in the cloud can have gaps.

![Latency in all scenarios: Cloud-only between 23 ms and 26 s, Edge-only and Hybrid about 1 ms](graphs/latency.png)

All programs run on one computer, and the network to the cloud is simulated. The order of the architectures can be
transferred to real systems, the exact times cannot.
[Section 8 of the report](report/report.md#8-limitations-and-threats-to-validity) explains the limits. All numbers are
in [`results/summary/tables.md`](results/summary/tables.md), and more graphs are in [`graphs/`](graphs/).

## Setup

You need **Python 3.11 or newer** and the MQTT broker **Mosquitto 2**. Developed and tested on macOS with Python
3.15. Linux should work but was not tested. Windows is not supported, because the programs are stopped with Unix
signals.

Download the project with git, or with **Code > Download ZIP** on GitHub, and go into its folder:

```bash
git clone https://github.com/RamyRxr/edge-cloud-iot.git
```

```bash
cd edge-cloud-iot
```

Then use the commands for your system.

**macOS,** with [Homebrew](https://brew.sh). The second command uses the new Python from Homebrew, because `python3`
alone often starts Apple's old version:

```bash
brew install python mosquitto
```

```bash
$(brew --prefix)/bin/python3 -m venv .venv
```

**Debian 12, Ubuntu 24.04 or newer.** Older versions have an older Python:

```bash
sudo apt install python3-venv mosquitto mosquitto-clients
```

```bash
python3 -m venv .venv
```

**Then, on every system,** install the libraries:

```bash
.venv/bin/pip install -r requirements.txt
```

The broker is started and stopped automatically. If another broker already uses port 1883, add `--port 1884` to every
`src/run.py` command below, so that the project starts its own broker with the right settings. On Debian and Ubuntu this
is normal, because the installation also starts a broker.

## Run it

A demo of about 20 seconds that shows what every program prints:

```bash
.venv/bin/python src/run.py --scenario S1 --arch hybrid --reps 1 --quick --verbose --force
```

![Output of the demo: the devices sent 120 messages, the gateway delivered 23 to the cloud, 2 events](screenshots/demo_run.png)

The gateway received 120 readings and sent only 23 of them to the cloud, including both events. The sensor data comes
from a seed, so these numbers are the same each time you start the demo. Latency and CPU are measured, so they change.

The demo repeats the first 12 seconds of a saved run. This command compares both, message by message:

```bash
.venv/bin/python src/compare.py results/quick/S1_hybrid_seed101
```

```
S1_hybrid_seed101: 120 messages, compared with the 700 messages in results/raw/S1_hybrid_seed101
    event or not          120 of 120 the same
    forwarded or not      120 of 120 the same
    arrived in the cloud  120 of 120 the same
```

### Repeat the experiment

The results of all 210 runs are part of this repository, and finished runs are skipped. So give the folder with the saved
results another name before you start your own runs:

```bash
mv results/raw results/raw_original
```

One scenario and one architecture with 10 repetitions, about 13 minutes:

```bash
.venv/bin/python src/run.py --scenario S1 --arch edge --reps 10
```

The full experiment with 210 runs, about 4.5 hours. It can be interrupted and started again. On a Mac, connect the
charger and put `caffeinate -is` in front of the command, so the computer stays awake:

```bash
.venv/bin/python src/run.py --all
```

Tables and graphs from the results. This replaces the files in `results/summary` and `graphs`. If runs are missing, it
lists them and uses the others:

```bash
.venv/bin/python src/analyze.py
```

An independent check that recalculates the results from the raw messages, without the code that produced them:

```bash
.venv/bin/python src/verify.py
```

With all runs, it prints `210 runs checked, 0 problems`.

**Will your numbers be the same?** Almost. The readings and the lost messages come from the seeds, so they do not change
when you repeat a run. Six of the runs were repeated with a new installation: of 30,600 measured messages, only one had
another result. It was the last message on the overloaded line of S6 and still arrived, because it was sent 5 ms
earlier. Times, CPU and memory are measured, so they depend on your computer.

This compares your runs with the original ones, message by message, including the warm-up:

```bash
.venv/bin/python src/compare.py results/raw/* --saved results/raw_original
```

To get the original results back, with their tables and graphs:

```bash
mv results/raw results/raw_own && mv results/raw_original results/raw && .venv/bin/python src/analyze.py
```

`.venv/bin/python src/run.py --help` shows all options.

## Configuration

| | Devices | Delay | Loss | Bandwidth | Outage |
|---|---|---|---|---|---|
| **S1** Baseline | 10 | 20 ms | 0% | 1 Mbps | |
| **S2** Medium scale | 50 | 20 ms | 0% | 1 Mbps | |
| **S3** Large scale | 100 | 20 ms | 0% | 1 Mbps | |
| **S4** High latency | 100 | **200 ms** | 0% | 1 Mbps | |
| **S5** Message loss | 100 | 20 ms | **5%** | 1 Mbps | |
| **S6** Limited bandwidth | 100 | 20 ms | 0% | **64 kbps** | |
| **S7** Disconnection | 100 | 20 ms | 0% | 1 Mbps | **second 20 to 50** |

Every device sends one reading per second. A run has 10 s of warm-up, 60 s of measurement and up to 15 s to wait for
late messages.

All values are in [`config/scenarios.yaml`](config/scenarios.yaml), none is hidden in the code. The settings of the
broker are in [`config/mosquitto.conf`](config/mosquitto.conf).

To try your own values, change `scenarios.yaml` and start a short run of the same scenario. If you change the loss of S5
from `0.05` to `0.2`, for example, this command shows a delivery ratio of 79.3% instead of 94.2%:

```bash
.venv/bin/python src/run.py --scenario S5 --arch cloud --reps 1 --quick --force
```

Short runs are saved in `results/quick` and never mixed with the others. Their duration and outage are in the part
`quick` of the file.

Two things only fit the original values: the labels in the graphs, and the sensor data of the saved results. If you
change the part `workload` or the times in the part `run`, the next run replaces the files in `data/`. With the original
values, the next run creates the original files again.

Each combination runs 10 times with the seeds 101 to 110. Inside a repetition, the three architectures receive
exactly the same readings, and the same messages are lost.

## Result files

| File | Content |
|---|---|
| `results/raw/<scenario>_<architecture>_seed<seed>/metrics.csv` | All metrics of one run |
| `results/raw/.../messages.csv.gz` | Every single message: when it was generated, decided, sent and received |
| `results/raw/.../resources.csv` | CPU and memory, once per second |
| `results/raw/.../run.json` | The exact settings of the run |
| `results/summary/all_runs.csv` | All runs in one table |
| `results/summary/summary.csv` | Average and standard deviation per scenario and architecture |
| `graphs/` | Graphs and architecture diagrams |

The definition of each metric is at the top of [`src/metrics.py`](src/metrics.py).

## How it works

| Program | Job |
|---|---|
| `src/workload.py` | Generates the sensor readings from a seed |
| `src/devices.py` | Sends them like 10, 50 or 100 real devices |
| `src/gateway.py` | Edge gateway: passes on, decides, or decides and filters, depending on the mode |
| `src/network.py` | Simulated link to the cloud: delay, loss, bandwidth, outage |
| `src/cloud.py` | Cloud service with an SQLite database |
| `src/run.py`, `src/experiment.py` | Start the programs, measure, check and repeat |
| `src/analyze.py`, `src/charts.py` | Tables and graphs |
| `src/verify.py` | Checks the results again with independent code |
| `src/compare.py` | Compares repeated runs with the original ones, message by message |

An **event** is a reading with `temperature > 35` or `humidity > 80`. In Hybrid mode, the gateway sends a reading to
the cloud if it is an event, or if the temperature changed by at least 0.5 °C or the humidity by at least 2% since
the last reading it sent for this device.

The cloud stores what it receives in an SQLite database. The option `--keep-files` keeps this database after the run.
These are the statistics per device after a short Cloud-only run
(`--scenario S1 --arch cloud --reps 1 --quick --force --keep-files`):

![Ten devices with 12 messages each. Only dev-010 had events, its humidity reached 80.8%](screenshots/database.png)

### Message format

```json
{
  "device_id": "dev-007",
  "message_id": "dev-007-000042",
  "seq": 42,
  "timestamp": 1798000000.123,
  "temperature": 36.4,
  "humidity": 58.2,
  "light": 410
}
```

| Field | Meaning |
|---|---|
| `device_id` | Which device sent it |
| `message_id` | Unique: device and sequence number. Used to find missing and duplicated messages |
| `seq` | Counter of the device, one per second, starting at 0 |
| `timestamp` | Moment of the measurement, in seconds since 1970, set just before sending |
| `temperature` | °C, between 18 and 40 |
| `humidity` | %, between 30 and 90 |
| `light` | Light intensity between 0 and 1000 (optional field) |
| `event` | Only on messages forwarded in Hybrid mode: the decision already made at the edge |

### MQTT topics

| Path | Topic |
|---|---|
| Device to gateway | `iot/devices/{device_id}/telemetry` |
| Gateway subscription | `iot/devices/+/telemetry` |
| Gateway to cloud, through the simulated network | `iot/cloud/telemetry` |

All messages use MQTT QoS 1. To watch them, start this in a second terminal while a run is active. If the run uses
another port, add it here too, for example `-p 1884`:

```bash
mosquitto_sub -h 127.0.0.1 -v -t 'iot/#'
```

![Eight devices send a reading, and only the one from dev-010 also appears on the topic of the cloud](screenshots/live_messages.png)

A part of the output during the demo. Eight devices send a reading, but only the one from `dev-010` is forwarded to the
cloud (blue), because a humidity of 80.3% is an event.

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest
```

![All 197 tests passed in 16 seconds](screenshots/tests.png)

The tests also start the real programs in nine short experiments and check, for example, that Edge-only works without
the cloud, that exactly the planned messages are lost, and that a repeated run has the same result as the original.

## License

[MIT License](LICENSE): you may use, change and share this project if you keep the license text in it.
