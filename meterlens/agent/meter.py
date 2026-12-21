from agent.profiles import EXTRA, wiring
from agent import operations
from pathlib import Path
from dotenv import dotenv_values
import os, json, re, time
from types import SimpleNamespace as NS
import pandas as pd
import numpy as np
import requests
from agent import dynamic
from agent.hosted import HostedClassifier, COURSE

V = ["vr", "vy", "vb"]
I = ["ir", "iy", "ib"]
X = V + I
TARGET = "anomaly_type"
KEY = ["meter_id", "timestamp"]


def read(source):
    df = pd.read_csv(source, dtype=str, keep_default_na=False, nrows=24001)
    if not 1 <= len(df) <= 24000 or len(df.columns) > 30:
        raise ValueError("Use 1–24,000 rows and at most 30 columns.")
    if missing := set(KEY + X) - set(df):
        raise ValueError("Missing columns: " + ", ".join(sorted(missing)))
    if TARGET not in df:
        df[TARGET] = ""
    df = df[KEY + X + [TARGET] + [c for c in EXTRA if c in df]].copy()
    for c in KEY + [TARGET] + [c for c in EXTRA if c in df]:
        df[c] = df[c].str.strip()
    df["timestamp"] = pd.to_datetime(
        df.timestamp, errors="coerce", utc=True, format="mixed"
    )
    if (
        df.timestamp.isna().any()
        or df.meter_id.eq("").any()
        or df.duplicated(KEY).any()
    ):
        raise ValueError(
            "Provide one unique meter and valid timestamp per observation."
        )
    df.timestamp = (
        df.timestamp.dt.strftime("%Y-%m-%d %H:%M:%S.%f").str.rstrip("0").str.rstrip(".")
    )
    df[X] = df[X].apply(pd.to_numeric, errors="coerce")
    if "connection_type" in df or "connected_phase" in df:
        # One installation per account. Never decide a phase was disconnected from a zero.
        def fixed(key):
            if key not in df:
                return pd.Series("",index=df.index)
            values=df[key].str.lower().str.replace(r"[ _-]","",regex=True).replace("",None)
            grouped=values.groupby(df.meter_id)
            if grouped.nunique().gt(1).any():
                raise ValueError(f"Provide one consistent {key} per meter.")
            return grouped.transform("first").fillna("")
        phases=fixed("connected_phase").str.upper()
        kind=fixed("connection_type")
        single=kind.isin(["singlephase","1phase","single","1"])
        three=kind.isin(["threephase","3phase","three","3"])
        if (~phases.isin(["","R","Y","B","RYB"])).any() or (three & phases.str.len().eq(1)).any() or (single & phases.eq("RYB")).any():
            raise ValueError("Use connected_phase R, Y or B for single-phase and RYB for three-phase.")
        if (single & phases.eq("")).any():
            raise ValueError("Specify connected_phase (R, Y or B) for each single-phase meter.")
        df["connected_phase"]=phases.replace("","RYB")
        df["connection_type"]=np.where(phases.str.len()==1,"Single-phase",np.where(three|phases.eq("RYB"),"Three-phase",df.get("connection_type","")))
        for phase in "RYB":
            unused=~df.connected_phase.str.contains(phase)
            cols=["v"+phase.lower(),"i"+phase.lower()]
            if df.loc[unused,cols].fillna(0).ne(0).any().any():
                raise ValueError("A reading is present on an unconnected phase. Check connected_phase.")
            df.loc[unused,cols]=0
    if not np.isfinite(df[X]).all().all() or (df[X] < 0).any().any():
        raise ValueError(
            "Expected finite, nonnegative voltages and current magnitudes."
        )
    return df.sort_values("timestamp").reset_index(drop=True)


def score(df, trace=None):
    if wiring(df).ne("RYB").any():
        raise ValueError("This reading classifier needs three-phase records. Single-phase channels cannot be treated as zero-valued examples.")
    train = df[df[TARGET] != ""]
    test = df[df[TARGET] == ""]
    counts = train[TARGET].value_counts()
    if (
        test.empty
        or not 2 <= len(counts) <= 10
        or counts.min() < 3
        or "reference" not in counts
    ):
        raise ValueError(
            "For classification supply blank targets and 2–10 historical classes including reference, with at least three readings each."
        )
    if train.timestamp.max() >= test.timestamp.min():
        raise ValueError("Labelled history must precede every unlabelled reading.")
    return classify(train, test, (trace or {}).get("selected",X), TARGET, "reference", trace)


def classify(train, test, features, target, negative, trace, *, return_model=False):
    trace = trace if trace is not None else {}
    start = time.perf_counter()
    model = HostedClassifier(train, features, target, trace)
    p = model.predict_proba(test[features].to_numpy())
    trace.update(
        task="classification",
        predict_ms=round((time.perf_counter() - start) * 1000, 2),
        context=len(train),
        batch=len(test),
        target=target,
        features=features,
    )
    result = test[KEY + X].copy()
    result["prediction"] = model.classes_[p.argmax(axis=1)]
    result["review_score"] = 1 - p[:, list(model.classes_).index(negative)]
    for c, values in zip(model.classes_, p.T):
        result["p_" + c] = values
    return (result, model) if return_model else result


PREDICTIONS = ("single_replacements","dynamic", "summer", "missing", "maximum", "predict", "prioritize", "maintenance", "dips", "spikes")
TASKS = {
    "connections": "look up registered use, connection type and sanctioned load for all meters or one named meter",
    "overload": "compare each phase current in amperes with its provided phase_limit_a to screen phase overload",
    "upgrade": "check repeated maximum demand above sanctioned_kw for a possible connection load upgrade",
    "summer": "next calendar month network daily peak MW and total energy MWh",
    "single_status": "look up observed single-phase idle periods, shared outages and possible faulty energy registers",
    "single_replacements": "predict which single-phase meters are likely to need replacement for a confirmed defect next month",
    "maintenance": "next month number of meters requiring replacement due to confirmed defects",
    "replaced": "count technician confirmed defect replacements in the latest completed month",
    "history_energy": "each consumer's total kWh over the last N days",
    "phase_check": "screen recorded phase readings for possible meter or supply problems, missing phases or persistent zeros",
    "missing": "estimate missing consumption from 14:00 to 18:00 on the final day",
    "maximum": "forecast evening maximum demand from 18:00 to midnight as of 14:00 on the final day",
    "registered": "look up which meters are registered or declared commercial, no inference",
    "daytime": "calculate the share of interval energy used between 08:00 and 18:00 for each meter, no inference. Only this exact time range is supported.",
    "usage": "screen measured daytime energy share on residential tariffs",
    "inspection": "rank possible theft or meter fault inspections by duration of recorded zero current",
    "dips": "find unlabelled readings likely to be voltage dips",
    "spikes": "find unlabelled readings likely to be current spikes",
    "voltage": "readings with any voltage below a specified number of volts",
    "zero": "readings with at least one zero phase current",
    "imbalance": "rank measured current imbalance",
    "predict": "predict missing anomaly types or classify unlabelled readings",
    "prioritize": "select readings for inspection based on predicted anomalies",
    "clarify": "unclear, suspicious without criteria, unrelated or unsupported request",
}

SKILL = (COURSE / ".claude/skills/tabpfn-handoff/SKILL.md").read_text()
GUIDANCE = (
    SKILL.split("# TabPFN handoff")[1].split("**Working files:")[0]
    + SKILL.split("## Workflow")[1].split("### 3.")[0]
)
TARGETS = {
    "summer": "monthly_demand",
    "missing": "interval_kwh",
    "maximum": "interval_kw",
    "single_replacements": "replacement",
    "maintenance": "replacement",
    "dips": TARGET,
    "spikes": TARGET,
    "predict": TARGET,
    "prioritize": TARGET,
}


def setting(name, default=None):
    local = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
    return os.getenv(name) or local.get(name) or default


HALF_HOUR = "slot weekend yesterday last_week week_mean week_max morning_mean morning_peak last_hour morning_ratio".split()
FEATURES = {
    **{a:X for a in ("predict","prioritize","dips","spikes")},
    "single_replacements":operations.SERVICE,
    "maintenance":operations.SERVICE,
    "maximum":HALF_HOUR, "missing":HALF_HOUR+["after_gap"],
    "summer":operations.NETWORK
}


def plan(question, df=None, *, retry=None):
    key = setting("GEMINI_API_KEY")
    if not key:
        raise ValueError("Configure the LLM API key in .env to ask questions.")
    model = setting("GEMINI_MODEL", "gemini-3.1-flash-lite")
    summary = {}
    if df is not None:
        summary = dict(
            previous_operation=df.attrs.get("previous") if df.attrs.get("previous") in TASKS else None,
            fleet_days=df.attrs.get("fleet_days",0),
            columns=list(df.columns),
            rows=len(df),
            meters=df.meter_id.nunique(),
            labelled_rows={
                c: int(df[c].ne("").sum()) for c in set(TARGETS.values()) if c in df
            },
        )
    # Avoid mixing the reading-level anomaly ranker with meter inspection ranking.
    predictions = list(TARGETS)
    if df is not None and df.attrs.get("fleet_days"):
        predictions = ["single_replacements","maintenance", "missing", "maximum", "summer"]
    elif df is not None:
        predictions = ["dips","spikes","predict","prioritize"]
    tasks = {name:desc for name,desc in TASKS.items()
             if name not in PREDICTIONS or name in predictions}
    flexible = df is not None and (df.attrs.get("fleet_days") or df.timestamp.str[:10].nunique()>=3)
    if flexible:
        summary["available_days"]=int(df.attrs.get("fleet_days") or df.timestamp.str[:10].nunique())
    instructions = (
        GUIDANCE
        + """
MeterLens is a read-only electricity analysis app. Choose one function for this question.
Use previous_operation only to resolve a follow-up such as "what about below 210 V?". A new question overrides the previous topic. Recorded facts and calculations use lookup. A missing outcome uses predict_tabpfn.
Always use lookup inspection for theft or tampering investigations, including questions about possible theft or a meter fault, and lookup usage for commercial resemblance.
Use lookup history_energy for last N days kWh. For daily consumption estimates include different lookback periods such as the prior day, prior week and prior fortnight, with different statistics. For future individual consumer energy over N days always use forecast_meters metric kwh stat sum comparison value, reference number, all hours unless specified. For future sanctioned load violations use forecast_meters metric kw stat max comparison above reference sanctioned_kw including load_ratio. Clarify missing time horizons.
With fleet_days=90, three years of service history and network summaries are also available. For single-phase replacement risk or failures next month use single_replacements target replacement. For counts across all meters use maintenance target replacement. Include stalled_intervals, self_checks, idle_days and shared_intervals for both. For observed single-phase service problems or comparing idle, outage and stalled energy registers use lookup single_status. These take precedence over connections and phase_check. For previous month defect replacements use lookup replaced. For next month summer network forecasts use summer target monthly_demand, include high_c and calendar.
When fleet_days is 90, the final day can be replayed with withheld readings. Use predict_tabpfn with action missing and target interval_kwh to estimate the 14:00 to 18:00 gap. For an evening maximum demand forecast use maximum and interval_kw. Both targets are derived from half-hour kwh history and are available only with fleet_days=90. Use forecast_meters for other future periods if available.
Use lookup connections for single-phase or three-phase lists and counts, registered connection details or sanctioned load, including a specific meter ID. Use lookup overload for phase overloading and lookup upgrade for HISTORICAL sanctioned load exceedances or connection upgrade review. These are comparisons with recorded limits.
Never advise load shedding or predict a specific outage. For possible phase failures or meter problems use lookup action phase_check to screen measured values. Only a field check can confirm a fault.
For reading-level anomaly predictions use anomaly_type. Use prioritize for ranking readings.
Predict outcomes with historical labels or derive them from past measurements using forecast_meters when available. Never invent values or accuse a consumer.
Use clarify for ambiguous intent, unavailable fields, unsupported filters or individual meter requests except connection details.
The server handles CSV preparation, model fitting, numerical answers and visualisation.
Supported operations are """
        + json.dumps(tasks)
        + " Available data: "
        + json.dumps(summary)
        + " For predict_tabpfn select relevant features only from the list for your chosen action. Keep slot for time forecasts. "
        + json.dumps({key:FEATURES[key] for key in predictions})
        + (dynamic.INSTRUCTIONS if flexible else "")
    )
    lookup = [k for k in TASKS if k not in PREDICTIONS and k != "clarify"]

    def choice(options):
        return dict(type="STRING", enum=options)

    defs = [
        dict(
            name="lookup",
            description="Calculate or retrieve existing facts without a model.",
            parameters=dict(
                type="OBJECT",
                properties=dict(action=choice(lookup)),
                required=["action"],
            ),
        ),
        dict(
            name="predict_tabpfn",
            description="Estimate a supported outcome from historical examples via Prior Labs MCP.",
            parameters=dict(
                type="OBJECT",
                properties=dict(
                    action=choice(predictions),
                    target=choice(sorted({TARGETS[name] for name in predictions})),
                    features=dict(type="ARRAY", items=choice(sorted({f for name in predictions for f in FEATURES[name]}))),
                ),
                required=["action", "target", "features"],
            ),
        ),
        dict(
            name="clarify",
            description="No supported answer or more information needed.",
        ),
    ]
    if flexible:
        defs.append(dynamic.declaration(df))
    for tool in defs:
        params=tool.setdefault("parameters",dict(type="OBJECT",properties={},required=[]))
        params["properties"]["reason"]=dict(type="STRING",description="Name the operation in 3–8 words, starting with a verb. Examples: Filter readings below 225 V, Sum recorded kWh by meter, Forecast daily kWh per meter. No explanation or punctuation.")
        params["required"].append("reason")
    if retry:
        instructions+=" The previous forecast plan was rejected. Correct this issue or clarify. "+retry
    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        timeout=40,
        json={
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "generationConfig": {"temperature": 0},
            "tools": [{"functionDeclarations": defs}],
            "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
        },
    )
    response.raise_for_status()
    calls = [
        p["functionCall"]
        for p in response.json()["candidates"][0]["content"]["parts"]
        if "functionCall" in p
    ]
    if len(calls) != 1:
        return "clarify", model
    call = calls[0]
    args = dict(call.get("args", {}))
    reason=args.pop("reason","")
    if df is not None:
        df.attrs["route_reason"]=reason.strip()[:450] if isinstance(reason,str) else ""
    if flexible and call["name"]=="forecast_meters":
        try:
            df.attrs["forecast_spec"]=dynamic.validate(args,df)
        except ValueError as e:
            if retry:
                raise
            return plan(question,df,retry=str(e)+" Select at least two distinct features, each with a valid historical day count.")
        return "dynamic",model
    action = args.get("action")
    if call["name"] == "lookup" and action in lookup:
        return action, model
    if (
        call["name"] == "predict_tabpfn"
        and action in predictions
        and args.get("target") == TARGETS[action]
    ):
        if df is not None and "features" in args:
            selected=args["features"]
            if not isinstance(selected,list) or not selected or any(f not in FEATURES[action] for f in selected):
                return "clarify",model
            required={"summer":["high_c","weekend"],"maximum":["slot"],"missing":["slot"]}.get(action,[])
            df.attrs["selected"]=list(dict.fromkeys(selected+required))
        return action, model
    return "clarify", model


def connection_records(df):
    """Use registered values only. A missing phase reading cannot identify the connection type."""
    cols=[k for k in ("declared_use","connection_type","connected_phase","sanctioned_kw","phase_limit_a") if k in df]
    if not cols:
        return pd.DataFrame()
    fields=df[cols].replace("",None).copy()
    for key in ("sanctioned_kw","phase_limit_a"):
        if key in fields:
            values=pd.to_numeric(fields[key],errors="coerce")
            fields[key]=values.where(np.isfinite(values)&(values>0))
    group=fields.groupby(df.meter_id,sort=False)
    return group.first().where(group.nunique()==1)


class MeterAgent:
    """Gemini selects a typed tool. Python checks its inputs and executes it."""

    def __init__(self, df, question):
        self.df = df
        t = time.perf_counter()
        self.action, self.model = plan(question, df)
        self.trace = dict(
            router="LLM",
            proposed=self.action,
            router_ms=round((time.perf_counter() - t) * 1000, 2),
        )
        self.spec=df.attrs.get("forecast_spec")
        if "selected" in df.attrs:
            self.trace["selected"]=df.attrs["selected"]
        q = question.lower()
        self.question=q
        self.pending=None
        self.prompt="Which measurement and time period should I check? I can look up past readings or forecast a future period."
        if re.search(r"sanctioned|load limit",q) and re.search(r"likely|will|predict|future|risk|forecast",q) and not re.search(r"days?|weeks?|month|tomorrow",q):
            self.prompt="How far ahead should I check for sanctioned-load exceedances? Choose 1 to 30 days."
            self.pending=question
            self.action="clarify"
        elif re.search(r"likely|will|predict|future|forecast",q) and self.action in ("upgrade","overload","history_energy","replaced"):
            self.action="clarify"
        if self.action in ("summer","maintenance","single_replacements","single_status","replaced") and not df.attrs.get("fleet_days"):
            self.action="clarify"
        if self.action in ("summer","maintenance","single_replacements") and not re.search(r"month|june",q):
            self.action="clarify"
            self.pending=question
            self.prompt="Should I forecast the next calendar month?"
        if self.action=="dynamic" and not re.search(r"\b(days?|weeks?|months?|tomorrow|weekend)\b",q):
            self.pending=question
            self.action="clarify"
            self.prompt="How many days ahead should I forecast? Choose 1 to 30 days."
        if self.action=="dynamic" and self.spec:
            explicit=re.search(r"(\d+)[ -]days?",q)
            if explicit and int(explicit[1])!=self.spec["horizon_days"]:
                self.action="clarify"
                self.prompt="I can forecast 1 to 30 days. How many days should I use?"
            if "sanctioned" in q and self.spec["reference"]!="sanctioned_kw":
                self.action="clarify"
        threshold = re.search(r"(?:below|under|less than|<)\s*(\d+(?:\.\d+)?)", q)
        self.volts = float(threshold[1]) if threshold else None
        limit = re.search(
            r"\b(?:top |first |prioriti[sz]e |inspect |review |which )?(\d+)\s*(?:meters?|readings?|observations?|rows?|intervals?)\b|\btop (\d+)\b",
            q,
        )
        self.limit = int(limit[1] or limit[2]) if limit else None
        if (
            self.action in ("missing","maximum","summer") and df.attrs.get("fleet_days") != 90
            or self.action == "voltage"
            and self.volts is None
            or (self.action not in ("summer","dynamic") and re.search(
                r"\b(stealing|thief|suspicious|yesterday|today|tomorrow)\b",
                q,
            ))
            or (self.action != "inspection" and re.search(r"\b(theft|tampering)\b", q))
            or self.limit == 0
        ):
            self.action = "clarify"
        self.result = pd.DataFrame()
        self.trace["function"] = (
            "forecast_meters" if self.trace["proposed"]=="dynamic" else "predict_tabpfn"
            if self.trace["proposed"] in PREDICTIONS
            else ("clarify" if self.trace["proposed"] == "clarify" else "lookup")
        )

    def ask(self, question, verbose=False):
        if self.action == "clarify":
            return NS(
                route=NS(task_type="other"),
                tool_calls=[],
                answer=self.prompt,
            )
        kind = "prediction" if self.action in PREDICTIONS else "lookup"
        answer = self._call_tool(self.action, {})
        self.trace["decision"]=dict(task_type=kind,reason=self.operation_label())
        return NS(
            route=NS(task_type=kind), tool_calls=[{"tool": self.action}], answer=answer
        )

    def operation_label(self):
        """Describe the executed operation using validated parameters."""
        if self.action=="voltage":
            return f"Filter readings below {self.volts:g} V"
        if self.action=="history_energy":
            return f"Sum recorded kWh per meter over {len(self.chart['dates'])} days"
        if self.action=="dynamic":
            days=self.spec["horizon_days"]
            period=f"{days} day" + ("s" if days!=1 else "")
            if hasattr(self,"chart"):
                return f"Forecast daily kWh per meter for {period}"
            verb="Estimate likelihood of" if self.trace["task"]=="classification" else "Forecast"
            return f"{verb} {self.trace['description']} over {period}"
        return {
            "connections":"Read connection details and sanctioned load",
            "zero":"Filter readings with zero phase current",
            "phase_check":"Filter phase interruptions lasting at least two hours",
            "inspection":"Rank meters by longest zero-current period",
            "upgrade":"Compare peak demand with sanctioned load",
            "overload":"Compare phase currents with rated limits",
            "imbalance":"Rank readings by current imbalance",
            "registered":"Filter registered commercial connections",
            "usage":"Rank residential meters by daytime usage share",
            "daytime":"Calculate energy share from 08:00 to 18:00",
            "replaced":"Count last month’s confirmed defect replacements",
            "single_replacements":"Estimate single-phase replacement risk next month",
            "single_status":"Check idle periods, shared outages and stalled readings",
            "maintenance":"Estimate next month’s defect replacements",
            "summer":"Forecast daily peaks and monthly consumption",
            "maximum":"Forecast evening peak demand per meter",
            "missing":"Estimate missing consumption from 14:00 to 18:00",
            "dips":"Identify likely voltage dips",
            "spikes":"Identify likely current spikes",
            "predict":"Classify unlabelled phase readings",
            "prioritize":"Rank readings by estimated anomaly likelihood",
        }.get(self.action,self.df.attrs.get("route_reason",self.action))

    def _call_tool(self, name, args):
        df = self.df
        if name=="connections":
            records=connection_records(df)
            if records.empty:
                raise ValueError("This file has no connection details.")
            if "connection_type" in records:
                types=[label for pattern,label in [(r"\b(single|1)[ -]?phase","Single-phase"),(r"\b(three|3)[ -]?phase","Three-phase")] if re.search(pattern,self.question)]
                if len(types)==1:
                    records=records[records.connection_type==types[0]]
                    if records.empty:
                        return "No matching connections were found."
            named=re.findall(r"\b[a-z]+-\d+\b",self.question)
            if named:
                records=records[records.index.str.lower().isin(named)]
                if records.empty:
                    raise ValueError("That meter ID is missing from this file.")
            self.result=df[KEY+X].drop_duplicates("meter_id",keep="last").join(records,on="meter_id",how="inner")
            self.result=self.result.head(self.limit or len(self.result))
            records=records.loc[self.result.meter_id]
            if len(records)==1:
                row=records.iloc[0]
                details=", ".join(str(row[c]) for c in ("declared_use","connection_type") if pd.notna(row.get(c)))
                if row.get("connected_phase") in ("R","Y","B"):
                    details+=f" on phase {row.connected_phase}"
                load=f"Sanctioned load is {row.sanctioned_kw:g} kW." if pd.notna(row.get("sanctioned_kw")) else "Sanctioned load is unavailable."
                return f"{records.index[0]}{(' · '+details) if details else ''}. {load}"
            answer=f"{len(records):,} connections"
            if "declared_use" in records and records.declared_use.notna().all():
                counts=records.declared_use.value_counts()
                if len(counts)<=4:
                    answer+=" ("+", ".join(f"{n:,} {k}" for k,n in counts.items())+")"
            if "connection_type" in records and records.connection_type.nunique()==1 and records.connection_type.notna().all():
                answer+=f". All are {records.connection_type.iloc[0].lower()}"
            elif "connection_type" in records and set(records.connection_type)=={"Single-phase","Three-phase"}:
                singles=records.connection_type.eq("Single-phase").sum()
                answer+=f". {singles} are single-phase and {len(records)-singles} are three-phase"
            if "sanctioned_kw" in records and records.sanctioned_kw.notna().all():
                kw=records.sanctioned_kw
                answer+=f". Sanctioned load ranges from {kw.min():g} to {kw.max():g} kW per connection" if kw.nunique()>1 else f". Each connection has {kw.iloc[0]:g} kW of sanctioned load"
            return answer+"."
        if name=="single_status":
            rows=operations.single_status(df)
            counts=rows.signal.value_counts()
            self.result=rows
            return (f'{counts.get("Idle",0)} single-phase meters recorded no use with voltage present. '
                    f'{counts.get("Shared outage",0)} lost supply together. '
                    f'{counts.get("Register check",0)} showed current without recorded energy and repeated diagnostic alerts. Only the last group needs a register check.')
        if name=="single_replacements":
            scores=operations.maintenance(self.trace,single=True)
            matches=operations.review_candidates(scores)
            self.result=matches.head(self.limit or len(matches))
            self.chart=dict(kind="service")
            return (f'{len(matches)} of {len(scores)} single-phase meters meet the June replacement review criteria. '
                    'Each has at least a 50% estimated chance of needing replacement, repeated diagnostic alerts and current without recorded energy. '
                    'Inactivity or a shared outage alone does not qualify.')
        if name=="maintenance":
            self.result=operations.maintenance(self.trace)
            count=self.result.estimate.sum()
            self.chart=dict(kind="service")
            return f"I expect about {count:.0f} of {len(self.result):,} meters to need replacement for a technician-confirmed defect in June. I added each meter’s estimated chance of failure. Scheduled upgrades and routine repairs are excluded."
        if name=="replaced":
            log=operations.defects()
            self.result=log[log.date.str.startswith("2025-05")].rename(columns={"date":"timestamp"})
            self.chart=dict(kind="service")
            return f"In May, technicians confirmed {len(self.result)} meter defects requiring replacement."
        if name=="history_energy" or (name=="dynamic" and self.spec["metric"]=="kwh" and self.spec["stat"]=="sum" and self.spec["comparison"]=="value"):
            forecast=name=="dynamic"
            match=re.search(r"(\d+)[ -]days?",self.question)
            if not forecast and (not match or not 1<=int(match[1])<=90 or "kwh" not in df):
                raise ValueError("Specify how many complete days of kWh readings to total, from 1 to 90.")
            days=self.spec["horizon_days"] if forecast else int(match[1])
            self.result,self.chart=operations.daily(df,self.spec if forecast else None,self.trace,self.limit,days)
            r=self.result.iloc[0]
            when="next" if forecast else "last"
            count=len(self.result)
            period=f"{days} days" if days!=1 else "day"
            verb=("are expected to use" if count>1 else "is expected to use") if forecast else "used"
            subject=f"the {count:,} connections" if count>1 else str(r.meter_id)
            hours=""
            if forecast and (self.spec["start_hour"],self.spec["end_hour"])!=(0,24):
                hours=f' from {self.spec["start_hour"]:02}:00 to {self.spec["end_hour"]:02}:00 each day'
            answer=f"Over the {when} {period}, {subject} {verb} {self.result.estimate.sum():,.0f} kWh in total{hours}."
            if count>1:
                label="highest expected consumption" if forecast else "highest recorded consumption"
                answer+=f" {r.meter_id} has the {label} at {r.estimate:,.0f} kWh."
            return answer
        if name=="dynamic":
            self.result,self.history=dynamic.predict(df,self.spec,self.trace,self.limit)
            r=self.result.iloc[0]
            chance="over 99.9%" if r.estimate>.999 else f"{r.estimate:.1%}"
            value=f"an estimated chance of {chance}" if self.trace["task"]=="classification" else f'{r.estimate:.2f} {self.trace["unit"]}'
            return f'For the next {self.spec["horizon_days"]} days, I ranked {len(self.result):,} meters by {self.trace["description"]}. {r.meter_id} ranks first with {value}.'
        if name in ("overload","upgrade"):
            from agent.profiles import capacity_review
            self.result,self.history=capacity_review(df,name)
            self.result=self.result.head(self.limit or len(self.result))
            return f"{len(self.result)} connections for review."
        if name == "summer":
            self.result=operations.summer(self.trace)
            r=self.result.loc[self.result.peak_mw.idxmax()]
            self.chart=dict(kind="network",unit="MW",dates=self.result.timestamp.str[5:].tolist(),values=[self.result.peak_mw.tolist()])
            return f"The 1,000 connections are expected to use {self.result.energy_mwh.sum():,.1f} MWh in June. The highest simultaneous demand is expected on {r.timestamp} at {r.peak_mw:.2f} MW, using the simulated temperature outlook."
        if name in ("phase_check","inspection"):
            from agent.profiles import phase_checks
            self.result = phase_checks(df)
            if name=="inspection" and not self.result.empty:
                self.result=(self.result.sort_values(["intervals","meter_id"],ascending=[False,True])
                             .drop_duplicates("meter_id"))
            self.result=self.result.head(self.limit or len(self.result))
            if self.result.empty:
                return "No sustained missing-phase events were found on three-phase connections."
            return f"{len(self.result)} phase events need review. Readings alone cannot confirm theft or a fault."
        if name in ("missing", "maximum"):
            from agent.forecast import predict
            self.result, self.chart = predict(name, self.trace)
            return "I estimated the missing 14:00–18:00 consumption for each meter." if name=="missing" else "Each meter’s expected peak demand between 18:00 and midnight is based on readings through 14:00."
        if name == "registered":
            if "declared_use" not in df:
                raise ValueError("This file has no declared_use column.")
            categories = df.declared_use.str.lower()
            if (
                categories.eq("").any()
                or categories.groupby(df.meter_id).nunique().gt(1).any()
            ):
                raise ValueError("Provide one registered category per meter.")
            self.result = df.loc[
                categories.eq("commercial"), KEY + X + ["declared_use"]
            ].drop_duplicates("meter_id", keep="last")
            return f"{len(self.result)} of {df.meter_id.nunique()} meters are registered as commercial."
        if name in ("daytime","usage"):
            if name=="usage" and "declared_use" not in df:
                raise ValueError("Provide registered use for tariff checks.")
            if name=="usage":
                df=df[df.declared_use.str.lower()=="residential"]
                if df.empty: raise ValueError("No residential connections found.")
            if "kwh" not in df:
                raise ValueError("This file needs half-hourly kwh readings.")
            from agent.profiles import daily_intervals

            results = []
            for _, group in df.groupby("meter_id"):
                _, energy = daily_intervals(group)
                if energy.sum()==0:
                    continue  # No daytime share exists for an idle day.
                row = group.iloc[-1][KEY + X].to_dict()
                row.update(
                    day_kwh=energy[16:36].sum(),
                    daily_kwh=energy.sum(),
                    business_share=energy[16:36].sum() / energy.sum(),
                )
                results.append(row)
            if not results:
                self.result=df.iloc[:0]
                return "No energy was recorded. Daytime shares are undefined."
            self.result = pd.DataFrame(results).sort_values(
                "business_share", ascending=False
            )
            if name=="usage":
                self.result=self.result.head(self.limit or 10)
                return "These residential accounts have the largest share of energy used from 08:00 to 18:00. Check the tariff and site activity before drawing conclusions."
            return "Calculated daytime consumption."
        if name in ("predict", "prioritize", "dips", "spikes"):
            out = score(df, self.trace)
            if name in ("dips", "spikes"):
                label = "voltage dip" if name == "dips" else "current spike"
                if "p_" + label not in out:
                    raise ValueError(
                        "This file needs historical examples labelled " + label + "."
                    )
                self.result = out[out.prediction == label].nlargest(
                    self.limit or len(out), "p_" + label
                )
                return f"{len(self.result)} predicted {label} readings."
            if name == "prioritize":
                out = out.sort_values("review_score", ascending=False)
            self.result = out.head(
                self.limit or (10 if name == "prioritize" else len(out))
            )
            return (
                f"TabPFN classified {len(out)} unlabelled readings using {len(df) - len(out)} earlier examples. "
                f"Showing {len(self.result)}. Review score is 1 minus the reference probability. It is not a theft probability."
            )
        out = df[KEY + X].copy()
        if name == "imbalance":
            df=df.loc[wiring(df).eq("RYB")]
            out=out.loc[df.index].copy()
            avg = df[I].mean(axis=1)
            out["imbalance_pct"] = (
                100 * df[I].sub(avg, axis=0).abs().max(axis=1) / avg.replace(0, np.nan)
            )
            self.result = out.dropna().nlargest(self.limit or len(out), "imbalance_pct")
            return f"Ranked {len(self.result)} readings by maximum absolute deviation from mean current divided by mean current. Excluded zero means."
        installed=np.column_stack([wiring(df).str.contains(p) for p in "RYB"])
        if name == "zero":
            match = (df[I].eq(0) & installed).any(axis=1)
            reason = "at least one phase at 0 A"
        else:
            match = (df[V].lt(self.volts) & installed).any(axis=1)
            reason = f"at least one phase below {self.volts:g} V"
        self.result = out[match].head(self.limit or len(out))
        return f"{match.sum()} of {len(df)} readings have {reason}."
