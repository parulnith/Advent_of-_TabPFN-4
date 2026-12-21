import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import fleet
import forecast
from app import app
from hosted import HandoffError, regression_values
from profiles import profiles


class ForecastTests(unittest.TestCase):
    def test_dataset_and_inspection_split(self):
        self.assertEqual(fleet.readings().shape, (1000,90,48,7))
        history, test, _ = profiles(fleet.snapshot(review=True), "inspection")
        self.assertEqual((len(history),len(test)),(950,50))
        self.assertFalse(set(history.meter_id) & set(test.meter_id))

    def test_no_leakage(self):
        for task in forecast.WINDOWS:
            start,end,_ = forecast.WINDOWS[task]
            energy = np.ones((2,9,48))
            def features():
                return forecast.features(energy,np.arange(2),np.array([8,8]),task)
            original = features()
            energy[:,-1,start if task=="missing" else 28:end] = 5000
            pd.testing.assert_frame_equal(original,features())

    def test_two_holdouts(self):
        for task,(start,end,target) in forecast.WINDOWS.items():
            with (patch("meter.plan",return_value=(task,"stub")),
                  patch("prior_auth.token",return_value="stub"),
                  patch("forecast.HostedRegressor.predict",side_effect=lambda frame:np.ones(len(frame)))):
                response=app.test_client().post("/api",headers={"X-MeterLens":"1"},
                                                data={"source":"sample","q":"estimate"})
            self.assertEqual(response.status_code,200)
            data=response.get_json()
            self.assertEqual(data["trace"]["target"],target)
            decision=data["trace"]["decision"]
            self.assertEqual(decision["task_type"],"prediction")
            self.assertTrue(decision["reason"].startswith(("Forecast","Estimate")))
            self.assertEqual(len(data["rows"]),1000)
            self.assertEqual(data["history"],[])
            self.assertEqual(np.shape(data["chart"]["values"]),(1000,end-start))
            self.assertEqual("after_gap" in data["trace"]["features"],task=="missing")
            self.assertNotIn("actual",data["rows"][0])
            self.assertEqual(data["rows"][0]["estimate"],1 if task=="maximum" else 8)

    def test_regression_output(self):
        np.testing.assert_equal(regression_values([[1],[2]],2),[1,2])
        for invalid in ([1], [np.nan,0], [[1,2],[3,4]], {"bad":1}):
            with self.assertRaises(HandoffError):
                regression_values(invalid,2)
