"""맞춤 메일 초안 저장 (custom_mail_rows 표). 행사·이메일당 1행, row_json = custom_mails.csv 한 행과 같은 열.

기존 out/custom_mails.csv 를 한 번 옮길 때:
    python -m backend.custom_mail.store --db data/processed/ieum.db --import-csv out/custom_mails.csv
표에 이미 행이 있으면 아무것도 하지 않고 끝냅니다 (덮어쓰지 않음).
옮긴 뒤 지금 DB 입력의 지문을 함께 기록해, 입력이 바뀌기 전에는 다시 만들지 않습니다 (backend/custom_mail/generate.py).
"""
import argparse
import csv
import json
import sys

from backend.db.conn import connect, now
from backend.db.event_data import ensure_schema


def norm_email(value):
    return (value or "").strip().lower()


def load_rows(con):
    """저장된 초안 행 목록 (CSV 와 같은 dict + '_version').
    _version = 그 초안이 만들어진 시각(generated_at). 다시 만들 때마다 바뀌어, 화면이 본 초안과 지금 초안이 같은지 가림."""
    return [{**json.loads(r[0]), "_version": r[1]}
            for r in con.execute("SELECT row_json, generated_at FROM custom_mail_rows ORDER BY event_id, email")]


def save_row(con, row, input_hash, generated_at):
    con.execute("INSERT OR REPLACE INTO custom_mail_rows (event_id, email, row_json, input_hash, generated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                [row["event_id"], norm_email(row["email"]), json.dumps(row, ensure_ascii=False), input_hash, generated_at])


def import_csv(con, path):
    """CSV 행을 그대로 넣음. 넣은 행 수. 표에 이미 행이 있으면 ValueError. 트랜잭션은 부르는 쪽."""
    if con.execute("SELECT 1 FROM custom_mail_rows LIMIT 1").fetchone():
        raise ValueError("custom_mail_rows 에 이미 초안이 있어요. 덮어쓰지 않았어요.")
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    stamp = now().strftime("%Y-%m-%d %H:%M:%S")
    for row in rows:
        save_row(con, row, None, stamp)
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="custom_mails.csv → custom_mail_rows (한 번)")
    ap.add_argument("--db", required=True, help="DB 파일 경로")
    ap.add_argument("--import-csv", required=True, help="out/custom_mails.csv")
    a = ap.parse_args(argv)
    con = connect(a.db)
    try:
        ensure_schema(con)
        with con:
            n = import_csv(con, a.import_csv)
    except ValueError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    finally:
        con.close()
    from backend.custom_mail import generate
    generate.run(a.db, adopt_only=True)
    print(f"맞춤 메일 초안 {n}건을 넣었어요: {a.db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
