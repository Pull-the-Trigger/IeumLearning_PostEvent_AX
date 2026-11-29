from __future__ import annotations

import argparse
import json

from .topic_analysis import analyze


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze and persist Q4/Q5 survey topics")
    parser.add_argument("--event", action="append", dest="events")
    parser.add_argument("--db", help="SQLite path for an isolated test database")
    parser.add_argument("--dry-run", action="store_true", help="estimate work without calling the LLM")
    args = parser.parse_args()
    print(json.dumps(analyze(db_path=args.db, event_ids=args.events, dry_run=args.dry_run), ensure_ascii=False))


if __name__ == "__main__":
    main()
