"""DB → build_profile 결과 파일(data/processed/*.csv · profiles.json)과 같은 모양의 입력.

맞춤 메일(backend/custom_mail/generate.py)과 맞춤 콘텐츠(backend/app/personal_content.py)가 화면에서 올린 데이터를 읽는 곳.
표 값은 CSV 를 읽은 것처럼 모두 문자열(빈 값 '')로 돌려줍니다. 순서는 원본 파일 순서와 같게 고정합니다
(업로드하면 그 행사 명단이 표 맨 뒤로 가므로 ORDER BY 없이 읽지 않습니다).
참석 명단·설문은 테스트 명단과 등록되지 않은(날짜 없는) 행사를 뺍니다.
"""
from backend.db.event_data import bp

_REGISTERED = "event_id IN (SELECT event_id FROM events WHERE COALESCE(event_date, '') <> '')"
QUERIES = {
    "events": "SELECT * FROM events ORDER BY event_id",
    "companies": "SELECT * FROM companies ORDER BY company_key",
    "participation": f"SELECT * FROM participation WHERE is_test = 0 AND {_REGISTERED} ORDER BY event_id, source_row",
    "surveys": f"SELECT * FROM surveys WHERE {_REGISTERED} ORDER BY event_id, response_date, rowid",
    "interactions": "SELECT interaction_id, event_id, name, company, contact_date, method, memo, result, email"
                    " FROM interactions ORDER BY interaction_id",
    "contents": "SELECT * FROM contents ORDER BY content_id",
}


def _select(con, name):
    cur = con.execute(QUERIES[name])
    return [d[0] for d in cur.description], [list(r) for r in cur.fetchall()]


def table(con, name):
    """(열 이름, [행 dict]) — csv.DictReader 로 읽은 것과 같은 값."""
    cols, rows = _select(con, name)
    out = [{c: "" if v is None else str(v) for c, v in zip(cols, row)} for row in rows]
    if name == "participation":
        for r in out:
            r["is_test"] = "False"
    return cols, out


def rows(con, name):
    return table(con, name)[1]


def profiles(con):
    """profiles.json 과 같은 통합 프로필 (build_profile.build_profiles). 참석 명단이 없으면 빈 목록."""
    def frame(name):
        cols, data = _select(con, name)
        return bp.pd.DataFrame(data, columns=cols, dtype=object)

    part = frame("participation")
    if not len(part):
        return []
    return bp.build_profiles(part, frame("events"), frame("surveys"), frame("interactions"), frame("companies"))
