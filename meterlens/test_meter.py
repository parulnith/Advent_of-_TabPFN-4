import os, unittest
from unittest.mock import patch
from app import app
from meter import read, score, plan


class Tests(unittest.TestCase):
    def ask(self, q, operation):
        with patch("meter.plan", return_value=(operation, "mock")):
            response = app.test_client().post(
                "/api", data={"q": q}, headers={"X-MeterLens": "1"}
            )
            self.assertEqual(response.status_code, 200)
            return response.get_json()

    @patch("meter.score", side_effect=AssertionError)
    def test_lookup_and_clarification(self, _):
        self.assertEqual(len(self.ask("below 120 V", "voltage")["rows"]), 98)
        self.assertEqual(
            self.ask("Who is stealing?", "predict")["route"], "Clarification"
        )
        self.assertEqual(self.ask("below what?", "voltage")["route"], "Clarification")

    def test_route_summary(self):
        result=self.ask("below 1 V","voltage")
        self.assertEqual(result["trace"]["decision"],dict(task_type="lookup", reason="Filter readings below 1 V"))
        self.assertNotIn("mcp",result["trace"])

    def test_trace(self):
        data = self.ask("below 120 V", "voltage")
        self.assertEqual(data["trace"]["calls"], ["voltage"])
        self.assertNotIn("predict_ms", data["trace"])
        self.assertEqual(len(data["history"]), 431)
        self.assertNotIn("anomaly_type", data["history"][0])
        self.assertEqual(self.ask("Who is stealing?", "predict")["trace"]["calls"], [])

    def test_gemini_adapter(self):
        with (
            patch.dict(os.environ, GEMINI_API_KEY="dummy"),
            patch("meter.requests.post") as post,
        ):
            post.return_value.json.return_value = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "predict_tabpfn",
                                        "args": {
                                            "target": "anomaly_type",
                                            "action": "prioritize",
                                        },
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
            self.assertEqual(plan("Rank possible anomalies")[0], "prioritize")
            self.assertNotIn("LAB", str(post.call_args.kwargs["json"]))

    def test_no_future_labels(self):
        df = read("data/demo.csv")
        df.loc[430, "anomaly_type"] = "reference"
        with self.assertRaisesRegex(ValueError, "precede"):
            score(df)

    def test_profiles(self):
        from profiles import profiles

        df = read("data/feeder.csv")
        for mode in ["usage", "inspection"]:
            history, query, features = profiles(df, mode)
            self.assertEqual((len(history), len(query)), (16, 4))
            self.assertFalse(set(history.meter_id) & set(query.meter_id))
            self.assertFalse(
                set(features)
                & {
                    "verified_use",
                    "declared_use",
                    "theft_inspection",
                    "meter_id",
                    "outcome",
                }
            )
            with self.assertRaisesRegex(ValueError, "complete local day"):
                profiles(df.iloc[1:], mode)
            with self.assertRaisesRegex(ValueError, "verification time"):
                profiles(df.assign(verified_at=""), mode)
            with self.assertRaisesRegex(ValueError, "needs"):
                profiles(read("data/demo.csv"), mode)

    def test_window_comparisons(self):
        from profiles import profiles, window_effects
        import numpy as np
        from unittest.mock import Mock

        df = read("data/feeder.csv")
        history, query, features = profiles(df, "usage")
        model = Mock(classes_=np.array(["commercial", "residential"]))
        model.predict_proba.side_effect = lambda x: np.tile([0.25, 0.75], (len(x), 1))
        results, count = window_effects(
            df,
            history.rename(columns={"outcome": "verified_use"}),
            query,
            "usage",
            model,
            features,
        )
        self.assertEqual(count, 4 * 6 * 8)
        for row, effect in zip(query.itertuples(), results):
            self.assertAlmostEqual(sum(effect["load"]) / 2, row.daily_kwh)
            self.assertEqual(
                [w["start"] for w in effect["windows"]], list(range(0, 48, 8))
            )
            self.assertTrue(all(w["score"] == 0.25 for w in effect["windows"]))

    @patch("meter.score", side_effect=AssertionError)
    @patch("meter.classify", side_effect=AssertionError)
    def test_registration_and_time_are_lookups(self, *_):
        for action in ("registered", "daytime"):
            with patch("meter.plan", return_value=(action, "mock")):
                data = (
                    app.test_client()
                    .post(
                        "/api",
                        data={"source": "feeder", "q": "sample"},
                        headers={"X-MeterLens": "1"},
                    )
                    .get_json()
                )
            self.assertEqual(data["trace"]["route"], "lookup")
            if action == "registered":
                self.assertEqual(len(data["rows"]), 8)
            else:
                meter = next(row for row in data["rows"] if row["meter_id"] == "F-120")
                self.assertAlmostEqual(meter["business_share"], 34.492 / 43.8455)

    def test_large_sample_separates_hidden_outcomes(self):
        import pandas as pd
        frame = read("data/meters.csv")
        truth = pd.read_csv("data/meters_truth.csv")
        self.assertEqual(len(frame), 24000)
        self.assertEqual(len(truth), 50)
        self.assertTrue(frame.groupby("meter_id").size().eq(48).all())
        for column in ("verified_use", "theft_inspection"):
            hidden = frame.loc[frame[column].eq(""), "meter_id"]
            self.assertEqual(set(hidden), set(truth.meter_id))
            self.assertEqual(len(hidden), 2400)
