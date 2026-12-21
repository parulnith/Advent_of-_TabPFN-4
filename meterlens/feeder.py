"""Fictional three-phase, half-hourly records for integration testing only."""

import numpy as np
import pandas as pd


def make_feeder():
    rng = np.random.default_rng(239)
    rows = []
    for i in range(20):
        history = i < 16
        date = "2024-08-01" if history else "2024-08-08"
        commercial = i % 2 == 1
        finding = i % 4 in (1, 2)
        for j, stamp in enumerate(pd.date_range(date, periods=48, freq="30min")):
            hour = j / 2
            occupied = (
                8 <= hour < 18 if commercial else 6 <= hour < 9 or 18 <= hour < 23
            )
            amps = rng.uniform(0.45, 1.55, 3) * (5 if occupied else 1)
            volts = rng.normal(230, 2, 3)
            # Simulated inspection groups overlap. No deterministic field rule.
            if finding and rng.random() < 0.18:
                amps[1] *= 0.12
            kwh = (volts @ amps) * 0.94 / 2000
            rows.append(
                [
                    f"F-{101 + i}",
                    stamp,
                    *volts,
                    *amps,
                    kwh,
                    "commercial" if history and commercial else "residential",
                    ("commercial" if commercial else "residential") if history else "",
                    ("confirmed" if finding else "clear") if history else "",
                    "2024-08-03" if history else "",
                ]
            )
    return pd.DataFrame(
        rows,
        columns="meter_id timestamp vr vy vb ir iy ib kwh declared_use verified_use theft_inspection verified_at".split(),
    ).round(4)


if __name__ == "__main__":
    make_feeder().to_csv("data/feeder.csv", index=False)


def make_large_sample(out):
    """One local day per meter. Outcomes for the later day stay outside the serving CSV."""
    rng = np.random.default_rng(1701)
    intervals = np.arange(48) / 2
    frames, truth = [], []
    for i in range(500):
        historical = i < 450
        meter = f"M-{i+1001}"
        date = "2024-08-01" if historical else "2024-08-08"
        kind = rng.choice(["residential", "commercial"], p=[0.65,0.35] if historical else [0.72,0.28])
        # Overlapping routines include daytime home loads and late businesses.
        start = rng.uniform(6,12)
        stop = start + rng.uniform(6,11)
        work = ((intervals >= start) & (intervals < stop)).astype(float)
        def peak(hour,width):
            return np.exp(-0.5*((intervals-hour)/width)**2)
        home = peak(rng.uniform(6,9),1.35)+peak(rng.uniform(18,22),1.9)
        share = rng.beta(4,2) if kind=="commercial" else rng.beta(1.6,4)
        load = rng.uniform(.12,.45) + share*work + (1-share)*home
        if rng.random()<.30:
            load += rng.uniform(.3,1)*((intervals>=22)|(intervals<5))
        scale = rng.lognormal(1.2,.45)
        amps = scale*load[:,None]*rng.uniform(.6,1.4,(1,3))*rng.lognormal(0,.25,(48,3))
        volts = rng.normal(230,2.6,(48,3))
        # This is an invented association for testing, not a detection rule.
        irregular = rng.random()<.20
        if irregular:
            k = rng.integers(0,38)
            amps[k:k+10,rng.integers(3)]*=rng.uniform(.03,.24)
        finding = "confirmed" if rng.random() < (.48 if irregular else .04) else "clear"
        frame = pd.DataFrame(np.column_stack([volts,amps]),columns=['vr','vy','vb','ir','iy','ib'])
        frame['meter_id']=meter
        frame['timestamp']=pd.date_range(date, periods=48, freq="30min")
        frame['kwh']=(volts*amps).sum(axis=1)*rng.uniform(.84,.99)/2000
        frame["declared_use"]=kind if historical else "residential"
        frame["verified_use"]=kind if historical else ""
        frame["theft_inspection"]=finding if historical else ""
        frame["verified_at"]="2024-08-03" if historical else ""
        frames.append(frame)
        if not historical:
            truth.append([meter,kind,finding])
    data=pd.concat(frames,ignore_index=True)
    data.round(4).to_csv(out/"meters.csv",index=False)
    pd.DataFrame(truth,columns=["meter_id","verified_use","theft_inspection"]).to_csv(out/"meters_truth.csv", index=False)
