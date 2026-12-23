#!/usr/bin/env python3
"""Migration idempotente des données SQLite vers PostgreSQL.

Le schéma cible est créé depuis les modèles SQLAlchemy (`Base.metadata`).
Les données SQLite sont ensuite copiées table par table en respectant l'ordre
des clés étrangères, avec conservation des identifiants, des dates, des JSON,
des octets et des valeurs NULL. Les lignes déjà présentes sont ignorées grâce
à `ON CONFLICT DO NOTHING`, ce qui rend le script relançable sans doublon.
Les séquences PostgreSQL sont réalignées sur le maximum des identifiants.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine, make_url

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database.models import Base
from backend.database.session import (
    build_database_url,
    create_engine_for_url,
)

# Ordre explicite respectant les dépendances de clés étrangères.
TABLE_ORDER = (
    "places",
    "users",
    "user_sessions",
    "user_history",
    "conversations",
    "conversation_messages",
    "agent_checkpoints",
    "agent_checkpoint_blobs",
    "agent_checkpoint_writes",
)


@dataclass
class TableStats:
    """Récapitulatif de migration pour une table."""

    table: str
    read: int = 0
    inserted: int = 0
    skipped: int = 0
    errors: int = 0
    simulated: int = 0
    note: str = ""


def _quote_sqlite(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _convert_value(column: Any, value: Any) -> Any:
    """Convertit une valeur SQLite vers le type Python attendu par PostgreSQL."""
    if value is None:
        return None

    column_type = column.type
    if isinstance(column_type, JSON):
        if isinstance(value, (bytes, bytearray)):
            value = value.decode("utf-8")
        if isinstance(value, str):
            return json.loads(value)
        return value
    if isinstance(column_type, DateTime):
        if isinstance(value, datetime):
            parsed = value
        else:
            raw = str(value).strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(UTC).replace(tzinfo=None)
        return parsed
    if isinstance(column_type, LargeBinary):
        return bytes(value)
    if isinstance(column_type, Boolean):
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "t", "yes", "y", "on"}
        return bool(value)
    if isinstance(column_type, (Integer, BigInteger)):
        return int(value)
    if isinstance(column_type, Float):
        return float(value)
    if isinstance(column_type, (String, Text)):
        return str(value)
    return value


def _source_columns(sqlite_conn: sqlite3.Connection, table_name: str) -> list[str]:
    rows = sqlite_conn.execute(
        f"PRAGMA table_info({_quote_sqlite(table_name)})"
    ).fetchall()
    return [str(row[1]) for row in rows]


def _read_sqlite_rows(
    sqlite_conn: sqlite3.Connection,
    table: Any,
) -> list[dict[str, Any]]:
    """Lit les lignes SQLite d'une table et convertit les valeurs."""
    source_columns = _source_columns(sqlite_conn, table.name)
    if not source_columns:
        raise RuntimeError(f"Table SQLite introuvable : {table.name}")

    target_columns = [column.name for column in table.columns]
    missing = [name for name in target_columns if name not in source_columns]
    if missing:
        raise RuntimeError(
            f"Colonnes absentes de SQLite pour {table.name} : {', '.join(missing)}"
        )

    columns = [column for column in table.columns if column.name in source_columns]
    column_sql = ", ".join(_quote_sqlite(column.name) for column in columns)
    order_columns = [column.name for column in table.primary_key.columns] or [
        columns[0].name
    ]
    order_sql = ", ".join(_quote_sqlite(name) for name in order_columns)
    query = f"SELECT {column_sql} FROM {_quote_sqlite(table.name)} ORDER BY {order_sql}"

    rows: list[dict[str, Any]] = []
    for raw_row in sqlite_conn.execute(query):
        converted: dict[str, Any] = {}
        for index, column in enumerate(columns):
            converted[column.name] = _convert_value(column, raw_row[index])
        rows.append(converted)
    return rows


def _target_existing_ids(
    conn: Connection,
    table: Any,
    rows: list[dict[str, Any]],
) -> set[int]:
    """Retourne les identifiants déjà présents côté PostgreSQL."""
    if not rows or not inspect(conn).has_table(table.name, schema="public"):
        return set()
    ids = [int(row["id"]) for row in rows if row.get("id") is not None]
    if not ids:
        return set()
    result = conn.execute(select(table.c.id).where(table.c.id.in_(ids))).scalars()
    return {int(value) for value in result}


def _insert_rows(
    conn: Connection,
    table: Any,
    rows: list[dict[str, Any]],
    *,
    batch_size: int,
) -> tuple[int, int]:
    """Insère les lignes par lots et retourne (insérées, ignorées)."""
    inserted = 0
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        statement = (
            pg_insert(table)
            .values(batch)
            .on_conflict_do_nothing()
            .returning(table.c.id)
        )
        inserted += len(conn.execute(statement).all())
    return inserted, len(rows) - inserted


def _reset_sequence(conn: Connection, table: Any) -> None:
    """Réaligne la séquence PostgreSQL d'une table sur MAX(id)."""
    qualified_name = f"public.{table.name}"
    sequence = conn.execute(
        text("SELECT pg_get_serial_sequence(:table_name, 'id')"),
        {"table_name": qualified_name},
    ).scalar()
    if not sequence:
        return

    max_id = conn.execute(select(func.max(table.c.id))).scalar()
    if max_id is None:
        conn.execute(
            text("SELECT setval(CAST(:sequence AS regclass), 1, false)"),
            {"sequence": sequence},
        )
        return
    conn.execute(
        text("SELECT setval(CAST(:sequence AS regclass), :max_id, true)"),
        {"sequence": sequence, "max_id": int(max_id)},
    )


def _ordered_tables() -> list[Any]:
    tables_by_name = {table.name: table for table in Base.metadata.sorted_tables}
    missing = [name for name in TABLE_ORDER if name not in tables_by_name]
    if missing:
        raise RuntimeError(
            f"Tables absentes des modèles SQLAlchemy : {', '.join(missing)}"
        )
    ordered = [tables_by_name[name] for name in TABLE_ORDER]
    extras = [
        table for name, table in tables_by_name.items() if name not in TABLE_ORDER
    ]
    return ordered + extras


def _print_summary(stats: list[TableStats], *, dry_run: bool) -> None:
    if dry_run:
        print(
            f"{'Table':<28} {'lues':>7} {'insérées':>9} "
            f"{'ignorées':>9} {'à insérer':>10} {'erreurs':>8}"
        )
        print("-" * 77)
    else:
        print(
            f"{'Table':<28} {'lues':>7} {'insérées':>9} {'ignorées':>9} {'erreurs':>8}"
        )
        print("-" * 67)

    for item in stats:
        if dry_run:
            print(
                f"{item.table:<28} {item.read:>7} {item.inserted:>9} "
                f"{item.skipped:>9} {item.simulated:>10} {item.errors:>8}"
            )
        else:
            print(
                f"{item.table:<28} {item.read:>7} {item.inserted:>9} "
                f"{item.skipped:>9} {item.errors:>8}"
            )
        if item.note:
            print(f"  ! {item.note}")

    print("-" * (77 if dry_run else 67))
    print(
        f"{'TOTAL':<28} {sum(i.read for i in stats):>7} "
        f"{sum(i.inserted for i in stats):>9} "
        f"{sum(i.skipped for i in stats):>9} "
        + (f"{sum(i.simulated for i in stats):>10} " if dry_run else "")
        + f"{sum(i.errors for i in stats):>8}"
    )


def migrate(
    sqlite_path: Path,
    target_url: str,
    *,
    dry_run: bool = False,
    batch_size: int = 500,
) -> tuple[list[TableStats], bool]:
    """Exécute la migration et retourne (récapitulatif, succès)."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"Base SQLite introuvable : {sqlite_path}")

    parsed_url = make_url(target_url)
    if not parsed_url.drivername.startswith("postgresql"):
        raise ValueError(
            "La cible de migration doit être une URL PostgreSQL "
            f"(reçu : {parsed_url.drivername})."
        )

    tables = _ordered_tables()
    stats = [TableStats(table=table.name) for table in tables]

    sqlite_conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    # Une transaction de lecture gèle un instantané cohérent de toutes les
    # tables SQLite pendant la migration (aucun mélange entre deux snapshots).
    sqlite_conn.execute("PRAGMA busy_timeout = 5000")
    sqlite_conn.execute("BEGIN")
    target_engine: Engine = create_engine_for_url(target_url)
    success = True

    try:
        if dry_run:
            with target_engine.connect() as conn:
                for table, item in zip(tables, stats, strict=True):
                    try:
                        rows = _read_sqlite_rows(sqlite_conn, table)
                        item.read = len(rows)
                        existing_ids = _target_existing_ids(conn, table, rows)
                        item.skipped = sum(
                            1
                            for row in rows
                            if row.get("id") is not None
                            and int(row["id"]) in existing_ids
                        )
                        item.simulated = item.read - item.skipped
                    except Exception as exc:  # noqa: BLE001 - récapitulatif
                        item.errors += 1
                        item.note = str(exc)
                        success = False
                        break
        else:
            current_item: TableStats | None = None
            try:
                with target_engine.begin() as conn:
                    Base.metadata.create_all(bind=conn)
                    for table, item in zip(tables, stats, strict=True):
                        current_item = item
                        rows = _read_sqlite_rows(sqlite_conn, table)
                        item.read = len(rows)
                        item.inserted, item.skipped = _insert_rows(
                            conn, table, rows, batch_size=batch_size
                        )
                        _reset_sequence(conn, table)
            except Exception as exc:  # noqa: BLE001 - récapitulatif
                target_item = current_item or stats[0]
                target_item.errors += 1
                target_item.note = str(exc)
                success = False
    finally:
        try:
            sqlite_conn.rollback()
        finally:
            sqlite_conn.close()
        target_engine.dispose()

    return stats, success


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Migre les données SQLite vers PostgreSQL sans dupliquer les "
            "lignes déjà présentes."
        )
    )
    parser.add_argument(
        "--sqlite",
        type=Path,
        default=PROJECT_ROOT / "data" / "smart_tourism.db",
        help="Chemin de la base SQLite source.",
    )
    parser.add_argument(
        "--target-url",
        default=None,
        help=(
            "URL SQLAlchemy PostgreSQL cible "
            "(par défaut : DATABASE_URL ou configuration .env)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Simule la migration sans créer de schéma, sans écrire ni "
            "modifier les séquences."
        ),
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Nombre de lignes par lot d'insertion (défaut : 500).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.batch_size <= 0:
        print("--batch-size doit être strictement positif.", file=sys.stderr)
        return 2

    sqlite_path = args.sqlite
    if not sqlite_path.is_absolute():
        sqlite_path = (PROJECT_ROOT / sqlite_path).resolve()

    target_url = args.target_url or build_database_url()
    print(
        f"Migration SQLite -> PostgreSQL"
        f"{' (DRY-RUN, aucune écriture)' if args.dry_run else ''}"
    )
    print(f"Source : {sqlite_path}")
    parsed = make_url(target_url)
    print(
        "Cible  : "
        f"{parsed.drivername}://{parsed.username or ''}@"
        f"{parsed.host or ''}:{parsed.port or ''}/{parsed.database or ''}"
    )

    try:
        stats, success = migrate(
            sqlite_path,
            target_url,
            dry_run=args.dry_run,
            batch_size=args.batch_size,
        )
    except Exception as exc:  # noqa: BLE001 - message CLI lisible
        print(f"Erreur de migration : {exc}", file=sys.stderr)
        return 1

    _print_summary(stats, dry_run=args.dry_run)
    if not success:
        print("Migration échouée : transaction annulée.", file=sys.stderr)
        return 1
    if args.dry_run:
        print("Dry-run terminé : aucune donnée n'a été écrite.")
    else:
        print("Migration terminée avec succès.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
