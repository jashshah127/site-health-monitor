# Site Health Monitor

Keeps deployed clean-in-place (CIP) models safe and delivering after go-live. It finds why a site's savings dropped and who has to act, proves every model upgrade before it ships, plans the move from the legacy edge rule to the new model, and turns all of it into a renewal story for the customer and leadership.

Built by Jash Shah. **All plant data is simulated** from first-principles washout physics; no Laminar data, customers or internals are used.

**Try it: [jashshah127.github.io/site-health-monitor](https://jashshah127.github.io/site-health-monitor/)**. That's a static copy that opens instantly in any browser. Every page is rendered by the app's own code, and the fault test and guided tour are precomputed. Run it locally (below) to change the costs and inject faults live.

![Plant view: zoom from the fleet into a site, its sensor and one cleaning cycle](docs/plant-view.png)

## What it does

- **Hands over each site.** The process from deployment and applications engineering, every signal with its PLC or historian tag and what it feeds, the validation record with re-validations due, and questions for the plant engineer generated from what the monitor saw.
- **Diagnoses each site.** Five checks, each pointing at a different owner: cleaning safety, the sensor, the product, the heater, the pump. A site gets one cause, its evidence, what's been ruled out, a next action and the dollars at stake.
- **Gates every upgrade.** Shadow replay per site and per product, an exact upper bound on the early-call rate, a non-inferiority test on savings, then a two-week trial with rollback.
- **Plans the migration.** v1 and v2.1 compared on the same cycles, readiness checks, and a safe answer for every failure mode: when the model can't decide, the plant's validated timer recipe runs.
- **Traces every dollar.** Each cycle against its own timer recipe; cash savings reported apart from line-time capacity; an early call saves nothing.
- **Shows where the money went.** A savings bridge from target to delivered: each site's gap to its own business case, labeled with its diagnosis.
- **Writes the renewal pack.** A two-page, customer-facing PDF per site: savings since go-live, what happened and what we're doing, the safety record, the v2.1 trial, next quarter's goals and where to do more. It never names another customer.
- **Finds where to expand.** CIP circuits still on timers, valued at a conservative share of the savings already proven, and held back until the site's current issue is fixed.
- **Writes for people.** A one-page exec summary (PDF) and a weekly plant-manager note, built from templates; Claude may only rewrite them, and code checks every draft.
- **Lets you break it.** Inject any of four faults at any site from the sidebar. The monitor isn't told which; it has to find it.
- **Walks you through it.** A guided tour in the sidebar steps through the story, switching pages and sites for you.
- **Reads a real handover.** The Data intake page reads a pilot site's raw exports the way they actually arrive: local-time historian files in each country's CSV dialect, a UTC sensor feed, batch reports, QA swabs and maintenance logs. It puts every system on one clock and finds what would poison a model: gaps, a frozen transmitter, text in numeric tags, resent and late readings, and a gateway clock running 38 s fast that a timestamp join would never show. Each finding cites its evidence, and where the maintenance log explains it, the work order. On the bundled pilot package, which was generated with planted problems and an answer key, it finds all of them with no false alarms.
- **Plant view.** One interactive scene goes from the fleet to a site's CIP circuit, into its sensor and down to one cleaning cycle replayed step by step. Pinch the trackpad (or hold Ctrl and scroll) to zoom into whatever is under the cursor, and pinch back to go up; clicking works too, and Play runs it on its own. Every layer is drawn from the same analysis as the other pages, so it follows any fault you inject.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
streamlit run app.py

pytest                    # 57 tests, including every fault at every site and every planted data problem
python -m shm report      # each site's diagnosis and both gate results
python -m shm sweep       # 80 fault injections: is each caught as the right cause?
python -m shm pdf out.pdf # the exec summary
python -m shm pack B pack.pdf   # a site's renewal pack
python -m shm intake      # read the pilot sample's raw exports and report every data problem
python tools/build_site.py docs   # rebuild the static GitHub Pages copy
```

**Deploy:** push to GitHub, then in Render choose **New > Blueprint**. `render.yaml` defines one free web service. Set `ANTHROPIC_API_KEY` to let Claude rewrite notes; without it the templates show, and the checks still run. Fonts are served by the app itself (`static/fonts`, SIL Open Font License), so nothing loads from a third party at runtime.

## Architecture

```mermaid
flowchart LR
  sim[simulate.py<br/>washout physics, sensor, telemetry] --> models[models.py<br/>v1 rule, v2 physics + ML + guard]
  models --> monitor[monitor.py<br/>decisions, daily checks, ledger]
  monitor --> triage[triage.py<br/>cause, evidence, owner, value]
  monitor --> gate[gate.py<br/>shadow replay, exact bounds]
  gate --> triage
  triage --> brief[brief.py + pdf.py<br/>exec summary]
  triage --> notes[notes.py + llm.py<br/>customer note, checks]
  triage --> renewal[renewal.py<br/>dated plan, owners]
  triage --> bridge[bridge.py<br/>where the money went]
  triage --> handover[handover.py<br/>process, signals, swabs, questions]
  handover --> pack
  triage --> expansion[expansion.py<br/>circuits on timers]
  renewal --> pack[renewal_pack.py<br/>customer-facing PDF]
  bridge --> pack
  expansion --> pack
  pack --> ui
  pipeline[pipeline.py<br/>build, analyze, inject a fault] -.-> sim
  brief --> ui[ui/<br/>Streamlit pages]
  notes --> ui
  renewal --> ui
```

`shm/` is the domain: plain Python and pandas, no Streamlit, fully type-checked. `ui/` is presentation only: cached state, design tokens, components, charts and one module per page. `app.py` wires them together.

```
app.py              entry point: sidebar, status strip, navigation
shm/config.py       every scenario setting and limit
shm/simulate.py     physics, sensor model, plant telemetry; re-simulates one site under a fault
shm/models.py       v1 edge rule; v2 physics core + learned sensor response + conformal margin + guard
shm/monitor.py      endpoint decisions, the daily metrics behind the checks, business cases, ledger
shm/triage.py       detection, then one narrative builder per cause
shm/gate.py         shadow replay per site and product, exact binomial bounds, release decision
shm/renewal.py      dated renewal plans with owners
shm/renewal_pack.py the customer-facing renewal pack: content as data, then the PDF
shm/handover.py     site handover: process, signal map with historian tags, validation record, plant-engineer questions
shm/bridge.py       savings bridges: fleet (last 4 weeks) and per site (since go-live)
shm/expansion.py    circuits still on timers, valued and gated on site health
shm/brief.py        exec summary in plain words
shm/pdf.py          PDF building blocks and the one-page exec summary
shm/notes.py        customer note templates and the three draft checks
shm/llm.py          the only place that calls a language model
shm/pipeline.py     build the fleet, analyze it, inject a fault
shm/cli.py          python -m shm {report, sweep, pdf, pack}
ui/state.py         cached data, session state, the per-run context
ui/theme.py         design tokens, page CSS, Plotly template
ui/components.py    HTML building blocks
ui/charts.py        figures
ui/tour.py          the guided tour
ui/pages/           plant view, exec summary, fleet, site, handover, upgrade gate, migration, customer note, how it works
ui/scene.py         the data behind the Plant view, gathered from the analysis; ui/scene.html draws it in the browser
tests/              pytest suite with shared fixtures
```

## Design decisions

**Physics first, machine learning only for what physics can't know.** v2 removes the sensor zero (read on fresh water at the start of every cycle) before fitting the washout curve, so sensor drift it never trained on can't fool it. A small gradient-boosted model learns one thing: how the sensor responds to each product. Small and checkable beats large and opaque when the failure is an unclean line.

**A model that doesn't know the product abstains.** A conformal margin covers the conditions it was calibrated on, not a new product. If a step's spectral signature is far from everything in training, v2 abstains and the timer recipe runs. Without that guard, v2.0 would have made 135 early calls on a product it never saw.

**Safety is proven with exact bounds and earned in stages.** Zero early calls in one site's 252 replayed steps still allows a true rate up to 1.2%, above the 0.5% limit. Pooled across the fleet the bound is 0.30%, which earns a trial on one line; each site keeps counting toward the ~600 clean steps it needs on its own.

**Savings only count on cleans that were actually clean.** An early call saves nothing. Cash (water, chemicals, heat) is reported apart from capacity (line time), which only counts if the plant uses it. Products a model hands to the timer run on the timer either way, so they're judged by safety, not savings.

**Templates own the claims.** Every fact, recommendation and caveat comes from a template filled with computed values. Claude may only rewrite it; code rejects a draft that adds a number, drops one, or makes an absolute claim.

**Fix first, then grow.** The expansion finder values every circuit still on a timer, but it holds the conversation until the site's current issue is fixed. Selling more to a customer whose deployment is under-delivering costs the renewal.

**Color means abnormal.** Borrowed from high-performance control-room screens (ISA-101): healthy sites and normal signals stay steel gray, and only problems take color, so the eye goes straight to what needs action.

## Test a fault

| Fault | What it does to the plant | Caught as | Time to catch (80 runs) |
|---|---|---|---|
| Sensor window fouls | The sensor zero creeps up | Sensor drift | 3 to 8 days |
| New product the sensor under-reads | The old rule ends its cleans too early | Early calls: cleaning safety | 0 to 2 days |
| CIP supply pump wears out | Flow drops 15% over 10 days | Plant change: low CIP flow | 10 to 14 days |
| Caustic heater runs cold | Caustic 8°C below setpoint | Plant change: cold caustic wash | 3 days |

Faults start after both models were built. The site is re-simulated on the same random seeds with its own scripted issue switched off, so the fault shows on its own.

## Quality

CI runs on every push: `ruff check`, `ruff format --check`, `mypy` on `shm/` (with pandas stubs), `pytest`, and the full fault sweep. The simulation is deterministic: re-simulating a site under its own configuration reproduces it exactly, which a test checks.

## The four scripted sites

| Site | What happened | What the monitor concludes |
|---|---|---|
| A, dairy | Nothing | Healthy, 112% of business case; v2.1 adds $491 a week |
| B, brewery | Sensor window fouling from Nov 23 | Sensor drift, fails safe. Clean the window at the Dec 22 shutdown ($1,239 a week); $2,316 lost since the Nov 29 alert |
| C, juice | New Mango nectar from Oct 5, read at 40% | v1 called 6 of 6 nectar steps clean too early, flagged the day it launched; on the timer since Oct 7. v2.1 fixes it (+$1,556 a week) |
| D, soft drinks | CIP pump wear, flow down 12% | The plant, not the model; temperature and sensor normal. A maintenance check is worth $592 a week |

## Design system

| Token | Value | Role |
|---|---|---|
| Ink | `#1C2A33` | text, primary actions |
| Steel | `#6A7882` | secondary text, normal-state lines |
| Canvas | `#F2F4F5` | the page |
| Alarm | `#C2412D` | a fault to fix |
| Stop | `#8F1F14` | cleaning safety |
| Advisory | `#B7791F` | the customer's equipment |
| Info | `#2F6690` | an upgrade is ready |

Type is IBM Plex Sans, IBM's open-source typeface engineered for interfaces, in two widths: Condensed for site names, figures and headings, regular for text, with tabular numerals for every number. Historian tags and code are set in IBM Plex Mono.

## Pilot data

`data/pilot-sample/` is a two-month slice (October and November 2026) of a larger, separately shipped pilot-data package: 26 weeks of the four sites as a plant and Laminar would hand them over, generated from this app's simulator so every reading agrees with it. The slice keeps every source system and drops the 16 absorbance bands from the sensor feed to stay small. `intake_report.json` is the saved result of `python -m shm intake`, and a test keeps it identical to a fresh run.

## Limits

Everything is simulated, including ground truth, which in a plant comes from swabs and validation runs against the plant's own acceptance criteria. Real data brings more recipes and products and sparser ground truth, so thresholds would be tuned per site. What carries over is the system around the models: the checks, the gate, the migration plan and the customer conversation.
