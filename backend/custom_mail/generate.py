"""DB 의 명단·설문·발행 글로 맞춤 메일 초안을 만들어 custom_mail_rows 에 저장. 판정·문안 규칙은 build_mails.py 그대로.

    python -m backend.custom_mail.generate --db data/processed/ieum.db

AI 는 필요한 사람에게만 부릅니다.
  1차  문장 AI 를 끄고 전체를 만듦 → 사람별 '입력 지문'(틀 결과의 hash)
  2차  새 사람 · 지문이 바뀐 사람 · 지난번 AI 가 실패한 사람만 문장 AI. 나머지 저장 문장은 그대로
  질문 사전에 없는 질문의 AI 분류·글 고르기 결과는 custom_mail_ai_cache 에 두고 다시 씀
키가 없으면 build_mails 처럼 기본 문장입니다. 나중에 키를 넣어도 입력이 같으면 다시 만들지 않습니다.

같은 실행에서 나온 영업 전달 행(sales_handoff)으로 영업 후보도 맞춥니다 (backend/sales/load.py sync_rows, AI 없음).
메일 초안은 저장됐는데 영업 후보 맞춤이 실패해도 메일 결과는 그대로이고 결과의 sales 에 error 만 남습니다.

손댄 메일은 문장을 바꾸거나 지우지 않습니다 (frozen): personal_mail_drafts 에 승인·예약·발송·제외·직접 편집이 기록된 메일.
요청함 설정만 바꾼 메일은 손대지 않은 것으로 봅니다. '기존 발송 기록' 행사(event_mail_settings.personal_mail_record_sent)는
실제로 보낸 문장이 DB 에 없는 시연용 가정이라 따로 동결하지 않고, 입력이 바뀌면 다른 행사처럼 다시 만듭니다.
"""
import argparse
import contextlib
import csv
import hashlib
import json
import logging
import sys
import tempfile
import threading
from pathlib import Path

from backend.custom_mail import store
from backend.db import live_inputs
from backend.db.conn import ROOT, connect, db_path, now, read_env
from backend.db.event_data import ensure_schema

INPUT_TABLES = ("events", "participation", "surveys", "interactions", "contents")
AI_FAILED = "template (AI 실패"   # mail_writer 가 실패했을 때 남기는 sentence_source
_lock = threading.Lock()          # 아래에서 모듈 값을 잠시 바꾸므로 한 번에 하나만
log = logging.getLogger(__name__)


def ai_available():
    return bool(read_env("OPENAI_API_KEY"))


def _sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _modules():
    """build_mails 는 같은 폴더 모듈을 이름만으로 가져오므로 경로를 넣고 가져옴."""
    for folder in ("custom_mail", "pre_question"):
        path = str(ROOT / "backend" / folder)
        if path not in sys.path:
            sys.path.insert(0, path)
    import build_mails
    import classify
    import mail_writer
    import plan_followups
    return build_mails, plan_followups, mail_writer, classify


@contextlib.contextmanager
def _patched(*changes):
    """(객체, 이름, 값) 들을 잠시 바꿨다가 되돌림."""
    missing = object()
    saved = [(obj, name, vars(obj).get(name, missing)) for obj, name, _ in changes]
    try:
        for obj, name, value in changes:
            setattr(obj, name, value)
        yield
    finally:
        for obj, name, value in saved:
            if value is missing:
                delattr(obj, name)
            else:
                setattr(obj, name, value)


def _write_inputs(con, folder):
    """build_profile 결과와 같은 모양의 파일을 임시 폴더에 씀. 참석자 수."""
    attended = 0
    for name in INPUT_TABLES:
        cols, rows = live_inputs.table(con, name)
        if name == "participation":
            attended = sum(r["attended"] == "Y" for r in rows)
        with open(folder / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    (folder / "profiles.json").write_text(json.dumps(live_inputs.profiles(con), ensure_ascii=False), encoding="utf-8")
    return attended


class _Build:
    """build_mails.main 을 임시 폴더에서 실행. AI 호출은 여기서 감싸서 저장·재사용·실패 처리."""

    def __init__(self, folder, cache, ai):
        self.bm, self.plan, self.writer, self.classify = _modules()
        self.folder, self.cache, self.ai = folder, cache, ai
        self.new_cache, self.failed_questions, self.calls = {}, set(), 0
        self.rows, self.handoff = [], []   # 마지막 실행의 맞춤 메일 행·영업 전달 행

    def _remember(self, kind, key, value):
        self.cache[(kind, key)] = self.new_cache[(kind, key)] = value

    def _classifier(self, original):
        def classify(question, use_llm=True):
            base = original(question, use_llm=False)   # 규칙·질문 사전. 사전에 없으면 source 'default'
            if base["source"] != "default":
                return base
            key = (question or "").strip()
            if ("classify", key) in self.cache:
                return self.cache[("classify", key)]
            if not self.ai:
                return base
            self.calls += 1
            try:
                result = original(question)
            except (Exception, SystemExit):   # 키 오류는 SystemExit
                self.failed_questions.add(key)
                return base
            self._remember("classify", key, result)
            return result
        return classify

    def _article_picker(self, original):
        def pick(picker, question, as_of):
            listed = [[a["content_id"], a["title"], a["topic"], a["audience"]] for a in picker.arts.values()
                      if a["topic"] != "행사 후기" and a["published_date"] <= as_of.isoformat()]
            key = _sha([question, listed])
            if ("article", key) in self.cache:
                content_id, reason = self.cache[("article", key)]
                return picker.arts.get(content_id), reason
            self.calls += 1
            try:
                article, reason = original(picker, question, as_of)
            except Exception:
                self.failed_questions.add(question.strip())
                return None, "맞는 글 없음 (AI 미사용)"
            self._remember("article", key, [article["content_id"] if article else None, reason])
            return article, reason
        return pick

    def _lines(self, original, wanted):
        """wanted 에 든 문장 키만 AI. 나머지는 틀 문장."""
        def lines_for(branch, title, q, art, label):
            key = (branch, self.writer.title_group(title), q, art["content_id"] if art else "")
            if key not in wanted:
                return self.writer.fallback(branch, q, art, label)
            if key not in self.writer._cache:
                self.calls += 1
            return original(branch, title, q, art, label)
        return lines_for

    def run(self, wanted=frozenset()):
        """build_mails 결과 행 목록."""
        out = self.folder / "out"
        quiet = lambda *args, **kwargs: None
        no_key = [] if self.ai else [(self.bm, "read_env", lambda *a, **k: None), (self.writer, "read_env", lambda *a, **k: None)]
        self.classify._cache.clear()
        self.writer._cache.clear()
        with _patched((self.bm, "PROCESSED", self.folder), (self.bm, "OUT", out), (self.plan, "PROCESSED", self.folder),
                      (self.bm, "print", quiet), (self.plan, "print", quiet),
                      (self.classify, "classify", self._classifier(self.classify.classify)),
                      (self.bm.ArticlePicker, "_llm", self._article_picker(self.bm.ArticlePicker._llm)),
                      (self.writer, "lines_for", self._lines(self.writer.lines_for, wanted)), *no_key):
            self.bm.main()
        with open(out / "custom_mails.csv", encoding="utf-8-sig", newline="") as f:
            self.rows = list(csv.DictReader(f))
        handoff = out / "sales_handoff.csv"
        if handoff.exists():
            with open(handoff, encoding="utf-8-sig", newline="") as f:
                self.handoff = list(csv.DictReader(f))
        else:
            self.handoff = []
        return self.rows

    def sentence_key(self, row):
        return (row["branch"], self.writer.title_group(row["title"]), row["pre_question"], row["article"].split(" ")[0])


def _frozen_keys(con):
    """다시 만들거나 지우면 안 되는 (event_id, email)."""
    frozen = set()
    for r in con.execute("SELECT * FROM personal_mail_drafts"):
        if (r["status"] != "review" or r["sent_at"] or r["scheduled_at"] or r["approved"] or r["excluded"]
                or r["subject_edited"] is not None or r["body_edited"] is not None):
            frozen.add((r["event_id"], r["email"]))
    return frozen


def _stored(con):
    out = {}
    for r in con.execute("SELECT event_id, email, row_json, input_hash FROM custom_mail_rows"):
        out[(r["event_id"], r["email"])] = (json.loads(r["row_json"]), r["input_hash"])
    return out


def _changed(old, digest):
    """다시 만들 대상: 새 사람, 지문이 바뀜, 지난번 AI 실패(''). 지문 없이 옮긴 행(None)은 지문만 기록."""
    return old is None or (old[1] is not None and old[1] != digest)


def run(path=None, adopt_only=False):
    """초안을 DB 기준으로 맞춤. adopt_only = CSV 에서 옮긴 행(지문 없음)에 지문만 기록.

    돌려주는 값: rows(만든 대상 수) · created · updated · removed · frozen(바뀌었지만 그대로 둔 수) · aiCalls · failed
    """
    with _lock, tempfile.TemporaryDirectory() as tmp:
        return _run(Path(path) if path else db_path(), Path(tmp), adopt_only)


def _run(path, folder, adopt_only):
    con = connect(path)
    try:
        ensure_schema(con)
        attended = _write_inputs(con, folder)
        cache = {(r["kind"], r["key"]): json.loads(r["value_json"]) for r in con.execute("SELECT * FROM custom_mail_ai_cache")}
        stored, frozen = _stored(con), _frozen_keys(con)
        topics = {r["content_id"]: r["topic"] for r in live_inputs.rows(con, "contents")}
    finally:
        con.close()

    build = _Build(folder, cache, ai_available() and not adopt_only)
    plain = build.run() if attended else []
    made = {(r["event_id"], store.norm_email(r["email"])): r for r in plain}
    digests = {key: _sha([row, topics.get(row["article"].split(" ")[0], "")]) for key, row in made.items()}
    targets = set() if adopt_only else {key for key in made
                                        if key not in frozen and _changed(stored.get(key), digests[key])}
    final = dict(made)
    if build.ai:
        wanted = {build.sentence_key(made[key]) for key in targets}
        if wanted:
            final = {(r["event_id"], store.norm_email(r["email"])): r for r in build.run(frozenset(wanted))}
    failed = {key for key, row in made.items() if row["pre_question"].strip() in build.failed_questions}
    failed |= {key for key in targets if final[key]["sentence_source"].startswith(AI_FAILED)}

    out = {"rows": len(made), "created": 0, "updated": 0, "removed": 0, "frozen": 0,
           "aiCalls": build.calls, "failed": len(failed & targets)}
    stamp = now().strftime("%Y-%m-%d %H:%M:%S")
    con = connect(path)
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            for (kind, key), value in build.new_cache.items():
                con.execute("INSERT OR REPLACE INTO custom_mail_ai_cache (kind, key, value_json, created_at)"
                            " VALUES (?, ?, ?, ?)", [kind, key, json.dumps(value, ensure_ascii=False), stamp])
            stored = _stored(con)
            frozen = _frozen_keys(con)   # 만드는 동안 승인·편집했을 수 있어 다시 확인
            for key, digest in digests.items():
                old = stored.get(key)
                if old is not None and old[1] is None:
                    con.execute("UPDATE custom_mail_rows SET input_hash = ? WHERE event_id = ? AND email = ?", [digest, *key])
                elif key in targets and key not in frozen:
                    store.save_row(con, final[key], "" if key in failed else digest, stamp)
                    out["updated" if old else "created"] += 1
                elif key in frozen and old is not None and old[1] != digest:
                    out["frozen"] += 1
            if not adopt_only:
                for key in set(stored) - set(made) - frozen:
                    con.execute("DELETE FROM custom_mail_rows WHERE event_id = ? AND email = ?", list(key))
                    out["removed"] += 1
    finally:
        con.close()
    if not adopt_only:
        out["sales"] = _sync_sales(path, build)
    return out


def _sync_sales(path, build):
    """영업 전달 행 → 영업 후보 (event_id 기준). 실패해도 예외를 밖으로 내지 않고 {"error": …}."""
    try:
        from backend.sales import analyze as sales_analyze, load as sales_load
        mails = [r for r in build.rows if r.get("branch") == "SALES"]
        if len(mails) != len(build.handoff):
            return {"error": f"영업 전달 행 {len(build.handoff)}건과 영업 갈래 메일 {len(mails)}건이 맞지 않아 영업 후보를 건드리지 않았어요."}
        rows = []
        for mail, handoff in zip(mails, build.handoff):
            if store.norm_email(mail["email"]) != store.norm_email(handoff["email"]) or mail["event_name"] != handoff["event"]:
                return {"error": "영업 전달 행과 메일 행의 순서가 달라 영업 후보를 건드리지 않았어요."}
            rows.append({**handoff, "event_id": mail["event_id"]})
        con = connect(path)
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                result = sales_load.sync_rows(con, rows)
                sales_analyze.link_source_records(con)
        finally:
            con.close()
        return result
    except Exception as e:
        log.exception("영업 후보 맞춤 실패")
        return {"error": str(e)[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="DB 기준 맞춤 메일 초안 만들기")
    ap.add_argument("--db", required=True, help="DB 파일 경로")
    a = ap.parse_args(argv)
    print(json.dumps(run(a.db), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
