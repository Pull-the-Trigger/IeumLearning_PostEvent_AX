"use client";

import { createPortal } from "react-dom";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, Download, Search, X } from "lucide-react";
import * as XLSX from "xlsx";
import { EmptyState } from "@/components/empty-state";
import { normalizeEmail } from "@/lib/thank-you-mail-data";
import { surveyTemplate } from "@/lib/survey-data";
import { getParticipationRows, getSurveyRows, type ParticipationRow, type SurveyRow } from "@/lib/data-management-data";

/* 만족도 설문 관리 창 (감사 메일 화면에서만 씀).
 * 맨 위 "응답 시트 연결"은 감사 메일 화면이 만든 응답 시트 박스(survey-sync-box.tsx)를 syncSlot 으로 받아 그대로 보여 줌.
 * refreshKey 가 바뀌면(응답을 가져오거나 파일을 올린 뒤) 응답 목록을 다시 불러옴. */

type IdentificationFilter = "all" | "identified" | "anonymous" | "unmatched";
type ResponseRow = SurveyRow & { person?: ParticipationRow; identification: "identified" | "anonymous" | "unmatched" };
type SurveyEvent = { eventId: string; eventName: string; eventDate: string };
type ModalProps = SurveyEvent & { syncSlot: ReactNode; refreshKey: number; onClose: () => void };
type Loaded = { status: "loading" } | { status: "error" } | { status: "ready"; responses: ResponseRow[]; attendedCount: number };

const LOAD_ERROR_MESSAGE = "데이터를 불러오지 못했습니다. 백엔드 서버가 켜져 있는지 확인해 주세요.";

function safeCell(value: unknown) {
  const text = value == null ? "" : String(value);
  return /^[=+\-@]/.test(text) ? `'${text}` : text;
}

function formatResponseDate(value?: string) { return value || "—"; }
/** 'YYYY-MM-DD…' → 'MM.DD' */
function md(value?: string) { return value && value.length >= 10 ? `${value.slice(5, 7)}.${value.slice(8, 10)}` : value || "—"; }

/** GET /surveys 를 행사로 거르고, 응답 이메일을 같은 행사의 GET /participation 행과 연결. */
function getResponseRows(eventId: string, surveys: SurveyRow[], participation: ParticipationRow[]): ResponseRow[] {
  const peopleByEmail = new Map(participation.filter((person) => person.eventId === eventId && person.email).map((person) => [normalizeEmail(person.email), person]));
  return surveys.filter((response) => response.eventId === eventId).map((response) => {
    const person = response.email ? peopleByEmail.get(normalizeEmail(response.email)) : undefined;
    const identification: ResponseRow["identification"] = person ? "identified" : response.email ? "unmatched" : "anonymous";
    return { ...response, person, identification };
  }).sort((a, b) => (b.responseDate ?? "").localeCompare(a.responseDate ?? "") || b.responseId.localeCompare(a.responseId));
}

function calculateAverage(rows: ResponseRow[], id: string, max: number) {
  const values = rows.map((row) => Number(row.answers[id])).filter((value) => Number.isFinite(value) && value >= 0 && value <= max);
  return values.length ? { value: (values.reduce((sum, value) => sum + value, 0) / values.length).toFixed(1), count: values.length, max } : null;
}

function SurveyManagementModalContent({ eventId, eventName, eventDate, syncSlot, refreshKey, onClose }: ModalProps) {
  const event = { id: eventId, name: eventName };
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });
  const responses = useMemo(() => loaded.status === "ready" ? loaded.responses : [], [loaded]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<IdentificationFilter>("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [detail, setDetail] = useState<ResponseRow | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([getSurveyRows(), getParticipationRows()]).then(([surveys, participation]) => {
      if (!alive) return;
      const attendedCount = participation.filter((person) => person.eventId === eventId && person.attended).length;
      setLoaded({ status: "ready", responses: getResponseRows(eventId, surveys, participation), attendedCount });
    }).catch(() => { if (alive) setLoaded({ status: "error" }); });
    return () => { alive = false; };
  }, [eventId, refreshKey]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);

  const identifiedCount = responses.filter((row) => row.identification === "identified").length;
  const anonymousCount = responses.filter((row) => row.identification === "anonymous").length;
  const unmatchedCount = responses.filter((row) => row.identification === "unmatched").length;
  const attendedCount = loaded.status === "ready" ? loaded.attendedCount : 0;
  const responseCount = responses.length;
  const responseRate = attendedCount > 0 ? `${((responseCount / attendedCount) * 100).toFixed(1)}%` : "—";
  const averages = [calculateAverage(responses, "Q1", 5), calculateAverage(responses, "Q2", 5), calculateAverage(responses, "Q3", 10)];
  const filtered = useMemo(() => responses.filter((row) => {
    const haystack = [row.person?.name, row.person?.company, row.person?.title, row.email].filter(Boolean).join(" ").toLowerCase();
    return (!query || haystack.includes(query.toLowerCase())) && (filter === "all" || row.identification === filter);
  }), [filter, query, responses]);
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);

  function downloadResponses() {
    const rows = responses.map((row) => ({
      "행사 ID": event.id,
      "행사명": event.name,
      "응답 ID": row.responseId,
      "응답일": formatResponseDate(row.responseDate),
      "응답자 이름": row.person?.name ?? "",
      "회사명": row.person?.company ?? "",
      "직함": row.person?.title ?? "",
      "식별 여부": row.identification === "identified" ? "식별 완료" : row.identification === "anonymous" ? "익명" : "미매칭",
      "Q1 만족도": row.answers.Q1 ? Number(row.answers.Q1) : "",
      "Q2 도움 정도": row.answers.Q2 ? Number(row.answers.Q2) : "",
      "Q3 추천 의향": row.answers.Q3 ? Number(row.answers.Q3) : "",
      "Q4 도움이 된 내용": safeCell(row.answers.Q4),
      "Q5 듣고 싶은 주제": safeCell(row.answers.Q5),
      "Q6 도입 검토": safeCell(row.answers.Q6),
      "Q7 연락 희망": safeCell(row.answers.Q7),
      "Q8 이메일": safeCell(row.email),
    }));
    const sheet = XLSX.utils.json_to_sheet(rows);
    sheet["!cols"] = [{ wch: 16 }, { wch: 28 }, { wch: 28 }, { wch: 14 }, { wch: 16 }, { wch: 20 }, { wch: 14 }, { wch: 12 }, { wch: 12 }, { wch: 12 }, { wch: 12 }, { wch: 34 }, { wch: 34 }, { wch: 16 }, { wch: 18 }, { wch: 32 }];
    const workbook = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(workbook, sheet, "만족도 응답");
    XLSX.writeFile(workbook, `${event.id}_${event.name.replace(/[\\/:*?"<>|]/g, "_")}_만족도설문_응답.xlsx`);
  }

  const scores = [{ label: "전반 만족도", average: averages[0] }, { label: "업무 도움", average: averages[1] }, { label: "추천 의향", average: averages[2] }];
  const validCount = Math.max(0, ...averages.map((item) => item?.count ?? 0));
  const ratePercent = attendedCount > 0 ? Math.min(100, (responseCount / attendedCount) * 100) : 0;
  const chips = [{ id: "all", label: "전체", count: responseCount }, { id: "identified", label: "이메일 확인", count: identifiedCount }, { id: "anonymous", label: "익명", count: anonymousCount }, ...(unmatchedCount ? [{ id: "unmatched", label: "미매칭", count: unmatchedCount }] : [])] as { id: IdentificationFilter; label: string; count: number }[];

  return <div className="modal-backdrop survey-management-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><div className="survey-management-modal thanks-dialog survey-admin-compact" role="dialog" aria-modal="true" aria-labelledby="survey-management-title">
    <div className="modal-header"><div><h2 id="survey-management-title">만족도 설문 관리</h2><p>{event.name} · {md(eventDate)} 개최</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기"><X size={20} /></button></div>
    <div className="survey-management-body">
      {syncSlot}
      <div className="survey-admin-cards">
        <section className="survey-admin-card">
          <h3>응답 수집</h3>
          <p className="survey-admin-big"><strong>{responseCount}건</strong> <span>/ 참석 {attendedCount}명 · 응답률 {responseRate}</span></p>
          <div className="score-bar" role="progressbar" aria-label="응답률" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(ratePercent)}><span style={{ width: `${ratePercent}%` }} /></div>
          <small>이메일 확인 {identifiedCount} · 익명 {anonymousCount}{unmatchedCount ? ` · 미매칭 ${unmatchedCount}` : ""}</small>
        </section>
        <section className="survey-admin-card">
          <div className="survey-admin-card-head"><h3>점수 평균 · 유효 응답 {validCount}건</h3><a className="text-button" href={`/sales/event-performance?eventId=${encodeURIComponent(event.id)}`}>행사 성과에서 보기 ›</a></div>
          <div className="survey-score-rows">{scores.map((item) => <div className="survey-score-row" key={item.label}><span>{item.label}</span><div className="score-bar"><span style={{ width: item.average ? `${(Number(item.average.value) / item.average.max) * 100}%` : "0%" }} /></div><strong>{item.average ? `${item.average.value} / ${item.average.max}` : "—"}</strong></div>)}</div>
        </section>
      </div>
      <section className="survey-response-section">
        <div className="survey-response-toolbar">
          <h3>응답 목록</h3>
          <div className="dialog-chips" role="group" aria-label="응답 보기">{chips.map((item) => <button className={filter === item.id ? "active" : ""} aria-pressed={filter === item.id} type="button" key={item.id} onClick={() => { setFilter(item.id); setPage(1); }}>{item.label} <span>{item.count}</span></button>)}</div>
          <label className="search-input"><Search size={16} /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="이름, 회사명, 이메일 검색" aria-label="응답 검색" /></label>
          <button className="secondary-button" type="button" onClick={downloadResponses} disabled={loaded.status !== "ready" || responses.length === 0}><Download size={15} /> 엑셀 내려받기</button>
        </div>
        <div className="survey-response-table-wrap"><table className="recipient-table survey-response-table"><thead><tr><th>응답자</th><th className="is-center">만족도</th><th className="is-center">업무 도움</th><th className="is-center">추천</th><th className="is-center">응답일</th><th aria-label="상세" /></tr></thead><tbody>{visible.map((row) => <tr key={row.responseId} className="survey-response-row" tabIndex={0} onClick={() => setDetail(row)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setDetail(row); } }} aria-label={`${row.person?.name ?? "익명 응답"} 응답 상세`}>
          <td>{row.person ? <div className="survey-respondent"><strong>{row.person.name}</strong><small>{[row.person.company, row.person.title].filter(Boolean).join(" · ") || "—"}</small></div> : <span className="survey-anonymous">{row.identification === "unmatched" ? "미매칭 응답" : "익명 응답"}</span>}</td>
          <td>{row.answers.Q1 ? `${row.answers.Q1} / 5` : "—"}</td><td>{row.answers.Q2 ? `${row.answers.Q2} / 5` : "—"}</td><td>{row.answers.Q3 ? `${row.answers.Q3} / 10` : "—"}</td>
          <td>{md(row.responseDate)}</td><td className="survey-row-chevron"><ChevronRight size={16} aria-hidden="true" /></td>
        </tr>)}</tbody></table>{loaded.status === "loading" ? <EmptyState message="데이터를 불러오는 중입니다." /> : loaded.status === "error" ? <EmptyState message={LOAD_ERROR_MESSAGE} /> : visible.length === 0 && <EmptyState message="조건에 맞는 설문 응답이 없습니다." />}</div>
        <div className="pagination survey-response-pagination"><span>전체 {responses.length}건 중 {filtered.length ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, filtered.length)}` : "0"}건</span><div>{responses.length > 20 && <span className="select-wrap survey-page-size"><select value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }} aria-label="페이지당 표시 수"><option value="10">10건</option><option value="20">20건</option><option value="50">50건</option></select><ChevronDown size={14} aria-hidden="true" /></span>}<button className="page-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button><span>{page} / {pageCount}</span><button className="page-button" type="button" disabled={page >= pageCount} onClick={() => setPage(page + 1)}>›</button></div></div>
      </section>
    </div>
    <div className="modal-footer survey-admin-footer"><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div>
  </div>{detail && <SurveyResponseDetail response={detail} event={event} onClose={() => setDetail(null)} />}</div>;
}

export function SurveyManagementModal(props: ModalProps) {
  if (typeof document === "undefined") return null;
  return createPortal(<SurveyManagementModalContent {...props} />, document.body);
}


function SurveyResponseDetail({ response, event, onClose }: { response: ResponseRow; event: { id: string; name: string }; onClose: () => void }) {
  return <div className="modal-backdrop survey-detail-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}><div className="survey-detail-modal" role="dialog" aria-modal="true" aria-label="설문 응답 상세"><div className="modal-header"><div><h2>설문 응답 상세</h2><p>{event.name}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="상세 닫기"><X size={20} /></button></div><div className="survey-detail-content"><div className="survey-detail-person"><span>응답자</span><strong>{response.person?.name ?? "익명 응답"}</strong>{response.person && <><span>회사명</span><strong>{response.person.company || "—"}</strong><span>직함</span><strong>{response.person.title || "—"}</strong></>}{response.email && <><span>이메일</span><strong>{response.email}</strong></>}<span>응답일</span><strong>{formatResponseDate(response.responseDate)}</strong><span>식별 여부</span><strong>{response.identification === "identified" ? "식별 완료" : response.identification === "unmatched" ? "미매칭" : "익명"}</strong></div><div className="survey-detail-answers">{surveyTemplate.questions.map((question) => <div className="survey-detail-answer" key={question.id}><div><span>{question.id}</span><strong>{question.text}</strong></div>{question.id === "Q1" || question.id === "Q2" || question.id === "Q3" ? <><b>{response.answers[question.id] || "미응답"} / {question.id === "Q3" ? 10 : 5}점</b><div className="score-bar"><span style={{ width: response.answers[question.id] ? `${(Number(response.answers[question.id]) / (question.id === "Q3" ? 10 : 5)) * 100}%` : "0%" }} /></div></> : <p>{response.answers[question.id] || "미입력"}</p>}</div>)}</div></div><div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div></div></div>;
}
