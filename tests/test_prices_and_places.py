"""Prices, the automatic weekly cap, demo-mode addresses and distance estimates."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from config import PRICES, PRICES_CHECKED, Config
from models import db
from models.profile import Profile
from models.user import User
from routes import budget_recommendation
from routes.planner import build_commute_plans
from services import maps_service, places
from services.ai_service import get_recommendation
from services.car_service import calculate_car_cost, toll_detector
from services.maps_service import get_route
from services.places import UnknownPlaceError, resolve_place

OFFICIAL_HOSTS = ("mta.info", "citibikenyc.com", "panynj.gov", "eia.gov")
BASE_URL = "https://localhost"


class DemoModeTestCase(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.multiple(
                Config,
                OFFLINE=True,
                GOOGLE_MAPS_API_KEY=None,
                NEWSAPI_KEY=None,
                COLLECT_API_KEY=None,
                OPENAI_API_KEY=None,
            )
        )
        maps_service._maps_cache.clear()

    def plans(self, **overrides):
        profile = {
            "origin": "Astoria, Queens",
            "destination": "Hunter College",
            "days_per_week": 5,
            "trips_per_day": 2,
            "transport_modes": ["subway"],
        }
        return build_commute_plans({**profile, **overrides})

    def miles(self, origin, destination, mode="transit"):
        return get_route(origin, destination, mode)["distance_meters"] / 1609.34


class PriceConfigTests(DemoModeTestCase):
    def test_current_fares(self):
        self.assertEqual(Config.OMNY_PER_RIDE, 3.00)
        self.assertEqual(Config.OMNY_WEEKLY_CAP, 35.00)
        self.assertEqual(Config.CITIBIKE_ANNUAL, 239.00)
        self.assertEqual(Config.CITIBIKE_SINGLE_RIDE, 4.99)
        self.assertEqual(Config.CITIBIKE_DAY_PASS, 25.00)
        self.assertEqual(Config.TOLLS["verrazano"], 7.46)
        self.assertEqual(Config.TOLLS["congestion_pricing_enter_manhattan"], 9.00)

    def test_every_price_has_a_source_or_is_an_estimate(self):
        self.assertGreater(len(PRICES), 8)
        for key, price in PRICES.items():
            with self.subTest(price=key):
                checked = date.fromisoformat(price["checked"])
                self.assertLessEqual(checked, date.fromisoformat(PRICES_CHECKED))
                self.assertGreater(price["amount"], 0)
                if price["verified"]:
                    host = urlparse(price["source_url"]).hostname
                    self.assertTrue(host.endswith(OFFICIAL_HOSTS), host)
                else:
                    self.assertTrue(price["note"], "say why an estimate is an estimate")

    def test_unlimited_pass_is_gone(self):
        self.assertFalse(hasattr(Config, "MTA_30DAY_UNLIMITED"))


class WeeklyCapTests(DemoModeTestCase):
    def test_one_transit_plan_below_the_cap(self):
        plans = self.plans(days_per_week=4)
        self.assertEqual([plan["weekly_cost"] for plan in plans], [24.00])
        self.assertFalse(plans[0]["cap_applied"])

    def test_cap_boundary(self):
        # 11 rides cost $33. The 12th reaches the cap at $35, and later rides are free.
        for days, trips, cost, capped in [(3, 4, 35.0, True), (5, 2, 30.0, False), (6, 2, 35.0, True), (7, 4, 35.0, True)]:
            with self.subTest(rides=days * trips):
                plan = self.plans(days_per_week=days, trips_per_day=trips)[0]
                self.assertEqual(plan["weekly_cost"], cost)
                self.assertEqual(plan["cap_applied"], capped)

    def test_cap_is_explained_and_not_offered_as_a_plan(self):
        plans = self.plans(days_per_week=7, transport_modes=["subway", "bus", "bike", "car"])
        names = [plan["plan_name"] for plan in plans]
        self.assertEqual(len(names), 3)
        self.assertFalse([name for name in names if "cap" in name.lower() or "pay-per-ride" in name.lower()])
        self.assertIn("$42.00", plans[0]["summary"])
        self.assertIn("$35", plans[0]["summary"])

    def test_plan_name_follows_selected_modes(self):
        self.assertEqual(self.plans(transport_modes=["subway"])[0]["plan_name"], "Subway")
        self.assertEqual(self.plans(transport_modes=["bus"])[0]["plan_name"], "Bus")
        self.assertEqual(self.plans(transport_modes=["subway", "bus"])[0]["plan_name"], "Subway and bus")

    def test_budget_preview_uses_the_same_cap(self):
        preview = budget_recommendation({"days_per_week": 7, "trips_per_day": 4, "transport_modes": ["subway"]})
        self.assertEqual(preview["cheapest"], 35.0)

    def test_tight_budget_recommendation_names_a_real_plan(self):
        profile = {"weekly_budget": 20, "days_per_week": 5, "trips_per_day": 2, "transport_modes": ["subway"]}
        plans = self.plans()
        result = get_recommendation(profile, plans)
        self.assertEqual(result["best_plan"], "Subway")
        self.assertIn("over your $20", result["reason"])

    def test_recommendation_does_not_push_a_very_long_ride(self):
        plans = self.plans(origin="Tottenville", destination="Riverdale", transport_modes=["subway", "bike"])
        self.assertEqual(get_recommendation({"weekly_budget": 50}, plans)["best_plan"], "Subway")


class BikeCostTests(DemoModeTestCase):
    def test_member_price_is_the_annual_fee_per_week(self):
        plan = self.plans(origin="Astoria", destination="Long Island City", transport_modes=["bike"])[0]
        self.assertEqual(plan["weekly_cost"], 4.60)
        self.assertIn("$239", plan["summary"])

    def test_occasional_rider_pays_single_rides(self):
        plan = self.plans(origin="Astoria", destination="Long Island City", days_per_week=1, transport_modes=["bike"])[0]
        self.assertEqual(plan["weekly_cost"], 9.98)

    def test_long_rides_add_overage(self):
        plan = self.plans(origin="Flushing", destination="Baruch College", transport_modes=["bike"])[0]
        extra_minutes = plan["duration_minutes"] - 45
        self.assertGreater(extra_minutes, 0)
        self.assertAlmostEqual(plan["weekly_cost"], round(239 / 52 + extra_minutes * 0.27 * 10, 2), places=2)


class PlaceLookupTests(DemoModeTestCase):
    def test_recognized_formats(self):
        cases = {
            "Astoria, Queens": "Astoria",
            "123 Main St, Brooklyn, NY 11211": "Williamsburg",
            "East New York": "East New York",
            "695 Park Ave, New York, NY 10065": "Hunter College",
            "Hell&#x27;s Kitchen": "Hell's Kitchen",
            "Murray Hill, Queens": "Queens",
            "123 Main St, Brooklyn, NY": "Brooklyn",
            "New York, NY": "Manhattan",
            "Bed-Stuy": "Bedford-Stuyvesant",
        }
        for address, expected in cases.items():
            with self.subTest(address=address):
                self.assertEqual(resolve_place(address).name, expected)

    def test_street_names_are_not_places(self):
        self.assertEqual(resolve_place("500 Flushing Ave, Brooklyn, NY 11205").name, "Fort Greene")
        self.assertEqual(resolve_place("900 Manhattan Ave, Brooklyn, NY 11222").borough, "brooklyn")
        self.assertEqual(resolve_place("90 Jamaica Avenue, Brooklyn").borough, "brooklyn")
        self.assertIsNone(resolve_place("12 Flushing Ave"))

    def test_places_outside_the_city_are_rejected(self):
        for address in ["", "asdf", "qwer", "Buffalo, New York", "Albany, NY 12207", "Newark, NJ", "Chelsea, MA", "Astoria, OR 97103", "Brooklyn, CT"]:
            with self.subTest(address=address):
                self.assertIsNone(resolve_place(address))

    def test_every_school_button_works(self):
        for school in Config.DEFAULT_SCHOOLS:
            with self.subTest(school=school["name"]):
                self.assertEqual(resolve_place(school["address"]).precision, "campus")
                self.assertEqual(resolve_place(school["address"]), resolve_place(school["name"]))

    def test_table_is_consistent(self):
        for label in places.known_place_labels():
            with self.subTest(label=label):
                place = resolve_place(label)
                self.assertEqual(place.label, label)
                self.assertTrue(40.49 < place.lat < 40.92 and -74.27 < place.lon < -73.69)

    def test_unknown_address_raises_and_suggests(self):
        with self.assertRaises(UnknownPlaceError) as caught:
            get_route("asdf", "qwer")
        self.assertIn('"asdf" or "qwer"', str(caught.exception))
        self.assertIn("Astoria", str(caught.exception))
        with self.assertRaises(UnknownPlaceError) as caught:
            get_route("Williamsberg", "Astoria")
        self.assertIn("Did you mean Williamsburg, Brooklyn?", str(caught.exception))

    def test_failed_maps_lookup_does_not_invent_a_trip(self):
        with (
            patch.object(Config, "GOOGLE_MAPS_API_KEY", "test-key"),
            patch("services.maps_service.safe_get_json", return_value={"status": "NOT_FOUND", "routes": []}),
            self.assertRaises(UnknownPlaceError),
        ):
            get_route("asdf", "qwer")


class DistanceTests(DemoModeTestCase):
    def test_brooklyn_trips_differ(self):
        short = self.miles("Park Slope, Brooklyn", "Carroll Gardens, Brooklyn")
        long = self.miles("Greenpoint, Brooklyn", "Coney Island, Brooklyn")
        self.assertLess(short, 2.5)
        self.assertGreater(long, 11)
        self.assertLess(long, 16)

    def test_distance_is_symmetric_and_labeled(self):
        there = get_route("Astoria", "Flushing", "bicycling")
        back = get_route("Flushing", "Astoria", "bicycling")
        self.assertEqual(there["distance_meters"], back["distance_meters"])
        self.assertTrue(there["estimated"])
        self.assertEqual(there["source"], "neighborhood_estimate")

    def test_same_neighborhood_has_a_minimum(self):
        self.assertAlmostEqual(self.miles("Astoria", "Astoria, Queens"), 0.5, places=2)

    def test_same_borough_only_asks_for_detail(self):
        with self.assertRaises(UnknownPlaceError) as caught:
            get_route("Brooklyn, NY", "12 Main St, Brooklyn")
        self.assertIn("neighborhood", str(caught.exception))

    def test_staten_island_drive_uses_the_verrazzano(self):
        self.assertGreater(self.miles("St. George", "Financial District", "driving"), 13)
        self.assertLess(self.miles("St. George", "Financial District", "transit"), 9)


class TollTests(DemoModeTestCase):
    def test_congestion_toll_only_below_60th(self):
        self.assertEqual(toll_detector("Astoria", "Baruch College")["toll_cost"], 9.00)
        self.assertEqual(toll_detector("Astoria", "Hunter College")["toll_cost"], 0)
        self.assertEqual(toll_detector("Harlem", "Midtown")["toll_cost"], 9.00)
        self.assertEqual(toll_detector("Midtown", "SoHo")["toll_cost"], 0)

    def test_verrazzano_is_charged_each_way(self):
        self.assertEqual(toll_detector("St. George", "Bay Ridge", trips_per_day=2)["toll_cost"], 14.92)
        self.assertEqual(toll_detector("St. George", "Bay Ridge", trips_per_day=1)["toll_cost"], 7.46)
        self.assertEqual(toll_detector("St. George, Staten Island", "Tottenville, Staten Island")["toll_cost"], 0)

    def test_port_authority_toll_is_charged_into_new_york_only(self):
        self.assertEqual(toll_detector("Newark, NJ", "Harlem", trips_per_day=2)["toll_cost"], Config.TOLLS["lincoln_tunnel"])

    def test_car_total_adds_up(self):
        cost = calculate_car_cost("Astoria", "Baruch College", days_per_week=5)
        self.assertEqual(cost["tolls"], 45.00)
        self.assertAlmostEqual(cost["total"], cost["gas"] + cost["tolls"] + cost["parking"], places=2)


class PageTests(DemoModeTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "WTF_CSRF_ENABLED": False,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(Path(folder.name) / 'pages.db').as_posix()}",
            }
        )
        context = self.app.app_context()
        context.push()
        self.addCleanup(context.pop)
        self.addCleanup(lambda: [engine.dispose() for engine in db.engines.values()])
        self.addCleanup(db.session.remove)
        self.client = self.app.test_client()

    def start_guest(self, **profile):
        with self.client.session_transaction() as session:
            session["guest_mode"] = session["is_guest"] = True
            session["onboarding_data"] = {"transport_modes": ["subway"], **profile}

    def get(self, path):
        return self.client.get(path, base_url=BASE_URL)

    def post(self, path, data, **options):
        return self.client.post(path, data=data, base_url=BASE_URL, **options)

    def test_planner_shows_checked_date_sources_and_estimates(self):
        self.start_guest()
        body = self.get("/plan").get_data(as_text=True)
        checked = date.fromisoformat(PRICES_CHECKED)
        self.assertIn(f"Prices checked {checked:%B} {checked.day}, {checked.year}", body)
        for price in PRICES.values():
            self.assertIn(price["label"], body)
            if price["source_url"]:
                self.assertIn(price["source_url"], body)
        self.assertEqual(body.count('data-price="estimate"'), sum(not price["verified"] for price in PRICES.values()))
        self.assertIn("Distance and time are estimates", body)

    def test_planner_rejects_unknown_addresses(self):
        self.start_guest()
        response = self.post("/plan", {"origin": "asdf", "destination": "qwer", "transport_modes": ["subway", "car"]})
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 422)
        self.assertIn("find &#34;asdf&#34; or &#34;qwer&#34; in New York City", body)
        self.assertIn('value="asdf"', body)
        self.assertNotIn("plan-card", body)
        self.assertIsNone(re.search(r"\d+ min\b", body))

    def test_planner_keeps_an_apostrophe_readable(self):
        self.start_guest()
        body = self.post("/plan", {"origin": "Hell's Kitchen", "destination": "Astoria"}).get_data(as_text=True)
        self.assertIn('value="Hell&#39;s Kitchen"', body)

    def test_dashboard_does_not_invent_a_trip_for_a_bad_saved_address(self):
        self.start_guest(home_address="asdf", school_address="Hunter College")
        response = self.get("/dashboard")
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("find &#34;asdf&#34; in New York City", body)
        self.assertNotIn("42 min", body)

    def test_onboarding_rejects_unknown_address_and_keeps_the_text(self):
        self.start_guest()
        response = self.post("/onboarding/1", {"home_address": "asdf"})
        self.assertEqual(response.status_code, 422)
        self.assertIn('value="asdf"', response.get_data(as_text=True))
        self.assertEqual(self.post("/onboarding/1", {"home_address": "Astoria, Queens"}).status_code, 302)
        self.assertEqual(self.post("/onboarding/2", {"school_name": "x", "school_address": "qwer"}).status_code, 422)

    def test_onboarding_accepts_any_address_with_a_maps_key(self):
        self.start_guest()
        with patch.object(Config, "GOOGLE_MAPS_API_KEY", "test-key"):
            self.assertEqual(self.post("/onboarding/1", {"home_address": "1 Unlisted Way"}).status_code, 302)

    def test_onboarding_preview_gets_prices_from_config(self):
        self.start_guest()
        body = self.get("/onboarding/3").get_data(as_text=True)
        self.assertIn('data-fare="3.0"', body)
        self.assertIn('data-weekly-cap="35.0"', body)
        script = (ROOT / "static/js/onboarding.js").read_text()
        for old in ("2.9", "17.99", "4.49", "34"):
            self.assertNotIn(old, script)

    def test_landing_example_uses_current_cap(self):
        body = self.get("/").get_data(as_text=True)
        self.assertIn("$35", body)
        self.assertNotIn("OMNY weekly cap", body)
        self.assertNotIn("$34", body)

    def test_account_can_use_the_default_budget(self):
        user = User(email="demo@example.com", is_guest=False)
        user.set_password("testpass123")
        db.session.add(user)
        db.session.flush()
        db.session.add(Profile(user_id=user.id))
        db.session.commit()
        self.assertEqual(db.session.get(User, user.id).profile.weekly_budget, 35.0)


if __name__ == "__main__":
    unittest.main()
