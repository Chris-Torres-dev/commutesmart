"""Weekly transit and Citi Bike costs, shared by the planner and the budget preview."""

from __future__ import annotations

from config import Config


def transit_week(days: int, trips: int) -> dict:
    """Subway and local bus cost with the 7-day fare cap applied, as the fare gate does."""
    rides = days * trips
    uncapped = round(Config.OMNY_PER_RIDE * rides, 2)
    cost = min(uncapped, Config.OMNY_WEEKLY_CAP)
    return {"rides": rides, "uncapped": uncapped, "cost": cost, "cap_applied": uncapped > Config.OMNY_WEEKLY_CAP}


def bike_week(days: int, trips: int, ride_minutes: int = 0) -> dict:
    """Classic-bike cost. Frequent riders get the annual membership price spread over 52 weeks."""
    rides = days * trips
    if days >= 4:
        extra = max(0, ride_minutes - Config.CITIBIKE_MEMBER_MINUTES) * Config.CITIBIKE_MEMBER_OVERAGE * rides
        return {"cost": round(Config.CITIBIKE_ANNUAL / 52 + extra, 2), "option": "annual", "extra": round(extra, 2)}

    extra = max(0, ride_minutes - Config.CITIBIKE_CASUAL_MINUTES) * Config.CITIBIKE_CASUAL_OVERAGE * rides
    day_passes = days * Config.CITIBIKE_DAY_PASS
    single_rides = rides * Config.CITIBIKE_SINGLE_RIDE
    option = "day pass" if day_passes < single_rides else "single ride"
    return {"cost": round(min(day_passes, single_rides) + extra, 2), "option": option, "extra": round(extra, 2)}
