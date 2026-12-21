"""Create one pre-verification daily profile per meter. No IDs or decisions as features."""

import numpy as np
import pandas as pd

EXTRA = ["connected_phase", "connection_type", "phase_limit_a", "sanctioned_kw", "kwh", "declared_use", "verified_use", "theft_inspection", "verified_at"]
MODES = {
    "usage": ("verified_use", "residential", "commercial"),
    "inspection": ("theft_inspection", "clear", "confirmed"),
}


def profiles(df, mode):
    target, negative, positive = MODES[mode]
    needed = ["kwh", "verified_at", target] + (
        ["declared_use"] if mode == "usage" else []
    )
    if set(needed) - set(df):
        raise ValueError(
            "This file needs a day of half-hour readings per meter and these columns: "
            + ", ".join(needed)
            + "."
        )
    records = []
    for meter, g in df.groupby("meter_id"):
        stamps, e = daily_intervals(g)

        def one(col):
            items = g[col].str.lower().unique()
            if len(items) != 1:
                raise ValueError(f"Use a single {col} value per meter.")
            return items[0]

        outcome = one(target)
        if outcome not in ("", negative, positive):
            raise ValueError(f"{target} must be {negative}, {positive} or blank.")
        when = pd.to_datetime(one("verified_at"), errors="coerce", utc=True)
        if outcome and (
            pd.isna(when)
            or when.tz_localize(None) < stamps.iloc[-1] + pd.Timedelta(minutes=30)
        ):
            raise ValueError(
                "Each historical outcome needs a verification time after the measured day."
            )
        current = g[["ir", "iy", "ib"]].to_numpy()
        rec = g.iloc[-1][
            ["meter_id", "timestamp", "vr", "vy", "vb", "ir", "iy", "ib"]
        ].to_dict()
        rec.update(
            outcome=outcome,
            verified=when,
            day=stamps.iloc[0],
            **summarize(e, current, g[["vr", "vy", "vb"]].to_numpy()),
        )
        if mode == "usage":
            rec["declared_use"] = one("declared_use")
            if rec["declared_use"] not in ("commercial", "residential"):
                raise ValueError("Use residential or commercial in declared_use.")
        records.append(rec)
    data = pd.DataFrame(records)
    history = data[data.outcome != ""]
    query = data[data.outcome == ""]
    if mode == "usage":
        query = query[query.declared_use == "residential"]
    if query.empty or any(
        (history.outcome == c).sum() < 3 for c in (negative, positive)
    ):
        raise ValueError(
            f"Include at least three verified {negative} and three verified {positive} profiles plus eligible unverified meters."
        )
    if history.verified.max().tz_localize(None) >= query.day.min():
        raise ValueError("Historical outcomes must be known before the scoring day.")
    features = [
        "daily_kwh",
        "night_share",
        "business_share",
        "peak_kw",
        "load_factor",
        "current_spread",
        "voltage_spread",
        "low_phase_share",
    ]
    return history, query, features


def summarize(e, current, voltage):
    return dict(
        daily_kwh=e.sum(),
        night_share=e[:12].sum() / e.sum() if e.sum() else np.nan,
        business_share=e[16:36].sum() / e.sum() if e.sum() else np.nan,
        peak_kw=e.max() * 2,
        load_factor=e.mean() / e.max() if e.max() else np.nan,
        current_spread=np.ptp(current, axis=1).mean(),
        voltage_spread=np.ptp(voltage, axis=1).mean(),
        low_phase_share=(current.min(axis=1) < current.max(axis=1) * 0.25).mean(),
    )


def window_effects(df, history, scored, mode, model, features):
    """Swap a four-hour block with each negative peer, one peer at a time."""
    target, negative, positive = MODES[mode]
    signals = ["kwh", "ir", "iy", "ib", "vr", "vy", "vb"]
    days = {m: g[signals].to_numpy(dtype=float) for m, g in df.groupby("meter_id")}
    peers = [days[m] for m in history.loc[history[target] == negative, "meter_id"]]
    # Bound the number of comparison queries when scaling up the feeder.
    if len(peers)>8:
        ranked=sorted(peers,key=lambda day:day[:,0].sum())
        peers=[ranked[int(len(ranked)*q)] for q in (.25,.50,.75)]
    average = np.mean(peers, axis=0)[:, 0] * 2
    candidates, blocks, result = [], [], []
    for meter in scored.meter_id:
        day = days[meter]
        windows = []
        for start in range(0, 48, 8):
            sl = slice(start, start + 8)
            begin = len(candidates)
            for peer in peers:
                mixed = day.copy()
                mixed[sl] = peer[sl]
                if mixed[:, 0].sum() <= 0:
                    continue
                summary = summarize(mixed[:, 0], mixed[:, 1:4], mixed[:, 4:])
                candidates.append([summary[f] for f in features])
            if len(candidates) > begin:
                blocks.append((windows, start, begin, len(candidates)))
        result.append(
            dict(
                load=(2 * day[:, 0]).tolist(),
                baseline=average.tolist(),
                windows=windows,
                peers=len(peers),
            )
        )
    if candidates:
        scores = model.predict_proba(np.asarray(candidates))[
            :, list(model.classes_).index(positive)
        ]
        for windows, start, begin, end in blocks:
            windows.append(
                dict(start=start, score=float(scores[begin:end].mean()), n=end - begin)
            )
    return result, len(candidates)


def daily_intervals(g):
    stamps = pd.to_datetime(g.timestamp, format="mixed")
    if (
        len(g) != 48
        or stamps.iloc[0] != stamps.iloc[0].normalize()
        or not stamps.diff().iloc[1:].eq(pd.Timedelta(minutes=30)).all()
    ):
        raise ValueError(
            "Provide one complete local day per meter, from 00:00 to 23:30 at 30-minute intervals."
        )
    e = pd.to_numeric(g.kwh, errors="coerce").to_numpy()
    if not np.isfinite(e).all() or min(e) < 0:
        raise ValueError(
            "Supply non-negative interval kWh."
        )
    return stamps, e


def wiring(df):
    """Phase labels describe installed channels, independent of instantaneous load."""
    if "connected_phase" in df:
        return df.connected_phase
    return pd.Series("RYB",index=df.index)


def phase_checks(df):
    """Screen observed zeros only on channels previously seen carrying load."""
    ordered=df.loc[wiring(df).eq("RYB")].sort_values(["meter_id","timestamp"]).reset_index(drop=True)
    meter=ordered.meter_id
    stamps=pd.to_datetime(ordered.timestamp,format="mixed")
    contiguous=meter.eq(meter.shift()) & stamps.diff().eq(pd.Timedelta(minutes=30))
    out=[]
    for suffix in "ryb":
        current=ordered["i"+suffix]
        voltage=ordered["v"+suffix]
        others=[p for p in "ryb" if p!=suffix]
        live=ordered[["v"+p for p in others]].gt(0).all(axis=1)
        loaded=ordered[["i"+p for p in others]].gt(0).any(axis=1)
        active_before=(current.gt(0)&voltage.gt(0)).groupby(meter).cummax()
        match=(current==0)&live&loaded&active_before
        missing=voltage.eq(0)
        groups=(~contiguous | ~match | missing.ne(missing.shift())).cumsum()
        for _,g in ordered[match].groupby(groups[match]):
            if len(g)<4:
                continue
            row=g.iloc[0].to_dict()
            row.update(phase=suffix.upper(), intervals=len(g),
                       end_time=str(stamps.iloc[g.index[-1]]+pd.Timedelta(minutes=30)),
                       issue="Voltage and current at zero" if row["v"+suffix]==0 else "Zero current with voltage present")
            out.append(row)
    if not out:
        return ordered.iloc[:0]
    return pd.DataFrame(out).sort_values(["issue","intervals"],ascending=[True,False])


def capacity_review(df,action):
    """Compare measured values with supplied limits. No inferred ratings."""
    phase = action=="overload"
    limit = "phase_limit_a" if phase else "sanctioned_kw"
    if limit not in df or (not phase and "kwh" not in df):
        raise ValueError("Provide phase_limit_a for current checks or sanctioned_kw and half-hour kwh for demand checks.")
    cap=pd.to_numeric(df[limit],errors="coerce")
    if not np.isfinite(cap).all() or (cap<=0).any() or cap.groupby(df.meter_id).nunique().max()>1:
        raise ValueError("Provide one positive "+limit+" value per meter.")
    sample = df.attrs.get("fleet_days")==90
    if sample:
        from agent import fleet
        raw=fleet.readings()
        cap=cap.groupby(df.meter_id).first().loc[fleet.IDS].to_numpy()
        values = raw[:,:,:,3:6].max(3) if phase else raw[:,:,:,6]*2
        excess = values > cap[:,None,None]
        days=excess.any(2).sum(1)
        # Show the date of the highest reading for each connection.
        peak = values.reshape(len(cap),-1).argmax(1)
        idx = np.flatnonzero(days)
        if not phase:
            idx = np.flatnonzero(days>=2)
        day,slot=np.divmod(peak[idx],48)
        times=fleet.DATES[day]+pd.to_timedelta(slot*30,unit="min")
        out=pd.DataFrame(raw[idx,day,slot],columns=fleet.FIELDS)
        out["meter_id"]=fleet.IDS[idx]
        out["timestamp"]=times.strftime("%Y-%m-%d %H:%M:%S")
        out[limit]=cap[idx]
        out["days_over"]=days[idx]
        out["observed"]=values[idx,day,slot]
        history=pd.DataFrame(raw[idx,day].reshape(-1,7),columns=fleet.FIELDS)
        history["meter_id"]=fleet.IDS[idx].repeat(48)
        history["timestamp"]=(fleet.DATES[day].repeat(48)+pd.to_timedelta(np.tile(np.arange(48)*30,len(idx)),unit="min")).strftime("%Y-%m-%d %H:%M:%S")
    else:
        out=df.copy()
        out[limit]=cap
        if not phase:
            diff=pd.to_datetime(df.timestamp,format="mixed").groupby(df.meter_id).diff()
            if not diff.dropna().eq(pd.Timedelta(minutes=30)).all() or df.groupby("meter_id").size().min()<2:
                raise ValueError("Demand checks require consecutive half-hour readings.")
            energy=pd.to_numeric(df.kwh,errors="coerce")
            if not np.isfinite(energy).all() or (energy<0).any():
                raise ValueError("Use nonnegative half-hour kWh readings.")
        out["observed"]=df[["ir","iy","ib"]].max(axis=1) if phase else energy*2
        out=out[out.observed>cap].copy()
        out["days_over"]=out.timestamp.str[:10].groupby(out.meter_id).transform("nunique")
        out=out.sort_values("observed",ascending=False).drop_duplicates("meter_id")
        history=df
    if phase and len(out):
        out["phase"]=out[["ir","iy","ib"]].idxmax(axis=1).str[-1].str.upper()
    out["excess_pct"]=(out.observed/out[limit]-1)*100
    return out.sort_values(["days_over","excess_pct"],ascending=False),history
