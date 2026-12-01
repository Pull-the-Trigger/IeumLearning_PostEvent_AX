"""Newsletter keyword candidate API."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.newsletter_keywords import ensure_schema, list_keywords
from backend.db.conn import connect

router = APIRouter(prefix="/newsletter/keywords", tags=["newsletter"])


@router.get("")
def newsletter_keywords() -> dict:
    con = connect()
    try:
        ensure_schema(con)
        row = con.execute("SELECT MAX(updated_at) AS generated_at FROM newsletter_keyword_candidates WHERE active = 1").fetchone()
        keywords = list_keywords()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="뉴스레터 키워드 후보군을 조회하지 못했습니다.") from exc
    finally:
        con.close()
    if not keywords:
        return {"status": "empty", "keywords": [], "candidateCount": 0, "generatedAt": row["generated_at"], "source": "persisted-newsletter-keyword-pool"}
    return {"status": "ready", "keywords": keywords, "candidateCount": len(keywords), "generatedAt": row["generated_at"], "source": "persisted-newsletter-keyword-pool"}
