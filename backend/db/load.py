"""data/processed/*.csv 를 SQLite DB에 넣고, 감사 메일 초안을 DB 기준으로 맞춥니다.

실행 (저장소 루트에서, build_profile.py 다음에):
    python backend/db/load.py [--csv-dir data/processed]

실행할 때마다 schema.sql 적용 → 표 비우기 → 다시 넣기를 하나의 트랜잭션으로 처리합니다.
중간에 실패하면 전부 되돌려 DB는 실행 전 상태 그대로 남습니다.

CSV 로 비우고 다시 넣는 표: events, companies, customers, participation, interactions, contents
  단, 화면에서 참석 명단을 업로드한 행사(event_uploads attendance source='upload')는 DB 에 있던 명단을 그대로 다시 넣고
  그 사람들의 customers·companies, 그 행사의 신청·참석 인원을 명단 기준으로 다시 계산합니다 (backend/db/event_data.py).
surveys(설문 응답)는 비우지 않습니다. 처음 한 번(event_uploads 에 survey initial_load 기록이 없을 때)만
  CSV 중 응답일 <= config.json initial_uploads.survey_until 인 응답을 넣고, 그 뒤로는 화면의 가져오기·파일 업로드로만 늘어납니다.
비우지 않는 표: mail_approvals, thanks_exclusions, thanks_settings, event_mail_settings, event_uploads, survey_connections
처음 한 번만 넣는 값 (이미 있으면 그대로 둠):
  event_uploads      config.json initial_uploads.attendance 행사의 참석 명단 기록 (source='initial_load')
  event_mail_settings 행이 없는 행사에 config.json links 로 (자료 공유 'Y'; thanks_settings 에 링크가 있으면 그 값)
감사 메일 초안(mail_drafts, mail_type='thanks')은 CSV 를 읽지 않고 행사마다 event_data.sync_thanks_drafts 로 맞춥니다.
  받는 사람·설문 응답 여부·문안이 모두 DB 기준이고, 바뀐 사람만 승인 무효. 발송 완료 행사의 초안은 그대로 둡니다.
  참석 명단 기록이 없는 행사는 초안을 두지 않습니다. custom·content 초안은 건드리지 않습니다.
"""
import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from conn import ROOT, connect, db_path, today
from conn import now as demo_now

sys.path.insert(0, str(ROOT))
from backend.db import event_data  # noqa: E402  (저장소 루트를 경로에 넣은 뒤 가져옴)
from backend.thanks_mail import build_thanks  # noqa: E402

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
# schema.sql 주석의 넣는 순서 (외래 키 때문에 참조되는 표가 먼저). surveys 는 비우지 않으므로 따로 처리
TABLES = ["events", "companies", "customers", "participation", "interactions", "contents"]
SURVEY_FILE = "02_만족도설문_문항과응답.xlsx"   # 초기 적재 기록에 남길 원본 파일 이름
# mail_approvals, thanks_exclusions, thanks_settings, event_uploads, event_mail_settings, survey_connections, surveys, newsletters, content_mail_drafts 는
# 이 파일 어디에서도 통째로 비우거나 DROP 하지 않음 (surveys 는 처음 한 번만 비우고 초기 적재).


def convert(value):
    """빈 값 → None, True/False → 1/0. 나머지는 문자열 그대로 (INTEGER 열은 SQLite가 숫자로 바꿈)."""
    if value is None or value.strip() == "":
        return None
    if value == "True":
        return 1
    if value == "False":
        return 0
    return value


def read_csv(path):
    # utf-8-sig: 첫 열 이름 앞의 BOM 제거
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        rows = [{c: convert(r[c]) for c in cols} for r in reader]
    return cols, rows


def filter_participation(rows):
    """테스트 행사 행과 이메일 빈 행을 뺌. 둘 다 해당하면 테스트로 셈."""
    kept, n_test, n_no_email = [], 0, 0
    for r in rows:
        if r["is_test"] == 1:
            n_test += 1
        elif r["email"] is None:
            n_no_email += 1
        else:
            kept.append(r)
    return kept, n_test, n_no_email


def read_all(csv_dir):
    data = {}
    for t in TABLES + ["surveys"]:
        path = csv_dir / f"{t}.csv"
        if not path.exists():
            raise FileNotFoundError(f"{path} 가 없습니다. build_profile.py 를 먼저 실행해 주세요.")
        data[t] = read_csv(path)
    return data


def seed_uploads(con, now):
    """config.json initial_uploads.attendance 행사에 initial_load 기록이 없으면 넣음. 넣은 (행사, 종류) 목록."""
    added = []
    kind = "attendance"
    sql = "SELECT GROUP_CONCAT(DISTINCT source_file) AS f, COUNT(*) AS n FROM participation WHERE event_id = ?"
    for eid in build_thanks.read_config().get("initial_uploads", {}).get("attendance", []):
        if con.execute("SELECT 1 FROM event_uploads WHERE event_id = ? AND kind = ? AND source = 'initial_load'",
                       [eid, kind]).fetchone():
            continue
        r = con.execute(sql, [eid]).fetchone()
        if not r["n"]:
            print(f"안내: initial_uploads {kind} {eid} 의 데이터가 DB에 없어 기록하지 않았습니다.")
            continue
        con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                    " VALUES (?, ?, ?, ?, ?, 'initial_load')", [eid, kind, r["f"], r["n"], now])
        added.append(f"{eid}:{kind}")
    return added


def seed_mail_settings(con, event_ids, now):
    """event_mail_settings 에 행이 없는 행사만 기본값으로 넣음 (thanks_settings 에 링크가 있으면 그 값). 넣은 행사 목록."""
    exclude = set(build_thanks.read_config().get("exclude_events", []))
    added = []
    for eid in event_ids:
        if eid in exclude or build_thanks.saved_mail_settings(con, eid):
            continue
        m = build_thanks.default_mail_settings(eid)
        old = build_thanks.saved_text(con, eid)
        if old:
            m["survey_url"], m["slides_url"] = old["survey_url"] or m["survey_url"], old["slides_url"] or m["slides_url"]
        if not m["survey_url"]:
            continue  # config.json links 에도 없는 행사 (감사 메일 대상 아님)
        con.execute("INSERT INTO event_mail_settings (event_id, survey_url, slides_url, slides_shared, unshared_reason,"
                    " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    [eid, m["survey_url"], m["slides_url"], m["slides_shared"], m["unshared_reason"], now])
        added.append(eid)
    return added


def seed_surveys(con, data, now):
    """처음 한 번만: surveys 를 비우고 CSV 중 응답일 <= survey_until 인 응답을 넣음 + 행사별 survey initial_load 기록.
    이미 했으면(기록이 있으면) 아무것도 안 함. 돌려주는 값: 넣은 응답 수 (안 했으면 None)."""
    if con.execute("SELECT 1 FROM event_uploads WHERE kind = 'survey' AND source = 'initial_load'").fetchone():
        return None
    until = build_thanks.read_config().get("initial_uploads", {}).get("survey_until")
    if not until:
        raise ValueError("config.json initial_uploads.survey_until (설문 초기 적재 마지막 날짜)이 없습니다.")
    cols, rows = data["surveys"]
    table_cols = [r[1] for r in con.execute("PRAGMA table_info(surveys)")]
    if table_cols != cols:
        raise ValueError(f"surveys: CSV 열 이름이 표와 다릅니다.\n  표 : {table_cols}\n  CSV: {cols}")
    rows = [r for r in rows if (r["response_date"] or "9999") <= until]
    con.execute("DELETE FROM surveys")
    con.executemany(f"INSERT INTO surveys ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    ([r[c] for c in cols] for r in rows))
    per = {}
    for r in rows:
        per[r["event_id"]] = per.get(r["event_id"], 0) + 1
    for eid, n in sorted(per.items()):
        con.execute("INSERT INTO event_uploads (event_id, kind, file_name, row_count, uploaded_at, source)"
                    " VALUES (?, 'survey', ?, ?, ?, 'initial_load')", [eid, SURVEY_FILE, n, now])
    return len(rows)


def uploaded_events(con):
    """화면에서 참석 명단을 업로드한 행사 목록 (표가 아직 없으면 빈 목록)."""
    try:
        return sorted({r[0] for r in con.execute(
            "SELECT event_id FROM event_uploads WHERE kind = 'attendance' AND source = 'upload'")})
    except sqlite3.OperationalError:
        return []


def load(con, data):
    """돌려주는 값: 처음 넣은 값·보존한 행사·초안 변화 요약."""
    con.executescript("BEGIN;\n" + SCHEMA_PATH.read_text(encoding="utf-8"))
    # events·customers 를 비웠다 다시 넣는 동안 mail_drafts·surveys 의 외래 키가 막지 않도록 COMMIT 때 검사
    con.execute("PRAGMA defer_foreign_keys = ON")
    # CSV 에는 없는 원본 행사 ID 칸 (행사 ID 와 같은 값)
    cols, rows = data["interactions"]
    if "source_event_id" not in cols:
        data = {**data, "interactions": (cols + ["source_event_id"],
                                         [{**r, "source_event_id": r["event_id"]} for r in rows])}
    for t in TABLES:
        table_cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
        if table_cols != data[t][0]:
            raise ValueError(f"{t}: CSV 열 이름이 표와 다릅니다.\n  표 : {table_cols}\n  CSV: {data[t][0]}")
    # 화면에서 업로드한 명단은 지우기 전에 읽어 둠
    kept_events = uploaded_events(con)
    kept = {eid: [dict(r) for r in con.execute(
        f"SELECT {', '.join(event_data.PART_COLS)} FROM participation WHERE event_id = ?", [eid])]
        for eid in kept_events}
    for t in reversed(TABLES):
        con.execute(f"DELETE FROM {t}")
    for t in TABLES:
        cols, rows = data[t]
        sql = f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
        try:
            con.executemany(sql, ([r[c] for c in cols] for r in rows))
        except sqlite3.Error as e:
            raise sqlite3.Error(f"{t} 넣기 실패: {e}") from e
    for eid, rows in kept.items():
        event_data.replace_event_participation(con, eid, rows)
        event_data.update_event_counts(con, eid)

    now = demo_now().strftime("%Y-%m-%d %H:%M:%S")  # 기준 시각 (API 승인 시각과 같은 기준)
    out = {"uploads": seed_uploads(con, now),
           "mailSettings": seed_mail_settings(con, [r["event_id"] for r in data["events"][1]], now),
           "surveys": seed_surveys(con, data, now), "kept": kept_events, "drafts": {}}
    event_data.refresh_survey_matched(con)
    t = today()
    for (eid,) in con.execute("SELECT event_id FROM events ORDER BY event_id").fetchall():
        out["drafts"][eid] = event_data.sync_thanks_drafts(con, eid, t, now)
    # 행사 목록에서 사라진 행사의 thanks 초안 (외래 키 때문에 남길 수 없음)
    con.execute("DELETE FROM mail_drafts WHERE mail_type = 'thanks' AND event_id NOT IN (SELECT event_id FROM events)")
    try:
        con.execute("COMMIT")
    except sqlite3.IntegrityError as e:
        raise sqlite3.Error(f"외래 키 검사 실패 (mail_drafts·surveys 가 가리키는 행사·사람이 없을 수 있음): {e}") from e
    return out


def main():
    ap = argparse.ArgumentParser(description="data/processed/*.csv → SQLite")
    ap.add_argument("--csv-dir", default=str(ROOT / "data" / "processed"), help="CSV 폴더 (기본 data/processed)")
    a = ap.parse_args()

    try:
        data = read_all(Path(a.csv_dir))
    except (OSError, KeyError, ValueError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1

    cols, rows = data["participation"]
    kept, n_test, n_no_email = filter_participation(rows)
    data["participation"] = (cols, kept)
    print(f"participation 제외: 테스트 행사 {n_test}행, 이메일 빈 행 {n_no_email}행 (합계 {n_test + n_no_email}행)")

    path = db_path()
    con = connect(path)
    con.isolation_level = None  # 트랜잭션을 직접 관리
    event_data.ensure_schema(con)  # 기존 DB 에 새 표·칸 (mail_approvals.approved_by, thanks_exclusions)
    try:
        seeded = load(con, data)
    except Exception as e:
        if con.in_transaction:
            con.execute("ROLLBACK")
        print(f"오류: {e}\n되돌렸습니다. DB는 실행 전 상태 그대로입니다.", file=sys.stderr)
        con.close()
        return 1

    print("넣은 행 수")
    for t in TABLES:
        print(f"  {t:<14}{con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>5}")
    n = con.execute("SELECT COUNT(*) FROM surveys").fetchone()[0]
    print(f"  surveys       {n:>5}  (비우지 않음" + (f", 이번에 초기 적재 {seeded['surveys']}건)" if seeded["surveys"] is not None else ")"))
    if seeded["kept"]:
        print(f"  화면에서 업로드한 명단을 그대로 둔 행사: {', '.join(seeded['kept'])}")
    print("메일 표 (현재 행 수)")
    for mt, n in con.execute("SELECT mail_type, COUNT(*) FROM mail_drafts GROUP BY mail_type ORDER BY mail_type"):
        print(f"  mail_drafts {mt:<8}{n:>5}")
    print(f"  mail_approvals{con.execute('SELECT COUNT(*) FROM mail_approvals').fetchone()[0]:>5}  (비우지 않음)")
    for t in ("thanks_settings", "event_mail_settings", "event_uploads", "survey_connections"):
        print(f"  {t:<20}{con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>4}  (비우지 않음)")
    if seeded["uploads"]:
        print(f"  처음 넣은 업로드 기록: {', '.join(seeded['uploads'])}")
    if seeded["mailSettings"]:
        print(f"  처음 넣은 자료·설문 설정: {', '.join(seeded['mailSettings'])}")
    print("감사 메일 초안 (DB 기준으로 맞춤)")
    for eid, d in seeded["drafts"].items():
        if d["frozen"]:
            print(f"  {eid}  발송 완료라 그대로")
        elif any(d[k] for k in ("created", "updated", "removed")):
            print(f"  {eid}  새로 {d['created']} · 바뀜 {d['updated']} · 지움 {d['removed']}"
                  f" · 설문 요청 빠짐 {d['askRemoved']} · 승인 무효 {d['invalidated']}")
    con.close()
    try:
        shown = path.relative_to(ROOT)
    except ValueError:
        shown = path
    print(f"DB: {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
