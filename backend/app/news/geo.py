"""Countries and places News4me can filter by.

A story belongs to a country when it was published by one of that country's own news outlets (a *local* source:
`national` or `regional` in `app/news/sources.py`). Stories that merely mention a country do not count, and neither
do world-wire outlets based there that mostly report on the rest of the world (`mixed`).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Country:
    code: str
    name: str


COUNTRIES: dict[str, Country] = {c.code: c for c in [
    Country("IN", "India"), Country("US", "United States"), Country("GB", "United Kingdom"), Country("CA", "Canada"),
    Country("AU", "Australia"), Country("SG", "Singapore"), Country("DE", "Germany"), Country("FR", "France"),
    Country("JP", "Japan"), Country("ZA", "South Africa"), Country("NG", "Nigeria"),
]}

# India only, for now: the states and big cities people ask for. country -> slug -> display name
REGIONS: dict[str, dict[str, str]] = {
    "IN": {
        "delhi": "Delhi", "maharashtra": "Maharashtra", "karnataka": "Karnataka", "tamil-nadu": "Tamil Nadu",
        "kerala": "Kerala", "telangana": "Telangana", "andhra-pradesh": "Andhra Pradesh", "west-bengal": "West Bengal",
        "gujarat": "Gujarat", "uttar-pradesh": "Uttar Pradesh", "rajasthan": "Rajasthan", "punjab": "Punjab",
    },
}

GLOBAL = ""  # the scope value for "no country filter"


def is_country(code: str | None) -> bool:
    return bool(code) and code in COUNTRIES


def is_region(country: str | None, region: str | None) -> bool:
    return bool(country and region) and region in REGIONS.get(country, {})


def scope_of(country: str | None, region: str | None = None) -> str:
    """'' = Global, 'IN' = a country, 'IN:tamil-nadu' = a region. Stored on the edition so a switch rebuilds it."""
    if not is_country(country):
        return GLOBAL
    return f"{country}:{region}" if is_region(country, region) else str(country)


def split_scope(scope: str | None) -> tuple[str | None, str | None]:
    if not scope:
        return None, None
    country, _, region = scope.partition(":")
    return country, (region or None)


def region_name(country: str, region: str) -> str:
    return REGIONS[country][region]


def listing() -> list[dict]:
    """What the app offers in the country picker."""
    return [
        {"code": c.code, "name": c.name, "regions": [{"slug": slug, "name": name} for slug, name in REGIONS.get(c.code, {}).items()]}
        for c in sorted(COUNTRIES.values(), key=lambda c: c.name)
    ]
