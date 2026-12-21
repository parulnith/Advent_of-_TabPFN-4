from pathlib import Path
import os
import re
import unittest
from unittest.mock import patch

import fleet
from meter import TASKS, plan, read


class CapabilityTests(unittest.TestCase):
    def test_menu_covers_all_operations(self):
        html=Path("templates/index.html").read_text()
        options=re.findall(r'<option value="(\w+)" data-q=',html)
        self.assertCountEqual(options,set(TASKS)-{"clarify"})

    def test_distinct_rankers(self):
        df = fleet.snapshot(review=True)
        df.attrs["fleet_days"]=90
        lab=read("data/demo.csv")
        cases=[(df,"maintenance","replacement","prioritize"),
               (lab,"prioritize","anomaly_type","inspection")]
        for frame,action,target,other in cases:
            with patch.dict(os.environ,GEMINI_API_KEY="dummy"),patch("meter.requests.post") as post:
                call=dict(name="predict_tabpfn",args=dict(action=action,target=target))
                post.return_value.json.return_value={"candidates":[{"content":{"parts":[{"functionCall":call}]}}]}
                self.assertEqual(plan("Rank for review",frame)[0],action)
                tools=post.call_args.kwargs["json"]["tools"][0]["functionDeclarations"]
                schema=next(t for t in tools if t["name"]=="predict_tabpfn")["parameters"]
                options=schema["properties"]["action"]["enum"]
                self.assertIn(action,options)
                self.assertNotIn(other,options)


class DistributionChecks(unittest.TestCase):
    def test_supply_and_current_are_distinct(self):
        from profiles import phase_checks
        df=fleet.snapshot()
        events=phase_checks(df)
        self.assertEqual(events.issue.value_counts().tolist(),[8,8])
        self.assertTrue((events.intervals>=4).all())
        # A phase which has never been active is not a lost phase.
        single=df[df.meter_id=="M-1001"].copy()
        single[["ir","iy"]]=0
        self.assertTrue(phase_checks(single).empty)
        self.assertTrue(phase_checks(df[df.meter_id=="M-1001"].iloc[16:20]).empty)

    def test_two_independent_limits(self):
        from profiles import capacity_review
        df=fleet.snapshot().iloc[:48].copy()
        df["phase_limit_a"]=1000
        df["sanctioned_kw"]=0.5
        self.assertTrue(capacity_review(df,"overload")[0].empty)
        self.assertEqual(len(capacity_review(df,"upgrade")[0]),1)
        df["phase_limit_a"]=1
        df["sanctioned_kw"]=1000
        self.assertTrue(capacity_review(df,"upgrade")[0].empty)
        self.assertEqual(len(capacity_review(df,"overload")[0]),1)

    def test_monthly_forecast(self):
        import numpy as np
        import operations
        train,test=operations.network_tables()
        self.assertLess(train.date.max(),test.date.min())
        self.assertNotIn("measured_c",operations.NETWORK)
        self.assertEqual(len(test),30)
        with patch("operations.HostedRegressor.predict",side_effect=[np.ones(30),np.full(30,3)]) as mock:
            result=operations.summer({})
        self.assertEqual(mock.call_count,2)
        self.assertEqual(result.energy_mwh.sum(),90)
        self.assertEqual(result.peak_mw.max(),1)
        raw=fleet.readings()[:,-1,:,6]
        self.assertAlmostEqual(train.peak_mw.iloc[-1],raw.sum(0,dtype=float).max()*2/1000)

    def test_service_labels(self):
        import operations
        train,current=operations.service_tables()
        self.assertEqual(len(current),1000)
        self.assertLess(train.month.max(),current.month.min())
        self.assertNotIn("replacement",current)
        labels=train[train.month=="2025-04"]
        events=operations.defects()
        may=events[events.date.str.startswith("2025-05")]
        self.assertSetEqual(set(labels[labels.replacement=="yes"].meter_id),set(may.meter_id))

    def test_daily_peaks_follow_meter_and_date(self):
        import operations
        df=fleet.snapshot()
        df.attrs["fleet_days"]=90
        rows,chart=operations.daily(df,None,{},10,14)
        for i,meter in enumerate(rows.meter_id):
            idx=list(fleet.IDS).index(meter)
            for day,peak in enumerate(chart["peak_kw"][i]):
                readings=fleet.readings()[idx,day-14,:,6]
                self.assertAlmostEqual(peak,2*float(readings.max()),places=4)

    def test_daily_forecast(self):
        import operations
        import numpy as np
        df=fleet.snapshot()
        df.attrs["fleet_days"]=90
        spec=dict(start_hour=0,end_hour=24,features=[dict(metric="kwh",stat="sum",days=7)])
        trace={}
        with patch("operations.HostedRegressor.predict",side_effect=lambda x:np.ones(len(x))):
            rows,chart=operations.daily(df,spec,trace,None,14)
        self.assertEqual(len(chart["peak_kw"][0]),len(chart["past_dates"]))
        self.assertEqual(trace["batch"],14000)
        self.assertEqual(trace["train_end"],"2025-05-31")
        self.assertEqual(chart["dates"][0],"01 Jun")
        self.assertTrue(rows.estimate.eq(14).all())
        self.assertNotIn("actual",chart)

    def test_missing_horizon(self):
        from meter import MeterAgent
        with patch("meter.plan",return_value=("upgrade","stub")):
            q="Which meters will exceed sanctioned load?"
            agent=MeterAgent(fleet.snapshot(),q)
            self.assertEqual(agent.action,"clarify")
            self.assertEqual(agent.pending,q)

    def test_inspection_order(self):
        from meter import MeterAgent
        q="Which meters should I inspect first for possible theft or a meter fault?"
        with patch("meter.plan",return_value=("inspection","stub")):
            agent=MeterAgent(fleet.snapshot(),q)
            self.assertEqual(agent.ask(q).route.task_type,"lookup")
            self.assertTrue(agent.result.intervals.is_monotonic_decreasing)
            self.assertTrue(agent.result.meter_id.is_unique)
            self.assertEqual(len(agent.result),16)

    def test_connection_lookup(self):
        from meter import MeterAgent
        df=fleet.snapshot()
        with patch("meter.plan",return_value=("connections","stub")):
            for question,n in [("Show connection types and sanctioned load",1000),("What is the sanctioned load for M-1005?",1)]:
                agent=MeterAgent(df,question)
                answer=agent.ask(question)
                self.assertEqual(answer.route.task_type,"lookup")
                self.assertEqual(len(agent.result),n)
                self.assertIn("kW",answer.answer)
                if n==1000:
                    self.assertEqual(set(agent.result.connection_type),{"Single-phase","Three-phase"})
                if n==1:
                    self.assertEqual(agent.result.iloc[0].sanctioned_kw,fleet.service_limits().iloc[4].sanctioned_kw)

    def test_inconsistent_or_missing_contract(self):
        from meter import connection_records
        import pandas as pd
        df=pd.DataFrame(dict(meter_id=["x","x","y"],sanctioned_kw=["5","6","10"],declared_use=["domestic","domestic",""]))
        info=connection_records(df)
        self.assertTrue(pd.isna(info.loc["x","sanctioned_kw"]))
        self.assertEqual(info.loc["y","sanctioned_kw"],10)
        self.assertTrue(pd.isna(info.loc["y","declared_use"]))
        self.assertNotIn("connection_type",info)

    def test_mixed_phase_fleet(self):
        import numpy as np
        import dynamic
        from meter import MeterAgent
        df=fleet.snapshot()
        df.attrs["fleet_days"]=90
        accounts=df.drop_duplicates("meter_id")
        single=accounts.connection_type.eq("Single-phase")
        homes=accounts[single]
        self.assertEqual(len(homes),512)
        self.assertEqual(set(homes.connected_phase),set("RYB"))
        self.assertTrue(homes.declared_use.eq("residential").all())
        self.assertTrue(homes.sanctioned_kw.between(1,5).all())
        data=dynamic.dataset(df)
        self.assertTrue((data.installed[single].sum(1)==1).all())
        for j in range(3):
            unused=~data.installed[:,j]
            self.assertFalse(data.raw[unused,:,:,j].any())
            self.assertFalse(data.raw[unused,:,:,j+3].any())
        low=dynamic.reduce_window(data,90,90,dict(metric="min_voltage",stat="min"),slice(None))
        installed_voltage=data.raw[:,:,:,:3].max(-1)
        np.testing.assert_allclose(low[single],installed_voltage[single].min((1,2)))
        self.assertTrue((low[single]==0).any())
        for action,q in [("zero","zero current"),("imbalance","imbalance"),("voltage","below 1 V"),
                         ("phase_check","missing phases"),("inspection","theft or fault")]:
            with patch("meter.plan",return_value=(action,"stub")):
                agent=MeterAgent(df,q)
                agent.ask(q)
                self.assertGreater(len(agent.result),0)
                singles=agent.result[agent.result.meter_id.isin(homes.meter_id)]
                if action in ("zero","voltage"):
                    # Legitimate zeros on wired phases remain visible.
                    self.assertEqual(singles.meter_id.nunique(),22 if action=="zero" else 8)
                    self.assertTrue(singles[["ir","iy","ib"]].max(axis=1).eq(0).all())
                else:
                    self.assertTrue(singles.empty,action)

    def test_real_zero_on_connected_y(self):
        from meter import MeterAgent
        import io
        df=read(io.StringIO("meter_id,timestamp,vr,vy,vb,ir,iy,ib,connection_type,connected_phase\n"
                            "x,2025-01-01 00:00,0,230,0,0,3,0,Single-phase,Y\n"
                            "x,2025-01-01 00:30,0,0,0,0,0,0,Single-phase,Y\n"))
        for action in ("voltage","zero","imbalance","phase_check"):
            with patch("meter.plan",return_value=(action,"stub")):
                agent=MeterAgent(df,"below 10 V")
                agent.ask("below 10 V")
                if action in ("voltage","zero"):
                    self.assertEqual(agent.result.timestamp.tolist(),["2025-01-01 00:30:00"])
                else:
                    self.assertTrue(agent.result.empty)

    def test_single_phase_signals(self):
        import operations
        df=fleet.snapshot()
        rows=operations.single_status(df)
        self.assertEqual(rows.signal.value_counts().to_dict(),{"Idle":14,"Register check":14,"Shared outage":8})
        idle=rows[rows.signal=="Idle"]
        outages=rows[rows.signal=="Shared outage"]
        faulty=rows[rows.signal=="Register check"]
        self.assertEqual(outages.area.nunique(),1)
        self.assertEqual(outages.timestamp.nunique(),1)
        self.assertTrue((outages.shared_intervals==6).all())
        self.assertTrue((idle.idle_days>=7).all())
        self.assertTrue((idle.self_checks==0).all())
        self.assertTrue(faulty[["ir","iy","ib"]].max(axis=1).gt(0).all())
        self.assertTrue(faulty.kwh.eq(0).all())
        self.assertTrue(faulty.self_checks.ge(2).all())

    def test_single_phase_review_requires_score_and_evidence(self):
        import operations
        train,current=operations.single_tables()
        self.assertEqual(len(current),512)
        self.assertEqual(len(train),512*35)
        self.assertTrue(set(operations.SERVICE).isdisjoint({"device","replacement","meter_id","area","signal"}))
        current["estimate"]=.99
        review=operations.review_candidates(current)
        self.assertTrue(review.idle_days.eq(0).all())
        self.assertTrue(review.shared_intervals.eq(0).all())
        self.assertEqual(len(review),14)
        current["estimate"]=.49
        self.assertTrue(operations.review_candidates(current).empty)

    def test_single_phase_prediction_scores_every_meter(self):
        import operations
        import numpy as np
        class Fake:
            classes_=["yes","no"]
            def predict_proba(self,x):
                return np.tile([.65,.35],(len(x),1))
        with patch("operations.HostedClassifier",return_value=Fake()):
            trace={"selected":["age_months"]}
            result=operations.maintenance(trace,single=True)
        self.assertEqual(trace["batch"],512)
        self.assertTrue(set(operations.SIGNALS)<=set(trace["features"]))
        self.assertTrue(result.estimate.eq(.65).all())

    def test_idle_day_has_no_usage_share(self):
        from meter import MeterAgent
        import operations
        df=fleet.snapshot()
        events=operations.single_status(df)
        idle=events[events.signal=="Idle"].meter_id
        with patch("meter.plan",return_value=("daytime","stub")):
            agent=MeterAgent(df,"Daytime share")
            agent.ask("Daytime share")
            self.assertFalse(agent.result.meter_id.isin(idle).any())
            self.assertTrue(agent.result.business_share.between(0,1).all())
