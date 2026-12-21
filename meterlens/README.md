# MeterLens

MeterLens uses the handoff instructions and MCP configuration from the [TabPFN data science agent](https://github.com/egargari/tabpfn-agent).

I used to work at a power distribution utility in the automated metering department. Each meter manufacturer had its own software, so I had to switch between programs to review readings. I could look up past electricity use, but I couldn't forecast future demand.

MeterLens gives utility metering teams one place to review past readings and forecast electricity demand using plain language.

[![MeterLens showing voltage, current and recorded energy for M-1111 alongside the chat](static/meterlens-demo.png)](https://meterlens-discom.vercel.app/)

## How it works

An LLM reads your question and a summary of the data. If the request is unclear, it asks a follow-up. Here's how it handles two nearly identical questions.

| Question | What MeterLens does |
| --- | --- |
| Show me the electricity consumption for each consumer over the **last** 14 days. | **Lookup.** MeterLens uses pandas to add up each consumer's recorded usage locally. |
| Show me the electricity consumption for each consumer over the **next** 14 days. | **Forecast.** The LLM selects the target and inputs. MeterLens checks the plan, prepares the CSVs and calls TabPFN through MCP. |

Open **Technical details** to see which route MeterLens took and why.

[![Watch the MeterLens demo on YouTube](static/video.svg)](https://youtu.be/39Vl9bBAdpE)

You can [try the demo here](https://meterlens-discom.vercel.app/).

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
