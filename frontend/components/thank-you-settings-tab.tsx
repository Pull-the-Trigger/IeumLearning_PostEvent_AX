"use client";

/**
 * 감사 메일 [자료·설문 링크] 탭의 발표 자료·설문 링크 설정 (GET/POST /thanks/{id}/settings).
 * 미공유 사유를 고르면 메일에 들어갈 고정 문단(GET template 의 fixed.slidesUnsharedBlocks)을 바로 보여 준다.
 */
import type { ReactNode } from "react";
import { ExternalLink, Save } from "lucide-react";
import { StatusText } from "@/components/status-text";
import type { ThanksTemplate, UnsharedReason } from "@/lib/thanks-api";

export type SettingsDraft = { surveyUrl: string; slidesUrl: string; slidesShared: boolean; unsharedReason: UnsharedReason | null };

function isHttpUrl(value: string) { return /^https?:\/\/[^\s@]+$/i.test(value.trim()); }

function UrlField({ label, value, disabled, onChange }: { label: string; value: string; disabled: boolean; onChange: (value: string) => void }) {
  return <label className="settings-field">{label}
    <div className="mail-link-field"><input value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled} placeholder="https://" /><button className="secondary-button compact-button" type="button" disabled={!isHttpUrl(value)} onClick={() => window.open(value.trim(), "_blank", "noopener,noreferrer")}><ExternalLink size={13} /> 링크 확인 ↗</button></div>
    {value && !isHttpUrl(value) && <small>http:// 또는 https:// 로 시작하고 공백·&apos;@&apos;가 없는 주소를 입력해 주세요.</small>}
  </label>;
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
      <h3>발표 자료</h3>
      <div className="segmented" role="group" aria-label="발표 자료 공유 여부">
        <button type="button" className={draft.slidesShared ? "active" : ""} aria-pressed={draft.slidesShared} disabled={disabled} onClick={() => onChange({ slidesShared: true, unsharedReason: null })}>링크 공유</button>
        <button type="button" className={!draft.slidesShared ? "active" : ""} aria-pressed={!draft.slidesShared} disabled={disabled} onClick={() => onChange({ slidesShared: false, unsharedReason: draft.unsharedReason ?? "instructor" })}>공유하지 않음</button>
      </div>
      {draft.slidesShared ? <UrlField label="발표 자료 링크" value={draft.slidesUrl} disabled={disabled} onChange={(slidesUrl) => onChange({ slidesUrl })} /> : <>
        <div className="settings-field">미공유 사유
          <div className="segmented" role="group" aria-label="미공유 사유">{(["instructor", "other"] as const).map((reason) => <button key={reason} type="button" className={draft.unsharedReason === reason ? "active" : ""} aria-pressed={draft.unsharedReason === reason} disabled={disabled} onClick={() => onChange({ unsharedReason: reason })}>{reason === "instructor" ? "강사 요청" : "기타"}</button>)}</div>
        </div>
        {reasonText && <div className="settings-preview"><span>메일에 들어갈 문단</span><p>{reasonText}</p></div>}
      </>}
    </section>
    <section className="settings-group">
      <h3>설문 링크</h3>
      <UrlField label="만족도 설문 링크 (설문 요청 문단에 들어가요)" value={draft.surveyUrl} disabled={disabled} onChange={(surveyUrl) => onChange({ surveyUrl })} />
      {syncSummary}
    </section>
    <div className="thank-you-card-actions">{dirty && <StatusText tone="warning">저장 안 됨</StatusText>}<span className="thank-you-actions-spacer" />{dirty && <button className="secondary-button" type="button" onClick={onCancel} disabled={busy}>취소</button>}<button className="primary-button" type="button" onClick={onSave} disabled={disabled || !dirty || invalid}><Save size={15} /> 저장</button></div>
  </div>;
}
