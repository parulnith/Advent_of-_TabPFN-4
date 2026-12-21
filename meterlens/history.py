"""Build compact historical tables before serving any requests."""
import numpy as np
import pandas as pd


def weather(dates):
    rng=np.random.default_rng(441)
    day=dates.dayofyear.to_numpy()
    base=30+10*np.cos(2*np.pi*(day-171)/365)
    forecast=base+rng.normal(0,1.7,len(day))
    actual=forecast+rng.normal(0,2.1,len(day))
    return pd.DataFrame(dict(date=dates,high_c=forecast.round(2),measured_c=actual.round(2),
        weekend=(dates.weekday>=5).astype(int),holiday=dates.strftime("%m-%d").isin(["01-26","08-15","10-02","12-25"]).astype(int)))


def scenario(month,n):
    """Synthetic service areas of eight nearby single-phase connections."""
    rng=np.random.default_rng(717+month.ordinal)
    block=int(rng.integers(n//8))
    outage=np.arange(8*block,8*block+8)
    chosen=rng.permutation(np.setdiff1d(np.arange(n),outage))
    idle=np.zeros(n,dtype=int)
    stalls=np.zeros(n,dtype=int)
    shared=np.zeros(n,dtype=int)
    idle[chosen[:14]]=rng.integers(7,12,14)
    shared[outage]=6
    stalls[chosen[14:28]]=rng.integers(6,27,14)
    stalls[chosen[28:37]]=rng.integers(1,4,9)
    return idle,shared,stalls


def build(out, raw, ids, dates, single, sanctioned_kw):
    rng=np.random.default_rng(915)
    start=dates[-1]+pd.Timedelta(days=1)-pd.DateOffset(years=3)
    days=pd.date_range(start,dates[-1])
    cal=weather(days)
    recent=len(days)-len(dates)
    # Use representative same-weekday shapes for the simulated earlier months.
    # Aggregate the simultaneous interval loads before discarding each older day.
    kwh=raw[:,:,:,6].astype(float)
    peaks=[];energy=[];monthly=[];service=[]
    age=rng.integers(0,175,len(ids))
    health=rng.uniform(0,1,len(ids))
    serial=np.zeros(len(ids),dtype=int)
    hazard=np.zeros(len(ids))
    idx=np.flatnonzero(single)
    for month,group in cal.groupby(cal.date.dt.to_period("M")):
        day_totals=[]
        idle,shared,stalls=np.zeros((3,len(ids)),dtype=int)
        idle[idx],shared[idx],stalls[idx]=scenario(month,len(idx))
        # Measure these signals directly when detailed readings exist.
        if month>=dates[0].to_period("M"):
            recent_raw=raw[:,dates.to_period("M")==month][idx]
            live=recent_raw[:,:,:,:3].max(-1)>180
            loaded=recent_raw[:,:,:,3:6].max(-1)>.05
            zero=recent_raw[:,:,:,6]==0
            idle[idx]=(live & ~loaded & zero).all(-1).sum(-1)
            stalls[idx]=(live & loaded & zero).sum((1,2))
            outages=(~live & zero).reshape(len(idx)//8,8,-1)
            shared[idx]=(outages & (outages.sum(1,keepdims=True)>=3)).sum(-1).ravel()
        for j in group.index:
            if j>=recent:
                load=kwh[:,j-recent]
            else:
                candidates=np.flatnonzero((dates.weekday==days[j].weekday()) & (dates.day<=15))
                choices=rng.choice(candidates,len(ids))
                scale=(1+.025*(cal.measured_c[j]-cal.measured_c.to_numpy()[recent+choices])).clip(.43,1.55)
                load=kwh[np.arange(len(ids)),choices]*scale[:,None]*rng.lognormal(0,.08,(len(ids),1))
                # Do not amplify a resampled peak into an extreme overload.
                load *= np.minimum(1., 1.095*sanctioned_kw/(2*load.max(1)).clip(.001))[:,None]
                left=len(group)-1-(j-group.index[0])
                load[idle>left]=0
                if left==0:
                    load[shared>0,36:42]=0
                    for i in np.flatnonzero(stalls):
                        load[i,-stalls[i]:]=0
            curve=load.sum(0)
            peaks.append(curve.max()*2/1000)
            energy.append(curve.sum()/1000)
            day_totals.append(load.sum(1))
        # The event occurs after the previous month's risk factors were recorded.
        risk=.002+.009*(age>110)+.10*(health>.88)+.024*(health>.72)
        failed=rng.random(len(ids))<np.maximum(risk,hazard)
        other=rng.random(len(ids))
        reasons=np.select([failed,other<.02,other<.035],["confirmed_defect","repair","scheduled_upgrade"],default="")
        for i in np.flatnonzero(reasons!=""):
            when=month.start_time+pd.Timedelta(days=int(rng.integers(0,14)))
            service.append([ids[i],serial[i],when,reasons[i],reasons[i] in ("confirmed_defect","scheduled_upgrade")])
        replaced=failed|(reasons=="scheduled_upgrade")
        age=np.where(replaced,0,age+1)
        serial+=replaced
        for i in np.flatnonzero(shared):
            service.append([ids[i],serial[i],month.end_time.normalize(),"supply_interruption",False])
        health=np.where(replaced,rng.uniform(.01,.25,len(ids)),np.clip(health+rng.normal(.019,.066,len(ids)),0,1))
        # The fault process creates symptoms now, and uncertain replacement next month.
        severe=stalls>=6
        hazard=np.where(severe,.38+.018*stalls,0.)
        alerts=rng.poisson(.12+health**5*2)+severe*rng.integers(2,7,len(ids))
        alerts[idle>0]=0
        monthly.append(pd.DataFrame(dict(meter_id=ids,device=serial.copy(),month=str(month),age_months=age,
            kwh=np.sum(day_totals,axis=0),dropouts=rng.poisson(.7+health**4*6),
            self_checks=alerts,idle_days=idle,shared_intervals=shared,stalled_intervals=stalls,repairs=(reasons=="repair").astype(int))))
    cal["peak_mw"]=peaks
    cal["energy_mwh"]=energy
    cal.to_csv(out/"network.csv",index=False,float_format="%.8f")
    pd.concat(monthly).to_csv(out/"monthly.csv",index=False,float_format="%.5f")
    pd.DataFrame(service,columns=["meter_id","device","date","cause","replaced"]).to_csv(out/"service.csv",index=False)
    future=pd.date_range(days[-1]+pd.Timedelta(days=1),periods=31)
    weather(days.append(future)).tail(31).drop(columns="measured_c").to_csv(out/"outlook.csv",index=False)
