"use client";

/**
 * 감사 메일 [자료·설문 링크] 탭의 발표 자료·설문 링크 설정 (GET/POST /thanks/{id}/settings).
 * 미공유 사유를 고르면 메일에 들어갈 고정 문단(GET template 의 fixed.slidesUnsharedBlocks)을 바로 보여 준다.
 * 공유 토글은 링크 값을 건드리지 않는다 (공유하지 않음이면 입력칸만 막고 값은 그대로 둠).
 */
import type { ReactNode } from "react";
import { ExternalLink, Save } from "lucide-react";
import { StatusText } from "@/components/status-text";
import type { ThanksTemplate, UnsharedReason } from "@/lib/thanks-api";

export type SettingsDraft = { surveyUrl: string; slidesUrl: string; slidesShared: boolean; unsharedReason: UnsharedReason | null };

function isHttpUrl(value: string) { return /^https?:\/\/[^\s@]+$/i.test(value.trim()); }

/** 입력칸 + [열기] 한 줄 (40px). 칸 이름은 묶음 제목이 대신하므로 aria-label 로만 둠 */
function UrlRow({ label, value, disabled, onChange }: { label: string; value: string; disabled: boolean; onChange: (value: string) => void }) {
  return <>
    <div className="settings-url-row">
      <input value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled} placeholder="https://" aria-label={label} />
      <button className="secondary-button" type="button" disabled={disabled || !isHttpUrl(value)} onClick={() => window.open(value.trim(), "_blank", "noopener,noreferrer")}><ExternalLink size={14} /> 열기</button>
    </div>
    {!disabled && value && !isHttpUrl(value) && <small className="settings-error">http:// 또는 https:// 로 시작하고 공백·&apos;@&apos;가 없는 주소를 입력해 주세요.</small>}
  </>;
}

export function MailSettingsForm({ template, draft, dirty, locked, busy, syncSummary, onChange, onCancel, onSave }: {
  template: ThanksTemplate; draft: SettingsDraft; dirty: boolean; locked: boolean; busy: boolean; syncSummary: ReactNode;
  onChange: (patch: Partial<SettingsDraft>) => void; onCancel: () => void; onSave: () => void;
}) {
  const disabled = locked || busy;
  const reasonText = draft.unsharedReason ? template.fixed.slidesUnsharedBlocks[draft.unsharedReason] : "";
  const invalid = !isHttpUrl(draft.surveyUrl) || (draft.slidesShared ? !isHttpUrl(draft.slidesUrl) : !draft.unsharedReason);
  return <div className="settings-form">
    <section className="settings-group">
      <div className="settings-group-head">
        <h3>발표 자료</h3>
        <div className="segmented" role="group" aria-label="발표 자료 공유 여부">
          <button type="button" className={draft.slidesShared ? "active" : ""} aria-pressed={draft.slidesShared} disabled={disabled} onClick={() => onChange({ slidesShared: true, unsharedReason: null })}>공유</button>
          <button type="button" className={!draft.slidesShared ? "active" : ""} aria-pressed={!draft.slidesShared} disabled={disabled} onClick={() => onChange({ slidesShared: false, unsharedReason: draft.unsharedReason ?? "instructor" })}>공유하지 않음</button>
        </div>
      </div>
      <UrlRow label="발표 자료 링크" value={draft.slidesUrl} disabled={disabled || !draft.slidesShared} onChange={(slidesUrl) => onChange({ slidesUrl })} />
      {!draft.slidesShared && <div className="settings-unshared">
        <div className="settings-reason"><span>미공유 사유</span>
          <div className="segmented" role="group" aria-label="미공유 사유">{(["instructor", "other"] as const).map((reason) => <button key={reason} type="button" className={draft.unsharedReason === reason ? "active" : ""} aria-pressed={draft.unsharedReason === reason} disabled={disabled} onClick={() => onChange({ unsharedReason: reason })}>{reason === "instructor" ? "강사 요청" : "기타"}</button>)}</div>
        </div>
        {reasonText && <div className="settings-preview"><span>메일에 들어갈 문단</span><p>{reasonText}</p></div>}
      </div>}
    </section>
    <section className="settings-group">
      <div className="settings-group-head settings-group-head-note"><h3>설문 링크</h3><small className="settings-note">(설문 요청 문단에 들어가요)</small></div>
      <UrlRow label="만족도 설문 링크" value={draft.surveyUrl} disabled={disabled} onChange={(surveyUrl) => onChange({ surveyUrl })} />
      {syncSummary}
    </section>
    <div className="thank-you-card-actions">{dirty && <StatusText tone="warning">저장 안 됨</StatusText>}<span className="thank-you-actions-spacer" />{dirty && <button className="secondary-button" type="button" onClick={onCancel} disabled={busy}>취소</button>}<button className="primary-button" type="button" onClick={onSave} disabled={disabled || !dirty || invalid}><Save size={15} /> 저장</button></div>
  </div>;
}
