"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Save, X } from "lucide-react";
import { StatusText } from "@/components/status-text";
import { useModalClose } from "@/lib/use-modal-close";

/** 저장 결과. lines 는 창에 보여 줄 문장, 첫 줄은 등록 이력에도 남김 */
export type UploadOutcome = { lines: string[]; failed: boolean };
/** 미리보기 결과 + 그 파일을 저장하는 함수 */
/** sections: 새로 들어오는 행·바뀌는 행·넣지 않는 행 같은 표 여러 개. saveCount: 저장 버튼에 보여 줄 저장할 행 수 */
export type UploadSection = { title: string; head: string[]; rows: string[][] };
export type UploadPlan = { facts: [string, string][]; errors: string[]; warnings: string[]; table?: { head: string[]; rows: string[][] }; sections?: UploadSection[]; saveCount?: number; canSave: boolean; save: () => Promise<UploadOutcome> };
export type UploadEventOption = { eventId: string; eventName: string };

const errorMessage = (error: unknown) => (error instanceof Error ? error.message : String(error));

type Props = {
  title: string;
  fileName: string;
  /** 저장하지 않고 파일을 확인. 같은 파일 창에서는 같은 함수를 넘겨야 함 */
  prepare: (eventId: string) => Promise<UploadPlan>;
  /** 행사를 골라야 하는 파일(참가자 명단)만 */
  events?: UploadEventOption[];
  initialEventId?: string;
  onSaved: (outcome: UploadOutcome) => void;
  onClose: () => void;
};

/** 데이터 관리 업로드 창: 미리보기 → 저장 (감사 메일 업로드 창과 같은 모양) */
export function DataUploadDialog({ title, fileName, prepare, events, initialEventId = "", onSaved, onClose }: Props) {
  const [eventId, setEventId] = useState(initialEventId);
  const [loaded, setLoaded] = useState<{ eventId: string; plan?: UploadPlan; message?: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [outcome, setOutcome] = useState<UploadOutcome | null>(null);
  const [saveError, setSaveError] = useState("");
  const needsEvent = events !== undefined;
  const waiting = needsEvent && !eventId;

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, []);

  useEffect(() => {
    if (waiting) return;
    let stale = false;
    prepare(eventId)
      .then((plan) => { if (!stale) setLoaded({ eventId, plan }); })
      .catch((error) => { if (!stale) setLoaded({ eventId, message: errorMessage(error) }); });
    return () => { stale = true; };
  }, [prepare, eventId, waiting]);

  const current = loaded && loaded.eventId === eventId ? loaded : null;
  const plan = current?.plan;

  async function save() {
    if (!plan?.canSave || saving) return;
    setSaving(true);
    setSaveError("");
    try {
      const result = await plan.save();
      setOutcome(result);
      onSaved(result);
    } catch (error) {
      setSaveError(errorMessage(error));
      onSaved({ lines: [errorMessage(error)], failed: true });
    }
    setSaving(false);
  }

  useModalClose({ onClose, busy: saving }); if (typeof document === "undefined") return null;
  return createPortal(<div className="modal-backdrop upload-backdrop" role="presentation"><div className="upload-modal" role="dialog" aria-modal="true" aria-labelledby="data-upload-title">
    <div className="modal-header"><div><h2 id="data-upload-title">{title}</h2><p>{fileName}</p></div><button className="icon-button" onClick={onClose} type="button" aria-label="닫기" disabled={saving}><X size={20} /></button></div>
    <div className="upload-modal-body">
      {outcome ? <ul className="upload-messages">{outcome.lines.map((line, index) => { const autoFailed = line.startsWith("자동 분석 실패"); return <li key={`${index}-${line}`}><StatusText tone={outcome.failed ? "danger" : autoFailed ? "warning" : "complete"}>{outcome.failed || autoFailed ? "확인" : "저장"}</StatusText><span>{line}</span></li>; })}</ul> : <>
        {needsEvent && <label className="data-form-field"><span>행사 *</span><select value={eventId} onChange={(event) => { setEventId(event.target.value); setSaveError(""); }} disabled={saving}><option value="">선택하세요</option>{events.map((item) => <option key={item.eventId} value={item.eventId}>{item.eventId} · {item.eventName}</option>)}</select></label>}
        {waiting ? <p className="form-help">{events.length ? "행사를 고르면 파일 내용을 확인합니다." : "등록된 행사가 없어요. 데이터 관리 › 행사에서 먼저 등록해 주세요."}</p>
          : !current ? <><span className="skeleton skeleton-line" /><p className="form-help">파일 내용을 확인하는 중…</p></>
          : !plan ? <ul className="upload-messages"><li><StatusText tone="danger">오류</StatusText><span>{current.message}</span></li></ul>
          : <>
            {plan.facts.length > 0 && <div className="upload-facts">{plan.facts.map(([label, value]) => <div className="fact" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>}
            {plan.errors.length || plan.warnings.length ? <ul className="upload-messages">{plan.errors.map((line) => <li key={`e-${line}`}><StatusText tone="danger">오류</StatusText><span>{line}</span></li>)}{plan.warnings.map((line) => <li key={`w-${line}`}><StatusText tone="warning">확인</StatusText><span>{line}</span></li>)}</ul> : <p className="upload-ok"><StatusText tone="complete">확인 완료</StatusText> 오류·경고가 없어요.</p>}
            {plan.table && plan.table.rows.length > 0 && <table className="recipient-table"><thead><tr>{plan.table.head.map((label) => <th key={label}>{label}</th>)}</tr></thead><tbody>{plan.table.rows.map((row, index) => <tr key={index}>{row.map((value, cell) => <td key={cell}>{value}</td>)}</tr>)}</tbody></table>}
            {plan.sections?.filter((section) => section.rows.length > 0).map((section) => <section className="upload-section" key={section.title}><h3>{section.title}</h3><table className="recipient-table"><thead><tr>{section.head.map((label) => <th key={label}>{label}</th>)}</tr></thead><tbody>{section.rows.map((row, index) => <tr key={index}>{row.map((value, cell) => <td key={cell}>{value}</td>)}</tr>)}</tbody></table></section>)}
          </>}
      </>}
    </div>
    <div className="modal-footer"><span className="thank-you-danger-text" role={saveError ? "alert" : undefined}>{saveError}</span><div>{outcome ? <button className="primary-button" type="button" onClick={onClose}>닫기</button> : <><button className="secondary-button" type="button" onClick={onClose} disabled={saving}>취소</button><button className="primary-button" type="button" onClick={save} disabled={!plan?.canSave || saving}>{saving ? "저장하는 중…" : <><Save size={15} /> {plan?.saveCount !== undefined ? `${plan.saveCount}행 저장` : "저장"}</>}</button></>}</div></div>
  </div></div>, document.body);
}
