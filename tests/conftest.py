"""Fixtures partagées pour les tests de l'agent et de sa mémoire."""

from datetime import UTC, datetime

import pytest

from tools.models import Place, ToolResult


def _result(tool: str, destination: str, names: list[str]) -> dict:
    return ToolResult(
        tool=tool,
        destination=destination,
        retrieved_at=datetime(2026, 12, 21, tzinfo=UTC),
        results=[
            Place(
                name=name,
                category=tool.removeprefix("search_"),
                latitude=31.63,
                longitude=-7.99,
                city=destination,
                source_name="OpenStreetMap (Overpass)",
                source_url=f"https://www.openstreetmap.org/node/{index}",
            )
            for index, name in enumerate(names, start=1)
        ],
    ).as_dict()


@pytest.fixture
def fake_tools(monkeypatch):
    """Remplace les quatre recherches réseau par des données déterministes.

    Le fixture n'effectue aucun appel Overpass/Nominatim : il permet de tester
    le graphe, l'orchestration et la mémoire hors ligne.
    """
    from ai_agent.nodes import tool_executor

    catalog = {
        "search_tourist_places": [
            "Jardin Majorelle",
            "Médersa Ben Youssef",
            "Palais Bahia",
            "Musée de Marrakech",
        ],
        "search_restaurants": [
            "Chez Ali",
            "Nomad",
            "Le Jardin",
            "Café Arabe",
        ],
        "search_accommodations": [
            "Riad Yasmine",
            "Hôtel Atlas",
            "Riad Kheirredine",
        ],
        "search_activities": [
            "Cours de cuisine",
            "Balade en calèche",
            "Atelier de poterie",
        ],
    }

    def make_fake(tool: str):
        def fake(destination: str, **kwargs):
            return _result(tool, destination, catalog[tool])

        return fake

    for tool in catalog:
        monkeypatch.setattr(tool_executor, tool, make_fake(tool))

    return catalog
