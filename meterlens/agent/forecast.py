"""Rolling historical examples and final-day holdout for two half-hour regressions."""
import numpy as np
import pandas as pd
from agent import fleet
from agent.hosted import HostedRegressor

WINDOWS = {"missing": (28, 36, "interval_kwh"), "maximum": (36, 48, "interval_kw")}


def features(energy, meters, days, action):
    start, end, _ = WINDOWS[action]
    slots = np.arange(start, end)
    # Never expose the withheld readings, their currents, or full-day statistics.
    prior = energy[meters[:,None], days[:,None] - np.arange(1,8)]
    before = energy[meters,days,:28]
    recent = prior[:,:,start:end]
    def repeat(values):
        return np.repeat(values, len(slots))
    cols = dict(
        slot=np.tile(slots,len(days)),
        weekend=repeat(fleet.DATES[days].weekday>=5).astype(int),
        yesterday=recent[:,0].ravel(),
        last_week=recent[:,-1].ravel(),
        week_mean=recent.mean(1).ravel(),
        week_max=recent.max(1).ravel(),
        morning_mean=repeat(before.mean(1)),
        morning_peak=repeat(before.max(1)),
        last_hour=repeat(before[:,-2:].mean(1)),
        morning_ratio=repeat(before.mean(1)/prior[:,:,:28].mean((1,2)).clip(.001)),
    )
    if action=="missing":
        cols["after_gap"] = repeat(energy[meters,days,36:38].mean(1))
    return pd.DataFrame(cols).round(5)


def predict(action, trace):
    start, end, target = WINDOWS[action]
    factor = 2 if action=="maximum" else 1
    energy = fleet.readings()[:,:,:,6]
    n, days, _ = energy.shape
    rng = np.random.default_rng(211)
    # Stratified dates across all eligible history, bounded context for hosted inference.
    hist_days = np.tile(np.arange(7,days-1),3)
    hist_ids = rng.integers(n,size=len(hist_days))
    train = features(energy,hist_ids,hist_days,action)
    cols = trace.get("selected",list(train))
    train[target] = energy[hist_ids,hist_days,start:end].ravel()*factor
    test = features(energy,np.arange(n),np.full(n,days-1),action)[cols]
    model = HostedRegressor(train,cols,target,trace)
    trace.update(context=len(train),batch=len(test),target=target,features=cols,
                 task="regression",meters=n)
    values = np.concatenate([model.predict(test.iloc[i:i+4000]) for i in range(0,len(test),4000)])
    pred = values.reshape(n,-1).clip(min=0)
    aggregate = np.max if action=="maximum" else np.sum
    result=pd.DataFrame(dict(meter_id=fleet.IDS,timestamp=str(fleet.DATES[-1].date()),
                             estimate=aggregate(pred,axis=1)))
    chart=dict(kind="interval",unit="kW" if factor==2 else "kWh",
               dates=[f"{i//2:02}:{i%2*30:02}" for i in range(start,end)],values=pred.round(5).tolist())
    return result,chart
