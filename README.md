# SkyGuard AI

**A trust layer between an Automatic Weather Station and everyone who uses its data.**
SIH 2026 · Problem Statement 26073 · Software · Disaster Management.

For every observation, SkyGuard answers four questions: *is this abnormal, why, is the instrument
degrading, and what is the correct value?* It keeps genuine extreme weather and rejects sensor
failure that imitates it. It does this by checking whether temperature, pressure and humidity are
**thermodynamically coherent with each other** — dew point, vapour pressure and saturation have to
agree — rather than by putting a threshold on any one variable. A heatwave moves all three together
in a way physics allows; a failing hygrometer does not.

![The Command Centre: India's station network, a station flagged after a frozen-humidity fault was injected, and the inspector showing the stuck reading, the verdict pipeline and the evidence by channel](docs/screens/command-centre.png)

*The Command Centre on live, replayed station data, a few seconds after FaultLab froze a humidity
sensor at Calcutta: the station escalates on the map, the verdict strip shows how the pipeline
reached its decision, and the inspector shows humidity pinned flat across its own 24-hour range.*

## Run it

You need Docker (Desktop on Windows or macOS) and git. Nothing else.

```bash
git clone <this repository>
cd skyguard-ai
docker compose up --build
```

Then open **<http://localhost:3000>**. The first build downloads base images and packages; after
that the system needs **no internet at all** — the fitted model, the demo station year and the
station network are inside the images, and a recorded year of real data replays through the live
pipeline as soon as the backend starts.

| Service | Address | Check |
|---|---|---|
| Operator console | <http://localhost:3000> | the Command Centre loads |
| API | <http://localhost:8000/docs> | interactive OpenAPI |
| Readiness | <http://localhost:8000/api/v1/health> | `"ready": true`, model and stations loaded |

Ports in use elsewhere? `BACKEND_PORT`, `FRONTEND_PORT` and `POSTGRES_PORT` override them.

**Rehearsing the demo hall.** `docker-compose.offline.yml` puts every container on a network with
no route to the internet. Build with the plain file first, then:

```bash
docker compose -f docker-compose.yml -f docker-compose.offline.yml up -d --wait
```

The published ports do not answer from the host while the override is on; the file explains how
to check the services from inside. This is exactly how the packaging gate was run (ADR-0086).

## What you are looking at

| Page | What it shows |
|---|---|
| **Command Centre** | The station network on a dotted map of India drawn locally (the outline is Natural Earth's India point-of-view edition, ADR-0087), each station coloured by state and named in words. Pick a station to see its newest verdict stage by stage (QC, channels, fusion, extreme-event guard, cause, correction), temperature against dew point across the network, each variable inside its own 24-hour range, health and trust, the evidence each channel saw, and its last 30 days of alerts |
| **Station Detail** | Temperature, pressure and humidity against their expected bands, the anomaly score over time, the trust badge and the station's anomaly history |
| **Alert Investigation** | One fault episode: score, confidence, severity, root cause, **which variable is at fault**, per-channel contributions, the plain-language explanation, raw against corrected values, and accept / reject / flag-as-genuine |
| **Sensor Health** | Per-variable degradation trend, drift slope with a confidence interval, degradation risk and maintenance recommendations |
| **FaultLab** | Inject a fault into the live stream — choose station, fault type, severity and duration, press **INJECT** — and watch detection happen |

**Suggested first five minutes.** Open the Command Centre and let the stream run. Go to FaultLab
and inject a **frozen sensor** on the demo station; watch it flagged, attributed to the right
variable, and explained on Alert Investigation. Then try a spike. Read *Limitations* below before
injecting a calibration offset.

![Alert Investigation for a frozen humidity sensor: the plain-language explanation, each channel's share of the verdict, raw against corrected values, and the extreme-event guard's call](docs/screens/alert-investigation.png)

## Where the numbers are

**[docs/BENCHMARKS.md](docs/BENCHMARKS.md).** Every result there is generated from
`benchmarks/results/*.json` by `make bench-report`, from a single run of every benchmark at one
commit; the generator refuses results from mixed commits. No number is typed by hand, in that file
or in this one — CI fails a document carrying an unsourced metric.

There is deliberately **no headline accuracy figure**. Every table is stratified by fault type and
severity band, and sets detection beside false alarms and beside how often genuine extreme weather
is preserved, so a detector cannot look good by alarming constantly. The detector is compared
against a ladder of simple baselines, each channel alone, each channel removed, with and without
the extreme-event guard, on held-out stations, and against real quality labels from NOAA's
Integrated Surface Database.

## How it works, briefly

Five evidence channels score every observation — statistical, isolation-based, a per-station
LightGBM temporal forecast, thermodynamic coherence, and persistence (stuck, silent and drifting
sensors) — and a learned fusion combines them into one calibrated score. An **extreme-event guard**
stops coherent extreme weather being flagged as a fault. A root-cause stage names the fault type
and the variable responsible. Correction proposes a value, with an interval, only where its gate
allows; otherwise it declines rather than guess. The full design is `docs/ROADMAP.md`; every
decision and its reason is in `docs/DECISIONS.md`.

## Limitations

Stated plainly, because knowing what the system does not do is part of trusting it.

- **An isolated temperature or pressure calibration offset is largely not detected.** When a
  sensor develops a constant bias on its own, the shipped system barely distinguishes it from
  chance on temperature and does not distinguish it at all on pressure; humidity offsets are
  detected. An offset preserves the daily shape and each variable's own dynamics, and pressure is
  not part of the coherence check that catches humidity. This is measured (ADR-0084, ADR-0085) and
  reported in `BENCHMARKS.md` beside the sealed benchmark's own offset figures, which credit
  offsets that were stacked with other faults. Corroboration against ERA5 reanalysis has been
  built and measured (ADR-0088, ADR-0089): it does catch severe and gross pressure offsets, but
  it also raised flags on healthy readings beyond the bound fixed before the run — mostly at the
  two elevated stations, where reducing pressure to sea level biases the comparison — so it is
  kept in the code but not enabled. A bias model that absorbs that error, and comparing a
  station with its neighbours, are the next remedies.
- **Faults are mostly synthetic.** Detection is validated against faults injected with parameters
  taken from real records, plus a real-label subset from NOAA ISD — not against real failures at
  scale.
- **Nine stations, three measured variables.** Temperature, pressure and humidity, plus the
  quantities derived from them. No wind, rain or radiation.
- **Local and unauthenticated by design.** The target is `docker compose up` on one machine; the
  database password in `docker-compose.yml` is a demo default, not a secret.

**What SkyGuard does not claim.** Its quality control is *aligned with WMO-No.8 principles*, not
"WMO-compliant". The trust score is *a product-level reliability index*, not a scientific
standard. Degradation is reported as *time to threshold under linear continuation, with a
confidence interval* — never as a predicted failure date.

## For developers

Python 3.12 with `uv`, Node for the frontend, GNU make.

```bash
make setup                    # the locked Python environment, with dev tools
make hooks                    # the pre-commit hooks
(cd frontend && npm ci)       # the frontend's locked packages
make ci                       # lint, format, types, tests, frontend lint and build, image build
make bench-all                # the full benchmark run at a clean commit, then the report
```

`CLAUDE.md` holds the working conventions; `docs/STATE.md` is where the build stands.
