import json
from importlib import import_module
from pathlib import Path

from nfl_analytics.teams import teams_for_season


def test_pipeline_package_is_importable() -> None:
    import_module("nfl_analytics")


def test_web_defaults_match_the_team_registry() -> None:
    path = Path(__file__).parents[2] / "apps" / "web" / "app" / "featured-teams.json"
    teams = json.loads(path.read_text(encoding="utf-8"))
    registry = teams_for_season(2026)

    assert [team["id"] for team in teams] == ["ATL", "PIT"]
    for team in teams:
        assert team["name"] == registry[team["id"]].name
