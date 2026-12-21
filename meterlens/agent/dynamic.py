"""Compile LLM-selected, bounded meter forecasts into chronological TabPFN tables."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from agent import fleet
from agent.profiles import wiring
from agent.hosted import HostedClassifier, HostedRegressor

REDUCE = {"max": np.max, "min": np.min, "mean": np.mean, "sum": np.sum, "std": np.std}
LIMITS = {"sanctioned_kw":"kw", "phase_limit_a":"max_current"}
UNITS = dict(kwh="kWh",kw="kW",max_current="A",min_voltage="V",
             current_spread="A",voltage_spread="V",load_ratio="%",phase_ratio="%")
UNITS.update({k:("V" if k.startswith("v") else "A") for k in fleet.FIELDS[:6]})
LABELS = dict(kw="demand",kwh="consumption",max_current="highest phase current",
              min_voltage="lowest phase voltage",current_spread="phase current spread",
              voltage_spread="phase voltage spread",load_ratio="demand as a share of sanctioned load",
              phase_ratio="current as a share of the phase limit")
LABELS.update({k:k[1].upper()+" phase "+("voltage" if k[0]=="v" else "current") for k in fleet.FIELDS[:6]})


def available(df):
    fields=list(fleet.FIELDS[:6])+["max_current","min_voltage","current_spread","voltage_spread"]
    if wiring(df).ne("RYB").any():
        # Cross-phase spreads and individual channels are not comparable across wiring types.
        fields=["max_current","min_voltage"]
    if "kwh" in df:
        fields+=["kwh","kw"]
        if "sanctioned_kw" in df:
            fields.append("load_ratio")
    if "phase_limit_a" in df:
        fields.append("phase_ratio")
    return fields


def declaration(df):
    def choice(options):
        return dict(type="STRING",enum=list(options))
    fields=available(df)
    metric=choice(fields)
    feature=dict(type="OBJECT", properties=dict(metric=metric,stat=choice(REDUCE),days=dict(type="INTEGER")),
                 required=["metric","stat","days"])
    args=dict(metric=metric,stat=choice(REDUCE),horizon_days=dict(type="INTEGER"),
              start_hour=dict(type="INTEGER"),end_hour=dict(type="INTEGER"),
              comparison=choice(["value","above","below","growth_above_pct"]),
              reference=choice(["number"]+[k for k in LIMITS if k in df]),
              threshold=dict(type="NUMBER"),features=dict(type="ARRAY",items=feature,minItems=2,maxItems=10))
    return dict(name="forecast_meters",description="Design a new per-meter forecast or event probability from time series.",
                parameters=dict(type="OBJECT",properties=args,required=list(args)))


INSTRUCTIONS="""
For NEW per-meter future questions that the existing tasks cannot answer use forecast_meters.
This tool designs a target and historical features, using all completed history before the forecast.
Choose metric, statistic over the future readings, horizon_days (1–30), and daily hours
(start_hour inclusive, end_hour exclusive, use 0 and 24 for full days).
kw is half-hour demand. kwh is half-hour energy. sum is allowed only for kwh.
To estimate a number choose comparison=value. For probability of exceeding use above with max,
or below with min for falling below. growth_above_pct compares to the previous equal period.
Reference is number unless comparing kw to sanctioned_kw or max_current to phase_limit_a.
Use threshold=0 when unused. Never invent a threshold or change a period.
For a per-meter limit comparison include a past load_ratio or phase_ratio to reflect the different limits. Choose 3 to 8 distinct relevant features from the available measurements, each with a stat and 1–30 past days.
load_ratio is percent of sanctioned kW, phase_ratio is percent of the phase ampere limit.
No fault diagnosis, causal attribution, time ranges spanning midnight, filters or unsupported outcomes.
For recorded historical violations still use lookup. Clarify if no supported interpretation.
"""


def validate(spec, df):
    def check(condition):
        if not condition:
            raise ValueError("I couldn't verify this forecast. Specify the quantity, comparison and number of days.")
    fields=available(df)
    def metric(row):
        check(isinstance(row,dict) and row.get("metric") in fields and row.get("stat") in list(REDUCE))
        check(row["stat"]!="sum" or row["metric"]=="kwh")
    metric(spec)
    for key,low,high in (("start_hour",0,23),("end_hour",1,24),("horizon_days",1,30)):
        check(type(spec.get(key)) is int and low<=spec[key]<=high)
    check(spec["start_hour"]<spec["end_hour"])
    check(spec.get("comparison") in ["above","below","value","growth_above_pct"])
    check(type(spec.get("threshold")) in (int,float) and 0<=spec["threshold"]<=1e8)
    ref=spec.get("reference")
    if ref!="number":
        check(ref in list(LIMITS) and ref in df and LIMITS[ref]==spec["metric"])
        check(spec["comparison"] in ["above","below"])
        spec["threshold"]=0
    features=spec.get("features")
    check(isinstance(features,list) and 2<=len(features)<=10)
    for f in features:
        metric(f)
        check(type(f.get("days")) is int and 1<=f["days"]<=30)
    check(len({name(f) for f in features})==len(features))
    if ref!="number":
        relative="load_ratio" if ref=="sanctioned_kw" else "phase_ratio"
        if not any(f["metric"]==relative for f in features):
            raise ValueError("Include a historical "+relative+" feature to account for differing connection limits.")
    return spec


def name(f):
    return f"{f['metric']}_{f['stat']}_{f['days']}d"


@dataclass
class Data:
    ids: np.ndarray
    dates: pd.DatetimeIndex
    raw: np.ndarray
    limits: dict
    installed: np.ndarray | None = None


def installed_channels(df,ids):
    phases=wiring(df).groupby(df.meter_id).first().loc[ids]
    return np.column_stack([phases.str.contains(p) for p in "RYB"])


def dataset(df):
    if df.attrs.get("fleet_days"):
        limits=fleet.service_limits()
        return Data(fleet.IDS,fleet.DATES,fleet.readings(),
                    {k:limits[k].to_numpy() for k in LIMITS},installed_channels(df,fleet.IDS))
    ordered=df.sort_values(["meter_id","timestamp"])
    groups=ordered.groupby("meter_id",sort=True)
    ids=groups.size().index.to_numpy()
    n=len(ids)
    stamps=pd.to_datetime(ordered.timestamp,format="mixed")
    length=int(groups.size().iloc[0])
    start=stamps.min().normalize()
    expected=pd.date_range(start,periods=length,freq="30min")
    if length%48 or not groups.size().eq(length).all() or not np.array_equal(stamps.to_numpy(),np.tile(expected.to_numpy(),n)):
        raise ValueError("I need the same complete days for every meter, with 48 half-hour readings per day.")
    limits={}
    for col in LIMITS:
        if col not in ordered:
            continue
        values=pd.to_numeric(ordered[col],errors="coerce").to_numpy().reshape(n,-1)
        if not np.isfinite(values).all() or (values<=0).any() or (np.ptp(values,axis=1)>0).any():
            raise ValueError("Provide one positive "+col+" per meter.")
        limits[col]=values[:,0]
    values=ordered.reindex(columns=fleet.FIELDS,fill_value=0).to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values<0).any():
        raise ValueError("I need valid, nonnegative measurements for each interval.")
    return Data(ids,expected[::48],values.reshape(n,-1,48,7),limits,installed_channels(df,ids))


def reduce_window(data, end, days, spec, sl):
    # Only read this window. The caller supplies a past cutoff or a label period.
    raw=data.raw[:,end-days:end,sl]
    key=spec["metric"]
    if key in fleet.FIELDS:
        v=raw[:,:,:,fleet.FIELDS.index(key)]
    elif key in ("kw","load_ratio"):
        v=raw[:,:,:,6]*2
        if key=="load_ratio":
            v=100*v/data.limits["sanctioned_kw"][:,None,None]
    elif key in ("max_current","phase_ratio"):
        v=raw[:,:,:,3:6].max(-1)
        if key=="phase_ratio":
            v=100*v/data.limits["phase_limit_a"][:,None,None]
    elif key=="min_voltage":
        voltages=raw[:,:,:,:3]
        if data.installed is not None:
            voltages=np.where(data.installed[:,None,None,:],voltages,np.inf)
        v=voltages.min(-1)
    else:
        v=np.ptp(raw[:,:,:,3:6] if key=="current_spread" else raw[:,:,:,:3],axis=-1)
    return REDUCE[spec["stat"]](v.astype(float),axis=(1,2))


def design(data,spec):
    h=spec["horizon_days"]
    cut=len(data.dates)
    sl=slice(spec["start_hour"]*2,spec["end_hour"]*2)
    features=spec["features"]
    lookback=max(f["days"] for f in features)
    if spec["comparison"]=="growth_above_pct":
        lookback=max(h,lookback)
    # Each historical label window ends on or before the last observation.
    ends=np.arange(lookback+h,cut+1,h)
    if len(ends):
        ends+=cut-ends[-1]
    if not len(ends) or len(ends)*len(data.ids)<20:
        raise ValueError("There isn't enough earlier history for this horizon and feature window. Try a shorter period.")
    budget=max(1,5000//len(data.ids))
    ends=ends[np.linspace(0,len(ends)-1,min(budget,len(ends)),dtype=int)]
    def inputs(end):
        return pd.DataFrame({name(f):reduce_window(data,end,f["days"],f,sl) for f in features}).round(6)
    def outcome(end):
        values=reduce_window(data,end,h,spec,sl)
        op=spec["comparison"]
        if op=="value":
            return values
        ref=data.limits[spec["reference"]] if spec["reference"]!="number" else spec["threshold"]
        if op=="growth_above_pct":
            base=reduce_window(data,end-h,h,spec,sl)
            if (base<=0).any():
                raise ValueError("Percentage growth needs a positive starting value for each meter.")
            ref=base*(1+spec["threshold"]/100)
        return np.where(values<ref if op=="below" else values>ref,"yes","no")
    target="future_"+spec["metric"]+"_"+spec["stat"]+"_"+str(h)+"d_"+spec["comparison"]
    frames=[]
    for end in ends:
        frame=inputs(end-h)
        frame[target]=outcome(end)
        frames.append(frame)
    train=pd.concat(frames,ignore_index=True)
    test=inputs(cut)
    return train,test,target,cut,ends


def describe(spec):
    key=spec["metric"]
    label={"max":"peak","min":"minimum","sum":"total","mean":"average","std":"standard deviation of"}[spec["stat"]]+" "+LABELS[key]
    comp=spec["comparison"]
    if comp=="value":
        return label
    if comp=="growth_above_pct":
        return label+" rising by more than "+str(spec["threshold"])+"% over the prior period"
    limit={"sanctioned_kw":"sanctioned load","phase_limit_a":"the phase limit"}.get(spec["reference"],str(spec["threshold"])+" "+UNITS[key])
    return label+" "+comp+" "+limit


def predict(df,spec,trace,limit):
    validate(spec,df)
    data=dataset(df)
    train,test,target,cut,ends=design(data,spec)
    features=list(test)
    event=spec["comparison"]!="value"
    if not np.isfinite(test).all().all() or not np.isfinite(train[features]).all().all():
        raise ValueError("Some measurements are invalid for this forecast.")
    if event:
        counts=train[target].value_counts()
        if len(counts)!=2 or counts.min()<3:
            raise ValueError("Too few historical examples on both sides of this threshold to estimate a likelihood.")
        model=HostedClassifier(train,features,target,trace)
        scores=model.predict_proba(test.to_numpy())[:,list(model.classes_).index("yes")]
    else:
        if train[target].nunique()<2:
            raise ValueError("The historical target has no variation.")
        model=HostedRegressor(train,features,target,trace)
        scores=model.predict(test).clip(min=0)
    trace.update(task=model.task,context=len(train),batch=len(test),features=features,target=target,
                 plan=spec,description=describe(spec),unit=UNITS[spec["metric"]],
                 train_end=str(data.dates[ends[-1]-1].date()),windows=len(ends))
    result=test.copy()
    result["meter_id"]=data.ids
    result["estimate"]=scores
    if spec["reference"]!="number":
        result[spec["reference"]]=data.limits[spec["reference"]]
    result=result.nlargest(limit or len(result),"estimate")
    # Show the final day available when making the forecast, never a future observation.
    dates=pd.date_range(data.dates[cut-1],periods=48,freq="30min")
    history=pd.DataFrame(data.raw[result.index,cut-1].reshape(-1,7),columns=fleet.FIELDS)
    history["meter_id"]=np.repeat(result.meter_id.to_numpy(),48)
    history["timestamp"]=np.tile(dates.strftime("%Y-%m-%d %H:%M:%S"),len(result))
    last=history.iloc[47::48].reset_index(drop=True)
    result=result.reset_index(drop=True)
    for key in ["timestamp"]+fleet.FIELDS[:6]:
        result[key]=last[key]
    return result,history
