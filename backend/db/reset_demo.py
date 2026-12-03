"""시연 초기화: 시연 기준 DB(data/processed/ieum_demo_base.db)를 ieum.db 로 되돌리고 기준일을 9/24로 맞춥니다.

    python backend/db/reset_demo.py          # 기준본 → ieum.db, .env DEMO_TODAY=2026-09-24
    python backend/db/reset_demo.py --save   # 지금 ieum.db 를 새 기준본으로 저장 (기준본을 바꿀 때만)

기준본 = 기준일 9/24 상태 (E01~E06 업로드 + 일부 처리한 시연 상태: backend/db/build_demo.py. 업로드만 한 DB 는 build_base.py).
기준일 뒤 날짜 기록(E06 후속 연락, 9/26·9/28 발행 글·설문 응답)은 없습니다.
API 서버를 끈 뒤 실행하고, 끝나면 다시 켜 주세요 (.env 는 서버가 요청마다 읽지만, 깔끔하게 다시 시작하는 것을 권장).
.env 는 DEMO_TODAY 줄만 바꾸고 다른 줄은 그대로 둡니다.
"""
import argparse
import re
import shutil
import sqlite3
import sys

from conn import ENV_PATH, ROOT, db_path

BASE = ROOT / "data" / "processed" / "ieum_demo_base.db"
DEMO_DAY = "2026-09-24"


def copy_db(src, dst):
    """SQLite 백업 API 로 복사 (열린 연결이 있어도 일관된 복사본)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(src) as s, sqlite3.connect(dst) as d:
        s.backup(d)


def set_demo_today(day):
    text = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    line = f"DEMO_TODAY={day}"
    if re.search(r"(?m)^DEMO_TODAY=.*$", text):
        text = re.sub(r"(?m)^DEMO_TODAY=.*$", line, text)
    else:
        text = text + ("" if text.endswith("\n") or not text else "\n") + line + "\n"
    ENV_PATH.write_text(text, encoding="utf-8")


def summary(path):
    con = sqlite3.connect(path)
    try:
        def q(sql):
            return con.execute(sql).fetchone()[0]
        approvals = q("SELECT COUNT(*) FROM mail_approvals")
        uploads = q("SELECT COUNT(*) FROM event_uploads WHERE source = 'upload'")
        connections = q("SELECT COUNT(*) FROM survey_connections")
        surveys = q("SELECT COUNT(*) FROM surveys")
        return f"승인 {approvals} · 화면 업로드 {uploads} · 시트 연결 {connections} · 설문 응답 {surveys}"
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser(description="시연 초기화")
    ap.add_argument("--save", action="store_true", help="지금 ieum.db 를 시연 기준본으로 저장")
    a = ap.parse_args()
    target = db_path()
    if a.save:
        if not target.exists():
            print(f"오류: {target} 가 없습니다.", file=sys.stderr)
            return 1
        copy_db(target, BASE)
        print(f"기준본 저장: {BASE.relative_to(ROOT)} ({summary(BASE)})")
        return 0
    if not BASE.exists():
        print(f"오류: 기준본 {BASE.relative_to(ROOT)} 가 없습니다. build_demo 로 만든 DB 를 data/processed/ieum_demo_base.db 로 두거나, 그 DB 를 ieum.db 로 두고 --save 로 저장해 주세요.", file=sys.stderr)
        return 1
    if target.exists():
        shutil.copy2(target, target.with_name(target.stem + "_before_reset.db"))
    copy_db(BASE, target)
    set_demo_today(DEMO_DAY)
    print(f"되돌림: {BASE.name} → {target.name} ({summary(target)})")
    print(f".env DEMO_TODAY={DEMO_DAY}")
    print(f"직전 DB 는 {target.stem}_before_reset.db 로 남겨 두었습니다. API 서버를 다시 켜 주세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
