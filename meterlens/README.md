# MeterLens

**A predictive assistant for electricity distribution teams** · Advent of TabPFN-4 · Door 10

Ask the same question twice, changing one word.

> Show me the electricity consumption for each consumer over the **last** 14 days.

> Show me the electricity consumption for each consumer over the **next** 14 days.

For **last**, the LLM routes the question to pandas to add up recorded energy. For **next**, MeterLens checks the proposed target and features, builds training and prediction tables, and calls TabPFN through the [official Prior Labs MCP server](https://docs.priorlabs.ai/agentic/mcp). The chart shows recorded consumption as a solid line and the forecast as a dotted line.

![The LLM routes a question to pandas for lookups or TabPFN via MCP for forecasts](docs/routing.png)

## Why electricity meters?

In my first job in automated metering, I spent hours looking through readings in different manufacturers’ software. I wanted one place to investigate what happened and ask what might happen next.

The walkthrough uses **1,000 synthetic meters**, 90 days of half-hour readings and three years of simulated summaries. No customer records are included. You can also upload a CSV with the columns described below.

## Reproduce the walkthrough

1. Ask “Which single-phase meters were idle, lost supply together or showed possible meter faults?” Compare **M-1026** (idle), **M-1282** (shared outage) and **M-1111** (register check).
2. On **M-1111**, compare noon with 12:30 on 31 May 2025. Voltage and current remain present while recorded energy drops to zero for 11.5 hours. This warrants investigation. It does not establish a fault or theft.
3. Ask “Which single-phase meters are likely to need replacement next month?” The target is a technician-confirmed defect requiring replacement in the following month. Review the evidence alongside each estimated probability.
4. Try the two questions above and select **M-1770**. Open **Check this result → Technical details** to see the route and the tools used. Forecast values can vary.

![M-1111 with the corresponding voltage, current and recorded energy traces](docs/meter-check.png)

## Run locally

Use Python 3.11 and uv from the project root. Git and network access are required at setup.

```sh
git clone https://github.com/parulnith/Advent_of-_TabPFN-4.git
cd Advent_of-_TabPFN-4/meterlens
uv venv --python 3.11
uv pip install -r requirements.txt
.venv/bin/python bootstrap.py
cp .env.example .env
# Add your Gemini API key to .env before asking questions.
.venv/bin/python app.py
```

Open [MeterLens](http://127.0.0.1:5057/). [Connect Prior Labs](http://127.0.0.1:5057/connect) in the same browser for hosted predictions. The Flask server is for local, single-user use. Use the numeric loopback URL for the OAuth callback. Session credentials are stored in the Git-ignored, owner-only file `.deps/mcp-session`. Remove that file to forget the local token. Reconnect when the session expires.

Use a [Google AI Studio](https://aistudio.google.com/apikey) key in the Git-ignored `.env` beside app.py. The default GEMINI_MODEL is gemini-3.1-flash-lite. Environment variables take precedence. Credentials stay server-side. Gemini receives the question, allowed columns, aggregate counts, tool definitions and task instructions. Avoid personal identifiers in questions.

The official MCP service consumes Prior Labs quota. For a user CSV, opt in before running predictions. The upload includes numerical features and historical target labels. No meter IDs, raw timestamps or hidden labels go to MCP. Only use authorised data. The server holds fitted IDs in memory for up to 30 minutes by session, exact training features and target. It never substitutes local predictions on errors.

## Lesson 5 integration

The routing design also draws on [Tuana Çelik’s predictive agents workshop](https://github.com/TuanaCelik/predictive-agents-workshop/blob/main/notebooks/03_predictive_agent.ipynb). MeterLens uses an LLM for routing and a validated set of meter operations.

The pinned repository is [TuanaCelik/tabpfn-agent at 9fe0aa9](https://github.com/TuanaCelik/tabpfn-agent/tree/9fe0aa9168b538e6e6806cb58240eb57ab5cd934). It contains the Claude Code handoff skill and scripts demonstrated in [Lesson 5](https://learn.deeplearning.ai/courses/tabular-foundation-models-for-data-science-agents/lesson/ldoicy/building-a-data-science-agent). Bootstrap checks out this revision under `.deps/tabpfn-agent`.

- meter.py reads the skill's role, task framing and data preparation instructions and adds the MeterLens schema. Gemini picks a native function, operation and, for predictions, target. Python validates supported combinations, constructs features, enforces the split and renders numerical results. Free-form model code never runs.
- hosted.py reads the course .mcp.json and checks the exact Prior Labs endpoint. It uses the Python MCP SDK to discover tools, prepare signed uploads, fit, poll status, prepare queries and predict. Storage transfers are separate HTTPS requests. Shell commands from tool output are never executed.
- prior_auth.py handles OAuth with PKCE. Check this result → Technical details shows the LLM route, tool arguments and local pandas or hosted MCP execution.
- evaluate.py invokes the instructor's baseline.py and evaluate.py on the chronological lab split. Run `.venv/bin/python evaluate.py --baseline-only` for local XGBoost or `.venv/bin/python evaluate.py` after connecting to generate the hosted comparison in reports/lab/report.md. The lab benchmark is distinct from the fictional inspection exercise.

## CSV contract

Use a UTF-8 file up to 8 MB locally or under 4.5 MB including form overhead on Vercel, 1–24,000 observations, at most 30 columns. Required header plus optional final target:

```
meter_id,timestamp,vr,vy,vb,ir,iy,ib,anomaly_type
```

For single-phase uploads provide connection_type Single-phase and connected_phase R, Y or B per meter. Use zero or blank fields on unused channels. Three-phase records use RYB. Files without wiring metadata retain the original three-phase interpretation. Only three-phase records support the separate labelled reading classifier.

Use unique meter/time pairs, ISO timestamps and finite nonnegative magnitudes in volts and amperes. Times are normalized to UTC, assuming UTC for naive timestamps. For row-level classification, only the six phase columns enter TabPFN. Classification requires 2–10 classes with at least three labels each including reference. Leave targets blank for later observations. Daily energy needs complete, aligned half-hour kwh data. Provide positive, constant sanctioned_kw and phase_limit_a per account to check limits.

- “How many readings have a phase below 120 V?” counts rows with any voltage strictly below 120.
- “Rank readings by current imbalance” uses max absolute deviation from the three-phase mean divided by that mean, expressed as a percentage. Zero means are excluded.
- “Predict the missing anomaly types” scores all unlabelled rows.
- “Which 10 readings should I inspect first?” orders observations by 1 − P(reference). Scores are uncalibrated. Multiple readings may be from the same meter.

This version supports single operations across the file. The current tab keeps replies and their associated charts in memory until New chat, a change of file or a refresh. Local follow-ups support navigation, phase values, explanations and short ranked lists. The router receives the previous operation for context on typed questions. Arbitrary filters and definitive theft determination are outside its scope. Check the returned operation and threshold before using the result. LLM routing can misinterpret questions.

## Data and evaluation

Saldarriaga-Zuluaga et al., [Electrical Measurement Dataset from a University Laboratory for Smart Energy Applications](https://doi.org/10.5281/zenodo.17107426), Monitor_Fri_Aug_09_2024.xlsx, 6–9 August 2024. The bootstrap checks the published MD5, maps A/B/C to R/Y/B, and assigns LAB as a single site identifier. data/original.csv preserves the six measurement channels. Source files and derived data are generated locally and ignored by Git.

The separate reading sample simulates dips and spikes in the laboratory data. Reference means an unchanged measurement. The last 111 labels are blank. This sample is separate from the synthetic distribution fleet.

## Try the handoff

Open **Check this result → Technical details** after a query. The trace shows the LLM function, validated features, row counts, fit reuse and each completed MCP tool call. Lookups stay in pandas after routing. The answer text is generated from the calculated results.

1. Choose “Total the last 14 days per meter”. This sums recorded half-hour kWh by connection and day.
2. Type “What will individual consumers’ electricity consumption be over the next 14 days?” The LLM proposes a quantity, time window, horizon and historical features. Python validates the plan, samples up to 4,800 past examples and adds forecast lead and weekday. Each label is energy on a later completed day. TabPFN estimates 14,000 future daily values in batches. Select a meter in the reply. Its solid line covers the recent past and its dotted line shows estimates.
3. Ask “Which meters are likely to exceed their sanctioned load?” and reply “seven days”. This predicts the probability that a later window's maximum half-hour demand exceeds each connection's contracted kW. Past upgrade review counts measured exceedances on at least two days in the fleet.
4. Ask “How many meters are likely to fail next month?” Each historical row describes a device at month end. Only a technician-confirmed defect requiring replacement of that device in the following month counts as a positive outcome. A sample of 5,000 labelled examples feeds TabPFN. Sum the 1,000 current probabilities to estimate spare stock needs.
5. Choose “Plan next month’s summer demand”. Two regression calls estimate daily simultaneous peak MW and daily energy MWh using the simulated temperature outlook, calendar and eligible prior-month summaries. Total the daily energy for June.

## Connection types

The synthetic fleet includes 512 single-phase homes with 1–5 kW sanctioned loads and 488 three-phase connections with 12, 15 or 20 kW. These choices illustrate the supply classes on page 1 of the [DERC order of 31 August 2017](https://www.derc.gov.in/sites/default/files/Schedule-of-Charges-and-Procedure.pdf). The mix, loads and current limits are simulation assumptions. Service type is recorded independently of the instantaneous readings.

Try “Show single-phase connections” or “What is the sanctioned load of M-1018?” This home uses Y. The unused R and B channels are excluded from voltage and zero-current lookups. Cross-phase imbalance and sustained missing-phase inspections apply only to three-phase accounts. An active phase reading zero remains visible in the relevant lookups. It does not prove a meter fault.

## Data boundaries

The synthetic clock stops on 31 May 2025. Run `.venv/bin/python fleet.py` to regenerate all fleet files together. The 1,000 connections have 90 days of half-hour measurements in fleet.npy and fleet.csv.gz. Service limits come from a fixed seed. The latest day feeds the phase screens. A screen requires four consecutive half-hours of zero current on a previously active phase while another phase carries load. Review supply and service records before arranging a field visit. Neither this screen nor a residential account's daytime share establishes misconduct.

network.csv and monthly.csv span June 2022 through May 2025. The generator resamples same-weekday shapes to simulate the older months. service.csv records dated service events and device changes. outlook.csv supplies simulated temperatures for future dates. All of these are synthetic scenarios. They cannot establish real-world accuracy. The interval gap and evening peak exercises replay the last recorded day with the target intervals hidden. The daily and monthly forecasts extend beyond the dataset. Uploaded files never use fleet service or weather history.

## Vercel

Run `.venv/bin/python stage.py` after setup. From .release, link the intended project with `vercel link`. Set sensitive production variables GEMINI_API_KEY and METERLENS_PASSWORD using the Vercel dashboard. Run `vercel deploy --prod` from .release. The staging script copies an allowlist of code and data. The function reconstructs the deterministic interval tensor in memory on cold start. Local keys, the local OAuth token and evaluation reports stay out of the build.

HTTP Basic login uses the username `meterlens`. Use HTTPS. Each browser must connect to Prior Labs for predictions. Return to the original tab and resend after sign-in. The protected deployment uses a signed Secure, HttpOnly session cookie. Close your private browser session to clear credentials. This is a shared-password challenge app for synthetic data. Use separate identity and access controls before handling real customer records.

Run `.venv/bin/python -m unittest -q` locally after bootstrap. These tests use mocked hosted inference.

## Single-phase maintenance

Choose **Check single-phase readings** to compare the latest month’s records. The sample models 64 local supply areas of eight homes. A shared loss of voltage across at least three homes in one area is a supply event. Homes with at least seven full days of voltage but no use appear as idle. A register check requires at least four half-hours with voltage above 180 V, current above 0.05 A and no recorded energy, plus at least two self-check alerts. These are illustrative screening criteria for this simulator. The lookup shows representative half-hour readings for each group.

Choose **Forecast single-phase replacements** for the next calendar month. TabPFN scores all 512 single-phase meters. The historical target is a technician-confirmed replacement of the same device the following month. Inputs include stalled intervals, self-check alerts, idle days and shared interruption intervals. Meter IDs, area names, scenario labels and future outcomes stay out of the model. The app displays a review list only when the model score reaches 50% and both register-check criteria hold. This conservative rule may miss defects with different symptoms. A technician must verify each case.

The simulated generator links register stalls to an increased chance of replacement the following month. Historical checks on this generated population illustrate routing and screening behaviour only. They cannot establish performance in a real distribution system.

## Viewing meter data

Choose **View data** in the header to open the selected synthetic meter in a separate tab. The readings sheet displays one day at a time from 3 March through 31 May 2025. Monthly summaries and network demand cover June 2022 through May 2025. Service events are dated individually. Choose **Download Excel** for the selected meter’s full 90 days, monthly records and service events, plus all connection details and network demand. The viewer and export use stored data without calling the LLM or TabPFN. The link is hidden when inspecting a private upload or the separate reading sample.

## Synthetic current and demand checks

The simulator scales each connection’s relative load shape to its sanctioned kW using the 99th percentile of its ordinary half-hour demand. It uses only wired phases and computes real power from the sum of phase-to-neutral voltage times current, multiplied by a per-meter power factor of 0.91–0.98. Recorded energy equals half the interval kW for each 30-minute interval, except during deliberate register-stall cases.

Ordinary loads taper as they approach either the per-phase current limit or total sanctioned power. Selected accounts have isolated half-hour events on three to seven separate days, from concentrated loading on one phase or simultaneous appliance use. Excursions stay within 9.5% above the phase screening limit and 9% above sanctioned kW, allowing for rounding. These bounds are simulation choices. The data does not model breaker curves, thermal damage or safe operating limits. Run the offline checks with `.venv/bin/python -m unittest test_capacity`.
