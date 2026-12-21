"""Reproducible half-hour fleet, indexed by meter, day and local interval."""
from pathlib import Path
import gzip
import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent / "data"
START = "2025-03-03"
FIELDS = ["vr", "vy", "vb", "ir", "iy", "ib", "kwh"]
N, DAYS = 1000, 90
IDS = np.array([f"M-{i+1001}" for i in range(N)])
DATES = pd.date_range(START, periods=DAYS, freq="D")
PENDING = 50


def forecast_high(days):
    # Synthetic temperature outlook fixed in advance, independent of daily noise.
    return 37 + 4*np.sin(np.asarray(days)*.29)


def service_currents(shape, volts, kw, limit, pf, utilization, single, commercial, meter_index):
    """Turn relative load shapes into 30-minute currents for a specific service."""
    # Each voltage is line-to-neutral. The same interval power factor is used
    # for all connected phases. Preserve the load split when scaling demand.
    phase_kw = volts * pf / 1000
    demand = (shape * phase_kw).sum(axis=2)
    amps = shape * (kw * utilization / np.percentile(demand, 99))
    # Taper unusually large draws near either contract constraint. Scale the
    # whole interval so phase relationships and zero channels are retained.
    ratio = np.maximum(amps.max(axis=2) / limit, (amps * phase_kw).sum(axis=2) / kw)
    high = ratio > .80
    amps[high] *= ((.80 + .17 * np.tanh((ratio[high] - .80) / .17)) / ratio[high])[:,None]

    # Independent scenario RNG keeps wiring, diagnostic events and service
    # histories stable. Keep phase-loss examples separate from overloads.
    rng = np.random.default_rng(9721 + meter_index)
    draw = rng.random()
    phase_event = not single and .065 <= draw < .145
    if meter_index < 16 or (draw >= .065 and not phase_event):
        return amps

    # Choose one busy half-hour on each of several distinct days. Keep away
    # from month-end idle, outage and stalled-register scenarios.
    eligible = np.flatnonzero(DATES.day <= 16) if single else np.arange(DAYS)
    days = rng.choice(eligible, size=rng.integers(3, 8), replace=False)
    slots = slice(20, 36) if commercial else slice(36, 45)
    heavy = int(rng.integers(3))
    for day in days:
        t = slots.start + (amps[day, slots] * phase_kw[day, slots]).sum(1).argmax()
        weights = phase_kw[day,t]
        if phase_event:
            # Concentrated load on one phase, below the overall kW contract.
            peak = limit * rng.uniform(1.025, 1.095)
            other = np.arange(3) != heavy
            spare = .96 * kw - peak * weights[heavy]
            baseline = amps[day,t,other]
            amps[day,t,other] = baseline * min(1., spare / (baseline @ weights[other]))
            amps[day,t,heavy] = peak
        else:
            # Simultaneous appliance use. Limit the aggregate excursion and
            # balance added load across the installed phases only.
            target = min(kw * rng.uniform(1.025, 1.09), 1.095 * limit * weights.sum())
            balanced = (weights > 0) * (target / weights.sum())
            original = amps[day,t]
            scaled = original * (target / (original @ weights))
            # Retain as much of the meter's usual imbalance as headroom permits.
            extra = (scaled - balanced).max()
            mix = min(.7, (1.095 * limit - balanced.max()) / max(extra, 1e-9))
            amps[day,t] = balanced + max(0.,mix) * (scaled - balanced)
    return amps


def generate(out=ROOT):
    if out is not None:
        out.mkdir(exist_ok=True)
    rng = np.random.default_rng(1701)
    h = np.arange(48)/2
    weekend = (DATES.weekday.to_numpy() >= 5)[:,None]
    from agent import history
    climate=history.weather(pd.date_range(DATES[-1]+pd.Timedelta(days=1)-pd.DateOffset(years=3),DATES[-1]))
    weather=(climate.measured_c.to_numpy()[-DAYS:,None]-32)*.024
    data = np.empty((N,DAYS,48,7),dtype="float32") if out is None else np.lib.format.open_memmap(out/"fleet.npy", mode="w+", dtype="float32",
                                    shape=(N,DAYS,48,7))
    accounts = []
    contracts=np.random.default_rng(456)
    single_count=0
    # The seeded generator creates 512 single-phase homes in 64 service areas.
    plans=[(np.flatnonzero(DATES.to_period("M")==month),history.scenario(month,512))
           for month in DATES.to_period("M").unique()]
    stamps = pd.date_range(START, periods=DAYS*48, freq="30min").strftime("%Y-%m-%d %H:%M")
    from contextlib import nullcontext
    with (gzip.open(out/"fleet.csv.gz","wt",compresslevel=1) if out is not None else nullcontext()) as stream:
        if stream: stream.write("meter_id,timestamp,declared_use,connection_type,connected_phase,sanctioned_kw,phase_limit_a,"+",".join(FIELDS)+"\n")
        for i, meter in enumerate(IDS):
            pending = i >= N-PENDING
            commercial = rng.random() < (.28 if pending else .35)
            kind = "commercial" if commercial else "residential"
            declared = "residential" if pending else kind
            share = rng.beta(4,2) if commercial else rng.beta(1.6,4)
            def peak(center,width):
                return np.exp(-.5*((h-center-rng.normal(0,.35,(DAYS,1)))/width)**2)
            home = peak(rng.uniform(6,9),1.35) + peak(rng.uniform(18,22),1.9)
            work = ((h>=rng.uniform(6,11)) & (h<rng.uniform(16,22))) * (1-weekend*.38)
            load = rng.uniform(.12,.45)+share*work+(1-share)*home*(1+.13*weekend)
            if rng.random()<.24:
                load += rng.uniform(.3,1)*((h>=22)|(h<5))
            load *= rng.lognormal(1.2,.45)*rng.lognormal(0,.09,(DAYS,1))*(1+weather)
            amps = load[:,:,None]*rng.uniform(.6,1.4,3)*rng.lognormal(0,.21,(DAYS,48,3))
            volts = rng.normal(230,2.6,amps.shape)
            irregular = rng.random()<.2
            if irregular:
                k = rng.integers(0,39)
                amps[:,k:k+10,rng.integers(3)] *= rng.uniform(.03,.24)
            finding = "confirmed" if rng.random() < (.48 if irregular else .04) else "clear"
            # Reserve the first 16 three-phase accounts for known phase-loss cases.
            single=i>=16 and declared=="residential" and contracts.random()<.76
            if single:
                kw=int(contracts.choice([1,2,3,4,5],p=[.08,.27,.34,.16,.15]))
                limit={1:10,2:16,3:20,4:25,5:32}[kw]
                phase=single_count%3
                single_count+=1
                wiring="Single-phase"
                connected="RYB"[phase]
                utilization=contracts.uniform(.24,.64)
                active=amps.mean(2)
                amps[:]=0
                amps[:,:,phase]=active
                volts[:,:,np.arange(3)!=phase]=0
            else:
                wiring="Three-phase"
                connected="RYB"
                kw=int(contracts.choice([12,15,20],p=[.46,.34,.2]))
                limit={12:20,15:25,20:40}[kw]
                utilization=contracts.uniform(.36,.72) if commercial else contracts.uniform(.20,.55)
            pf=rng.uniform(.91,.98)
            amps=service_currents(amps,volts,kw,limit,pf,utilization,single,commercial,i)
            if i < 16:
                start = 16+i%8
                phase = i%3
                event = slice(start, start+4+i%5)
                amps[-1,event,phase] = 0
                if i < 8:
                    volts[-1,event,phase] = 0
            # Derive kWh from the recorded V and A, except for explicit register faults.
            volts=volts.round(4)
            amps=amps.round(4)
            energy = (volts*amps).sum(axis=2)*pf/2000
            if single:
                home_id=single_count-1
                for days,(idle,shared,stalls) in plans:
                    if idle[home_id]:
                        vacation=days[-idle[home_id]:]
                        amps[vacation]=0
                        energy[vacation]=0
                    if shared[home_id]:
                        volts[days[-1],36:42]=0
                        amps[days[-1],36:42]=0
                        energy[days[-1],36:42]=0
                    if stalls[home_id]:
                        # A stalled energy register despite live current and voltage.
                        energy[days[-1],-stalls[home_id]:]=0
            data[i] = np.dstack((volts,amps,energy)).round(4)
            accounts.append([meter,declared,kind,finding,wiring,connected,kw,limit])
            if not stream: continue
            prefix=f"{declared},{wiring},{connected},{kw},{limit}"
            fmt=",".join(["%.4f"]*7)
            stream.writelines(f"{meter},{s},{prefix},"+fmt%tuple(row)+"\n" for s,row in zip(stamps,data[i].reshape(-1,7)))
    if out is None: return data
    data.flush()
    history.build(out,data,IDS,DATES,np.array([a[4]=="Single-phase" for a in accounts]),np.array([a[6] for a in accounts]))
    info = pd.DataFrame(accounts, columns=["meter_id","declared_use","verified_use","theft_inspection","connection_type","connected_phase","sanctioned_kw","phase_limit_a"])
    info["area"]=""
    info.loc[info.connection_type=="Single-phase","area"]=[f"Zone {j//8+1:02}" for j in range(single_count)]
    info.iloc[-PENDING:].to_csv(out/"fleet_truth.csv",index=False)
    info["verified_at"] = str(DATES[-2].date())
    info.loc[info.index[-PENDING:],["verified_use","theft_inspection","verified_at"]] = ""
    info.to_csv(out/"fleet_accounts.csv",index=False)


from functools import lru_cache
@lru_cache(maxsize=1)
def readings():
    if not (ROOT/"fleet.npy").exists(): return generate(None)
    return np.load(ROOT/"fleet.npy", mmap_mode="r")


def service_limits():
    return pd.read_csv(ROOT/"fleet_accounts.csv",usecols=["meter_id","sanctioned_kw","phase_limit_a"])


def snapshot(review=False):
    # Inspection examples must precede both verification and the scoring day.
    days = np.full(N,DAYS-1)
    if review:
        days[:-PENDING] -= 7
    frame = pd.DataFrame(readings()[np.arange(N),days].reshape(-1,7),columns=FIELDS)
    frame["meter_id"] = IDS.repeat(48)
    frame["timestamp"] = (DATES[days].repeat(48) + pd.to_timedelta(np.tile(np.arange(48)*30,N),unit="m")).strftime("%Y-%m-%d %H:%M:%S")
    info = pd.read_csv(ROOT/"fleet_accounts.csv",keep_default_na=False)
    if not review:
        info=info.drop(columns=["verified_use","theft_inspection","verified_at"])
    frame["anomaly_type"] = ""
    return frame.merge(info,on="meter_id",validate="many_to_one")


if __name__=="__main__":
    generate()
