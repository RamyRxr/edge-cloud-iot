# Edge–Cloud Intelligence for IoT

**A reproducible comparison of Cloud-only, Edge-only and Hybrid processing under normal and degraded networks**

RamyRxr, December 2026

Code, data and all results: https://github.com/RamyRxr/edge-cloud-iot

---

## Summary

Should sensor data be processed in the cloud, on a gateway close to the sensors (the edge), or in both places? This
project implements all three architectures in Python with MQTT and compares them in 210 automatic runs. The seven
scenarios reach from 10 devices with a normal network to 100 devices with a disconnection of 30 seconds.

- **With a normal network,** all three architectures make every decision. Cloud-only needs 23 ms, and the edge about 1
  ms.
- **With a bad network,** only the decisions of Cloud-only suffer. On a slow line of 64 kbps, 46% of all events are
  still undetected at the end of a run. During an outage of 30 seconds, no decision is made at all.
- **Hybrid** decides as quickly as Edge-only and still informs the cloud, with 23% of the data. In return, it needs
  logic in two places, and the records in the cloud can have gaps.

A decision that must not wait for the network therefore belongs at the edge.

---

## 1. Introduction and problem

### 1.1 Context

IoT devices produce a steady stream of small messages: a temperature, a humidity value, a time. Most of them are
harmless. A few need a quick reaction, for example when a storage room becomes too hot. Some program has to look
at every reading and decide which kind it is.

That program can run in different places. In the **cloud** it is easy to manage and sees the data of all devices,
but every reading first has to cross a network that may be slow, overloaded or down. At the **edge**, on a gateway
close to the devices, the network matters less, but the machine is small and nobody else sees the data. A
**hybrid** design splits the work: decide locally, and send only a selection to the cloud.

### 1.2 Research question

> Where should IoT sensor data be processed: in the cloud, at the edge, or in both places?

The answer depends on the conditions, so the question is split into four:

1. How long does a decision take in each architecture, and what happens when the network becomes slow?
2. How many decisions are lost when the network loses messages?
3. How much data is sent to the cloud, and what happens when there is not enough bandwidth?
4. What happens during a temporary disconnection, and how long does the recovery take?

### 1.3 Approach

The three architectures are implemented in Python and connected with MQTT, a messaging protocol that is common in
IoT. Up to 100 simulated devices send one reading per second. Between the gateway and the cloud, a network
simulator adds delay, message loss, a bandwidth limit or an outage.

Each architecture runs in seven scenarios with ten repetitions, 210 runs in total. In every repetition the three
architectures receive exactly the same readings, and the network drops the same messages if they are sent.
Differences in the results therefore come from the architecture and not from the data.

### 1.4 Expectations

These expectations were written down before the final runs, from calculations and not from results. Section 7
compares them with what was measured.

| Condition | Expectation |
|---|---|
| Normal network (S1 to S3) | All architectures keep up with the load. Cloud-only needs at least 20 ms more per decision, because that is the delay of the link |
| High latency (S4) | Cloud-only becomes slower by the added delay. The other two do not change |
| Message loss (S5) | Cloud-only loses about 5% of its decisions. Hybrid loses about 5% of its forwarded copies, but no decision |
| Limited bandwidth (S6) | The link can carry about 50 messages per second and Cloud-only needs 100, so it falls further and further behind |
| Disconnection (S7) | Cloud-only makes no decisions for 30 seconds and then works through a backlog of about 3000 messages |

---

## 2. Related work

### 2.1 What "edge" means

Shi et al. [1] use a wide definition: the edge is any computing and network resource on the path between the data
sources and the cloud data centers. NIST [3] is stricter. In its model, the edge is the network layer of the end
devices themselves, and *fog* nodes are the machines between these devices and the central cloud.

This report follows the wide definition and calls the gateway "the edge". A reader who uses the terms of NIST would
call the same gateway a fog node.

### 2.2 Reasons to process data near its source

Satyanarayanan [2] names four advantages of computing close to the devices:

| Advantage | Where it appears in this project |
|---|---|
| Faster responses, because the distance is short | Latency in all scenarios, above all S4 |
| Less data sent to the cloud, because raw data is analyzed first | Network bytes in all scenarios, above all S6 |
| Privacy rules can be applied before data leaves the site | Not measured |
| Failures of the cloud or the network can be hidden for a while | S7 |

The possible gain in response time is large. Shi et al. [1] report an experiment in which face recognition took
169 ms at the edge instead of 900 ms in the cloud. The network alone is a considerable part of such times: a
measurement cited in [2] found an average round trip of 74 ms between 260 places in the world and the nearest
data center of a large cloud provider.

### 2.3 Experimental comparisons

| Study | Compared | Setup | Main result |
|---|---|---|---|
| Silva et al. [4], 2019 | Cloud-only and hybrid | Computing cluster, taxi and video data, several bandwidths | Bandwidth influences every metric. Hybrid processing reduces the data sent and the cost, but does not always improve performance |
| Rosendo et al. [5], 2023 | Cloud-centric and hybrid | Real edge devices and cloud servers, images over a very slow link, 100 measurements per configuration | Hybrid was faster: 24 instead of 27 s at 15 Kbit, 11 instead of 13 s at 25 Kbit |
| Altaie et al. [6], 2026 | Edge and cloud | Simulation on one computer with an MQTT broker, 30 runs per architecture | Average latency of 40 ms at the edge and 117 ms in the cloud, message loss of 0.1% and 1.0% |

Two points are important for this project.

**The edge is not automatically faster.** In the experiments of Silva et al. [4], preparing the data at the edge
took extra time. With enough bandwidth, this made the hybrid version slower than the cloud version. The advantage
appeared when the bandwidth was scarce. Rosendo et al. [5] saw the same tendency: the more bandwidth there was, the
smaller the difference became.

**Simulations measure what they are given.** Altaie et al. [6] set the delay and the loss rate of both architectures
as inputs, as this project does. Such a study cannot discover how slow a real network is. It can show how an
architecture reacts to a network with known properties, and this is what the present report does.

### 2.4 MQTT and its delivery guarantee

MQTT programs do not talk to each other directly. They publish messages to a *broker*, and the broker passes them to
every program that subscribed. The standard [7] defines three quality levels. This project uses level 1, "at least
once": the sender keeps a message until its arrival is confirmed. The message is therefore assured to arrive, but it
may arrive twice. For this reason every message in this project has a unique ID, and duplicates are counted
separately.

This guarantee protects against problems on a connection. It does not protect against the loss in scenario S5,
because the simulator removes these messages before MQTT receives them. Section 8 returns to this point.

### 2.5 What this project adds

Study [6] compares edge and cloud without a hybrid version. Studies [4] and [5] compare the cloud with a hybrid
version, without an Edge-only version, and do not report experiments with message loss or disconnections.

This project compares all three architectures in one experiment, with identical data and identical network
conditions. It includes message loss, limited bandwidth and a 30-second disconnection. All code, settings, random
seeds and raw results are published, so every number can be checked and every run can be repeated.

---

## 3. Requirements and architecture

### 3.1 Requirements

The scenarios and metrics follow a university project brief. Details that the brief leaves open were decided for this
project and are marked in section 5.

| | Requirement |
|---|---|
| Functional | Simulate 10, 50 and 100 devices that send one reading per second |
| | Send readings as JSON messages with a unique ID over MQTT |
| | Validate messages, recognize duplicates and detect events |
| | Process the same data in three architectures: Cloud-only, Edge-only and Hybrid |
| | Simulate delay, message loss, limited bandwidth and a temporary disconnection |
| Quality | **Repeatable:** the same seed gives the same data and the same lost messages |
| | **Fair:** the three architectures differ only in where the work is done |
| | **Automatic:** one command runs, checks and measures everything |
| | **Accessible:** one normal computer is enough, no paid cloud service |

### 3.2 Components

| Component | Job |
|---|---|
| Device simulator | Sends the prepared readings of all devices, each at its planned moment |
| MQTT broker | Passes messages between the programs |
| Edge gateway | Receives all readings. Its job depends on the architecture |
| Network simulator | Part of the gateway. Every message to the cloud passes through it and is delayed, dropped or held back |
| Cloud service | A local program with a database that plays the role of the cloud |

Network effects are applied only between the gateway and the cloud. The connection from the devices to the gateway is
a local one without added effects, like a sensor network inside a building.

### 3.3 The three architectures

![Cloud-only](../graphs/architecture_cloud.png)

*Figure 1. Cloud-only: the network lies between the reading and the decision.*

![Edge-only](../graphs/architecture_edge.png)

*Figure 2. Edge-only: nothing leaves the gateway.*

![Hybrid](../graphs/architecture_hybrid.png)

*Figure 3. Hybrid: the gateway decides first and then sends a selection to the cloud.*

| | Cloud-only | Edge-only | Hybrid |
|---|---|---|---|
| Who decides | Cloud | Gateway | Gateway |
| Sent to the cloud | Every reading | Nothing | Events and real changes |
| Job of the cloud | Validate, decide, store | Not started at all | Store, statistics per device |
| A network problem affects | The decision itself | Nothing | Only the copy in the cloud |

The last line is the most important one. In Cloud-only, the network lies between the reading and the decision. In the
other two architectures, the decision is already made when the network comes into play.

### 3.4 Event rule and Hybrid filter

A reading is an **event** if `temperature > 35 °C` or `humidity > 80%`. The rule exists only once in the code, and the
gateway and the cloud call the same function.

In Hybrid, the gateway forwards a reading if at least one of these conditions is true:

1. It is an event.
2. It is the first reading of the device.
3. The temperature changed by at least 0.5 °C, or the humidity by at least 2%, since the last *forwarded* reading of
   this device.

The comparison with the last forwarded reading is important. If each reading were compared with the previous one, a
slow drift of 0.3 °C per second would never be reported, although the temperature rises by 18 °C in a minute.

---

## 4. Implementation and technologies

### 4.1 Technologies

| Tool | Version | Role |
|---|---|---|
| Python | 3.15.3 | All programs |
| Mosquitto | 2.1.4 | MQTT broker |
| paho-mqtt | 2.2.0 | MQTT client library |
| SQLite | 3.55.0 | Database of the cloud service |
| PyYAML | 6.0.5 | Reads the configuration file |
| psutil | 7.2.2 | Measures the CPU |
| pandas, matplotlib | 3.1.2, 3.11.2 | Statistics and graphs |
| pytest | 9.2.0 | Tests |

### 4.2 Separate programs

The device simulator, the gateway and the cloud service are separate programs. They only exchange MQTT messages, as
they would on separate machines. This also makes it possible to measure the CPU and memory of the gateway and of the
cloud separately. A runner starts all programs, waits until each one is connected, and stops them after the run.

One MQTT connection carries the messages of all simulated devices. The gateway cannot see a difference, because every
message contains the ID of its device and is published on the topic of this device.

In the gateway and in the cloud, the MQTT library only puts incoming messages into a queue. The main loop of the
program takes them out and does the work. Slow work can therefore never block the network connection.

### 4.3 Network simulator

The simulator treats the link as a single lane that carries one message at a time. For each message it calculates
three moments:

```
start    = the later of: now, or the moment when the link is free again
           (if this falls into an outage: the end of the outage)
link free again = start + message size in bits / bandwidth
arrival  = link free again + delay
```

It then really holds the message back until its arrival time and passes it on. A message of 158 bytes, the average
size in these experiments, occupies the link for 1.3 ms at 1 Mbps and for 20 ms at 64 kbps.

| Effect | Behavior |
|---|---|
| Delay | Added once to every message |
| Loss | Decided from the seed and the message ID. The same messages are therefore lost in every architecture |
| Bandwidth | A lost message still occupies the link, because it was sent. Its bytes are counted |
| Outage | Messages wait in the gateway and are sent in their original order afterwards. A message that is already on its way still arrives |

Lost messages are not sent again by the application.

### 4.4 Invalid and duplicated messages

The program that decides checks every message first. It must be valid JSON, contain all required fields, and have
values of the right type. Invalid messages are counted and ignored. A message ID that was already processed is counted
as a duplicate and does not produce a second decision.

### 4.5 Precise timing

The results are times of a few milliseconds, so the programs must wait precisely. Two problems had to be solved:

- **Drift.** A loop that sends and then sleeps for one second becomes a little later with every message. The device
  simulator therefore calculates every moment from the start time of the run.
- **Late timers.** To save power, macOS wakes sleeping programs late, and how late changes during the day. In two
  measurements on the same morning, a single sleep of 20 ms ended 2.6 ms and 7.7 ms late on average. This error would
  be as large as a third of the simulated delay. The programs therefore sleep for only half of the remaining time,
  again and again, until the moment is reached. This was 0.2 ms late on average and never more than 0.3 ms.
  `examples/timer_precision.py` repeats this comparison on any computer.

### 4.6 Tests

The project has 197 automatic tests. Most of them check single functions with values that can be calculated by hand,
for example the arrival time of a message on a link with a known bandwidth. The others start the real programs in nine
short experiments and check, among other things, that:

- every device sends one message per second,
- Edge-only works without the cloud program,
- all three architectures detect exactly the same events,
- exactly the planned messages are lost, and a repeated run has the same result as the original one,
- nothing reaches the cloud during an outage and everything arrives afterwards.

The results themselves are checked a second time. `src/verify.py` reads the list of messages of every run and
recalculates the main metrics with separate, simple code that shares nothing with the rest of the project. It also
checks that every decision was correct, that exactly the planned messages were lost, and that the delay, the bandwidth
and the outage were really applied.

---

## 5. Methodology

### 5.1 Scenarios

| | Devices | Delay | Loss | Bandwidth | Special condition |
|---|---|---|---|---|---|
| S1 Baseline | 10 | 20 ms | 0% | 1 Mbps | |
| S2 Medium scale | 50 | 20 ms | 0% | 1 Mbps | |
| S3 Large scale | 100 | 20 ms | 0% | 1 Mbps | |
| S4 High latency | 100 | **200 ms** | 0% | 1 Mbps | |
| S5 Message loss | 100 | 20 ms | **5%** | 1 Mbps | |
| S6 Limited bandwidth | 100 | 20 ms | 0% | **64 kbps** | |
| S7 Disconnection | 100 | 20 ms | 0% | 1 Mbps | **No connection from second 20 to 50** |

S1 to S3 change only the number of devices. S4 to S7 use 100 devices and change exactly one property of the network
compared with S3. Every difference between S3 and one of these scenarios therefore has one known cause.

### 5.2 Sensor data

The readings are generated before the experiments and saved in files, one file per repetition. *The values in this
table are decisions of this project.*

| Property | Choice | Reason |
|---|---|---|
| Ranges | 18 to 40 °C, 30 to 90% humidity | Rooms, including overheated ones |
| Start values | 9 of 10 devices at 22 to 28 °C and 45 to 65%. Every tenth device at 33 to 37 °C and 75 to 85% | Most devices are quiet, a few are close to the limits and produce events |
| Changes | At most 0.3 °C and 1% per second | Real rooms change slowly |
| Moment of sending | Each device has its own fixed moment inside every second | Real devices are not synchronized |
| Seeds | 101 to 110 | One per repetition |

Between 6% and 9% of all readings are events, depending on the seed. S1 and S2 use the first 10 and 50 devices of the
same files.

### 5.3 Course of one run

```
  3 s          10 s              60 s                    up to 15 s
[ start ] [ warm-up ] [ measured window ............ ] [ late messages ]
           sent but     all results come from here      no new messages,
           not measured                                  only waiting
```

The warm-up removes effects of the start, for example the first connection. A message that has not arrived 15 seconds
after the measured window counts as not delivered. Every run starts with new programs and an empty database.

### 5.4 Metrics

| Metric | Definition |
|---|---|
| Latency | Time from the moment a reading is generated until the decision about it is made |
| Throughput | Decisions finished inside the 60-second window, divided by 60 |
| Delivery ratio | Readings with a decision, divided by all generated readings |
| Loss ratio | 100% minus the delivery ratio |
| Network load | Bytes of all messages sent to the cloud inside the window: content and topic, lost messages included, without the headers of MQTT and TCP |
| CPU | Gateway and cloud program, one sample per second, average over the window. 100% means one fully used core |
| Memory | Memory footprint of the same two programs, sampled in the same way |
| Waiting messages | The most messages that waited in the gateway at the same moment, without the warm-up |
| Recovery time (S7) | From the end of the outage until the last message that waited has reached the cloud |

Four details are needed to read the results correctly:

- **Latency only exists for messages that received a decision.** If many messages never arrive, the average describes
  the lucky ones and is too optimistic. Latency and delivery ratio must be read together.
- **A reading that Hybrid does not forward is not lost.** Its decision was made at the edge.
- **Edge-only has no recovery time,** because nothing waits for the cloud.
- **Memory means the memory footprint,** the value that the Activity Monitor of macOS shows. The more common value,
  the resident memory, was not reliable here: macOS compressed the memory of some programs in the middle of a run, and
  the resident memory of a gateway dropped from 32 to 17 MB although it still needed all of it. The footprint also
  counts compressed memory (manual page `footprint`).

All results are given as average and sample standard deviation of 10 repetitions.

### 5.5 Fair comparison

| Risk | Measure |
|---|---|
| Different data | All architectures of a repetition read the same file. Its checksum is saved with every run and compared |
| Different luck | The same messages are lost in all architectures |
| The computer gets warmer or busier during the experiment | The runs are ordered by repetition, and each repetition starts with another architecture |
| The computer freezes for a moment | A run in which a message was sent more than 250 ms late is repeated |
| The simulated network is not precise | The planned and the real arrival time of every message are compared. A run with an average error above 2 ms is repeated |
| A program fails or loses data | After each run the logs are compared. If the numbers do not add up, the run is repeated |

### 5.6 Test computer

Apple M3 with 8 cores and 24 GB of memory, macOS 27.2.1, connected to the charger. All programs run on this computer
and share its clock, so times measured by different programs can be compared directly.

During the first pass, the computer ran on battery for 2.5 hours. The 120 affected runs were repeated on the charger
with the same sensor data, and only the repeated runs are used. Both versions are practically the same: the average
latency does not differ, and the CPU use of the gateway differs by 2.7%, much less than two runs normally differ.

### 5.7 Repeating the experiment

The README describes the installation and every step. The project already contains the results, and finished runs are
skipped. To repeat the experiment, first give the folder `results/raw` another name, then start:

```
python src/run.py --all        210 runs, about 4.5 hours
python src/analyze.py          tables and graphs
```

The settings are in `config/scenarios.yaml`. The exact settings of each run are saved next to its results. The program
`src/compare.py` compares repeated runs with the original ones, message by message.

This was tested with a new installation in an empty folder on the same computer. Six runs were repeated there: one of
S1, two of S5, two of S6 and one of S7. Of their 30,600 measured messages, only one had another result: the last message
on the overloaded line of S6 still arrived, because it was sent 5 ms earlier than in the original run. The times and the
CPU values depend on the computer and its load, so they were not compared.

---

## 6. Results

All 210 runs finished without an error. Together they measured 1,008,000 readings. No message arrived twice, so no
duplicate had to be removed. This section shows what was measured, and section 7 explains what it means.

The tables show the most important values. All metrics for all scenarios are in `results/summary/tables.md`, and every
single run is in `results/summary/all_runs.csv`.

### 6.1 Check of the simulation

Before the final runs, the results of Cloud-only were also calculated without the simulator, only from the size of a
message (158 bytes) and the settings of the network. If the simulator, the programs and the measurement are correct,
both must agree.

| Cloud-only | Calculated | Measured |
|---|---|---|
| Latency in S1, S2, S3 and S5 | 21.3 ms | 23.4, 23.1, 23.0 and 22.9 ms |
| Latency in S4 | 201.3 ms | 203.1 ms |
| Delivery ratio in S5 | 95% | 95.0% |
| Latency in S6 | 25.9 s | 25.8 s |
| Delivery ratio in S6 | 55.1% | 55.1% |
| Latency in S7 | 8.6 s | 8.6 s |
| Recovery time in S7 | 3.8 s | 3.8 s |

With a normal network, the measured latency is about 2 ms higher. The calculation only contains the network. The rest is
the work of the programs and the way through the broker.

### 6.2 Latency

![Latency](../graphs/latency.png)

*Figure 4. Average latency. Edge-only and Hybrid stay at about 1 ms, whatever happens to the network.*

| Average latency | Cloud-only | Edge-only | Hybrid |
|---|---|---|---|
| S1 Baseline | 23.4 ± 0.3 ms | 1.2 ± 0.1 ms | 1.2 ± 0.1 ms |
| S2 Medium scale | 23.1 ± 0.3 ms | 1.0 ± 0.2 ms | 0.9 ± 0.2 ms |
| S3 Large scale | 23.0 ± 0.1 ms | 0.8 ± 0.1 ms | 0.8 ± 0.1 ms |
| S4 High latency | 203.1 ± 0.6 ms | 0.8 ± 0.1 ms | 0.8 ± 0.1 ms |
| S5 Message loss | 22.9 ± 0.3 ms | 0.7 ± 0.2 ms | 0.7 ± 0.1 ms |
| S6 Limited bandwidth | 25,810 ± 21 ms | 0.7 ± 0.1 ms | 0.7 ± 0.1 ms |
| S7 Disconnection | 8,599 ± 12 ms | 0.7 ± 0.1 ms | 0.7 ± 0.1 ms |

- **Normal network (S1 to S3):** Cloud-only needs 22 ms more than Edge-only. This is 20 times as long with 10 devices,
  and 31 times as long with 100 devices. Even in the closest repetition, it was 17.6 times as long.
- **Edge-only and Hybrid are equally fast.** With the same sensor data, Hybrid was faster in 35 of 70 comparisons, and
  Edge-only in the other 35.
- **Most decisions are close to the average.** Depending on the scenario, 95% of the decisions at the edge were made
  within 1.2 to 1.7 ms. Single decisions took longer, up to 87 ms.

The averages of S6 and S7 hide that the latency changes all the time during these runs:

![Latency over time](../graphs/latency_over_time.png)

*Figure 5. Latency during the run. In S6, Cloud-only becomes slower and slower. In S7, it jumps to 30 seconds and
then returns to normal.*

- **S6:** 100 readings per second are generated, but only about 50 fit through the line. The others wait, and the queue
  grows as long as the sensors send. The first measured readings already waited for 10 s, because the queue started in the
  warm-up. The last ones that received a decision waited for 42 s. Readings generated after second 33 received no
  decision before the run ended. The average of 25.8 s only contains the readings that did receive one.
- **S7:** Cloud-only made no decision for 30 seconds. The readings from the beginning of the outage waited longest, up
  to 30 s.

### 6.3 Delivery ratio and throughput

![Delivery ratio](../graphs/delivery.png)

*Figure 6. Share of the readings that received a decision.*

Only two scenarios show a difference, and only for Cloud-only:

| | Cloud-only | Edge-only and Hybrid |
|---|---|---|
| **S5 Message loss:** delivery ratio | 95.01 ± 0.33% | 100% |
| Loss ratio | 4.99 ± 0.33% | 0% |
| Throughput | 95.0 ± 0.4 per second | 100 per second |
| Detected events | 95.4 ± 0.6% of all events | 100% |
| **S6 Limited bandwidth:** delivery ratio | 55.06 ± 0.01% | 100% |
| Loss ratio | 44.94 ± 0.01% | 0% |
| Throughput | 50.6 ± 0.0 per second | 100 per second |
| Detected events | 53.8 ± 1.6% of all events | 100% |

In S6, the network loses nothing. The missing readings were still waiting in the gateway when the run ended. The
delivery ratio is higher than the throughput, because it also counts the decisions of the 15 seconds after the measured
window.

In all other scenarios, every architecture decided about every reading, and the throughput was equal to the number of
generated readings: 10, 50 or 100 per second. This includes Cloud-only in S7. Its decisions were late, but none was
lost. The graph of the throughput, `graphs/throughput.png`, shows the same picture as Figure 6.

### 6.4 Data sent to the cloud

![Network load](../graphs/network.png)

*Figure 7. Data sent from the gateway to the cloud in 60 seconds.*

| Sent in 60 seconds | Cloud-only | Edge-only | Hybrid | Hybrid in % of Cloud-only |
|---|---|---|---|---|
| S1 | 94.9 ± 0.0 kB | 0 | 20.6 ± 3.8 kB | 22% |
| S2 | 474.5 ± 0.0 kB | 0 | 108.0 ± 5.7 kB | 23% |
| S3 | 949.1 ± 0.0 kB | 0 | 214.7 ± 7.4 kB | 23% |
| S4, S5 and S7 | 949 kB | 0 | 215 kB | 23% |
| S6 | 480.0 ± 0.1 kB | 0 | 214.7 ± 7.3 kB | 45% |

- In S3, Hybrid forwards 1250 of 6000 readings (21%). Of these, 38% are events, and the others are changes of the
  temperature or the humidity.
- A message of Hybrid is 9% larger than one of Cloud-only, because it also contains the decision.
- In S6, Hybrid seems to save less. In fact, Cloud-only also needs to send 949 kB there, but the line only carries 480
  kB in 60 seconds. Hybrid uses 45% of the line.

### 6.5 Disconnection and recovery

![Waiting messages](../graphs/s7_buffer.png)

*Figure 8. Messages waiting in the gateway during S7.*

| S7 | Cloud-only | Edge-only | Hybrid |
|---|---|---|---|
| Decisions during the outage | None | All | All |
| Most messages waiting | 3000 ± 0 | 0 | 626 ± 20 |
| Recovery time | 3.82 ± 0.00 s | Not applicable | 0.88 ± 0.03 s |
| Lost messages | None | None | None |

**What happens to the messages:** During the outage, the gateway keeps them in its memory. Afterwards it sends them in
their original order at the full speed of the line, and new messages wait behind them. Cloud-only then makes 786
decisions per second until the backlog is gone. In Hybrid, all decisions were already made during the outage. Only the
copies for the cloud were late, by 15 s on average and by 30 s at most.

### 6.6 CPU and memory

![CPU and memory](../graphs/resources.png)

*Figure 9. CPU and memory of the gateway (left) and of the cloud (right).*

| CPU in % of one core | Gateway: Cloud-only | Gateway: Edge-only | Gateway: Hybrid | Cloud: Cloud-only | Cloud: Hybrid |
|---|---|---|---|---|---|
| S1 (10 devices) | 1.3 ± 0.2 | 0.7 ± 0.1 | 0.9 ± 0.1 | 1.0 ± 0.2 | 0.5 ± 0.1 |
| S2 (50 devices) | 5.0 ± 0.5 | 2.5 ± 0.3 | 3.3 ± 0.5 | 3.3 ± 0.3 | 1.1 ± 0.1 |
| S3 (100 devices) | 8.7 ± 0.8 | 4.1 ± 0.5 | 5.8 ± 0.4 | 5.6 ± 0.6 | 1.9 ± 0.1 |
| S4 High latency | 8.5 ± 0.9 | 4.0 ± 0.5 | 5.6 ± 0.5 | 5.4 ± 0.6 | 1.8 ± 0.2 |
| S5 Message loss | 8.2 ± 0.8 | 3.8 ± 0.5 | 5.3 ± 0.8 | 5.0 ± 0.6 | 1.6 ± 0.3 |
| S6 Limited bandwidth | 6.5 ± 0.9 | 4.1 ± 0.4 | 5.6 ± 0.5 | 3.3 ± 0.5 | 1.8 ± 0.2 |
| S7 Disconnection | 7.2 ± 0.9 | 4.0 ± 0.5 | 5.0 ± 0.6 | 3.9 ± 0.5 | 1.2 ± 0.2 |

- **The gateway needs the most CPU in Cloud-only,** although it makes no decision there. This was the case in all 70
  comparisons with Edge-only and in 69 of 70 with Hybrid. Section 7.3 explains it.
- **Ten times as many devices need six to seven times as much CPU in the gateway** (S1 and S3). The highest value of a
  single run was 10% of one core, so no result was limited by the speed of the computer.
- **Memory is nearly the same everywhere:** 20 to 22 MB per program in all scenarios. Python and its libraries alone
  need about 20 MB, before the first message arrives. Even 3,454 waiting messages in S6 added less than 2 MB.

---

## 7. Comparative analysis and discussion

### 7.1 Answers to the four questions

**1. How long does a decision take, and what happens when the network becomes slow?** At the edge it takes about 1 ms,
in every scenario. In the cloud it takes 23 ms with a normal network. In S4 it takes 180 ms longer, which is exactly the
added delay. The reason is the network, not the calculation. In S3, a message of Cloud-only spends 22.0 of its 23.0 ms
between the gateway and the cloud. The decision itself takes about 0.1 ms, in the cloud and at the edge. A faster cloud
computer would therefore not help.

**2. How many decisions are lost when the network loses messages?** Cloud-only loses what the network loses: 5% of all
decisions, and with them 4.6% of the events. Edge-only and Hybrid lose no decision. In Hybrid, the network can only lose
the copy of a reading that is already decided.

**3. How much data is sent, and what happens without enough bandwidth?** Hybrid sends 23% of the data of Cloud-only, and
Edge-only sends nothing. With too little bandwidth, Cloud-only does not become a little slower. It fails: as soon as
more messages arrive than fit through the line, the queue grows without end. In S6, 45% of all readings and 46% of the
events were still waiting for their decision when the run ended. The 64 kbps line is full with 50 devices in Cloud-only.
Hybrid used 45% of it with 100 devices, so it would reach the limit at about 220 devices (both limits are calculated,
not measured).

**4. What happens during a disconnection, and how long does the recovery take?** Cloud-only is blind for 30 seconds. An
event at the beginning of the outage is noticed 30 seconds late. Edge-only and Hybrid react as always. After the outage,
the waiting messages need 3.8 s to reach the cloud in Cloud-only and 0.9 s in Hybrid. Both are quick, because the line
is mostly empty in normal operation. Cloud-only uses 13% of it, so the messages of 30 s need only 13% of this time.
Hybrid uses 3%. On a line that is half full, the recovery would take 15 s.

### 7.2 Expectations and measurements

Section 1.4 listed what was expected before the final runs.

| Condition | Expected | Measured |
|---|---|---|
| Normal network (S1 to S3) | All keep up. Cloud-only needs at least 20 ms more | Confirmed. All keep up, and Cloud-only needs 22 ms more |
| High latency (S4) | Cloud-only becomes slower by the added delay, the others do not change | Confirmed. Cloud-only needs 180.1 ms more than in S3, the others changed by less than 0.1 ms |
| Message loss (S5) | Cloud-only loses about 5% of its decisions, Hybrid about 5% of its copies | Confirmed. 4.99 ± 0.33% of the decisions, 4.5 ± 0.7% of the copies |
| Limited bandwidth (S6) | The link carries about 50 messages per second, so Cloud-only falls further and further behind | Confirmed. 50.6 per second, and the latency grows from 10 to 42 s |
| Disconnection (S7) | Cloud-only makes no decision for 30 s, then works through about 3000 messages | Confirmed. No decision, 3000 waiting messages, gone after 3.8 s |

This is good news for the simulator, but it is not a discovery. The network was simulated with the same numbers that
were used for the expectations. The next results are more interesting, because they were not expected.

### 7.3 Unexpected results

**The gateway works hardest when it decides nothing.** In S3 it needs 8.7% CPU in Cloud-only, 5.8% in Hybrid and 4.1% in
Edge-only. The order follows the number of forwarded messages (6000, 1250 and 0), not the number of decisions (0, 6000
and 6000). Deciding is cheap: it means comparing two numbers with two limits. Sending is expensive: every message is
handed to the MQTT library, sent, and confirmed by the broker. One restriction is important: the simulated network also
runs inside the gateway. A part of this CPU would not exist in a real gateway, and how large this part is was not
measured.

**With fewer devices, the edge is slower and not faster.** A decision takes 1.2 ms with 10 devices, but only 0.8 ms with
100. Less work should not take longer. A possible reason is the power saving of the processor. With 10 messages per
second it is idle most of the time and first has to wake up. This explanation was not tested. The difference is 0.4 ms,
so it changes no conclusion.

**Memory does not help to choose an architecture.** All programs need nearly the same, because Python and its libraries
need much more than the messages.

### 7.4 What Hybrid costs

In the graphs, Hybrid looks like the winner. It is as fast as Edge-only, misses no event, and still informs the cloud.
But it has a price:

| Price | What was measured |
|---|---|
| The cloud does not see everything | 79% of the readings stay in the building. Small changes, below 0.5 °C and 2%, stay invisible in the cloud, also later |
| The copy in the cloud can have gaps | In S5, 4.6% of the events never reached the cloud. The gateway had detected them, but the records of the cloud are incomplete, and nothing reports the gap |
| After an outage, the cloud is informed late | By 15 s on average, and by 30 s at most |
| More work than Edge-only | Gateway and cloud together need 7.7% CPU instead of 4.1% (S3) |
| Two places with logic | Not measured, but real. With 100 buildings, a new rule has to be installed on 100 gateways. In Cloud-only it is changed once |

The second line is easy to overlook. The delivery ratio of Hybrid is 100% in S5, because it counts decisions. An
application that also needs complete records in the cloud would have to add its own confirmation between gateway and
cloud, and send lost messages again.

### 7.5 Which architecture for which situation

| Situation | Suggestion | Reason |
|---|---|---|
| A quick reaction is needed, also without a connection. Example: the alarm of a cold store | Edge-only or Hybrid | About 1 ms per decision, also during the outage |
| One building, and nobody outside needs the data | Edge-only | No data sent, the least CPU, the simplest system |
| Many buildings and one central overview | Hybrid | Decisions on site, and the cloud receives what matters with 23% of the data |
| A slow or expensive connection, for example a mobile network | Edge-only or Hybrid | At 64 kbps, 46% of the events were still undetected in Cloud-only when the run ended |
| Every single reading is needed in the cloud, the network is good, and a short delay does not matter | Cloud-only | Complete data, and the rules are changed in one place |

**Cloud-only is better than most graphs suggest.** With a normal network it decided about every reading, in 23 ms. The
temperature of a room changes within minutes, so nobody would notice this delay. The weakness of Cloud-only is not its
speed on a good day. Its weakness is that every problem of the network immediately becomes a problem of the decision.

### 7.6 Comparison with other studies

- **The direction agrees with Altaie et al. [6].** They measured 40 ms at the edge and 117 ms in the cloud. The factor
  is about 3 there and 20 to 31 here. This is no contradiction: both studies choose the delays themselves, so the factor
  mainly describes the settings.
- **Hybrid was never slower than Cloud-only here, but it was in Silva et al. [4].** With enough bandwidth, their hybrid
  version lost against the cloud, because preparing the data at the edge took extra time. In this project, the work at
  the edge takes 0.1 ms. The clear advantage of the edge is therefore only valid for small tasks. With images or videos
  the result could be different.
- **The edge helps most when bandwidth is scarce,** as in Rosendo et al. [5]. With 1 Mbps, Hybrid saves 22 ms per
  decision compared with Cloud-only (S3). With 64 kbps, it saves 26 seconds (S6).
- **Three of the four advantages of Satyanarayanan [2] are visible in the measurements:** faster responses (S1 to S4),
  less data (S1 to S7), and failures of the network that stay hidden (S7). Privacy was not measured.
- **The normal network of this project is rather fast.** Its delay is 20 ms in one direction. The round trip of 74 ms
  that is cited in [2] means about 37 ms in one direction. In such a network, Cloud-only would be slower than shown
  here.

---

## 8. Limitations and threats to validity

### 8.1 The simulation is simpler than reality

A simplification can favor one of the architectures. The table shows which one, so that readers can judge the results.

| Simplification | Who benefits, and why |
|---|---|
| Gateway and cloud run on the same fast laptop | **The edge.** A real gateway is often a small computer. The decision takes 0.1 ms here. It could take 200 times longer before Cloud-only would be as fast in S3 |
| The latency ends with the decision. The way back is not simulated | **Cloud-only.** If a machine in the building has to react, the answer of the cloud needs at least the same delay again |
| Messages are really lost in S5 | **The edge.** With real MQTT, Cloud-only would lose fewer messages, see below |
| The delay is constant, losses are independent, and there is one clean outage | **Cloud-only.** Real delays vary and losses come in groups. Only Cloud-only decides after the network and would suffer from this |
| Only content and topic count as data, without the headers of MQTT, TCP and encryption | **Cloud-only.** It sends the most messages. With headers, the line in S6 would be full even earlier |
| The gateway never fails and has unlimited memory for waiting messages | **All three.** Every message passes through the gateway. A power failure would stop all architectures and delete the waiting messages |
| No encryption | **Cloud-only.** Encryption costs time and CPU for every message, and Cloud-only sends the most |

**Loss and MQTT.** Section 2.4 explained that QoS 1 cannot repair the loss in S5. The project brief asks for a loss of
whole messages, so the simulator removes them before MQTT receives them. In reality, MQTT requires a connection that
delivers everything in order and without loss [7]. This is normally TCP, which sends lost packets again. On a bad line,
most messages would therefore be late and not lost. S5 shows what lost messages do to an architecture. It does not show
how MQTT behaves on a bad line.

### 8.2 Limits of the measurements

- **The CPU values are the least exact.** Their standard deviation is 6 to 17% of the value. They also changed during
  the day, from 9% above the average in the morning to 10% below it in the evening. The three architectures of a
  scenario always ran within a few minutes, so the comparison is still fair. Small differences should not be
  interpreted.
- **The CPU of the broker is missing.** In Cloud-only every message passes through it twice, so the total work of
  Cloud-only is higher than shown.
- **The computer was a normal laptop.** Other programs were open during the runs. Single decisions at the edge took up
  to 87 ms. For a system that must *always* react within a few milliseconds, an average is not enough.
- **The averages of S6 depend on the length of the run.** The queue grows as long as the experiment lasts. In a longer
  run, the latency would be higher, and the delivery ratio would fall towards 50.6%. The result of S6 is "the line is
  overloaded" and not "Cloud-only needs 26 seconds".
- **The standard deviations are small because the network is simulated.** The ten repetitions change the sensor data and
  the lost messages, but not the delay, the bandwidth or the outage. The ± values show how exact the experiment is. They
  do not show how much a real network varies.

### 8.3 What can be transferred to other systems?

| Result | Transferable? |
|---|---|
| The order of the architectures in S4 to S7 | **Yes.** It follows from the design: a decision that is made before the network cannot be disturbed by the network |
| The gateway needs more CPU for sending than for deciding | **Probably,** for simple rules and small messages |
| Hybrid sends 23% of the data | **Only for similar data.** Here, 8% of the readings are events, and values change slowly. If values change faster, Hybrid sends more. If every reading were important, it would even send 9% more than Cloud-only |
| The edge is 20 to 31 times faster | **No.** The factor depends on the delay and on the computer |
| CPU in % and memory in MB | **No.** Only the comparison between the architectures is useful |

Energy, security, privacy and costs were not measured, so this report makes no statement about them.

---

## 9. Conclusion and possible improvements

### 9.1 Conclusion

Where should IoT sensor data be processed? The experiments lead to a simple rule: **a decision that must not wait for
the network belongs at the edge. Everything that needs an overview and can wait belongs in the cloud.**

- With a normal network, all three architectures made every decision. Cloud-only needed 23 ms and the edge about 1 ms.
  For the temperature of a room, both are fast enough.
- With a bad network, the place of the decision becomes decisive. On a slow line, 46% of the events were still
  undetected in Cloud-only when the run ended. When messages were lost, it missed 4.6% of the events. During an outage,
  it noticed them up to 30 seconds late. Edge-only and Hybrid detected every event immediately.
- Hybrid combines quick decisions with a central overview and sends 23% of the data. In return, it needs logic in two
  places, and the records in the cloud can have gaps.

An architecture should therefore not be chosen by its average on a good day, but by the question: what may happen when
the network fails?

### 9.2 Possible improvements

| Improvement | Reason |
|---|---|
| Run the gateway on a small computer, for example a Raspberry Pi, and the cloud service on a rented server | Replaces the two largest simplifications of this project |
| Add a confirmation between gateway and cloud, and send lost messages again | Closes the gaps in the cloud copy of Hybrid |
| Save waiting messages on disk, and send events first after an outage | They would survive a power failure, and the most important messages would arrive first |
| Put several readings into one message | Sending is the most expensive part of the work, so fewer messages save CPU and headers |
| Use a more demanding analysis than two limits, for example the detection of unusual patterns | Shows at which point the edge becomes too weak |
| Use recorded data of real sensors, and test other thresholds for the filter | The savings of Hybrid depend on both |
| Compare QoS 0, 1 and 2, and add encryption | Shows what reliability and security cost |

---

## 10. References

[1] W. Shi, J. Cao, Q. Zhang, Y. Li, and L. Xu, "Edge Computing: Vision and Challenges," *IEEE Internet of Things
Journal*, vol. 3, no. 5, pp. 637–646, Oct. 2016, doi: 10.1109/JIOT.2016.2579198.

[2] M. Satyanarayanan, "The Emergence of Edge Computing," *Computer*, vol. 50, no. 1, pp. 30–39, Jan. 2017,
doi: 10.1109/MC.2017.9.

[3] M. Iorga, L. Feldman, R. Barton, M. J. Martin, N. Goren, and C. Mahmoudi, *Fog Computing Conceptual Model*, NIST
Special Publication 500-325, 2018, doi: 10.6028/NIST.SP.500-325.

[4] P. Silva, A. Costan, and G. Antoniu, "Investigating Edge vs. Cloud Computing Trade-offs for Stream Processing," in
*2019 IEEE International Conference on Big Data*, Dec. 2019, pp. 469–474, doi: 10.1109/BigData47090.2019.9006139.

[5] D. Rosendo, K. Keahey, A. Costan, M. Simonin, P. Valduriez, and G. Antoniu, "KheOps: Cost-effective Repeatability,
Reproducibility, and Replicability of Edge-to-Cloud Experiments," in *Proceedings of the 2023 ACM Conference on
Reproducibility and Replicability*, Jun. 2023, pp. 62–73, doi: 10.1145/3589806.3600032.

[6] S. Altaie, S. S. M. Tahir, and M. Alfathe, "Performance Benchmarking of IoT Edge Computing Versus Cloud Computing:
A Controlled Simulation-Based Study Using Node-RED and the Intel Berkeley Sensor Dataset," *JESA*, pp. 1933–1944,
2026, doi: 10.18280/jesa.590710.

[7] A. Banks and R. Gupta, Eds., *MQTT Version 3.1.1*, OASIS Standard, 29 Oct. 2014. [Online]. Available:
http://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html
