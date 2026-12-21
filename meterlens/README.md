# MeterLens

[MeterLens](https://meterlens-discom.vercel.app) helps power utilities investigate meter faults and forecast electricity use. An LLM routes questions about past readings to pandas and sends prediction tasks to TabPFN through MCP.

![The LLM routes “last 14 days” to pandas for a lookup and “next 14 days” to TabPFN through MCP for a forecast.](docs/routing.png)

MeterLens uses the handoff instructions and MCP configuration from the [TabPFN data science agent](https://github.com/egargari/tabpfn-agent).

## Run locally

The hosted app is password-protected. To run it on your computer, install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands on macOS or Linux.

```sh
git clone https://github.com/parulnith/Advent_of-_TabPFN-4.git
cd Advent_of-_TabPFN-4/meterlens
uv venv --python 3.11
uv pip install -r requirements.txt
.venv/bin/python bootstrap.py
cp .env.example .env
```

Set `GEMINI_API_KEY` in `.env` using your [Google AI Studio key](https://aistudio.google.com/apikey). Start the app with `.venv/bin/python app.py` and open [MeterLens locally](http://127.0.0.1:5057/).

Explore the synthetic readings for 1,000 meters or upload a CSV. Questions use your Gemini quota. For predictions, [connect your Prior Labs account](http://127.0.0.1:5057/connect) and return to the app.
