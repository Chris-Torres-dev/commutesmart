"""Offline NYC place lookup used when there is no Google Maps key.

Coordinates are approximate neighborhood centers, usually within about a mile of an address there.
They are not geocoded addresses, so every distance built from them is an estimate.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from difflib import get_close_matches
from math import asin, cos, radians, sin, sqrt

BOROUGH_LABELS = {
    "manhattan": "Manhattan",
    "brooklyn": "Brooklyn",
    "queens": "Queens",
    "bronx": "Bronx",
    "staten_island": "Staten Island",
}


@dataclass(frozen=True)
class Place:
    name: str
    borough: str
    lat: float
    lon: float
    precision: str = "neighborhood"  # "campus", "neighborhood" or "borough"
    # True when the place is inside the Congestion Relief Zone (Manhattan at or below 60 St).
    in_toll_zone: bool = False

    @property
    def label(self) -> str:
        borough = BOROUGH_LABELS[self.borough]
        return self.name if self.name == borough else f"{self.name}, {borough}"


class UnknownPlaceError(ValueError):
    """Raised instead of guessing when an address cannot be placed in NYC."""


# name, latitude, longitude, ZIP codes, other spellings
_MANHATTAN_TOLL_ZONE = [
    ("Financial District", 40.7075, -74.0090, "10004 10005 10006 10038 10041 10045 10270 10271 10279 10280 10281 10282", "fidi|wall street|battery park city|lower manhattan"),
    ("Tribeca", 40.7180, -74.0085, "10007 10013", ""),
    ("Chinatown", 40.7158, -73.9970, "", "little italy"),
    ("Lower East Side", 40.7150, -73.9860, "10002", "les"),
    ("SoHo", 40.7240, -74.0000, "10012", "noho|nolita"),
    ("East Village", 40.7265, -73.9830, "10003 10009", "alphabet city"),
    ("Greenwich Village", 40.7335, -73.9995, "10011 10014", "west village|washington square"),
    ("Chelsea", 40.7465, -74.0010, "10001", "penn station|hudson yards"),
    ("Gramercy", 40.7380, -73.9850, "10010", "flatiron|union square"),
    ("Murray Hill", 40.7480, -73.9780, "10016", "kips bay"),
    ("Midtown", 40.7560, -73.9800, "10017 10018 10020 10022 10036 10103 10110 10111 10112 10118 10119 10154 10165 10167 10168 10169 10170 10171 10172 10173 10174 10177", "times square|grand central|midtown east|midtown manhattan|herald square|theater district"),
    ("Hell's Kitchen", 40.7640, -73.9900, "10019", "clinton hells kitchen|columbus circle"),
]
_MANHATTAN = [
    ("Upper East Side", 40.7730, -73.9570, "10021 10028 10044 10065 10075 10128 10162", "ues|yorkville|lenox hill|roosevelt island"),
    ("Upper West Side", 40.7870, -73.9750, "10023 10024 10025 10069", "uws|lincoln center"),
    ("Morningside Heights", 40.8090, -73.9630, "", ""),
    ("East Harlem", 40.7950, -73.9395, "10029 10035", "spanish harlem|el barrio"),
    ("Harlem", 40.8110, -73.9470, "10026 10027 10030 10037", "central harlem"),
    ("Hamilton Heights", 40.8245, -73.9500, "10031 10039", "sugar hill"),
    ("Washington Heights", 40.8450, -73.9390, "10032 10033 10040", ""),
    ("Inwood", 40.8670, -73.9210, "10034", ""),
]
_BROOKLYN = [
    ("Greenpoint", 40.7290, -73.9510, "11222", ""),
    ("Williamsburg", 40.7110, -73.9540, "11211 11249", ""),
    ("East Williamsburg", 40.7110, -73.9410, "11206", ""),
    ("Bushwick", 40.6980, -73.9210, "11221 11237", ""),
    ("Bedford-Stuyvesant", 40.6860, -73.9420, "11216 11233", "bed stuy|bedstuy|bedford stuyvesant"),
    ("Downtown Brooklyn", 40.6930, -73.9870, "11201", "dumbo|vinegar hill|metrotech"),
    ("Brooklyn Heights", 40.6960, -73.9940, "", ""),
    ("Fort Greene", 40.6900, -73.9740, "11205", "navy yard"),
    ("Clinton Hill", 40.6880, -73.9640, "11238", ""),
    ("Boerum Hill", 40.6850, -73.9840, "11217", "gowanus"),
    ("Carroll Gardens", 40.6800, -73.9970, "11231", "cobble hill"),
    ("Red Hook", 40.6750, -74.0110, "", ""),
    ("Park Slope", 40.6690, -73.9830, "11215", ""),
    ("Prospect Heights", 40.6770, -73.9690, "", ""),
    ("Crown Heights", 40.6690, -73.9440, "11213 11225", "prospect lefferts gardens"),
    ("Brownsville", 40.6620, -73.9120, "11212", "ocean hill"),
    ("East New York", 40.6680, -73.8830, "11207 11208", "cypress hills"),
    ("Starrett City", 40.6460, -73.8800, "11239", "spring creek"),
    ("Canarsie", 40.6400, -73.9010, "11236", ""),
    ("East Flatbush", 40.6500, -73.9340, "11203", ""),
    ("Flatbush", 40.6480, -73.9600, "11226", "ditmas park"),
    ("Flatlands", 40.6240, -73.9350, "11234", "mill basin|marine park"),
    ("Kensington", 40.6380, -73.9730, "11218", "windsor terrace"),
    ("Sunset Park", 40.6480, -74.0070, "11220 11232", "industry city"),
    ("Borough Park", 40.6340, -73.9940, "11219", "boro park"),
    ("Bay Ridge", 40.6260, -74.0300, "11209", "fort hamilton"),
    ("Dyker Heights", 40.6190, -74.0110, "11228", ""),
    ("Bensonhurst", 40.6080, -73.9960, "11204 11214", "bath beach"),
    ("Midwood", 40.6220, -73.9600, "11210 11230", ""),
    ("Gravesend", 40.5970, -73.9760, "11223", ""),
    ("Sheepshead Bay", 40.5910, -73.9460, "11229", "gerritsen beach"),
    ("Brighton Beach", 40.5790, -73.9610, "11235", "manhattan beach"),
    ("Coney Island", 40.5760, -73.9860, "11224", ""),
]
_QUEENS = [
    ("Astoria", 40.7690, -73.9210, "11102 11103 11105 11106", "ditmars"),
    ("Long Island City", 40.7470, -73.9430, "11101 11109", "lic|hunters point|court square"),
    ("Sunnyside", 40.7430, -73.9200, "11104", ""),
    ("Woodside", 40.7450, -73.9050, "11377", ""),
    ("Jackson Heights", 40.7520, -73.8830, "11372", ""),
    ("East Elmhurst", 40.7620, -73.8730, "11369 11370 11371", "laguardia airport|lga"),
    ("Elmhurst", 40.7370, -73.8790, "11373", ""),
    ("Corona", 40.7490, -73.8620, "11368", ""),
    ("Flushing", 40.7600, -73.8280, "11354 11355", ""),
    ("Kew Gardens Hills", 40.7290, -73.8220, "11367", ""),
    ("College Point", 40.7860, -73.8440, "11356", ""),
    ("Whitestone", 40.7900, -73.8130, "11357", ""),
    ("Bayside", 40.7650, -73.7730, "11358 11359 11360 11361", ""),
    ("Oakland Gardens", 40.7450, -73.7550, "11364", ""),
    ("Little Neck", 40.7620, -73.7340, "11362 11363", "douglaston"),
    ("Fresh Meadows", 40.7370, -73.7920, "11365 11366", ""),
    ("Floral Park", 40.7370, -73.7060, "11001 11004 11005 11426", "glen oaks|bellerose"),
    ("Maspeth", 40.7250, -73.9050, "11378", ""),
    ("Middle Village", 40.7170, -73.8790, "11379", ""),
    ("Ridgewood", 40.7010, -73.8990, "11385", "glendale"),
    ("Rego Park", 40.7270, -73.8620, "11374", ""),
    ("Forest Hills", 40.7200, -73.8450, "11375", ""),
    ("Kew Gardens", 40.7090, -73.8300, "11415", ""),
    ("Woodhaven", 40.6890, -73.8580, "11421", ""),
    ("Ozone Park", 40.6810, -73.8450, "11416 11417", ""),
    ("South Ozone Park", 40.6740, -73.8160, "11420 11436", ""),
    ("Howard Beach", 40.6580, -73.8420, "11414", ""),
    ("Richmond Hill", 40.6950, -73.8290, "11418 11419", ""),
    ("Jamaica", 40.7020, -73.7950, "11432 11433 11435 11451", "south jamaica"),
    ("Hollis", 40.7130, -73.7650, "11423", ""),
    ("St. Albans", 40.6940, -73.7620, "11412", "saint albans"),
    ("Springfield Gardens", 40.6750, -73.7680, "11434", ""),
    ("Queens Village", 40.7200, -73.7380, "11427 11428 11429", ""),
    ("Cambria Heights", 40.6940, -73.7380, "11411", ""),
    ("Laurelton", 40.6700, -73.7480, "11413", ""),
    ("Rosedale", 40.6620, -73.7350, "11422", ""),
    ("JFK Airport", 40.6440, -73.7830, "11430", "jfk|kennedy airport"),
    ("Far Rockaway", 40.6030, -73.7550, "11691", ""),
    ("Rockaway Beach", 40.5870, -73.8120, "11692 11693", "the rockaways|arverne"),
    ("Rockaway Park", 40.5790, -73.8400, "11694", "belle harbor"),
    ("Breezy Point", 40.5570, -73.9250, "11697", ""),
]
_BRONX = [
    ("Mott Haven", 40.8090, -73.9220, "10454", "port morris"),
    ("South Bronx", 40.8170, -73.9180, "10451 10455", "the hub"),
    ("Hunts Point", 40.8150, -73.8890, "10459 10474", "longwood"),
    ("Morrisania", 40.8290, -73.9080, "10456", ""),
    ("Highbridge", 40.8380, -73.9250, "10452", "yankee stadium"),
    ("Morris Heights", 40.8510, -73.9130, "10453", "university heights"),
    ("Tremont", 40.8470, -73.8990, "10457", ""),
    ("Belmont", 40.8550, -73.8870, "10458", "fordham|arthur avenue"),
    ("West Farms", 40.8410, -73.8790, "10460", ""),
    ("Kingsbridge", 40.8790, -73.9050, "10463", "marble hill|spuyten duyvil"),
    ("Bedford Park", 40.8700, -73.8960, "10468", "kingsbridge heights"),
    ("Norwood", 40.8770, -73.8790, "10467", ""),
    ("Riverdale", 40.8980, -73.9080, "10471", ""),
    ("Woodlawn", 40.8980, -73.8670, "10470", ""),
    ("Williamsbridge", 40.8780, -73.8570, "", ""),
    ("Wakefield", 40.8940, -73.8520, "10466", ""),
    ("Baychester", 40.8700, -73.8330, "10469 10475", "co op city|coop city|eastchester"),
    ("Pelham Parkway", 40.8570, -73.8540, "10461 10462", "morris park|parkchester|van nest"),
    ("Pelham Bay", 40.8490, -73.8320, "", "country club"),
    ("Throgs Neck", 40.8230, -73.8200, "10465", ""),
    ("Soundview", 40.8200, -73.8620, "10472 10473", "castle hill"),
    ("City Island", 40.8470, -73.7860, "10464", ""),
]
_STATEN_ISLAND = [
    ("St. George", 40.6430, -74.0760, "10301", "saint george|new brighton"),
    ("Stapleton", 40.6270, -74.0760, "10304", "clifton staten island"),
    ("Port Richmond", 40.6320, -74.1350, "10302", ""),
    ("Mariners Harbor", 40.6320, -74.1580, "10303", ""),
    ("West Brighton", 40.6320, -74.1150, "10310", "west new brighton"),
    ("South Beach", 40.5970, -74.0760, "10305", "rosebank"),
    ("New Dorp", 40.5710, -74.1170, "10306", ""),
    ("New Springville", 40.5950, -74.1610, "10314", "willowbrook|bulls head"),
    ("Great Kills", 40.5520, -74.1500, "10308", "eltingville"),
    ("Annadale", 40.5400, -74.1790, "10312", ""),
    ("Tottenville", 40.5110, -74.2380, "10307", ""),
    ("Rossville", 40.5450, -74.2120, "10309", "charleston staten island"),
]
_CAMPUSES = [
    ("City College", "manhattan", 40.8200, -73.9493, "ccny|city college of new york|160 convent ave", False),
    ("Brooklyn College", "brooklyn", 40.6310, -73.9524, "2900 bedford ave", False),
    ("Queens College", "queens", 40.7365, -73.8203, "65 30 kissena blvd", False),
    ("Baruch College", "manhattan", 40.7402, -73.9834, "baruch|55 lexington ave", True),
    ("Hunter College", "manhattan", 40.7685, -73.9647, "695 park ave", False),
    ("City Tech", "brooklyn", 40.6955, -73.9875, "new york city college of technology|300 jay st", False),
    ("Lehman College", "bronx", 40.8733, -73.8941, "250 bedford park blvd w", False),
    ("College of Staten Island", "staten_island", 40.6020, -74.1500, "2800 victory blvd", False),
    ("Medgar Evers College", "brooklyn", 40.6664, -73.9573, "1650 bedford ave", False),
    ("York College", "queens", 40.7020, -73.7960, "94 20 guy r brewer blvd", False),
    ("BMCC", "manhattan", 40.7188, -74.0118, "borough of manhattan community college", True),
    ("John Jay College", "manhattan", 40.7704, -73.9886, "", True),
    ("LaGuardia Community College", "queens", 40.7440, -73.9350, "", False),
    ("Kingsborough Community College", "brooklyn", 40.5780, -73.9350, "", False),
    ("Queensborough Community College", "queens", 40.7553, -73.7566, "", False),
    ("Bronx Community College", "bronx", 40.8570, -73.9120, "", False),
    ("Hostos Community College", "bronx", 40.8180, -73.9270, "", False),
    ("NYU", "manhattan", 40.7295, -73.9965, "new york university", True),
    ("Columbia University", "manhattan", 40.8075, -73.9626, "", False),
    ("Fordham University", "bronx", 40.8615, -73.8855, "", False),
    ("Pratt Institute", "brooklyn", 40.6910, -73.9640, "", False),
    ("St. John's University", "queens", 40.7220, -73.7940, "", False),
]
_BOROUGH_CENTERS = {
    "manhattan": (40.7831, -73.9712),
    "brooklyn": (40.6500, -73.9496),
    "queens": (40.7282, -73.8300),
    "bronx": (40.8500, -73.8780),
    "staten_island": (40.5830, -74.1400),
}
_BOROUGH_NAMES = {
    "manhattan": "manhattan",
    "brooklyn": "brooklyn",
    "bklyn": "brooklyn",
    "queens": "queens",
    "bronx": "bronx",
    "staten island": "staten_island",
}
_ZIP_PREFIX_BOROUGH = {
    "100": "manhattan", "101": "manhattan", "102": "manhattan",
    "103": "staten_island", "104": "bronx", "112": "brooklyn",
    "111": "queens", "113": "queens", "114": "queens", "116": "queens",
}  # fmt: skip
_OTHER_STATES = set(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM "
    "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)
# "Flushing Ave" is in Brooklyn and "Manhattan Ave" is not in Manhattan, so a name that is
# really a street name must not count as a place.
_STREET_SUFFIX = (
    r"(?! (?:ave|avenue|st|street|blvd|boulevard|rd|road|pkwy|parkway|pl|place|ln|lane|dr|drive|"
    r"expy|expressway|bridge|tpke|turnpike|ct|court|ter|terrace|hwy|highway|sq|walk)\b)"
)


def _normalize(value: str) -> str:
    # Form values are stored HTML-escaped, sometimes more than once.
    previous = None
    while previous != value:
        previous, value = value, html.unescape(value)
    value = re.sub(r"['’.]", "", value.lower())
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _build_index() -> tuple[list[tuple[str, Place]], dict[str, Place]]:
    names: list[tuple[str, Place]] = []
    zips: dict[str, Place] = {}
    groups = [
        ("manhattan", _MANHATTAN_TOLL_ZONE, True),
        ("manhattan", _MANHATTAN, False),
        ("brooklyn", _BROOKLYN, False),
        ("queens", _QUEENS, False),
        ("bronx", _BRONX, False),
        ("staten_island", _STATEN_ISLAND, False),
    ]
    for borough, rows, in_zone in groups:
        for name, lat, lon, zip_codes, aliases in rows:
            place = Place(name, borough, lat, lon, in_toll_zone=in_zone)
            for spelling in [name, *filter(None, aliases.split("|"))]:
                names.append((_normalize(spelling), place))
            for zip_code in zip_codes.split():
                zips[zip_code] = place
    # Longest first, so "East New York" and "Brooklyn Heights" win over shorter names.
    names.sort(key=lambda item: -len(item[0]))
    return names, zips


def _build_campuses() -> list[tuple[str, Place]]:
    rows = []
    for name, borough, lat, lon, aliases, in_zone in _CAMPUSES:
        place = Place(name, borough, lat, lon, "campus", in_zone)
        for spelling in [name, *filter(None, aliases.split("|"))]:
            rows.append((_normalize(spelling), place))
    return sorted(rows, key=lambda item: -len(item[0]))


_NAME_INDEX, _ZIP_INDEX = _build_index()
_CAMPUS_INDEX = _build_campuses()


def _contains(text: str, name: str, *, allow_street: bool = False) -> bool:
    return re.search(rf"\b{re.escape(name)}\b" + ("" if allow_street else _STREET_SUFFIX), text) is not None


def _borough_center(borough: str) -> Place:
    lat, lon = _BOROUGH_CENTERS[borough]
    # Manhattan alone could mean either side of 60 St. Assume the toll applies.
    return Place(BOROUGH_LABELS[borough], borough, lat, lon, "borough", borough == "manhattan")


def resolve_place(address: str | None) -> Place | None:
    """Return the best offline match for an address, or None when it is not recognizably in NYC."""
    raw = html.unescape(address or "").strip()
    text = _normalize(raw)
    if not text:
        return None

    ending = re.search(r",\s*([A-Za-z]{2})\.?(?:\s+(\d{5})(?:-\d{4})?)?\s*(?:,?\s*USA?)?\s*$", raw)
    if ending and ending.group(1).upper() in _OTHER_STATES:
        return None
    zip_match = re.search(r"\b(\d{5})(?:-\d{4})?\s*(?:,?\s*USA?)?\s*$", raw, re.IGNORECASE)
    zip_code = zip_match.group(1) if zip_match else None
    zip_place = _ZIP_INDEX.get(zip_code) if zip_code else None
    zip_borough = zip_place.borough if zip_place else _ZIP_PREFIX_BOROUGH.get((zip_code or "")[:3])
    if zip_code and not zip_borough:
        return None

    for name, place in _CAMPUS_INDEX:
        if _contains(text, name, allow_street=True) and (not zip_borough or zip_borough == place.borough):
            return place

    borough = zip_borough or next(
        (key for name, key in _BOROUGH_NAMES.items() if _contains(text, name)), None
    )
    for name, place in _NAME_INDEX:
        if _contains(text, name) and (not borough or borough == place.borough):
            return place
    if zip_place:
        return zip_place
    if not borough and (re.search(r"\bnew york (?:ny|city)\b|\bnyc\b", text) or text == "new york"):
        borough = "manhattan"
    return _borough_center(borough) if borough else None


def known_place_labels() -> list[str]:
    """Labels for the planner's autocomplete list."""
    return sorted({place.label for _, place in [*_CAMPUS_INDEX, *_NAME_INDEX]})


def unknown_place_message(*addresses: str) -> str:
    names = {name: place for name, place in [*_CAMPUS_INDEX, *_NAME_INDEX]}
    shown, hints = [], []
    for address in dict.fromkeys(addresses):
        text = " ".join(html.unescape(html.unescape(address or "")).split())
        shown.append('"' + (text if len(text) <= 60 else text[:57] + "...") + '"')
        close = get_close_matches(_normalize(text.split(",")[0]), names, n=1, cutoff=0.8)
        if close:
            hints.append(f"Did you mean {names[close[0]].label}? ")
    return (
        f"We couldn't find {' or '.join(shown)} in New York City. {''.join(hints)}"
        'Try a neighborhood, a ZIP code or a CUNY campus, such as "Astoria, Queens", "11211" or "Hunter College".'
    )


def straight_line_miles(start: tuple[float, float], end: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(radians, (*start, *end))
    half = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * asin(sqrt(half))
