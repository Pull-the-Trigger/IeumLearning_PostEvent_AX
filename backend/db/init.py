"""빈 DB 만들기: 모든 표 + 세팅값(기존 회사 기록). 업무 데이터는 이후 화면 업로드로 채웁니다.

실행 (저장소 루트에서):
    python -m backend.db.init --db <새 DB 경로> [--seed-dir <세팅값 폴더>]

세팅값
  contents      03_*.xlsx (발행글목록)
  interactions  04_*.xlsx (후속연락기록). 행사·명단이 아직 없어 원본 값(행사 ID·이름·회사)만 저장하고,
                행사 등록·참석 명단 업로드 때 연결 (backend/db/event_data.py link_interactions)
  newsletters   지난 호 (backend/app/newsletters.py)
그 밖의 표(행사·참가자·설문·감사 메일 초안 등)는 비어 있습니다.

세팅값 폴더: --seed-dir → 환경변수·.env 의 SEED_DIR → data/raw. 상대 경로는 저장소 루트 기준.
이미 데이터가 있는 DB 는 건드리지 않고 끝냅니다. 임시 파일에 만든 뒤 옮기므로 실패하면 아무것도 남지 않습니다.
--db 는 기본값이 없습니다 (DB_PATH 를 실수로 덮지 않도록).
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path

from backend.db import event_data as ed
from backend.db.conn import ROOT, connect, read_env

DEFAULT_SEED_DIR = ROOT / "data" / "raw"
SEED_FILES = {"contents": "03_*.xlsx", "interactions": "04_*.xlsx"}


class InitError(Exception):
    pass


def seed_dir(value=None):
    p = Path(value or read_env("SEED_DIR") or DEFAULT_SEED_DIR).expanduser()
    return p if p.is_absolute() else ROOT / p


def seed_file(folder, pattern):
    found = sorted(folder.glob(pattern))
    if len(found) != 1:
        raise InitError(f"{folder} 에 {pattern} 파일이 {len(found)}개예요. 1개여야 해요.")
    return found[0]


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


def build(con, folder):
    con.executescript(ed.SCHEMA_PATH.read_text(encoding="utf-8"))
    ed.ensure_schema(con)   # 지난 호 뉴스레터 포함
    for table, read, save in (("contents", ed.content_rows, ed.upsert_contents),
                              ("interactions", ed.interaction_rows, ed.upsert_interactions)):
        path = seed_file(folder, SEED_FILES[table])
        rows, _ = read(path, path.name)
        if not rows:
            raise InitError(f"{path.name} 에서 읽은 행이 없어요.")
        save(con, rows)
    con.commit()


def init_db(path, folder):
    """path 에 새 DB 를 만듦. 돌려주는 값: {표 이름: 행 수}."""
    path = Path(path).expanduser().resolve()
    if path.exists() and has_data(path):
        raise InitError(f"이미 데이터가 있는 DB 예요: {path}\n덮어쓰지 않았어요. 새 경로를 지정해 주세요.")
    if not folder.is_dir():
        raise InitError(f"세팅값 폴더가 없어요: {folder}")
    tmp = path.with_name(path.name + ".init-tmp")
    tmp.unlink(missing_ok=True)
    try:
        con = connect(tmp)
        try:
            build(con, folder)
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
    ap = argparse.ArgumentParser(description="빈 DB + 세팅값 만들기")
    ap.add_argument("--db", required=True, help="만들 DB 파일 경로")
    ap.add_argument("--seed-dir", help="세팅값 폴더 (기본 SEED_DIR 또는 data/raw)")
    a = ap.parse_args(argv)
    folder = seed_dir(a.seed_dir)
    try:
        counts = init_db(a.db, folder)
    except InitError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    print(f"새 DB: {Path(a.db).expanduser().resolve()}")
    print(f"세팅값 폴더: {folder}")
    for table, n in counts.items():
        if n:
            print(f"  {table:<14}{n:>5}")
    print(f"  나머지 {sum(not n for n in counts.values())}개 표는 비어 있어요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
