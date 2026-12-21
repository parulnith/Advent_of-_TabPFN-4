import asyncio
import io
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import httpx
import hosted
from app import app
from meter import read

BASE = "https://storage.googleapis.com/p2or-datasets-prod/test/"


def link(name):
    return BASE + name + "?signed=test"


class Session:
    async def list_tools(self):
        return NS(tools=[NS(name=name) for name in hosted.REQUIRED])

    async def call_tool(self, name, args):
        responses = {
            "prepare_train_set_upload": {
                "train_set_upload_id": "train",
                "uploads": [
                    {"upload_command": f"curl -X PUT -H 'Content-Type: text/csv' -H 'X-Goog-Content-Length-Range: 0,137438953472' -T <path/to/{k}.csv> '{link(k)}'"}
                    for k in ("x_train", "y_train")
                ],
            },
            "fit": {"fitted_train_set_id": "model"},
            "get_fit_status": {"status": "completed"},
            "prepare_test_set_upload": {
                "test_set_upload_id": "test",
                "x_test": {"upload_command": link("query")},
            },
            "predict": {
                "metadata": {"classes": ["voltage dip", "reference", "current spike"]},
                "prediction_uri": link("result"),
            },
        }
        return NS(isError=False, structuredContent=responses[name])


class HostedTests(unittest.TestCase):
    def test_handoff(self):
        hosted.CACHE.clear()
        train = read("data/demo.csv").iloc[:320]
        captured = {}

        def handler(request):
            self.assertNotIn("authorization", request.headers)
            if request.method == "PUT":
                if request.url.path.endswith(("x_train","y_train")):
                    self.assertEqual(request.headers["X-Goog-Content-Length-Range"],"0,137438953472")
                    self.assertEqual(request.headers["Content-Type"],"text/csv")
                captured[request.url.path.split("/")[-1]] = request.content
                return httpx.Response(200)
            return httpx.Response(200, json=[[0.2, 0.1, 0.7]])

        client = httpx.AsyncClient
        for expected in (False, True):
            trace = {}
            with (
                patch("prior_auth.token", return_value="fake"),
                patch(
                    "hosted.httpx.AsyncClient",
                    side_effect=lambda **kw: client(
                        transport=httpx.MockTransport(handler), **kw
                    ),
                ),
            ):
                model = hosted.HostedClassifier(
                    train, ["vr", "ir"], "anomaly_type", trace
                )
                p = asyncio.run(model.infer(Session(), train[["vr", "ir"]].head(1)))
                self.assertEqual(trace["cached"], expected)
                self.assertEqual(model.classes_[p.argmax()], "current spike")
                self.assertEqual(len(trace["mcp"]), 2 if expected else 5)
        self.assertEqual(captured["x_train"].splitlines()[0], b"vr,ir")
        self.assertEqual(captured["query"].splitlines()[0], b"vr,ir")
        self.assertEqual(len(captured["y_train"].splitlines()), 321)

    def test_bucket_hostname(self):
        url="https://p2or-datasets-prod.storage.googleapis.com/train_set_uploads/sample?signed=test"
        self.assertEqual(hosted.storage_url(url),url)
        with self.assertRaises(hosted.HandoffError):
            hosted.storage_url(url.replace(".com/",".com.example.org/"))

    def test_pending_prediction(self):
        class Pending(Session):
            async def call_tool(self,name,args):
                if name=="predict":
                    return NS(isError=False, structuredContent={"fitted_test_set_id":"job","retry_in_secs":1})
                if name=="get_predict_result":
                    assert args=={"fitted_test_set_id":"job"}
                    return await super().call_tool("predict",{})
                return await super().call_tool(name,args)
        with patch("prior_auth.token",return_value="fake"),patch("hosted.upload"),patch("hosted.asyncio.sleep"),patch("httpx.AsyncClient.get") as get:
            get.return_value=httpx.Response(200,json=[[0.2,0.1,0.7]],request=httpx.Request("GET",link("result")))
            train=read("data/demo.csv").iloc[:320]
            model=hosted.HostedClassifier(train,["ir"],"anomaly_type",{})
            result=asyncio.run(model.infer(Pending(),train[["ir"]].head(1)))
            self.assertEqual(result.shape,(1,3))

    def test_failed_signin_and_consent(self):
        with (
            patch("meter.plan", return_value=("predict", "gemini")),
            patch("prior_auth.token", return_value=None),
        ):
            result = app.test_client().post(
                "/api",
                headers={"X-MeterLens": "1"},
                data={"q": "classify readings", "source": "feeder"},
            )
            self.assertEqual(result.status_code, 401)
        with (
            patch("meter.plan", return_value=("predict", "gemini")),
            patch("prior_auth.token", return_value="fake"),
        ):
            result = app.test_client().post(
                "/api",
                headers={"X-MeterLens": "1"},
                data={
                    "q": "classify readings",
                    "file": (
                        io.BytesIO(
                            b"meter_id,timestamp,vr,vy,vb,ir,iy,ib\nm,2026-01-01,1,2,3,4,5,6"
                        ),
                        "file.csv",
                    ),
                },
            )
            self.assertEqual(result.status_code, 409)

    def test_reject_external_storage(self):
        for url in [
            "https://example.com/data?url=1",
            "https://storage.googleapis.com/other/upload?x=1",
        ]:
            with self.assertRaises(hosted.HandoffError):
                hosted.storage_url(url)

    def test_only_authentication_errors_request_signin(self):
        for error, status in [(hosted.HandoffError("Transfer blocked"),502),
                              (hosted.SignInRequired("Expired"),401)]:
            with patch("meter.plan",return_value=("usage","gemini")), patch("prior_auth.token",return_value="fake"), patch("meter.MeterAgent.ask",side_effect=error):
                response=app.test_client().post("/api",headers={"X-MeterLens":"1"},data={"q":"commercial use","source":"feeder"})
                self.assertEqual(response.status_code,status)
                self.assertEqual(bool(response.get_json().get("connect")),status==401)
