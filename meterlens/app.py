from time import perf_counter
import json
from flask import Flask, request, render_template, jsonify, send_file
import requests
from meter import MeterAgent, read, PREDICTIONS, connection_records
from hosted import HandoffError, SignInRequired

from records import records

app = Flask(__name__)
app.register_blueprint(records)
import prior_auth
import fleet

prior_auth.install(app)
app.config.update(
    MAX_CONTENT_LENGTH=8_000_000, TRUSTED_HOSTS=["localhost", "127.0.0.1"]
)


if prior_auth.CLOUD:
    prior_auth.protect(app)
else:
    app.secret_key=prior_auth.secrets.token_bytes(32)


@app.after_request
def compress(response):
    if response.is_json and "gzip" in request.accept_encodings and len(response.data)>50000:
        import gzip
        response.data=gzip.compress(response.data,compresslevel=3)
        response.headers["Content-Encoding"]="gzip"
        response.vary.add("Accept-Encoding")
    return response


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/demo.csv")
def demo():
    return send_file("data/demo.csv", as_attachment=True)


@app.post("/api")
def api():
    if request.headers.get("X-MeterLens") != "1":
        return "", 403
    try:
        start = perf_counter()
        trace = None
        source = request.files.get("file")
        sample = not source and request.form.get("source") == "sample"
        q = request.form.get("q", "").strip()
        if sample:
            df = fleet.snapshot()
            df.attrs["fleet_days"] = fleet.DAYS
        else:
            df = read(source or ("data/feeder.csv" if not prior_auth.CLOUD and request.form.get("source") == "feeder" else "data/demo.csv"))
        result = df.drop_duplicates("meter_id") if sample else df
        route = "Preview"
        answer = "Select a question or ask your own."
        if q:
            if len(q) > 600:
                raise ValueError("Limit questions to 600 characters.")
            df.attrs["previous"]=request.form.get("previous","")
            agent = MeterAgent(df, q)
            if agent.action in PREDICTIONS:
                if not prior_auth.token():
                    return jsonify(
                        error="Sign in to Prior Labs to run this prediction.",
                        connect=True,
                    ), 401
                if request.files.get("file") and request.form.get("hosted") != "yes":
                    return jsonify(
                        error="Allow hosted analysis for this CSV before sending features and historical labels to Prior Labs.",
                        consent=True,
                    ), 409
            before_tool = perf_counter()
            turn = agent.ask(q, verbose=False)
            trace = dict(
                agent.trace,
                action=agent.action,
                route=turn.route.task_type,
                calls=[c["tool"] for c in turn.tool_calls],
                tool_ms=round((perf_counter() - before_tool) * 1000, 2),
                total_ms=round((perf_counter() - start) * 1000, 2),
            )
            route = {
                "lookup": "Lookup · pandas",
                "prediction": "Prediction · TabPFN MCP",
                "other": "Clarification",
            }[turn.route.task_type]
            if agent.action == "prioritize":
                route = "Inspection ranking · TabPFN MCP"
            answer = turn.answer
            result = agent.result
        chart=getattr(agent,"chart",None) if q else None
        history=df
        if chart:
            history=df.iloc[:0]
        elif q and hasattr(agent,"history"):
            history=agent.history
        elif sample and q:
            history = df[df.meter_id.isin(result.meter_id)] if len(result) else df.iloc[:0]
            if agent.action in ("zero","voltage"):
                history = df
        signals=["meter_id","timestamp","vr","vy","vb","ir","iy","ib"]
        if "kwh" in history and not chart:
            signals.append("kwh")
        if q and (agent.action=="upgrade" or (agent.action=="dynamic" and "sanctioned_kw" in result)):
            history=history.assign(kw=history.kwh.astype(float)*2)
            signals.append("kw")
        connections=connection_records(df) if "meter_id" in result else None
        return jsonify(
            connections=json.loads(connections.to_json(orient="index")) if connections is not None and not connections.empty else {},
            chart=chart, pending=agent.pending if q else None,
            fleet_days=fleet.DAYS if sample else 0,
            trace=trace,
            profile_file="declared_use" in df,
            fields=list(df.columns),
            classes=sorted(set(df.anomaly_type)-{""}),
            effects=getattr(agent, "effects", None) if q else None,
            demo=not bool(request.files.get("file")),
            limit=agent.limit if q else None,
            volts=agent.volts if q and agent.action == "voltage" else None,
            history=json.loads(
                history[signals].to_json(orient="records", double_precision=8)
            ),
            rows=json.loads(result.to_json(orient="records", double_precision=8)),
            route=route,
            answer=answer,
            total=len(df),
            blank=int(df.anomaly_type.eq("").sum()),
            meters=df.meter_id.nunique(),
        )
    except SignInRequired as exc:
        return jsonify(error=str(exc), connect=True), 401
    except HandoffError as exc:
        return jsonify(error=str(exc)), 502
    except requests.RequestException as exc:
        status = exc.response.status_code if exc.response is not None else "unreachable"
        return jsonify(
            error=f"Router {status}. Check the LLM key, model and quota."
        ), 502
    except (KeyError, IndexError):
        return jsonify(error="No valid plan returned. Please rephrase."), 422
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


if __name__ == "__main__":
    app.run(port=5057, threaded=False)
