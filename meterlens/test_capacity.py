"""Offline, full-fleet regression checks for the synthetic load generator."""
import unittest

import numpy as np
import pandas as pd

import fleet


class CapacityTests(unittest.TestCase):
    def test_all_intervals_and_overloads(self):
        data=fleet.readings()
        contracts=fleet.service_limits()
        np.testing.assert_array_equal(contracts.meter_id,fleet.IDS)
        phases=data[:,:,:,3:6]
        demand=2*data[:,:,:,6]
        current_ratio=phases.max(axis=3)/contracts.phase_limit_a.to_numpy()[:,None,None]
        kw_ratio=demand/contracts.sanctioned_kw.to_numpy()[:,None,None]
        self.assertTrue(np.isfinite(data).all() and (data>=0).all())
        self.assertLessEqual(current_ratio.max(),1.096)
        self.assertLessEqual(kw_ratio.max(),1.091)
        for ratio in (current_ratio,kw_ratio):
            events=ratio>1
            count=events.any(axis=(1,2)).sum()
            self.assertGreater(count,0)
            self.assertLess(count,fleet.N*.15)
            self.assertLessEqual(events.sum(axis=2).max(),1)
            self.assertLessEqual(events.sum(axis=(1,2)).max(),7)
        # Phase stress can occur below the total connection allowance, and vice versa.
        self.assertTrue(((current_ratio>1)&(kw_ratio<1)).any())
        self.assertTrue(((kw_ratio>1)&(current_ratio<1)).any())
        self.assertTrue(((kw_ratio>1).any(axis=2).sum(axis=1)>=2).any())
        meter=np.flatnonzero(fleet.IDS=="M-1740")[0]
        day=fleet.DATES.get_loc("2025-05-08")
        self.assertLess(current_ratio[meter,day,17],1)
        self.assertLess(kw_ratio[meter,day,17],1)

    def test_voltage_current_energy_alignment(self):
        raw=fleet.readings()
        # 0.5 hours at a simulated power factor between 0.91 and 0.98.
        apparent=(raw[:,:,:,:3]*raw[:,:,:,3:6]).sum(-1,dtype=float)/2000
        kwh=raw[:,:,:,6]
        self.assertTrue((kwh<=apparent*.98+.00006).all())
        stalls=(apparent>0)&(kwh==0)
        self.assertTrue((stalls | (kwh>=apparent*.91-.00006)).all())
        summary=pd.read_csv(fleet.ROOT/"monthly.csv")
        for month in fleet.DATES.to_period("M").unique():
            rows=summary[summary.month==str(month)].set_index("meter_id").loc[fleet.IDS]
            mask=fleet.DATES.to_period("M")==month
            np.testing.assert_array_equal(stalls[:,mask].sum((1,2)),rows.stalled_intervals)
            if mask.sum()==month.days_in_month:
                np.testing.assert_allclose(kwh[:,mask].sum((1,2),dtype=float),rows.kwh,atol=.00001)
        curve=kwh.sum(axis=0,dtype=float)
        network=pd.read_csv(fleet.ROOT/"network.csv").tail(fleet.DAYS)
        np.testing.assert_allclose(curve.max(1)/500,network.peak_mw,atol=1e-8)
        np.testing.assert_allclose(curve.sum(1)/1000,network.energy_mwh,atol=1e-8)

    def test_hosted_data_matches_export(self):
        # Vercel reconstructs the compact tensor without a local .npy.
        self.assertTrue(np.array_equal(fleet.generate(None),fleet.readings()))
