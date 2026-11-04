"""Install requirements-dev.txt, then run: python -m unittest discover -s tests -v."""

import json
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Importing the app must never select a developer's configured database.
with patch.dict(os.environ, {"DATABASE_URL": "sqlite://"}):
    import app as application
    from database import Base, CCIPrice, CokingCCIPrice


class DateFilterTests(unittest.TestCase):
    endpoints = ("/api/prices", "/api/coking/prices")

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.session_patch = patch.object(application, "SessionLocal", self.sessions)
        self.session_patch.start()
        self.client = TestClient(application.app)
        self.today = date.today()
        self.dates = [
            date(2020, 1, 1), date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 4),
            self.today - timedelta(days=91), self.today - timedelta(days=90),
            self.today, self.today + timedelta(days=1),
        ]
        with self.sessions() as db:
            for day in self.dates:
                db.add(CCIPrice(name="Ordos 5000", date=day, latest=500))
                db.add(CokingCCIPrice(name="Shanxi Low S", date=day, latest=1000))
                db.add(CokingCCIPrice(name="Shanxi High S", date=day, latest=900))
            db.commit()

    def tearDown(self):
        self.client.close()
        self.session_patch.stop()
        self.engine.dispose()

    def assert_dates(self, params, expected):
        for endpoint in self.endpoints:
            with self.subTest(endpoint=endpoint, params=params):
                response = self.client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual([row["date"] for row in response.json()], [str(d) for d in expected])
                if endpoint == "/api/coking/prices":
                    for row in response.json():
                        self.assertEqual(row["low_s"], 1000)
                        self.assertEqual(row["high_s"], 900)

    def test_historical_range_is_inclusive_and_overrides_days(self):
        self.assert_dates(
            {"start_date": "2020-01-02", "end_date": "2020-01-03", "days": 0},
            self.dates[1:3],
        )

    def test_single_day_range(self):
        self.assert_dates(
            {"start_date": "2020-01-02", "end_date": "2020-01-02"}, self.dates[1:2]
        )

    def test_start_only_has_no_implicit_end(self):
        self.assert_dates({"start_date": "2020-01-03", "days": 0}, self.dates[2:])

    def test_end_only_has_no_implicit_start(self):
        self.assert_dates({"end_date": "2020-01-02"}, self.dates[:2])

    def test_days_fallback_keeps_existing_behavior(self):
        self.assert_dates({}, self.dates[-3:])
        self.assert_dates({"days": 0}, self.dates[-2:])

    def test_empty_range_returns_empty_lists(self):
        self.assert_dates({"start_date": "2020-02-01", "end_date": "2020-02-02"}, [])

    def test_invalid_inputs_return_422(self):
        invalid_params = [
            {"start_date": "not-a-date"},
            {"end_date": "2020-02-30"},
            {"start_date": "2020-01-03", "end_date": "2020-01-02"},
            {"days": -1},
            {"days": 99999999999999999999},
        ]
        for endpoint in self.endpoints:
            for params in invalid_params:
                with self.subTest(endpoint=endpoint, params=params):
                    self.assertEqual(self.client.get(endpoint, params=params).status_code, 422)

    def test_dashboard_payload_matches_default_range_and_excludes_future(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        initial_data = json.loads(response.context["initial_data"])
        self.assertEqual(initial_data["range"], {
            "start_date": str(self.today - timedelta(days=90)),
            "end_date": str(self.today),
        })
        for coal_type in ("thermal", "coking"):
            self.assertEqual(
                [row["date"] for row in initial_data[coal_type]["prices"]],
                [str(day) for day in self.dates[-3:-1]],
            )

    def test_latest_endpoints_remain_unfiltered(self):
        for endpoint in ("/api/latest", "/api/coking/latest"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["date"], str(self.dates[-1]))


if __name__ == "__main__":
    unittest.main()
