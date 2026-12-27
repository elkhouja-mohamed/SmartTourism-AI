"""Tests de la mémoire persistante LangGraph et des modifications de programme."""

from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from ai_agent.graph import get_thread_state, reset_graph_cache, run_agent
from ai_agent.memory import (
    SQLAlchemyCheckpointSaver,
    conversation_thread_id,
    delete_conversation_checkpoints,
    has_checkpoint,
    reset_checkpointer_cache,
)
from ai_agent.state import Intent
from backend.database.models import (
    AgentCheckpointBlobRecord,
    AgentCheckpointRecord,
    AgentCheckpointWriteRecord,
)
from backend.database.session import build_session_factory, init_db

PLANNING_QUERY = (
    "Organise-moi un séjour de 3 jours à Marrakech avec un budget de 2 000 DH."
)
MODIFICATION_QUERY = "Remplace le restaurant du deuxième jour"


def _make_environment():
    reset_graph_cache()
    reset_checkpointer_cache()
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    init_db(engine)
    factory = build_session_factory(engine=engine)
    return engine, factory


def _saver(factory):
    return SQLAlchemyCheckpointSaver(session_factory=factory)


def test_threaded_planning_persists_program_and_modification(fake_tools):
    _, factory = _make_environment()
    saver = _saver(factory)
    thread_id = conversation_thread_id(user_id=1, conversation_id=10)

    first = run_agent(
        PLANNING_QUERY,
        thread_id=thread_id,
        checkpointer=saver,
        user_id=1,
        conversation_id=10,
        use_llm=False,
    )

    assert first["intent"] == Intent.TRIP_PLANNING
    assert first["entities"]["destination"] == "Marrakech"
    assert first["entities"]["duration_days"] == 3
    assert first["entities"]["budget"] == 2000.0
    assert first["entities"]["currency"] == "MAD"

    # Les cinq outils (4 recherches + budget) sont réellement exécutés.
    executed = {result["tool"] for result in first["tool_results"]}
    assert executed == {
        "search_tourist_places",
        "search_restaurants",
        "search_accommodations",
        "search_activities",
        "calculate_trip_budget",
    }
    assert first["program"]["days"] == 3
    assert len(first["program"]["items"]) == 3
    for day in first["program"]["items"]:
        assert day["places"]
        assert day["restaurant"]
        assert day["accommodation"]
        assert day["activity"]
    assert first["budget_report"]["budget_status"] == "unverified"
    assert first["budget_report"]["indicative_status"] is None
    assert "Planification" in first["response"]
    assert "Jour 1" not in first["response"]
    assert has_checkpoint(saver, user_id=1, conversation_id=10)

    # Deuxième tour sans historique explicite : le programme vient du checkpoint.
    second = run_agent(
        MODIFICATION_QUERY,
        thread_id=thread_id,
        checkpointer=saver,
        user_id=1,
        conversation_id=10,
        use_llm=False,
    )

    assert second["intent"] == Intent.TRIP_PLANNING
    assert second["modification"] == {
        "action": "replace",
        "target": "restaurant",
        "day": 2,
        "cuisine": None,
    }
    assert second["modification_result"]["success"] is True
    assert second["modification_result"]["day"] == 2
    assert second["modification_result"]["previous"] == "Nomad"
    # Le remplaçant n'est ni l'ancien restaurant, ni un restaurant déjà utilisé.
    assert second["modification_result"]["new"] not in {"Nomad", "Chez Ali"}
    assert second["program"]["items"][1]["restaurant"]["name"] == (
        second["modification_result"]["new"]
    )
    # Les autres jours n'ont pas été modifiés.
    assert second["program"]["items"][0]["restaurant"]["name"] == "Chez Ali"
    assert second["program"]["items"][2]["restaurant"]["name"] == "Le Jardin"
    assert "J'ai remplacé le restaurant du jour 2" in second["response"]
    assert "Planification" in second["response"]
    assert "Jour 1" not in second["response"]
    # Les trajets et le budget sont recalculés après la modification.
    assert second["program"]["travel_mode"] == "foot"
    assert second["program"]["travel_summary"]["leg_count"] > 0
    assert any(day.get("transport_items") for day in second["program"]["items"])
    assert set(second["budget_report"]["breakdown"]) == {
        "lodging",
        "food",
        "activities",
        "transport",
        "other",
    }
    # Seul l'outil restaurant est relancé pour la modification ciblée.
    assert [result["tool"] for result in second["tool_results"]] == [
        "search_restaurants",
        "calculate_trip_budget",
    ]

    # Le journal des étapes est réinitialisé à chaque tour.
    assert any("modification replace restaurant jour 2" in step for step in second["steps"])
    assert not any("5 outil(s)" in step for step in second["steps"])

    # L'historique conversationnel est conservé dans l'état persistant.
    assert len(second["history"]) == 4
    assert second["history"][0]["role"] == "user"
    assert second["history"][0]["content"] == PLANNING_QUERY
    assert second["history"][-2]["content"] == MODIFICATION_QUERY

    snapshot = get_thread_state(thread_id=thread_id, checkpointer=saver)
    assert snapshot is not None
    assert snapshot["program"]["items"][1]["restaurant"]["name"] == (
        second["modification_result"]["new"]
    )

    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(AgentCheckpointRecord)
        ) > 0
        assert session.scalar(
            select(func.count()).select_from(AgentCheckpointBlobRecord)
        ) > 0
        assert session.scalar(
            select(func.count()).select_from(AgentCheckpointWriteRecord)
        ) >= 0


def test_checkpoints_are_restored_after_reconnection(fake_tools):
    """Un nouveau checkpointer sur la même base retrouve le contexte."""
    _, factory = _make_environment()
    thread_id = conversation_thread_id(user_id=7, conversation_id=42)

    run_agent(
        PLANNING_QUERY,
        thread_id=thread_id,
        checkpointer=_saver(factory),
        user_id=7,
        conversation_id=42,
        use_llm=False,
    )

    # Simulation d'une reconnexion : nouveau saver, nouveau graphe compilé.
    reset_graph_cache()
    reconnect_saver = _saver(factory)
    modified = run_agent(
        MODIFICATION_QUERY,
        thread_id=thread_id,
        checkpointer=reconnect_saver,
        user_id=7,
        conversation_id=42,
        use_llm=False,
    )

    assert modified["modification_result"]["success"] is True
    assert modified["program"]["items"][1]["restaurant"]["name"] == (
        modified["modification_result"]["new"]
    )


def test_memory_is_isolated_between_users(fake_tools):
    _, factory = _make_environment()
    saver = _saver(factory)

    run_agent(
        PLANNING_QUERY,
        thread_id=conversation_thread_id(user_id=1, conversation_id=1),
        checkpointer=saver,
        user_id=1,
        conversation_id=1,
        use_llm=False,
    )

    # Même identifiant de conversation, autre utilisateur : aucun programme.
    other = run_agent(
        MODIFICATION_QUERY,
        thread_id=conversation_thread_id(user_id=2, conversation_id=1),
        checkpointer=saver,
        user_id=2,
        conversation_id=1,
        use_llm=False,
    )

    assert other["clarification_needed"] is True
    assert other["clarification_reason"] == "no_program"
    assert "pas encore de programme" in other["response"]
    assert other.get("program") is None
    other_state = get_thread_state(
        thread_id=conversation_thread_id(user_id=2, conversation_id=1),
        checkpointer=saver,
    )
    assert other_state is not None
    assert other_state.get("program") is None

    # Un thread anonyme/sans programme ne réutilise jamais le premier.
    anonymous = run_agent(
        MODIFICATION_QUERY,
        thread_id="anonymous-thread",
        checkpointer=saver,
        use_llm=False,
    )
    assert anonymous["clarification_reason"] == "no_program"


def test_remove_activity_and_invalid_day_clarification(fake_tools):
    _, factory = _make_environment()
    saver = _saver(factory)
    thread_id = conversation_thread_id(user_id=3, conversation_id=5)
    kwargs = {
        "thread_id": thread_id,
        "checkpointer": saver,
        "user_id": 3,
        "conversation_id": 5,
        "use_llm": False,
    }

    run_agent(PLANNING_QUERY, **kwargs)
    removed = run_agent("Supprime l'activité du jour 3", **kwargs)
    assert removed["modification_result"]["success"] is True
    assert removed["program"]["items"][2]["activity"] is None
    assert removed["program"]["items"][0]["activity"] is not None
    # Aucun outil de recherche n'est nécessaire pour une suppression.
    assert [result["tool"] for result in removed["tool_results"]] == [
        "calculate_trip_budget"
    ]

    invalid = run_agent("Change l'hôtel du jour 9", **kwargs)
    assert invalid["clarification_needed"] is True
    assert invalid["clarification_reason"] == "modification_day_out_of_range"
    assert "1 et 3" in invalid["response"]


def test_delete_conversation_checkpoints_removes_thread_data(fake_tools):
    _, factory = _make_environment()
    saver = _saver(factory)
    thread_id = conversation_thread_id(user_id=4, conversation_id=8)

    run_agent(
        PLANNING_QUERY,
        thread_id=thread_id,
        checkpointer=saver,
        user_id=4,
        conversation_id=8,
        use_llm=False,
    )
    with factory() as session:
        assert session.scalar(
            select(func.count())
            .select_from(AgentCheckpointRecord)
            .where(AgentCheckpointRecord.thread_id == thread_id)
        ) > 0

    delete_conversation_checkpoints(saver, user_id=4, conversation_id=8)

    assert not has_checkpoint(saver, user_id=4, conversation_id=8)
    with factory() as session:
        assert session.scalar(
            select(func.count())
            .select_from(AgentCheckpointRecord)
            .where(AgentCheckpointRecord.thread_id == thread_id)
        ) == 0
        assert session.scalar(
            select(func.count())
            .select_from(AgentCheckpointBlobRecord)
            .where(AgentCheckpointBlobRecord.thread_id == thread_id)
        ) == 0
        assert session.scalar(
            select(func.count())
            .select_from(AgentCheckpointWriteRecord)
            .where(AgentCheckpointWriteRecord.thread_id == thread_id)
        ) == 0
