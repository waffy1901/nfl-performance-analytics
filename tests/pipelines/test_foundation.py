import json
from importlib import import_module
from pathlib import Path


def test_pipeline_package_is_importable() -> None:
    import_module("nfl_analytics")


def test_featured_teams_fixture() -> None:
    path = Path(__file__).parents[1] / "fixtures" / "featured-teams.json"
    teams = json.loads(path.read_text(encoding="utf-8"))

    assert teams == [
        {"id": "ATL", "name": "Atlanta Falcons"},
        {"id": "PIT", "name": "Pittsburgh Steelers"},
    ]
