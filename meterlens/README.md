# MeterLens

[![Watch the MeterLens demo on YouTube](static/video.svg)](https://youtu.be/39Vl9bBAdpE)

[Try MeterLens](https://meterlens-discom.vercel.app/) · [Watch on YouTube](https://youtu.be/39Vl9bBAdpE)

MeterLens uses the handoff instructions and MCP configuration from the [TabPFN data science agent](https://github.com/egargari/tabpfn-agent).

My first job was in the automated metering department of a power distribution utility. Each meter manufacturer had its own software, so I'd switch programs depending on the make of the meter, load the readings and check the voltage and current on each phase by hand.

The software could tell me how much electricity a consumer had used over the last 14 days. But what if I wanted to know how much they were likely to use over the next 14 days? The first answer was already in the records. The second needed a forecast. I thought, why can't I ask both questions in the same place?

That's why I built MeterLens. An LLM reads the question and a summary of the data. If the question is unclear, it asks a follow-up. For a lookup, pandas works through the readings locally, so there's no need to send millions of rows to the LLM or call TabPFN.

For a forecast, the LLM proposes what to predict and which inputs to use. MeterLens checks the plan, prepares the CSVs and calls TabPFN through MCP. Open **Technical details** to see which route it took and why.

## Try changing one word

* Show me the electricity consumption for each consumer over the **last** 14 days.
* Show me the electricity consumption for each consumer over the **next** 14 days.

For a meter check, ask "Which single-phase meters were idle, lost supply together or showed possible meter faults?" Select **M-1111** and compare voltage, current and energy. Then ask "Which single-phase meters are likely to need replacement next month?"

## Dataset

For the lookups and forecasts in the video, I simulated 90 days of readings for 1,000 electricity meters. The utility records I worked with were confidential, so I drew on my experience in automated metering and used the [State Grid Corporation of China dataset](https://github.com/henryRDlab/ElectricityTheftDetection) as a reference for daily electricity use. I needed more detail to investigate possible faults, so I simulated voltage, current and energy readings every 30 minutes. I also generated three years of summaries and maintenance records for the forecasts.

For the **Reading checks** feature, I also used [three-phase voltage and current measurements from a university laboratory](https://zenodo.org/records/17107426). I added voltage dips and current spikes to some of those readings so TabPFN could learn to spot them.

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
