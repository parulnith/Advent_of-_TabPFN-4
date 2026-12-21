# MeterLens

[![Watch the MeterLens demo on YouTube](static/video.svg)](https://youtu.be/39Vl9bBAdpE)

[Try MeterLens](https://meterlens-discom.vercel.app/) · [Watch on YouTube](https://youtu.be/39Vl9bBAdpE)

I built MeterLens with help from the ChatGPT agent. MeterLens uses the handoff instructions and MCP configuration from the [TabPFN data science agent](https://github.com/egargari/tabpfn-agent).

In my first job in automated metering, I spent a lot of time checking voltage and current readings by hand. If a meter stopped recording energy, we needed to see what was happening on each phase. Planning which meters might need replacing next month was a different question. I built MeterLens so a metering team could do both in one place.

For a new question, the LLM gets the question and a summary of the data. It can ask for clarification. For routine checks, pandas filters and totals the readings locally. That saves us from sending millions of readings to the LLM or calling TabPFN for a simple lookup.

For a prediction, the LLM proposes what to predict and which inputs to use. MeterLens checks the plan, prepares the CSVs and calls TabPFN through MCP. Open **Technical details** to see which route it took and why.

## Try changing one word

* Show me the electricity consumption for each consumer over the **last** 14 days.
* Show me the electricity consumption for each consumer over the **next** 14 days.

For a meter check, ask "Which single-phase meters were idle, lost supply together or showed possible meter faults?" Select **M-1111** and compare voltage, current and energy. Then ask "Which single-phase meters are likely to need replacement next month?"

## Dataset

The utility records I worked with were confidential. When I looked for public data, I found the [State Grid Corporation of China dataset](https://github.com/henryRDlab/ElectricityTheftDetection). It shows how much electricity each consumer used each day. To investigate a meter that stopped recording energy at 12:30, I also needed to know whether it still had voltage and whether current was flowing at that time.

I drew on my experience in automated metering to simulate those situations. All 1,000 accounts in the main demo are fictional. No customer records from my former employer or the Chinese dataset are included.

| Records | What they contain |
| --- | --- |
| Connections | 512 single-phase and 488 three-phase connections. Each account includes the declared use, the approved load in kW and the current limit per phase in amperes. |
| Half-hour readings | From March 3 to May 31, 2025, each meter has 48 readings a day. That gives 4.32 million records with voltage and current for each connected phase and energy used in kWh. |
| Historical summaries | From June 2022 through May 2025, monthly records track each meter's age, consumption, idle days and warning signs. Daily totals for the network include peak demand, energy use and simulated weather. |
| Service history | Simulated service visits distinguish repairs, supply interruptions, scheduled upgrades and confirmed defects. Only a defect requiring replacement counts as a failure for the maintenance forecast. |

**Why the readings matter.** A home can use no electricity while the supply is on. On meter M-1111, the current keeps flowing even after the meter stops recording energy. That combination gives the team a reason to inspect the meter. It cannot establish theft or confirm a fault on its own.

**Separate lab sample.** The reading sample uses [published university laboratory measurements](https://zenodo.org/records/17107426) of voltage and current on three phases. I added voltage dips and current spikes to selected readings. A "reference" reading is one I left unchanged. The labels describe these edits, not findings from field inspections.

## Run locally

The hosted app is open through January 31, 2027 (CET). Predictions require your own Prior Labs sign-in.

To run it on your computer, install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands on macOS or Linux.

```sh
git clone https://github.com/parulnith/Advent_of-_TabPFN-4.git
cd Advent_of-_TabPFN-4/meterlens
uv venv --python 3.11
uv pip install -r requirements.txt
.venv/bin/python bootstrap.py
cp .env.example .env
```

Set `GEMINI_API_KEY` in `.env` using your [Google AI Studio key](https://aistudio.google.com/apikey). Start the app with `.venv/bin/python app.py` and open [MeterLens locally](http://127.0.0.1:5057/).

Questions use your Gemini quota. For predictions, [connect your Prior Labs account](http://127.0.0.1:5057/connect) and return to the app.
