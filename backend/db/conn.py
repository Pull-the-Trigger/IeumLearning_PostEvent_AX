"""SQLite 연결.

DB 파일 위치는 환경변수 → 루트 .env 의 DB_PATH 순서로 찾고, 없으면 data/processed/ieum.db.
상대 경로는 저장소 루트 기준입니다. 연결할 때마다 외래 키를 켭니다.

기준일: today()/now() 는 DEMO_TODAY(YYYY-MM-DD, 시연용)가 있으면 그 날짜, 없으면 실제 오늘 (Asia/Seoul).
다른 코드에서: from backend.db.conn import today, now
"""
import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = ROOT / ".env"
DEFAULT_DB_PATH = ROOT / "data" / "processed" / "ieum.db"
TZ = ZoneInfo("Asia/Seoul")


def read_env(name, prefer_file=False):
    """환경변수 → .env 순서로 찾음. 없거나 빈 값이면 None."""
    def from_file():
        if not ENV_PATH.exists():
            return None
        for line in ENV_PATH.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip('"').strip("'") or None
        return None

    if prefer_file:
        return from_file() or os.environ.get(name)
    if os.environ.get(name):
        return os.environ[name]
    return from_file()


def demo_today():
    """DEMO_TODAY 날짜 (date). 없거나 비면 None, 형식이 틀리면 ValueError."""
    value = read_env("DEMO_TODAY")
    if not value:
        return None
    try:
        if len(value) != 10:
            raise ValueError
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(
            f"DEMO_TODAY 형식이 틀렸습니다: {value!r}. "
            "YYYY-MM-DD 로 적거나 비워 두세요 (예: DEMO_TODAY=2026-07-09)."
        ) from None


def today():
    """기준일 (date). DEMO_TODAY 가 있으면 그 날짜, 없으면 실제 오늘 (Asia/Seoul)."""
    return demo_today() or datetime.now(TZ).date()


def now():
    """기준 시각 (Asia/Seoul, tz 포함). 날짜는 today(), 시·분·초는 실제 현재 시각."""
    return datetime.combine(today(), datetime.now(TZ).timetz())


def db_path():
    value = read_env("DB_PATH")
    if not value:
        return DEFAULT_DB_PATH
    p = Path(value).expanduser()
    return p if p.is_absolute() else ROOT / p


def seed_if_missing():
    """배포 첫 실행용: SEED_DB_PATH 가 있고 DB_PATH 파일이 아직 없을 때만 시드 DB 를 복사. 복사했으면 True.
    SEED_DB_PATH 가 없으면(로컬·테스트) 아무것도 안 함. 이미 DB 가 있으면 건드리지 않음 (재배포해도 볼륨 데이터 유지)."""
    value = read_env("SEED_DB_PATH")
    target = db_path()
    if not value or target.exists():
        return False
    seed = Path(value).expanduser()
    seed = seed if seed.is_absolute() else ROOT / seed
    if not seed.exists():
        raise FileNotFoundError(f"SEED_DB_PATH 파일이 없습니다: {seed}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".seed-tmp")
    with sqlite3.connect(f"file:{seed}?mode=ro", uri=True) as s, sqlite3.connect(tmp) as d:
        s.backup(d)
    s.close()
    d.close()
    tmp.replace(target)
    return True


def body_hash(subject, body):
    """메일 초안 승인 확인용 값 sha256(subject + "\n" + body). 제목만 바뀌어도 달라짐 → 다시 승인."""
    return hashlib.sha256(f"{subject or ''}\n{body or ''}".encode("utf-8")).hexdigest()


def connect(path=None):
    """DB에 연결. 행은 sqlite3.Row(열 이름으로 꺼낼 수 있음)로 돌려줌."""
    path = Path(path) if path else db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con
