"""Chronological tables for fleet planning, service events and daily consumption."""
import numpy as np
import pandas as pd
from agent import fleet
from agent import dynamic
from agent.hosted import HostedClassifier, HostedRegressor

NETWORK="high_c weekend holiday month_number day prior_peak prior_energy".split()
SERVICE="age_months kwh dropouts self_checks repairs stalled_intervals idle_days shared_intervals".split()
SIGNALS=["stalled_intervals","self_checks","idle_days","shared_intervals"]


def network_tables():
    past=pd.read_csv(fleet.ROOT/"network.csv")
    future=pd.read_csv(fleet.ROOT/"outlook.csv")
    months=pd.to_datetime(past.date).dt.to_period("M")
    prior=past.groupby(months)[["peak_mw","energy_mwh"]].mean()
    for df in (past,future):
        date=pd.to_datetime(df.date)
        previous=date.dt.to_period("M")-1
        df["month_number"]=date.dt.month
        df["day"]=date.dt.day
        df["prior_peak"]=previous.map(prior.peak_mw)
        df["prior_energy"]=previous.map(prior.energy_mwh)
    return past.dropna(),future[future.date.str[:7]==str(months.max()+1)].copy()


def summer(trace):
    train,test=network_tables()
    cols=trace.get("selected",NETWORK)
    calls=[]
    fits=[]
    for target in ["peak_mw","energy_mwh"]:
        sub={}
        model=HostedRegressor(train,cols,target,sub)
        test[target]=model.predict(test[cols]).clip(min=0)
        calls.extend(sub["mcp"])
        fits.append(sub["cached"])
    trace.update(task="regression",target="peak_mw + energy_mwh",features=cols,
                 context=len(train),batch=len(test),mcp=calls,cached=all(fits),
                 train_end=train.date.max(),source="network.csv + outlook.csv · two daily targets")
    return test.rename(columns={"date":"timestamp"})


def defects():
    log=pd.read_csv(fleet.ROOT/"service.csv")
    return log[(log.cause=="confirmed_defect") & log.replaced].copy()


def service_tables():
    snapshots=pd.read_csv(fleet.ROOT/"monthly.csv")
    events=defects()
    events["month"]=(pd.to_datetime(events.date).dt.to_period("M")-1).astype(str)
    keys=["meter_id","device","month"]
    current=snapshots.month==snapshots.month.max()
    train=snapshots[~current].copy()
    train["replacement"]=np.where(pd.MultiIndex.from_frame(train[keys]).isin(
        pd.MultiIndex.from_frame(events[keys])),"yes","no")
    return train,snapshots[current].copy()


def single_tables():
    accounts=pd.read_csv(fleet.ROOT/"fleet_accounts.csv")
    areas=accounts[accounts.connection_type=="Single-phase"].set_index("meter_id").area
    train,test=service_tables()
    return (train[train.meter_id.isin(areas.index)].copy(),
            test[test.meter_id.isin(areas.index)].join(areas,on="meter_id"))


def review_candidates(scored):
    # Eligibility uses observable evidence only. A model score by itself is insufficient.
    evidence=(scored.stalled_intervals>=4)&(scored.self_checks>=2)
    return scored[evidence & (scored.estimate>=.5)].sort_values("estimate",ascending=False)


def single_status(df):
    _,records=single_tables()
    records["signal"]=np.select([
        (records.stalled_intervals>=4)&(records.self_checks>=2),
        records.shared_intervals>0, records.idle_days>=7],
        ["Register check","Shared outage","Idle"],default="")
    signals=records[records.signal!=""].copy()
    # Select a representative measurement for each signal from the latest day.
    readings=df[df.meter_id.isin(signals.meter_id)].merge(signals,on="meter_id",suffixes=("","_month"))
    voltage=readings[["vr","vy","vb"]].max(axis=1)
    amps=readings[["ir","iy","ib"]].max(axis=1)
    matched=readings.kwh.eq(0)&(
        (readings.signal.eq("Register check") & (voltage>180)&(amps>.05)) |
        (readings.signal.eq("Shared outage") & voltage.eq(0)) |
        (readings.signal.eq("Idle") & (voltage>180)&amps.eq(0)))
    return readings[matched].drop_duplicates("meter_id").sort_values(["signal","meter_id"])


def maintenance(trace,single=False):
    train,test=single_tables() if single else service_tables()
    train=train.sample(min(5000,len(train)),random_state=33)
    cols=list(dict.fromkeys(trace.get("selected",SERVICE)+SIGNALS))
    model=HostedClassifier(train,cols,"replacement",trace)
    test["estimate"]=model.predict_proba(test[cols].to_numpy())[:,list(model.classes_).index("yes")]
    trace.update(task="classification",target="replacement",features=cols,context=len(train),
                 batch=len(test),source="monthly.csv + service.csv · same device, next month",
                 train_end=test.month.max(),aggregation="Sum of individual probabilities")
    if single:
        trace.update(scope="Single-phase connections",aggregation="Review at ≥50% with at least 4 stalled intervals and 2 diagnostic alerts")
    test["timestamp"]=test.month+"-31"
    return test.sort_values("estimate",ascending=False)


def daily(df,spec,trace,limit,days):
    data=dynamic.dataset(df)
    end=len(data.dates)
    sl=slice(spec["start_hour"]*2,spec["end_hour"]*2) if spec else slice(None)
    energy=data.raw[:,:,sl,6].sum(2,dtype=float)
    n=len(data.ids)
    dates=pd.date_range(data.dates[-1]+pd.Timedelta(days=1),periods=days)
    past=min(days,end)
    if spec:
        features=spec["features"]
        lookback=max(f["days"] for f in features)
        origins=np.unique(np.linspace(lookback,end-days,12,dtype=int))
        if end-days<lookback or len(origins)*n*days<20:
            raise ValueError("I need more complete days to learn this forecast. Try a shorter period.")
        def frame(t,idx):
            meters,lead=divmod(idx,days)
            values={dynamic.name(f):dynamic.reduce_window(data,t,f["days"],f,sl)[meters] for f in features}
            values["lead_days"]=lead+1
            values["weekday"]=(data.dates[t-1].weekday()+lead+1)%7
            return pd.DataFrame(values).round(5)
        rng=np.random.default_rng(45)
        samples=[]
        for t in origins:
            idx=rng.choice(n*days,min(n*days,4800//len(origins)),replace=False)
            part=frame(t,idx)
            part["daily_kwh"]=energy[idx//days,t+idx%days]
            samples.append(part)
        train=pd.concat(samples,ignore_index=True)
        test=frame(end,np.arange(n*days))
        cols=list(test)
        model=HostedRegressor(train,cols,"daily_kwh",trace)
        values=np.concatenate([model.predict(test.iloc[i:i+4000]) for i in range(0,len(test),4000)])
        values=values.clip(min=0).reshape(n,days).round(5)
        trace.update(task="regression",context=len(train),batch=len(test),features=cols,target="daily_kwh",
                     plan=spec,train_end=str(data.dates[-1].date()),aggregation="Sum daily kWh per meter")
    else:
        if end<days:
            raise ValueError("The file doesn't cover the requested number of days.")
        values=energy[:,-days:].round(5)
        dates=data.dates[-days:]
    rows=pd.DataFrame(dict(meter_id=data.ids,timestamp=str(dates[0].date()),estimate=values.sum(1)))
    rows=rows.join(pd.DataFrame(values,columns=dates.strftime("%Y-%m-%d")))
    rows=rows.nlargest(limit or n,"estimate")
    chart=dict(kind="daily",dates=dates.strftime("%d %b").tolist(),unit="kWh",
               values=values[rows.index].tolist())
    if not spec or (spec["start_hour"] == 0 and spec["end_hour"] == 24):
        # Only recorded half-hour energy can establish the daily peak demand.
        peaks = data.raw[:, -past:, :, 6].max(axis=2).astype(float) * 2
        chart["peak_kw"] = peaks[rows.index].round(5).tolist()
    if spec:
        chart.update(past=energy[rows.index,-past:].round(4).tolist(),
                     past_dates=data.dates[-past:].strftime("%d %b").tolist())
    return rows,chart
