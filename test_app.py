"""Testes automatizados do Dashboard de NPS (apenas unittest da stdlib)."""

from __future__ import annotations

import base64
import csv
import io
import json
import unittest
from datetime import date
from unittest.mock import patch
from urllib import error as urllib_error

import app as nps_app


class _FakeResp:
    def __init__(self, payload: object) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _http_503() -> urllib_error.HTTPError:
    return urllib_error.HTTPError("https://x/nps", 503, "Service Unavailable", hdrs=None, fp=io.BytesIO(b""))


class TestNPSDashboard(unittest.TestCase):
    def setUp(self) -> None:
        nps_app.app.config["TESTING"] = True
        self.client = nps_app.app.test_client()

    def test_nps_calculation_and_zones(self) -> None:
        # 5 promotores (9-10), 3 neutros (7-8), 2 detratores (0-6) -> 50% - 20% = 30.0
        records = (
            [{"date": date(2025, 1, 1), "score": 10}] * 5
            + [{"date": date(2025, 1, 2), "score": 8}] * 3
            + [{"date": date(2025, 1, 3), "score": 4}] * 2
        )
        m = nps_app.calculate_nps(records)
        self.assertEqual(m["nps"], 30.0)
        self.assertEqual(m["zone"], "improvement")
        self.assertEqual(nps_app.classify_zone(75.0)[0], "excellence")
        self.assertEqual(nps_app.classify_zone(50.0)[0], "quality")
        self.assertEqual(nps_app.classify_zone(-1.0)[0], "critical")
        self.assertIsNone(nps_app.calculate_nps([])["nps"])

    def test_month_and_quarter_aggregation(self) -> None:
        records = [
            {"date": date(2025, 3, 31), "score": 9},
            {"date": date(2025, 4, 1), "score": 6},
            {"date": date(2025, 4, 20), "score": 10},
            {"date": date(2025, 10, 5), "score": 10},
        ]
        monthly = nps_app.aggregate_records(records, "month")
        self.assertEqual([x["period"] for x in monthly], ["2025-03", "2025-04", "2025-10"])
        self.assertEqual(monthly[1]["nps"], 0.0)

        quarterly = nps_app.aggregate_records(records, "quarter")
        self.assertEqual([x["period"] for x in quarterly], ["2025-Q1", "2025-Q2", "2025-Q4"])
        self.assertEqual(quarterly[0]["nps"], 100.0)
        self.assertEqual(quarterly[1]["nps"], 0.0)

    def test_normalize_records_formats_and_invalid_schema(self) -> None:
        payload = {
            "success": True,
            "data": [
                {"Id": "168156608", "Score": "6", "Response Date": "2025-09-07 14:59:44 -0300", "Metric Type": "NPS"},
                {"date": "2025-01-10", "score": 10},
                {"createdAt": "2025-02-15T14:30:00Z", "nota": "8"},
                {"submitted_at": "20/03/2025", "rating": 5},
                {"created_at": "Wed, 15 Apr 2025 00:00:00 GMT", "npsScore": 9},
                {"date": "2025-05-01", "score": 11},  # inválido
            ],
        }
        recs = nps_app.normalize_records(payload)
        self.assertEqual(len(recs), 5)
        self.assertEqual([r["score"] for r in recs], [10, 8, 5, 9, 6])
        self.assertEqual(recs[-1]["date"], date(2025, 9, 7))

        with self.assertRaises(ValueError):
            nps_app.normalize_records([{"foo": "bar"}])

    def test_basic_auth_and_503_fallback(self) -> None:
        captured: dict = {}

        def fake_open(req, timeout: int):
            captured["auth"] = req.get_header("Authorization")
            return _FakeResp([{"date": "2025-05-01", "score": 10}])

        with patch.dict(nps_app.os.environ, {"NPS_API_USER": "user", "NPS_API_PASSWORD": "secret"}):
            with patch("app.urllib_request.urlopen", side_effect=fake_open):
                live = nps_app.fetch_nps_data(mode_override="live")
        expected_auth = "Basic " + base64.b64encode(b"user:secret").decode("ascii")
        self.assertEqual(captured["auth"], expected_auth)
        self.assertEqual(live["source"], "live")

        with patch("app.urllib_request.urlopen", side_effect=lambda *a, **kw: (_ for _ in ()).throw(_http_503())):
            fb = nps_app.fetch_nps_data(mode_override="auto")
            self.assertEqual(fb["source"], "mock_fallback")
            self.assertIn("503", fb["api_error"])

            r_live = self.client.get("/api/nps?mode=live")
            self.assertEqual(r_live.status_code, 502)

    def test_flask_routes_and_validations(self) -> None:
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/health").status_code, 200)

        r_q = self.client.get("/api/nps?mode=mock&granularity=quarter&start_date=2025-01-01&end_date=2025-06-30")
        self.assertEqual(r_q.status_code, 200)
        self.assertEqual(r_q.headers.get("Cache-Control"), "no-store")
        data = r_q.get_json()
        self.assertEqual([x["period"] for x in data["series"]], ["2025-Q1", "2025-Q2"])

        for bad in ("granularity=week", "start_date=20250101", "start_date=2025-06-01&end_date=2025-01-01", "mode=xyz"):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get(f"/api/nps?{bad}").status_code, 400)

        csv_resp = self.client.get("/api/nps/export.csv?mode=mock&granularity=quarter")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp.headers.get("Cache-Control"), "no-store")
        rows = list(csv.reader(io.StringIO(csv_resp.get_data(as_text=True))))
        self.assertEqual(len(rows), 7)


if __name__ == "__main__":
    unittest.main()
