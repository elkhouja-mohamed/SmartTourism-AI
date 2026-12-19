"""Interface en ligne de commande de collecte et de consultation.

Exemples :
    python -m tools.cli init-db
    python -m tools.cli collect --city Marrakech --limit 50
    python -m tools.cli list --city Marrakech --limit 20
"""

import argparse
import json

from sqlalchemy.orm import Session, sessionmaker

from backend.database.repository import count_places, list_places
from backend.database.session import (
    build_session_factory,
    get_session_factory,
    init_db,
    session_scope,
)
from tools.pipeline import collect_and_store


def _session_factory(database_url: str | None) -> sessionmaker[Session]:
    if database_url:
        return build_session_factory(database_url)
    return get_session_factory()


def _cmd_init_db(args: argparse.Namespace) -> int:
    factory = _session_factory(args.database_url)
    bind = getattr(factory, "kw", {}).get("bind")
    init_db(bind)
    print("Base de données initialisée (table 'places').")
    return 0


def _cmd_collect(args: argparse.Namespace) -> int:
    report = collect_and_store(
        args.city,
        limit=args.limit,
        radius_meters=args.radius,
        session_factory=_session_factory(args.database_url),
        export_files=not args.no_export,
    )
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    factory = _session_factory(args.database_url)
    with session_scope(factory) as session:
        records = list_places(
            session,
            city=args.city,
            category=args.category,
            limit=args.limit,
        )
        total = count_places(session, city=args.city)
        payload = {
            "total": total,
            "returned": len(records),
            "places": [
                {
                    "name": record.name,
                    "category": record.category,
                    "city": record.city,
                    "latitude": record.latitude,
                    "longitude": record.longitude,
                }
                for record in records
            ],
        }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construit le parseur d'arguments de la CLI."""
    parser = argparse.ArgumentParser(
        description="Collecte et consultation des données touristiques locales."
    )
    parser.add_argument(
        "--database-url",
        help="URL SQLAlchemy (par défaut : configuration .env).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init-db", help="Crée les tables locales.")
    init_parser.set_defaults(func=_cmd_init_db)

    collect_parser = subparsers.add_parser(
        "collect", help="Collecte les lieux d'une ville et les enregistre."
    )
    collect_parser.add_argument("--city", required=True, help="Nom de la ville.")
    collect_parser.add_argument(
        "--limit", type=int, default=50, help="Nombre maximal de lieux."
    )
    collect_parser.add_argument(
        "--radius", type=int, default=None, help="Rayon de recherche en mètres."
    )
    collect_parser.add_argument(
        "--no-export",
        action="store_true",
        help="N'écrit pas les fichiers JSON dans data/.",
    )
    collect_parser.set_defaults(func=_cmd_collect)

    list_parser = subparsers.add_parser("list", help="Liste les lieux enregistrés.")
    list_parser.add_argument("--city", default=None, help="Filtrer par ville.")
    list_parser.add_argument("--category", default=None, help="Filtrer par catégorie.")
    list_parser.add_argument(
        "--limit", type=int, default=50, help="Nombre maximal de lieux."
    )
    list_parser.set_defaults(func=_cmd_list)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée de la CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
