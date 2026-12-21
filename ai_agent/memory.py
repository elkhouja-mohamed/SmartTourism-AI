"""Mémoire conversationnelle persistante de l'agent (checkpoints LangGraph).

Chaque conversation possède un `thread_id` déterministe dérivé de l'utilisateur
et de la conversation. Les checkpoints, blobs d'état et écritures intermédiaires
sont stockés dans la base SQLAlchemy de l'application (SQLite ou PostgreSQL),
ce qui permet de retrouver le contexte après reconnexion ou redémarrage.

L'implémentation suit l'interface `BaseCheckpointSaver` de LangGraph et réutilise
le sérialiseur officiel (`self.serde`) afin de rester compatible avec les mises à
jour de LangGraph sans dépendre de paquets de checkpoint externes.
"""

from __future__ import annotations

import random
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from weakref import WeakKeyDictionary

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ai_agent.state import Intent
from backend.database.models import (
    AgentCheckpointBlobRecord,
    AgentCheckpointRecord,
    AgentCheckpointWriteRecord,
)
from backend.database.session import get_session_factory


def conversation_thread_id(user_id: int, conversation_id: int) -> str:
    """Retourne l'identifiant de thread LangGraph d'une conversation.

    Le préfixe utilisateur garantit l'isolation : un thread ne peut jamais être
    partagé entre deux comptes, même si les identifiants de conversation se
    ressemblent.
    """
    return f"user:{int(user_id)}:conversation:{int(conversation_id)}"


class SQLAlchemyCheckpointSaver(BaseCheckpointSaver[str]):
    """Checkpointer LangGraph persistant dans les tables SQL de l'application."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        serde: SerializerProtocol | None = None,
    ) -> None:
        if serde is None:
            serde = JsonPlusSerializer(
                allowed_msgpack_modules=[Intent],
            )
        super().__init__(serde=serde)
        self._session_factory = session_factory
        # LangGraph peut exécuter plusieurs nœuds en parallèle ; SQLite ne
        # supporte pas les écritures concurrentes sur une même connexion.
        self._lock = threading.RLock()

    @contextmanager
    def _session(self) -> Iterator[Session]:
        factory = self._session_factory or get_session_factory()
        with self._lock:
            session = factory()
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()

    def get_next_version(self, current: str | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(str(current).split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032.0f}.{next_h:016f}"

    def _load_blobs(
        self,
        session: Session,
        thread_id: str,
        checkpoint_ns: str,
        versions: ChannelVersions,
    ) -> dict[str, Any]:
        rows = session.scalars(
            select(AgentCheckpointBlobRecord).where(
                AgentCheckpointBlobRecord.thread_id == thread_id,
                AgentCheckpointBlobRecord.checkpoint_ns == checkpoint_ns,
            )
        ).all()
        lookup = {
            (row.channel, row.version): (row.value_type, bytes(row.value))
            for row in rows
        }
        values: dict[str, Any] = {}
        for channel, version in versions.items():
            blob = lookup.get((channel, str(version)))
            if blob is None or blob[0] == "empty":
                continue
            values[channel] = self.serde.loads_typed(blob)
        return values

    def _pending_writes(
        self,
        session: Session,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        rows = session.scalars(
            select(AgentCheckpointWriteRecord).where(
                AgentCheckpointWriteRecord.thread_id == thread_id,
                AgentCheckpointWriteRecord.checkpoint_ns == checkpoint_ns,
                AgentCheckpointWriteRecord.checkpoint_id == checkpoint_id,
            )
        ).all()
        ordered = sorted(
            rows,
            key=lambda row: writes_sort_key(row.task_path, row.task_id, row.idx),
        )
        return [
            (
                row.task_id,
                row.channel,
                self.serde.loads_typed((row.value_type, bytes(row.value))),
            )
            for row in ordered
        ]

    def _to_tuple(
        self,
        session: Session,
        row: AgentCheckpointRecord,
        *,
        explicit_checkpoint_id: bool,
    ) -> CheckpointTuple:
        checkpoint = self.serde.loads_typed(
            (row.checkpoint_type, bytes(row.checkpoint))
        )
        checkpoint = {
            **checkpoint,
            "channel_values": self._load_blobs(
                session,
                row.thread_id,
                row.checkpoint_ns,
                checkpoint.get("channel_versions", {}) or {},
            ),
        }
        metadata = self.serde.loads_typed(
            (row.metadata_type, bytes(row.metadata_blob))
        )
        config: RunnableConfig = {
            "configurable": {
                "thread_id": row.thread_id,
                "checkpoint_ns": row.checkpoint_ns,
                "checkpoint_id": row.checkpoint_id,
            }
        }
        parent_config = (
            {
                "configurable": {
                    "thread_id": row.thread_id,
                    "checkpoint_ns": row.checkpoint_ns,
                    "checkpoint_id": row.parent_checkpoint_id,
                }
            }
            if row.parent_checkpoint_id
            else None
        )
        return CheckpointTuple(
            config=config,
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=self._pending_writes(
                session,
                row.thread_id,
                row.checkpoint_ns,
                row.checkpoint_id,
            ),
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = get_checkpoint_id(config)

        with self._session() as session:
            statement = select(AgentCheckpointRecord).where(
                AgentCheckpointRecord.thread_id == thread_id,
                AgentCheckpointRecord.checkpoint_ns == checkpoint_ns,
            )
            if checkpoint_id:
                statement = statement.where(
                    AgentCheckpointRecord.checkpoint_id == checkpoint_id
                )
            else:
                statement = statement.order_by(
                    AgentCheckpointRecord.checkpoint_id.desc()
                ).limit(1)
            row = session.scalar(statement)
            if row is None:
                return None
            return self._to_tuple(
                session,
                row,
                explicit_checkpoint_id=bool(checkpoint_id),
            )

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        with self._session() as session:
            statement = select(AgentCheckpointRecord)
            if config:
                thread_id = config["configurable"]["thread_id"]
                statement = statement.where(
                    AgentCheckpointRecord.thread_id == thread_id
                )
                checkpoint_ns = config["configurable"].get("checkpoint_ns")
                if checkpoint_ns is not None:
                    statement = statement.where(
                        AgentCheckpointRecord.checkpoint_ns == checkpoint_ns
                    )
                checkpoint_id = get_checkpoint_id(config)
                if checkpoint_id:
                    statement = statement.where(
                        AgentCheckpointRecord.checkpoint_id == checkpoint_id
                    )
            statement = statement.order_by(
                AgentCheckpointRecord.checkpoint_id.desc()
            )
            before_checkpoint_id = (
                get_checkpoint_id(before) if before else None
            )
            remaining = limit
            rows = list(session.scalars(statement).all())
            results: list[CheckpointTuple] = []
            for row in rows:
                if (
                    before_checkpoint_id
                    and row.checkpoint_id >= before_checkpoint_id
                ):
                    continue
                if filter:
                    metadata = self.serde.loads_typed(
                        (row.metadata_type, bytes(row.metadata_blob))
                    )
                    if not all(
                        metadata.get(key) == value
                        for key, value in filter.items()
                    ):
                        continue
                if remaining is not None and remaining <= 0:
                    break
                if remaining is not None:
                    remaining -= 1
                results.append(
                    self._to_tuple(
                        session,
                        row,
                        explicit_checkpoint_id=bool(config),
                    )
                )
            return iter(results)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        parent_checkpoint_id = config["configurable"].get("checkpoint_id")
        checkpoint_copy = dict(checkpoint)
        values: dict[str, Any] = checkpoint_copy.pop("channel_values", {})  # type: ignore[assignment]
        checkpoint_id = str(checkpoint["id"])

        checkpoint_type, checkpoint_bytes = self.serde.dumps_typed(checkpoint_copy)
        metadata_type, metadata_bytes = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )

        with self._session() as session:
            existing = session.scalar(
                select(AgentCheckpointRecord).where(
                    AgentCheckpointRecord.thread_id == thread_id,
                    AgentCheckpointRecord.checkpoint_ns == checkpoint_ns,
                    AgentCheckpointRecord.checkpoint_id == checkpoint_id,
                )
            )
            if existing is None:
                existing = AgentCheckpointRecord(
                    thread_id=thread_id,
                    checkpoint_ns=checkpoint_ns,
                    checkpoint_id=checkpoint_id,
                )
                session.add(existing)
            existing.parent_checkpoint_id = parent_checkpoint_id
            existing.checkpoint_type = checkpoint_type
            existing.checkpoint = checkpoint_bytes
            existing.metadata_type = metadata_type
            existing.metadata_blob = metadata_bytes

            for channel, version in new_versions.items():
                version_text = str(version)
                blob = session.scalar(
                    select(AgentCheckpointBlobRecord).where(
                        AgentCheckpointBlobRecord.thread_id == thread_id,
                        AgentCheckpointBlobRecord.checkpoint_ns == checkpoint_ns,
                        AgentCheckpointBlobRecord.channel == channel,
                        AgentCheckpointBlobRecord.version == version_text,
                    )
                )
                if blob is None:
                    blob = AgentCheckpointBlobRecord(
                        thread_id=thread_id,
                        checkpoint_ns=checkpoint_ns,
                        channel=channel,
                        version=version_text,
                    )
                    session.add(blob)
                if channel in values:
                    value_type, value_bytes = self.serde.dumps_typed(
                        values[channel]
                    )
                else:
                    value_type, value_bytes = "empty", b""
                blob.value_type = value_type
                blob.value = value_bytes

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = str(config["configurable"]["checkpoint_id"])

        with self._session() as session:
            for idx, (channel, value) in enumerate(writes):
                inner_idx = WRITES_IDX_MAP.get(channel, idx)
                existing = session.scalar(
                    select(AgentCheckpointWriteRecord).where(
                        AgentCheckpointWriteRecord.thread_id == thread_id,
                        AgentCheckpointWriteRecord.checkpoint_ns == checkpoint_ns,
                        AgentCheckpointWriteRecord.checkpoint_id == checkpoint_id,
                        AgentCheckpointWriteRecord.task_id == task_id,
                        AgentCheckpointWriteRecord.idx == inner_idx,
                    )
                )
                if existing is not None and inner_idx >= 0:
                    continue
                value_type, value_bytes = self.serde.dumps_typed(value)
                if existing is None:
                    existing = AgentCheckpointWriteRecord(
                        thread_id=thread_id,
                        checkpoint_ns=checkpoint_ns,
                        checkpoint_id=checkpoint_id,
                        task_id=task_id,
                        idx=inner_idx,
                    )
                    session.add(existing)
                existing.task_path = task_path
                existing.channel = channel
                existing.value_type = value_type
                existing.value = value_bytes

    def delete_thread(self, thread_id: str) -> None:
        with self._session() as session:
            session.execute(
                delete(AgentCheckpointWriteRecord).where(
                    AgentCheckpointWriteRecord.thread_id == thread_id
                )
            )
            session.execute(
                delete(AgentCheckpointBlobRecord).where(
                    AgentCheckpointBlobRecord.thread_id == thread_id
                )
            )
            session.execute(
                delete(AgentCheckpointRecord).where(
                    AgentCheckpointRecord.thread_id == thread_id
                )
            )

    async def aget_tuple(
        self, config: RunnableConfig
    ) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        for item in self.list(
            config,
            filter=filter,
            before=before,
            limit=limit,
        ):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        return self.delete_thread(thread_id)


_CHECKPOINTERS: WeakKeyDictionary[Any, SQLAlchemyCheckpointSaver] = (
    WeakKeyDictionary()
)


def get_checkpointer_for_bind(bind: Any) -> SQLAlchemyCheckpointSaver:
    """Retourne un checkpointer SQLAlchemy partagé pour un moteur de base.

    `bind` peut être un `Engine` SQLAlchemy ou une connexion. Le cache est
    indexé par moteur afin de réutiliser le graphe compilé entre les requêtes.
    """
    engine = getattr(bind, "engine", bind)
    try:
        cached = _CHECKPOINTERS.get(engine)
    except TypeError:
        cached = None
    if cached is not None:
        return cached

    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    saver = SQLAlchemyCheckpointSaver(session_factory=factory)
    try:
        _CHECKPOINTERS[engine] = saver
    except TypeError:
        pass
    return saver


def reset_checkpointer_cache() -> None:
    """Vide le cache local des checkpointers (utile pour les tests)."""
    _CHECKPOINTERS.clear()


def thread_config(
    *,
    user_id: int,
    conversation_id: int,
    **extra: Any,
) -> RunnableConfig:
    """Construit la configuration LangGraph d'une conversation utilisateur.

    Le ``thread_id`` inclut l'identifiant utilisateur : deux comptes ne peuvent
    jamais partager un même thread, même avec des identifiants de conversation
    identiques.
    """
    return {
        "configurable": {
            "thread_id": conversation_thread_id(user_id, conversation_id),
            **extra,
        }
    }


def has_checkpoint(
    checkpointer: BaseCheckpointSaver,
    *,
    user_id: int,
    conversation_id: int,
) -> bool:
    """Indique si un checkpoint existe pour cette conversation."""
    config = thread_config(user_id=user_id, conversation_id=conversation_id)
    return checkpointer.get_tuple(config) is not None


def delete_conversation_checkpoints(
    checkpointer: SQLAlchemyCheckpointSaver | None,
    *,
    user_id: int,
    conversation_id: int,
) -> None:
    """Supprime tous les checkpoints d'une conversation ``thread_id``."""
    if checkpointer is None:
        return
    checkpointer.delete_thread(conversation_thread_id(user_id, conversation_id))
