"use client";

import { useEffect, useState } from "react";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { useModalClose } from "@/lib/use-modal-close";
import { getSalesPerformance, getSalesRequest, getSalesRequests, type SalesPerformance, type SalesRequestDetail, type SalesRequestItem } from "@/lib/sales-api";

const routeOrder = [["맞춤 메일", "custom_mail"], ["문의 답변", "inquiry_reply"], ["과거 후속 연락 기록", "historical_followup"]] as const;
const statusOrder = [["확인 중", "checking"], ["회신 완료", "replied"], ["이관됨", "transferred"], ["과거 기록", "historical_unknown"]] as const;
const contactResultOrder = [["안내 완료", "complete"], ["추가 진행 예정", "accent"], ["연락 안 닿음", "warning"]] as const;
const routeLabels: Record<string, string> = { custom_mail: "맞춤 메일", inquiry_reply: "문의 답변", historical_followup: "과거 후속 연락 기록", unknown: "경로 미확인" };
const statusLabels: Record<string, string> = Object.fromEntries(statusOrder.map(([label, key]) => [key, label]));

function formatRate(value: number, total: number) { return total ? `${((value / total) * 100).toFixed(1)}%` : "—"; }
function resultLabel(value: string | null) { return value || "—"; }

function DetailModal({ detail, onClose }: { detail: SalesRequestDetail; onClose: () => void }) {
  useModalClose({ onClose });
  return <div className="modal-backdrop sales-modal-layer" role="presentation"><div className="recipient-modal sales-detail-modal" role="dialog" aria-modal="true">
    <div className="modal-header"><div><h2>{detail.customerName ?? "—"} · {detail.companyName ?? "—"}</h2><p>{detail.eventName ?? "—"} · {detail.title ?? "—"}</p></div><button className="icon-button" type="button" onClick={onClose} aria-label="닫기">×</button></div>
    <div className="sales-detail-body"><div className="sales-detail-columns">
      <div className="sales-detail-left">
        <section className="sales-info-card"><div className="sales-section-heading"><h3>영업 요청 기본 정보</h3></div><div className="sales-info-grid">
          <span>고객<strong>{detail.customerName ?? "—"}</strong></span><span>기업명<strong>{detail.companyName ?? "—"}</strong></span>
          <span>전달 경로<strong>{routeLabels[detail.route] ?? detail.route}</strong></span><span>업무 상태<strong>{statusLabels[detail.workStatus] ?? detail.workStatus}</strong></span>
          <span>연락 결과<strong>{resultLabel(detail.contactResult)}</strong></span><span>영업성과<strong>{detail.salesPerformance ? "집계 완료" : "미집계"}</strong></span>
        </div></section>
        <section className="sales-info-card"><div className="sales-section-heading"><h3>요청 및 처리 기록</h3></div><div className="sales-source-list">
          <article><strong>{routeLabels[detail.route] ?? detail.route}</strong><small>{detail.occurredAt ?? "날짜 미확인"} · {statusLabels[detail.workStatus] ?? detail.workStatus}</small><p>{detail.customerText ?? "고객 문의 원문 미기록"}</p>{detail.staffContext && <small>요청 내용: {detail.staffContext}</small>}{detail.contactMemo && <small>연락 메모: {detail.contactMemo}</small>}<small>{detail.verifiedHandoff ? "영업 전달 확인" : "전달 확인 없음"} · {detail.salesPerformance ? "영업성과 집계" : "영업성과 미집계"}</small></article>
        </div></section>
      </div>
      <div className="sales-detail-right">
        <section className="sales-compose-card sales-report-card"><div className="sales-section-heading"><h3>연락 결과</h3><span>조회 전용</span></div><div className="sales-info-grid">
          <span>회신 방식<strong>{detail.replyMode === "direct" ? "고객에게 직접 연락" : detail.replyMode === "marketing" ? "마케팅 팀에 회신" : "—"}</strong></span>
          <span>연락 결과<strong>{resultLabel(detail.contactResult)}</strong></span>
          <span>업무 상태<strong>{statusLabels[detail.workStatus] ?? detail.workStatus}</strong></span><span>성과 집계<strong>{detail.salesPerformance ? "집계 완료" : "미집계"}</strong></span>
        </div></section>
        <section className="sales-compose-card sales-report-card"><div className="sales-section-heading"><h3>연계 데이터</h3><span>실제 연결 정보</span></div><div className="sales-report-sections">
          <section><h4>현재 행사 참석</h4><p>{detail.currentParticipation ? "연결됨" : "기록 없음"}</p></section><section><h4>참여 이력</h4><p>{detail.participationHistory.length}건</p></section><section><h4>설문</h4><p>{detail.surveys.length}건</p></section><section><h4>과거 후속 연락</h4><p>{detail.interactions.length}건</p></section>
        </div></section>
      </div>
    </div></div>
    <div className="modal-footer"><button className="secondary-button" type="button" onClick={onClose}>닫기</button></div>
  </div></div>;
}

export function SalesPerformanceDetailPage({ initialEventId }: { initialEventId: string }) {
  const eventId = initialEventId;
  const [performance, setPerformance] = useState<SalesPerformance | null>(null);
  const [list, setList] = useState<{ items: SalesRequestItem[]; total: number; page: number; totalPages: number } | null>(null);
  const [source, setSource] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<SalesRequestDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([getSalesPerformance(eventId, controller.signal), getSalesRequests({ event_id: eventId, source_type: source || undefined, page, page_size: 20, sort_order: "desc" }, controller.signal)])
      .then(([stats, requests]) => { setError(null); setPerformance(stats); setList(requests); })
      .catch((reason) => { if (reason?.name !== "AbortError") setError("영업 성과를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [eventId, page, source]);

  const openDetail = (requestId: string) => {
    setDetailLoading(true);
    getSalesRequest(requestId).then(setDetail).catch(() => setError("영업 요청 상세를 불러오지 못했어요. 잠시 뒤 다시 눌러 주세요.")).finally(() => setDetailLoading(false));
  };

  return <div className="mail-page event-performance-page sales-performance-detail-page">
    <PageHeader href="/sales/event-performance" menuHref={`/sales/event-performance?event=${encodeURIComponent(eventId)}`} title="영업 성과 상세 분석" trail={[{ label: "영업 성과 상세 분석" }]} description={performance?.eventName ? `${performance.eventName} · ${performance.eventDate ?? ""}` : undefined} />
    {error && <section className="mail-card"><EmptyState message={error} /></section>}{loading && <section className="mail-card"><EmptyState message="불러오는 중…" /></section>}
    {!loading && performance && <>
      <section className="mail-section sales-performance-summary-section"><div className="event-performance-sales-metrics sales-performance-summary-metrics"><Stat label="전체 영업 요청" value={`${performance.totalRequestCount}건`} /><Stat label="영업 처리 완료" value={`${performance.completedRequestCount}건`} /><Stat label="영업성과" value={`${performance.salesPerformanceCount}건`} /><Stat label="영업성과 전환율" value={performance.salesPerformanceConversionRate == null ? "—" : `${performance.salesPerformanceConversionRate.toFixed(1)}%`} /></div></section>
      <div className="event-performance-detail-analysis-grid sales-performance-work-grid">
        <section className="mail-card event-performance-detail-block"><div className="event-performance-detail-heading"><h2>01. 영업 전달 경로</h2><span>전체 영업 요청 기준</span></div>{routeOrder.map(([label, key]) => { const count = performance.routes[key] ?? 0; const rate = formatRate(count, performance.totalRequestCount); return <button key={key} className="sales-performance-metric-row" type="button" onClick={() => { setSource(source === key ? "" : key); setPage(1); }}><span>{label}</span><strong>{count}건 · {rate}</strong><i><b style={{ width: performance.totalRequestCount ? rate : "0%" }} /></i></button>; })}<p className="sales-performance-card-total">전체 영업 요청 <strong>{performance.totalRequestCount}건</strong></p></section>
        <section className="mail-card event-performance-detail-block"><div className="event-performance-detail-heading"><h2>02. 영업 업무 처리 현황</h2><span>전체 영업 요청 기준</span></div>{statusOrder.map(([label, key]) => { const count = performance.processingStatus[key] ?? 0; const rate = formatRate(count, performance.totalRequestCount); return <div className={`sales-performance-metric-row sales-performance-status-row status-${key}`} key={key}><span>{label}</span><strong>{count}건 · {rate}</strong><i><b style={{ width: performance.totalRequestCount ? rate : "0%" }} /></i></div>; })}<p className="event-performance-note">과거 기록은 현재 업무 처리 상태를 확인할 수 없는 기존 후속 연락 이력입니다.</p></section>
      </div>
      <section className="mail-card sales-performance-contact-results"><div className="event-performance-detail-heading"><h2>03. 고객 연락 결과</h2><span>직접 연락 후 회신 완료 {performance.directCompletedCount}건 기준</span></div><div className="sales-contact-result-cards">{contactResultOrder.map(([label, tone]) => { const count = performance.contactResults[label] ?? 0; return <article key={label}><span>{label}</span><strong>{count}건</strong><small>{formatRate(count, performance.directCompletedCount)}</small><i className={`contact-${tone}`} /></article>; })}</div><div className="sales-contact-result-bar" aria-label={`고객 연락 결과 전체 ${performance.directCompletedCount}건`}>{contactResultOrder.map(([label, tone]) => { const count = performance.contactResults[label] ?? 0; return <i key={label} className={`contact-${tone}`} style={{ width: performance.directCompletedCount ? `${(count / performance.directCompletedCount) * 100}%` : "0%" }} />; })}</div>{!performance.directCompletedCount && <p className="event-performance-empty-copy">직접 연락 후 회신 완료된 업무가 없습니다.</p>}<p className="event-performance-note">추가 진행 예정으로 회신 완료된 업무를 영업성과로 집계합니다.</p></section>
      <section className="mail-card sales-performance-candidate-list"><div className="event-performance-detail-heading"><h2>04. 영업 요청 상세 목록</h2><span>총 {list?.total ?? 0}건</span></div>{list?.items.length ? <div className="data-table-wrap sales-table-wrap"><table className="recipient-table data-table sales-table"><thead><tr><th>고객</th><th>기업명</th><th>전달 경로</th><th>업무 상태</th><th>연락 결과</th><th>영업성과</th></tr></thead><tbody>{list.items.map((item) => <tr key={item.requestId} onClick={() => openDetail(item.requestId)}><td><button type="button" className="sales-customer-link" onClick={(event) => { event.stopPropagation(); openDetail(item.requestId); }}>{item.customerName ?? "—"}</button></td><td>{item.companyName ?? "—"}</td><td>{routeLabels[item.route] ?? item.route}</td><td>{statusLabels[item.workStatus] ?? item.workStatus}</td><td>{resultLabel(item.contactResult)}</td><td>{item.salesPerformance ? "집계 완료" : "미집계"}</td></tr>)}</tbody></table></div> : <EmptyState message={source ? "조건에 맞는 영업 요청이 없어요. 필터를 풀어 보세요." : "이 행사의 영업 요청·성과 기록이 없어요."} />}<div className="pagination"><span>전체 {list?.total ?? 0}건</span><div><button className="page-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button><span>{page} / {list?.totalPages || 1}</span><button className="page-button" type="button" disabled={page >= (list?.totalPages || 1)} onClick={() => setPage(page + 1)}>›</button></div></div></section>
    </>}
    {detailLoading && <EmptyState message="불러오는 중…" />}{detail && !detailLoading && <DetailModal detail={detail} onClose={() => setDetail(null)} />}
  </div>;
}

function Stat({ label, value }: { label: string; value: string }) { return <article className="event-performance-metric-card"><span>{label}</span><strong>{value}</strong></article>; }
