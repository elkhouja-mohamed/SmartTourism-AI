"""Wrappers LangChain/LangGraph des outils de recherche touristique.

Ces outils sont compatibles avec `llm.bind_tools(...)` (Google Gemini via
`langchain-google-genai`) et avec le `ToolNode` de LangGraph. Ils retournent
le même format JSON commun que les fonctions de `tools.search_tools`.
"""

from typing import Annotated, Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool, tool
from pydantic import Field

from tools.budget import SUPPORTED_CURRENCIES, calculate_trip_budget as _calculate_trip_budget
from tools.search_tools import (
    search_accommodations as _search_accommodations,
)
from tools.search_tools import (
    search_activities as _search_activities,
)
from tools.search_tools import (
    search_restaurants as _search_restaurants,
)
from tools.search_tools import (
    search_tourist_places as _search_tourist_places,
)

_DESTINATION_DESCRIPTION = (
    "Ville, quartier ou destination touristique à rechercher (ex: Marrakech)."
)
_LIMIT_DESCRIPTION = "Nombre maximum de résultats (1 à 20)."
_RADIUS_DESCRIPTION = "Rayon de recherche en mètres autour du centre de la destination."


@tool("search_tourist_places", description=(
    "Recherche des monuments, musées, sites historiques et attractions "
    "touristiques dans une destination. Retourne nom, adresse, coordonnées GPS, "
    "catégorie, ville, source et date de récupération."
))
def search_tourist_places_tool(
    destination: Annotated[str, Field(description=_DESTINATION_DESCRIPTION)],
    limit: Annotated[int, Field(ge=1, le=20, description=_LIMIT_DESCRIPTION)] = 8,
    radius_meters: Annotated[
        int | None,
        Field(ge=100, le=50_000, description=_RADIUS_DESCRIPTION),
    ] = None,
) -> dict[str, Any]:
    """Recherche les lieux touristiques d'une destination."""
    return _search_tourist_places(
        destination,
        limit=limit,
        radius_meters=radius_meters,
    ).as_dict()


@tool("search_restaurants", description=(
    "Recherche des restaurants, cafés et lieux de restauration dans une "
    "destination, éventuellement filtrés par type de cuisine. Retourne nom, "
    "adresse, coordonnées GPS, catégorie, cuisine, horaires et prix lorsqu'ils "
    "sont disponibles, avec la source et la date de récupération."
))
def search_restaurants_tool(
    destination: Annotated[str, Field(description=_DESTINATION_DESCRIPTION)],
    cuisine: Annotated[
        str | None,
        Field(description="Type de cuisine recherché (ex: marocaine, italienne)."),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=20, description=_LIMIT_DESCRIPTION)] = 8,
    radius_meters: Annotated[
        int | None,
        Field(ge=100, le=50_000, description=_RADIUS_DESCRIPTION),
    ] = None,
) -> dict[str, Any]:
    """Recherche des restaurants dans une destination."""
    return _search_restaurants(
        destination,
        cuisine=cuisine,
        limit=limit,
        radius_meters=radius_meters,
    ).as_dict()


@tool("search_accommodations", description=(
    "Recherche des hébergements (hôtels, auberges, campings, etc.) dans une "
    "destination. Retourne nom, adresse, localisation, catégorie, source et "
    "date de récupération. Les prix et disponibilités ne sont retournés que "
    "s'ils sont explicitement fournis par la source."
))
def search_accommodations_tool(
    destination: Annotated[str, Field(description=_DESTINATION_DESCRIPTION)],
    limit: Annotated[int, Field(ge=1, le=20, description=_LIMIT_DESCRIPTION)] = 8,
    radius_meters: Annotated[
        int | None,
        Field(ge=100, le=50_000, description=_RADIUS_DESCRIPTION),
    ] = None,
) -> dict[str, Any]:
    """Recherche des hébergements dans une destination."""
    return _search_accommodations(
        destination,
        limit=limit,
        radius_meters=radius_meters,
    ).as_dict()


@tool("search_activities", description=(
    "Recherche des activités touristiques, culturelles, sportives et de "
    "loisirs dans une destination. Retourne description, localisation, "
    "catégorie, tarifs lorsqu'ils sont disponibles, source et date de "
    "récupération."
))
def search_activities_tool(
    destination: Annotated[str, Field(description=_DESTINATION_DESCRIPTION)],
    interests: Annotated[
        list[str] | None,
        Field(description="Centres d'intérêt pour prioriser les activités."),
    ] = None,
    limit: Annotated[int, Field(ge=1, le=20, description=_LIMIT_DESCRIPTION)] = 8,
    radius_meters: Annotated[
        int | None,
        Field(ge=100, le=50_000, description=_RADIUS_DESCRIPTION),
    ] = None,
) -> dict[str, Any]:
    """Recherche des activités dans une destination."""
    return _search_activities(
        destination,
        interests=interests,
        limit=limit,
        radius_meters=radius_meters,
    ).as_dict()


@tool("calculate_trip_budget", description=(
    "Calcule le coût des éléments touristiques dont le prix est explicitement "
    "fourni et valide un budget de séjour. N'invente aucun prix : les éléments "
    "sans tarif sont signalés comme non vérifiés, avec une estimation "
    "indicative clairement séparée si demandée."
))
def calculate_trip_budget_tool(
    destination: Annotated[str, Field(description=_DESTINATION_DESCRIPTION)],
    days: Annotated[
        int,
        Field(ge=1, le=365, description="Durée du séjour en jours."),
    ] = 3,
    budget: Annotated[
        float | None,
        Field(ge=0, description="Budget cible éventuel dans la devise indiquée."),
    ] = None,
    currency: Annotated[
        str | None,
        Field(
            description=(
                "Devise du budget ("
                + ", ".join(SUPPORTED_CURRENCIES)
                + ")."
            )
        ),
    ] = None,
    items: Annotated[
        list[dict[str, Any]] | None,
        Field(
            description=(
                "Éléments à chiffrer : nom, catégorie, prix explicite éventuel, "
                "devise et source."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Calcule et valide le budget d'un séjour."""
    return _calculate_trip_budget(
        destination,
        days=days,
        budget=budget,
        currency=currency,
        items=items,
    ).as_dict()


TOURISM_TOOLS: list[BaseTool] = [
    search_tourist_places_tool,
    search_restaurants_tool,
    search_accommodations_tool,
    search_activities_tool,
]

TOOL_BY_NAME: dict[str, BaseTool] = {item.name: item for item in TOURISM_TOOLS}

ALL_TOOLS: list[BaseTool] = [
    *TOURISM_TOOLS,
    calculate_trip_budget_tool,
]

ALL_TOOL_BY_NAME: dict[str, BaseTool] = {item.name: item for item in ALL_TOOLS}


def get_tools() -> list[BaseTool]:
    """Retourne les outils prêts à être liés à un LLM ou à un ToolNode."""
    return list(ALL_TOOLS)


def bind_tools(llm: BaseChatModel) -> Any:
    """Lie les outils de recherche et de budget à un LLM compatible tool calling."""
    return llm.bind_tools(ALL_TOOLS)


def build_tool_node() -> Any:
    """Construit un `ToolNode` LangGraph à partir des outils touristiques."""
    from langgraph.prebuilt import ToolNode

    return ToolNode(ALL_TOOLS)


def run_tool(name: str, **kwargs: Any) -> dict[str, Any]:
    """Exécute un outil par son nom et retourne son résultat JSON."""
    selected = ALL_TOOL_BY_NAME.get(name)
    if selected is None:
        raise ValueError(f"Outil inconnu : {name!r}")
    result = selected.invoke(kwargs)
    return result if isinstance(result, dict) else {"result": result}
