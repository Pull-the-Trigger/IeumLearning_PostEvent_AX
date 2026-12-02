"""빈 DB 만들기: 모든 표 + 지난 호 뉴스레터. 업무 데이터는 이후 화면 업로드로 채웁니다.

실행 (저장소 루트에서):
    python -m backend.db.init --db <새 DB 경로>

들어가는 것은 지난 호 뉴스레터(backend/app/newsletters.py) 뿐입니다. 행사(00)·참석 명단(01)·설문(02)·발행 글(03)·
후속 연락 기록(04)·감사 메일 초안 등은 모두 비어 있고, 실무와 같게 화면(업로드 API)으로 넣습니다
(기준본 만들기: backend/db/build_base.py). 엑셀 파일은 필요 없습니다.
이미 데이터가 있는 DB 는 건드리지 않고 끝냅니다. 임시 파일에 만든 뒤 옮기므로 실패하면 아무것도 남지 않습니다.
--db 는 기본값이 없습니다 (DB_PATH 를 실수로 덮지 않도록).
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

from backend.db import event_data as ed
from backend.db.conn import connect


class InitError(Exception):
    pass


def has_data(path):
    """어느 표든 행이 1개라도 있으면 True. SQLite 파일이 아니면 InitError."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return any(con.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone() for t in tables)
    except sqlite3.DatabaseError as e:
        raise InitError(f"{path} 는 SQLite DB 가 아니에요: {e}") from e
    finally:
        con.close()


def build(con):
    con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
    ed.ensure_schema(con)   # 지난 호 뉴스레터 포함
    con.commit()


def init_db(path):
    """path 에 새 DB 를 만듦. 돌려주는 값: {표 이름: 행 수}."""
    path = Path(path).expanduser().resolve()
    if path.exists() and has_data(path):
        raise InitError(f"이미 데이터가 있는 DB 예요: {path}\n덮어쓰지 않았어요. 새 경로를 지정해 주세요.")
    tmp = path.with_name(path.name + ".init-tmp")
    tmp.unlink(missing_ok=True)
    try:
        con = connect(tmp)
        try:
            build(con)
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        finally:
            con.close()
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description="빈 DB 만들기 (지난 호 뉴스레터만 포함)")
    ap.add_argument("--db", required=True, help="만들 DB 파일 경로")
    a = ap.parse_args(argv)
    try:
        counts = init_db(a.db)
    except InitError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    print(f"새 DB: {Path(a.db).expanduser().resolve()}")
    for table, n in counts.items():
        if n:
            print(f"  {table:<14}{n:>5}")
    print(f"  나머지 {sum(not n for n in counts.values())}개 표는 비어 있어요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
