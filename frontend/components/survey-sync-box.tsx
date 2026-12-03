"use client";

/**
 * 만족도 설문 응답 시트 연결 박스 (구글 응답 시트 연결 시뮬레이션).
 * 감사 메일 [자료·설문 링크] 탭과 [만족도 설문 관리] 창이 같이 씀. 데이터·API 호출은 부르는 쪽(감사 메일 화면)이 맡고
 * 이 부품은 보여 주기와 입력만 한다. compact=true 는 [만족도 설문 관리] 창용 한 줄 모양 (기능은 같음). API: GET/POST /thanks/{id}/survey-sync, POST .../pull (backend/README.md)
 */
import { useState } from "react";
import { ExternalLink, RefreshCw, Upload } from "lucide-react";
import { SimulationBadge, StatusText } from "@/components/status-text";
import type { SurveySync, ThanksStatus } from "@/lib/thanks-api";

export type SyncNotice = { tone: "complete" | "warning" | "danger"; lines: string[] };
type Load<T> = { status: "loading" } | { status: "error" } | { status: "ready"; data: T };

function isHttpUrl(value: string) { return /^https?:\/\/[^\s@]+$/i.test(value.trim()); }
// [동기화](응답 가져오기)는 외부 설문 시트 연동이 정해질 때까지 막아 둔다. 기능 코드(onPull·서버 API)는 그대로.
const PULL_DISABLED_TIP = "외부 설문 시트와 연동하는 자리예요. 지금은 설문 파일 업로드를 써 주세요.";
const connectBadge = <SimulationBadge label="연결 시뮬레이션" tip="실제 구글 시트와 연결되지 않아요" />;
function mdTime(value: string) { return `${value.slice(5, 7)}.${value.slice(8, 10)} ${value.slice(11, 16)}`; }

export function SurveySyncBox({ sync, status, busy, notice, compact = false, onConnect, onDisconnect, onPull, onRetry, onUploadFile }: {
  sync: Load<SurveySync>; status: ThanksStatus; busy: boolean; notice: SyncNotice | null; compact?: boolean;
  onConnect: (sheetUrl: string) => void; onDisconnect: () => void; onPull: () => void; onRetry: () => void; onUploadFile: () => void;
}) {
  const [url, setUrl] = useState("");
  if (sync.status === "loading") return <div className="survey-sync-box"><span className="skeleton skeleton-line" /></div>;
  if (sync.status === "error") return <div className="survey-sync-box" role="alert"><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button className="secondary-button" type="button" onClick={onRetry}>다시 시도하기</button></div>;
  const data = sync.data;
  const note = status === "sent" ? "발송 완료된 행사라 동기화해도 초안은 바뀌지 않아요." : status === "scheduled" ? "발송 예정 행사예요. 새 응답으로 설문 요청이 빠지는 사람은 승인이 무효가 돼요." : null;
  const noticeBand = notice && <p className={`survey-sync-notice survey-sync-${notice.tone}`} role="status">{notice.lines.map((line, index) => <span key={`${index}-${line}`}>{index > 0 && <br />}{line}</span>)}</p>;

  if (compact) {
    return <div className="survey-sync-line-wrap">
      <div className="survey-sync-line">
        {data.connected ? <>
          <span className="survey-sync-state"><span className="survey-sync-dot" aria-hidden="true">●</span> 응답 시트 연결됨 · {data.lastSyncedAt ? `${mdTime(data.lastSyncedAt)} 동기화됨` : "아직 동기화 안 함"}</span>
          {connectBadge}
          <span className="survey-sync-spacer" />
          <button className="text-button" type="button" onClick={onUploadFile} disabled={busy}>파일 업로드</button>
          <button className="secondary-button" type="button" onClick={onPull} disabled title={PULL_DISABLED_TIP}><RefreshCw size={15} /> 동기화</button>
        </> : <>
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="응답 시트 주소 (https://docs.google.com/spreadsheets/…)" aria-label="응답 시트 주소" disabled={busy} />
          {connectBadge}
          <button className="text-button" type="button" onClick={onUploadFile} disabled={busy}>파일 업로드</button>
          <button className="secondary-button" type="button" onClick={() => onConnect(url.trim())} disabled={busy || !isHttpUrl(url)}><ExternalLink size={15} /> 연결</button>
        </>}
      </div>
      {noticeBand}
      {!data.connected && url && !isHttpUrl(url) && <small className="form-help">http:// 또는 https:// 로 시작하고 공백·&apos;@&apos;가 없는 주소를 넣어 주세요.</small>}
      {data.connected && <p className="survey-sync-sub">{data.sheetUrl && <a href={data.sheetUrl} target="_blank" rel="noopener noreferrer">{data.sheetUrl} ↗</a>}{note && <span>{note}</span>}<button className="text-button" type="button" onClick={onDisconnect} disabled={busy}>연결 끊기</button></p>}
    </div>;
  }

  return <div className="survey-sync-box">
    {noticeBand}
    <div className="survey-sync-head"><strong>만족도 설문 응답</strong>{connectBadge}</div>
    {data.connected ? <>
      <div className="survey-sync-row">
        <div className="survey-sync-copy">
          <span>구글 응답 시트 연결됨</span>
          {data.sheetUrl && <a href={data.sheetUrl} target="_blank" rel="noopener noreferrer">{data.sheetUrl} ↗</a>}
          <small>응답 <strong>{data.responseCount}</strong>건{data.lastSyncedAt ? "" : " · 아직 동기화 안 함"}</small>
        </div>
        <div className="survey-sync-action">{data.lastSyncedAt && <small>{mdTime(data.lastSyncedAt)} 동기화됨</small>}<button className="secondary-button" type="button" onClick={onPull} disabled title={PULL_DISABLED_TIP}><RefreshCw size={15} /> 동기화</button></div>
      </div>
      {note && <p className="form-help">{note}</p>}
      <button className="text-button survey-sync-disconnect" type="button" onClick={onDisconnect} disabled={busy}>연결 끊기</button>
    </> : <>
      <p className="form-help">행사 전에 만든 구글 설문의 응답 시트 주소를 넣으면 응답을 가져올 수 있어요. 지금 응답 {data.responseCount}건.</p>
      <div className="survey-sync-row">
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://docs.google.com/spreadsheets/…" aria-label="응답 시트 주소" disabled={busy} />
        <button className="secondary-button" type="button" onClick={() => onConnect(url.trim())} disabled={busy || !isHttpUrl(url)}><ExternalLink size={15} /> 연결</button>
      </div>
      {url && !isHttpUrl(url) && <small className="form-help">http:// 또는 https:// 로 시작하고 공백·&apos;@&apos;가 없는 주소를 넣어 주세요.</small>}
    </>}
    <button className="text-button survey-sync-upload" type="button" onClick={onUploadFile} disabled={busy}><Upload size={13} /> 파일 업로드</button>
  </div>;
}
