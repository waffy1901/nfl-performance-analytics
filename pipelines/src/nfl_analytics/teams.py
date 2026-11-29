"""Franchise IDs and season-specific nflverse schedule codes."""

from dataclasses import dataclass

FIRST_SEASON = 1999


@dataclass(frozen=True)
class Team:
    franchise_id: str
    name: str


_CURRENT_TEAMS = {
    "ARI": "Arizona Cardinals",
    "ATL": "Atlanta Falcons",
    "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers",
    "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals",
    "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos",
    "DET": "Detroit Lions",
    "GB": "Green Bay Packers",
    "HOU": "Houston Texans",
    "IND": "Indianapolis Colts",
    "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs",
    "LA": "Los Angeles Rams",
    "LAC": "Los Angeles Chargers",
    "LV": "Las Vegas Raiders",
    "MIA": "Miami Dolphins",
    "MIN": "Minnesota Vikings",
    "NE": "New England Patriots",
    "NO": "New Orleans Saints",
    "NYG": "New York Giants",
    "NYJ": "New York Jets",
    "PHI": "Philadelphia Eagles",
    "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks",
    "SF": "San Francisco 49ers",
    "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans",
    "WAS": "Washington Commanders",
}

_RELOCATIONS = (
    (2016, "LA", "STL", "St. Louis Rams"),
    (2017, "LAC", "SD", "San Diego Chargers"),
    (2020, "LV", "OAK", "Oakland Raiders"),
)


def franchise_ids_by_code() -> dict[str, str]:
    """Map both original and standardized nflverse codes to one franchise ID."""
    return {
        **{code: code for code in _CURRENT_TEAMS},
        **{old_code: franchise for _, franchise, old_code, _ in _RELOCATIONS},
    }


def teams_for_season(season: int) -> dict[str, Team]:
    """Return the teams by their schedule code for an NFL season."""
    if season < FIRST_SEASON:
        raise ValueError(f"Schedule coverage begins in {FIRST_SEASON}")

    teams = {code: Team(code, name) for code, name in _CURRENT_TEAMS.items()}
    if season < 2002:
        del teams["HOU"]
    for first_season, franchise, old_code, old_name in _RELOCATIONS:
        if season < first_season:
            del teams[franchise]
            teams[old_code] = Team(franchise, old_name)
    if season < 2022:
        name = "Washington Football Team" if season >= 2020 else "Washington Redskins"
        teams["WAS"] = Team("WAS", name)
    return teams
