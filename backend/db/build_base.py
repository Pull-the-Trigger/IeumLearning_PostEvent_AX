"""업로드만 한 DB 만들기: 빈 DB + 파일 업로드만 한 상태 (사람이 한 작업은 하나도 없는 DB). 시연 기준본은 이 DB 위에 build_demo.py 가 처리를 채운 것.

    python -m backend.db.build_base --db data/processed/new_base.db [--in data/raw] [--today 2026-09-24]
                                    [--exclude E06 ...] [--results out/reply_results.json] [--replies data/test/test_replies.json]
                                    [--skip-replies]

순서 (화면 흐름과 같음, 서버 없이 업로드 API 함수를 그대로 부릅니다):
  1 빈 DB 만들기 (backend.db.init: 표 + 지난 호 뉴스레터)
  2 00 행사목록 (기본은 제외 없음: 00 파일의 행사 전부. --exclude 로 준 행사의 행만 메모리에서 뺌. 원본 파일은 안 바꿈)
  3 01 참석 명단: 00에 남은 행사마다 (파일 이름의 행사 ID로 찾음)
  4 02 설문 응답: 같은 파일을 행사마다
  5 03 발행 글, 04 후속 연락 기록
  6 업로드 뒤 자동 실행(사전 질문 분류·키워드 후보·맞춤 메일 초안·영업 후보)이 끝날 때까지 기다림
  7 고객 회신 들여오기 (out/reply_results.json + data/test/test_replies.json). 들여온 뒤 상태는 바꾸지 않음
설문 희망 주제·영업 수요 [분석하기]는 돌리지 않습니다. 승인·발송·제외·편집·부서 요청 등 사람이 하는 작업도 없습니다.

기준일은 --today(기본 2026-09-24)를 DEMO_TODAY 로 씁니다 (기준일 뒤 날짜의 기록은 업로드 규칙대로 들어가지 않음).
AI 키(OPENAI_API_KEY, 환경변수 또는 .env)가 있으면 맞춤 메일 초안 문장을 AI 로 만들고(수 분, 호출 수는 끝에 보여 줌),
없으면 기본 문장으로 진행합니다. 키를 넣은 기준본과 아닌 기준본은 문장이 다르니 시연용은 키를 켜고 만드세요.
--db 는 기본값이 없고 이미 있는 파일이면 거부합니다. 임시 파일(<db>.build-tmp)에 만든 뒤 끝나면 옮기므로 실패하면 아무것도 안 남습니다.
쓰는 DB 는 --db 뿐입니다 (data/processed/ieum.db 는 건드리지 않음). 시연 기준본으로 쓰려면 build_demo.py 로 이어서 채우세요 (--base 로 이 DB 를 줌).
"""
import argparse
import io
import os
import sys
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_TODAY = "2026-09-24"
STAGES = ("00", "01", "02", "03", "04")


class BuildError(Exception):
    pass


def find_file(folder, prefix):
    """폴더에서 이름이 prefix 로 시작하는 .xlsx 하나 (macOS 한글 이름 정규화 차이 무시)."""
    want = unicodedata.normalize("NFC", prefix)
    found = [f for f in sorted(folder.iterdir())
             if f.suffix.lower() == ".xlsx" and not f.name.startswith("~$")
             and unicodedata.normalize("NFC", f.name).startswith(want)]
    if len(found) != 1:
        raise BuildError(f"{folder} 에 '{prefix}…xlsx' 파일이 {len(found)}개예요. 1개여야 해요.")
    return found[0]


def events_file_without(path, excluded):
    """00 파일에서 excluded 행사의 행만 뺀 사본 (메모리). 돌려주는 값: (xlsx 바이트, 남은 행사 ID 목록)."""
    import openpyxl
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    header = [str(c.value or "").strip() for c in ws[1]]
    if "행사 ID" not in header:
        raise BuildError(f"{path.name} 에 '행사 ID' 열이 없어요.")
    col = header.index("행사 ID") + 1
    kept = []
    for row in range(ws.max_row, 1, -1):
        value = ws.cell(row, col).value
        if value in excluded:
            ws.delete_rows(row)
    for row in range(2, ws.max_row + 1):
        value = ws.cell(row, col).value
        if value:
            kept.append(str(value).strip())
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), kept


def build(db, folder, today=DEFAULT_TODAY, exclude=(), results=None, replies=None, skip_replies=False, log=print):
    """db 에 기준본을 만듦. 돌려주는 값: {"ai_calls", "ai_seconds", "steps"}."""
    db, folder = Path(db).expanduser().resolve(), Path(folder).expanduser().resolve()
    if db.exists():
        raise BuildError(f"이미 있는 파일이에요: {db}\n덮어쓰지 않았어요. 지우거나 다른 경로를 지정해 주세요.")
    if not folder.is_dir():
        raise BuildError(f"입력 폴더가 없어요: {folder}")
    # 파일을 먼저 다 찾아 둠 (없으면 DB 를 만들기 전에 끝남)
    events_path = find_file(folder, "00_")
    survey_path, contents_path, interactions_path = (find_file(folder, p) for p in ("02_", "03_", "04_"))
    events_bytes, event_ids = events_file_without(events_path, set(exclude))
    roster_paths = {eid: find_file(folder, f"01_참가자명단_{eid}_") for eid in event_ids}
    tmp = db.with_name(db.name + ".build-tmp")
    tmp.unlink(missing_ok=True)

    os.environ["DB_PATH"] = str(tmp)        # 서버 모듈을 가져오기 전에 정해야 함
    os.environ["DEMO_TODAY"] = today
    from backend.db import conn, init
    key = bool(conn.read_env("OPENAI_API_KEY"))
    log(f"기준일 {today} · 새 DB {db}")
    log("AI 키 있음 → 맞춤 메일 초안 문장을 AI 로 만들어요 (수 분 걸려요)." if key else
        "AI 키 없음 → 맞춤 메일 초안은 기본 문장으로 만들어요 (OPENAI_API_KEY 를 넣으면 AI 문장).")
    stats = {"calls": 0, "seconds": 0.0}
    _count_ai_calls(stats)

    from fastapi import HTTPException
    from starlette.datastructures import UploadFile
    from backend.app import auto_analysis, data_uploads, event_registry, uploads

    steps = []

    def step(label, fn, *args):
        started = time.time()
        try:
            result = fn(*args)
        except HTTPException as e:
            raise BuildError(f"{label}: {e.detail}") from e
        auto_analysis.wait_idle(3600)     # 자동 실행(백그라운드)이 끝난 뒤 다음 단계로
        secs = time.time() - started
        steps.append(label)
        extra = [w for w in (result.get("warnings") or []) if isinstance(w, str)] if isinstance(result, dict) else []
        log(f"  ✓ {label} ({secs:.0f}초)" + "".join(f"\n      · {w}" for w in extra))
        return result

    def upload(name, data):
        return UploadFile(file=io.BytesIO(data), filename=name)

    try:
        counts = init.init_db(tmp)
        log(f"  ✓ 빈 DB ({sum(counts.values())}행: 지난 호 뉴스레터 {counts.get('newsletters', 0)})")
        step(f"00 행사목록 ({', '.join(event_ids)}; 제외 {', '.join(exclude) or '없음'})", event_registry.events_file_save,
             upload(events_path.name, events_bytes))
        for eid, path in roster_paths.items():
            step(f"01 참석 명단 {eid}", uploads.attendance_save, eid, upload(path.name, path.read_bytes()))
        for eid in event_ids:
            step(f"02 설문 응답 {eid}", uploads.survey_file_save, eid, upload(survey_path.name, survey_path.read_bytes()))
        step("03 발행 글", data_uploads.contents_save, upload(contents_path.name, contents_path.read_bytes()))
        step("04 후속 연락 기록", data_uploads.interactions_save, upload(interactions_path.name, interactions_path.read_bytes()))
        auto_analysis.wait_idle(3600)
        if skip_replies:
            log("  - 고객 회신 들여오기는 건너뜀 (--skip-replies)")
        else:
            from backend.inquiry import import_replies
            kwargs = {k: v for k, v in (("results_path", results), ("replies_path", replies)) if v}
            added, skipped = import_replies.run(**kwargs, log=lambda *_: None)
            log(f"  ✓ 고객 회신 {len(added)}건 들여옴 (건너뜀 {len(skipped)}건)")
        auto_analysis.wait_idle(3600)
        os.replace(tmp, db)
    except BaseException:
        auto_analysis.wait_idle(60)
        tmp.unlink(missing_ok=True)
        raise
    finally:
        tmp.unlink(missing_ok=True)
    log(f"끝: {db}")
    log(f"AI 호출 {stats['calls']}회 · AI 시간 {stats['seconds']:.0f}초")
    return {"ai_calls": stats["calls"], "ai_seconds": stats["seconds"], "steps": steps}


def _count_ai_calls(stats):
    """OpenAI 채팅 호출 수·시간을 셈 (openai 가 없으면 건너뜀)."""
    try:
        from openai.resources.chat.completions import Completions
    except ImportError:
        return
    lock, original = threading.Lock(), Completions.create

    def counted(self, *args, **kwargs):
        started = time.time()
        try:
            return original(self, *args, **kwargs)
        finally:
            with lock:
                stats["calls"] += 1
                stats["seconds"] += time.time() - started

    Completions.create = counted


def main(argv=None):
    ap = argparse.ArgumentParser(description="시연 기준본 만들기 (빈 DB + 파일 업로드)")
    ap.add_argument("--db", required=True, help="만들 DB 파일 경로 (이미 있으면 거부)")
    ap.add_argument("--in", dest="folder", default=str(ROOT / "data" / "raw"), help="엑셀 폴더 (기본 data/raw)")
    ap.add_argument("--today", default=DEFAULT_TODAY, help=f"기준일 YYYY-MM-DD (기본 {DEFAULT_TODAY})")
    ap.add_argument("--exclude", nargs="*", default=[], help="00 행사목록에서 뺄 행사 (기본 없음)")
    ap.add_argument("--results", help="회신 분류 결과 JSON (기본 out/reply_results.json)")
    ap.add_argument("--replies", help="회신 원본 JSON (기본 data/test/test_replies.json)")
    ap.add_argument("--skip-replies", action="store_true", help="고객 회신 들여오기를 건너뜀")
    a = ap.parse_args(argv)
    try:
        build(a.db, a.folder, a.today, tuple(a.exclude), a.results, a.replies, a.skip_replies)
    except BuildError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
