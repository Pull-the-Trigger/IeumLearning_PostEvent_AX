"""데이터 관리 등록 이력 (backend/db/schema.sql upload_history).

파일을 저장할 때마다 같은 트랜잭션 안에서 record() 로 한 줄을 남기고, GET /data-uploads 가 최신순으로 돌려줍니다.
참석 명단·설문은 event_uploads 에도 남는데, 이 표가 생기기 전 기록(처음 적재 포함)은 그쪽에서 읽어 함께 보여 줍니다.
결과 글은 서버가 한글로 만듭니다: '저장됨 · 새 3 · 바뀜 1 · 그대로 10 · 2행 제외'.
"""
import sqlite3

from fastapi import APIRouter, HTTPException, Query

from backend.app import mail_approvals as ma

router = APIRouter()

KIND_LABEL = {"events": "행사 목록", "attendance": "참가자 명단", "survey": "만족도 설문",
              "interactions": "후속 연락 기록", "contents": "발행 글"}


def record(con, kind, file_name, file_rows, event_id=None, new=None, changed=None, same=None, skipped=0, now=None):
    """저장과 같은 트랜잭션 안에서 부름. new/changed/same 을 None 으로 두면 구분하지 않은 기록."""
    con.execute("INSERT INTO upload_history (kind, event_id, file_name, file_rows, new_rows, changed_rows, same_rows,"
                " skipped_rows, uploaded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [kind, event_id, file_name, file_rows, new, changed, same, skipped or 0, now or ma.now_str()])


def result_text(file_rows, new, changed, same, skipped):
    parts = ["저장됨"]
    split = [(label, value) for label, value in (("새", new), ("바뀜", changed), ("그대로", same)) if value is not None]
    parts += [f"{label} {value}" for label, value in split] or [f"{file_rows}행"]
    if skipped:
        parts.append(f"{skipped}행 제외")
    return " · ".join(parts)


def _item(upload_id, kind, event_id, event_names, file_name, uploaded_at, result, file_rows, new, changed, same, skipped):
    return {"uploadId": upload_id, "kind": kind, "kindLabel": KIND_LABEL[kind], "eventId": event_id,
            "eventName": event_names.get(event_id), "fileName": file_name, "uploadedAt": uploaded_at, "result": result,
            "fileRows": file_rows, "newRows": new, "changedRows": changed, "sameRows": same, "skippedRows": skipped}


def history(con, kinds=None, limit=200):
    """최신순 등록 이력. kinds 가 있으면 그 종류만."""
    kinds = [k for k in (kinds or KIND_LABEL) if k in KIND_LABEL]
    marks = ",".join("?" * len(kinds))
    names = {r["event_id"]: r["event_name"] for r in con.execute("SELECT event_id, event_name FROM events")}
    items, seen = [], set()
    for r in con.execute(f"SELECT * FROM upload_history WHERE kind IN ({marks})", kinds):
        seen.add((r["kind"], r["event_id"], r["uploaded_at"]))
        items.append(_item(f"h{r['upload_id']}", r["kind"], r["event_id"], names, r["file_name"], r["uploaded_at"],
                           result_text(r["file_rows"], r["new_rows"], r["changed_rows"], r["same_rows"], r["skipped_rows"]),
                           r["file_rows"], r["new_rows"], r["changed_rows"], r["same_rows"], r["skipped_rows"]))
    legacy = [k for k in kinds if k in ("attendance", "survey")]
    if legacy:   # 이 표가 생기기 전 참석 명단·설문 기록 (event_uploads)
        try:
            rows = con.execute(f"SELECT * FROM event_uploads WHERE kind IN ({','.join('?' * len(legacy))})", legacy).fetchall()
        except sqlite3.OperationalError:
            rows = []
        for r in rows:
            if (r["kind"], r["event_id"], r["uploaded_at"]) in seen:
                continue
            text = "처음 적재" if r["source"] == "initial_load" else result_text(r["row_count"] or 0, None, None, None, 0)
            items.append(_item(f"e{r['upload_id']}", r["kind"], r["event_id"], names, r["file_name"], r["uploaded_at"],
                               text, r["row_count"] or 0, None, None, None, 0))
    items.sort(key=lambda i: (i["uploadedAt"], i["uploadId"]), reverse=True)
    return items[:limit]


@router.get("/data-uploads")
def data_uploads(kinds: str = Query("", description="쉼표로 나눈 종류. 비우면 전부")):
    wanted = [k.strip() for k in kinds.split(",") if k.strip()]
    unknown = [k for k in wanted if k not in KIND_LABEL]
    if unknown:
        raise HTTPException(400, f"알 수 없는 종류예요: {', '.join(unknown)}")
    con = ma.open_db()
    try:
        return history(con, wanted)
    except sqlite3.OperationalError as e:
        raise HTTPException(503, f"업로드 기록을 읽지 못했어요 ({e}).")
    finally:
        con.close()
