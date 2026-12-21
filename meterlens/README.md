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

I used the [State Grid Corporation of China dataset](https://github.com/henryRDlab/ElectricityTheftDetection) as a reference for daily electricity use. I wanted to see whether current was still flowing when a meter stopped recording energy, so I drew on my metering experience to simulate half-hourly voltage, current and energy readings for 1,000 meters.

For the separate lab sample, I added voltage dips and current spikes to [published three-phase measurements](https://zenodo.org/records/17107426).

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
