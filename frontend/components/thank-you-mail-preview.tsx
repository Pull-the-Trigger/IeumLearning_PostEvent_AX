"use client";

/**
 * 감사 메일 [메일 내용] 탭: 받는 사람 한 명 기준 미리보기 + 그 자리에서 문안 고치기.
 *
 * 문단 나누기: 본문 템플릿을 빈 줄(\n\n 이상) 기준으로 나누고 구분자는 그대로 보존한다.
 *   고친 문단만 바꿔 다시 이어 붙이므로 안 건드린 부분은 한 글자도 바뀌지 않는다.
 *   `{자료 문단}`·`{설문 문단}` 만 있는 문단은 구조 자리(고정 문단·설문 문단)로 보여 주고 고칠 수 없다.
 * 미리보기 글자는 backend/thanks_mail/build_thanks.py render() 와 같은 순서로 만든다 (renderPlain).
 *   저장 안 한 변경이 없을 때 이 글자와 실제 초안(API)을 비교해 다르면 알린다.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, Pencil } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { StatusText } from "@/components/status-text";
import type { ThanksRecipient, ThanksTemplate } from "@/lib/thanks-api";

export type MailTextDraft = { subjectTemplate: string; bodyTemplate: string; surveyAskBlock: string };
type TextField = keyof MailTextDraft;
type MailEvent = { eventName: string; eventDate: string };

const SLIDES_SLOT = "{자료 문단}";
const SURVEY_SLOT = "{설문 문단}";
const GREETING = "{이름} {직함}님";
const GREETING_MARK = "{__호칭__}";
const TOKEN_RE = /(\{[^{}\n]+\})/g;

/** 자동 입력 값 (build_thanks.render 의 values 와 같은 순서) */
function tokenValues(template: ThanksTemplate, person: ThanksRecipient, event: MailEvent): [string, string][] {
  const [, month, day] = event.eventDate.slice(0, 10).split("-").map(Number);
  const hasTitle = !!(person.title ?? "").trim();
  return [
    ["{행사명}", event.eventName], ["{M월 D일}", `${month}월 ${day}일`],
    ["{발표 자료 링크}", template.slidesShared ? template.slidesUrl.trim() : ""], ["{설문 링크}", template.surveyUrl.trim()],
    ["{이름}", person.name ?? ""], ["{직함}", hasTitle ? person.title.trim() : ""],
  ];
}

function slidesBlock(template: ThanksTemplate) {
  if (template.slidesShared) return template.fixed.slidesSharedBlock;
  return template.unsharedReason === "instructor" ? template.fixed.slidesUnsharedBlocks.instructor : template.fixed.slidesUnsharedBlocks.other;
}

function surveyBlock(template: ThanksTemplate, draft: MailTextDraft, person: ThanksRecipient) {
  return person.surveyIncluded ? draft.surveyAskBlock.replace(/^\n+|\n+$/g, "") : template.fixed.surveyThanksBlock;
}

/** 서버(build_thanks.render)와 같은 규칙으로 제목·본문 글자를 만듦 */
export function renderPlain(template: ThanksTemplate, draft: MailTextDraft, person: ThanksRecipient, event: MailEvent) {
  const hasTitle = !!(person.title ?? "").trim();
  const greeting = hasTitle ? `${person.name} ${person.title}님` : "담당자님";
  let body = `${draft.bodyTemplate.replace(/^\n+|\n+$/g, "")}\n\n${template.fixed.signature}`;
  body = body.replaceAll(GREETING, greeting).replaceAll(SLIDES_SLOT, slidesBlock(template)).replaceAll(SURVEY_SLOT, surveyBlock(template, draft, person));
  let subject = draft.subjectTemplate.trim();
  for (const [key, value] of tokenValues(template, person, event)) { body = body.replaceAll(key, value); subject = subject.replaceAll(key, value); }
  body = `${body.replace(/\n{3,}/g, "\n\n").trim()}\n`;
  return { subject, body };
}

/** 본문 → [앞 줄바꿈, 문단·구분자 번갈아(짝수 칸 = 문단), 뒤 줄바꿈] */
function splitBody(body: string) {
  const lead = body.match(/^\n*/)?.[0] ?? "";
  const trail = body.slice(lead.length).match(/\n*$/)?.[0] ?? "";
  const core = body.slice(lead.length, body.length - trail.length);
  return { lead, trail, parts: core ? core.split(/(\n{2,})/) : [] };
}

function replaceParagraph(body: string, index: number, text: string) {
  const { lead, trail, parts } = splitBody(body);
  const next = text.replace(/^\n+|\n+$/g, "");
  if (next) parts[index] = next;
  else if (index + 1 < parts.length) parts.splice(index, 2);        // 문단 + 뒤 구분자
  else if (index > 0) parts.splice(index - 1, 2);                    // 앞 구분자 + 마지막 문단
  else parts.splice(index, 1);
  return lead + parts.join("") + trail;
}

function count(text: string, token: string) { return text.split(token).length - 1; }

/** 자동 입력 값은 회색 칩으로. 직함이 없으면 '{이름} {직함}님' 은 '담당자님' 한 칩 */
function TemplateText({ text, values, hasTitle }: { text: string; values: Map<string, string>; hasTitle: boolean }) {
  const prepared = hasTitle ? text : text.replaceAll(GREETING, GREETING_MARK);
  return <>{prepared.split(TOKEN_RE).map((part, index) => {
    if (part === GREETING_MARK) return <span className="mail-token" key={index} title="직함이 없으면 '담당자님'">담당자님</span>;
    if (values.has(part)) { const value = values.get(part) ?? ""; return <span className="mail-token" key={index} title={part}>{value || tokenLabel(part)}</span>; }
    return <span key={index}>{part}</span>;
  })}</>;
}

function tokenLabel(token: string) { return token.replace(/^\{|\}$/g, ""); }

type EditKey = { field: "subjectTemplate" } | { field: "bodyTemplate"; index: number } | { field: "surveyAskBlock" };
function sameKey(a: EditKey | null, b: EditKey) { return !!a && a.field === b.field && (a.field !== "bodyTemplate" || b.field !== "bodyTemplate" || a.index === b.index); }

export function MailContentPreview({ template, draft, recipients, excluded, event, locked, textDirty, onChange }: {
  template: ThanksTemplate; draft: MailTextDraft; recipients: ThanksRecipient[]; excluded: Set<string>; event: MailEvent;
  locked: boolean; textDirty: boolean; onChange: (field: TextField, value: string) => void;
}) {
  const [email, setEmail] = useState("");
  const [editing, setEditing] = useState<EditKey | null>(null);
  const [editError, setEditError] = useState("");
  const asking = recipients.filter((person) => person.surveyIncluded);
  const thanked = recipients.filter((person) => !person.surveyIncluded);
  const person = recipients.find((item) => item.email === email) ?? asking[0] ?? recipients[0];
  if (!person) return <EmptyState message="메일 초안이 없어 미리보기를 표시할 수 없습니다." />;

  const hasTitle = !!(person.title ?? "").trim();
  const values = new Map(tokenValues(template, person, event));
  const { parts } = splitBody(draft.bodyTemplate);
  const plain = renderPlain(template, draft, person, event);
  const mismatch = !textDirty && (plain.subject !== person.subject || plain.body !== person.body);
  const editable = !locked;

  function startEdit(key: EditKey) { if (editable) { setEditError(""); setEditing(key); } }
  function apply(key: EditKey, text: string) {
    if (key.field === "bodyTemplate") {
      const body = replaceParagraph(draft.bodyTemplate, key.index, text);
      const problems = [SLIDES_SLOT, SURVEY_SLOT].filter((slot) => count(body, slot) !== 1);
      if (problems.length) { setEditError(`본문에 ${problems.join(", ")} 자리가 한 번 있어야 해요.`); return; }
      onChange("bodyTemplate", body);
    } else {
      const value = key.field === "subjectTemplate" ? text.replace(/\n+/g, " ").trim() : text.replace(/^\n+|\n+$/g, "");
      if (!value) { setEditError("비워 둘 수 없어요."); return; }
      onChange(key.field, value);
    }
    setEditing(null);
  }

  function editableBlock(key: EditKey, text: string, label: string, options: { singleLine?: boolean; className?: string } = {}) {
    const tokens = template.placeholders[key.field].filter((token) => token !== SLIDES_SLOT && token !== SURVEY_SLOT);
    if (sameKey(editing, key)) {
      return <div className={`mail-edit-open ${options.className ?? ""}`}>
        <TokenEditor initial={text} tokens={tokens} knownTokens={template.placeholders[key.field]} singleLine={!!options.singleLine} label={label} onCancel={() => { setEditing(null); setEditError(""); }} onApply={(next) => apply(key, next)} />
        {editError && <p className="thank-you-danger-text">{editError}</p>}
      </div>;
    }
    return <div className={`mail-block mail-block-editable ${editable ? "" : "is-locked"} ${options.className ?? ""}`} role={editable ? "button" : undefined} tabIndex={editable ? 0 : undefined} aria-label={editable ? `${label} 고치기` : undefined}
      onClick={() => startEdit(key)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); startEdit(key); } }}>
      <TemplateText text={text} values={values} hasTitle={hasTitle} />
      {editable && <span className="mail-block-hint" aria-hidden="true"><Pencil size={12} /> 고치기</span>}
    </div>;
  }

  function fixedBlock(text: string, note: string) {
    return <div className="mail-block mail-block-fixed" title={note}><TemplateText text={text} values={values} hasTitle={hasTitle} /><span className="mail-block-fixed-tag">고정</span></div>;
  }

  return <div className="mail-preview mail-preview-inline">
    <div className="preview-toolbar">
      <div className="select-wrap"><select value={person.email} onChange={(e) => { setEmail(e.target.value); setEditing(null); }} aria-label="미리볼 받는 사람">
        {asking.length > 0 && <optgroup label={`설문 요청 포함 (${asking.length}명)`}>{asking.map((item) => <option key={item.email} value={item.email}>{item.name} · {item.email}{excluded.has(item.email) ? " (제외)" : ""}</option>)}</optgroup>}
        {thanked.length > 0 && <optgroup label={`설문 요청 미포함 (${thanked.length}명)`}>{thanked.map((item) => <option key={item.email} value={item.email}>{item.name} · {item.email}{excluded.has(item.email) ? " (제외)" : ""}</option>)}</optgroup>}
      </select><ChevronDown size={15} /></div>
      <StatusText tone={person.surveyIncluded ? "pending" : "complete"}>{person.surveyIncluded ? `설문 요청 포함 (${asking.length}명)` : `설문 요청 미포함 (${thanked.length}명)`}</StatusText>
    </div>
    <div className="preview-meta"><span>발신자</span><strong>{person.sender}</strong><span>수신자</span><strong>{person.email}</strong><span>제목</span>{editableBlock({ field: "subjectTemplate" }, draft.subjectTemplate.trim(), "제목", { singleLine: true, className: "mail-subject" })}</div>
    <div className="mail-body">
      {parts.map((part, index) => {
        if (index % 2 === 1) return null;
        const trimmed = part.trim();
        if (trimmed === SLIDES_SLOT) return <div key={index}>{fixedBlock(slidesBlock(template), "발표 자료 문단 — 자료·설문 링크 탭의 공유 설정에 따라 바뀌어요.")}</div>;
        if (trimmed === SURVEY_SLOT) return <div key={index}>{person.surveyIncluded ? editableBlock({ field: "surveyAskBlock" }, draft.surveyAskBlock.replace(/^\n+|\n+$/g, ""), "설문 요청 문단") : fixedBlock(template.fixed.surveyThanksBlock, "응답 감사 문단 — 이미 응답한 사람에게 들어가요.")}</div>;
        return <div key={index}>{editableBlock({ field: "bodyTemplate", index }, part, `본문 ${index / 2 + 1}번째 문단`)}</div>;
      })}
      {fixedBlock(template.fixed.signature, "서명 — 모든 메일 끝에 붙어요.")}
    </div>
    {excluded.has(person.email) && <p className="preview-note">이 받는 사람은 발송 대상에서 제외되어 있습니다.</p>}
    {person.approvalInvalid && <p className="preview-note">승인 후 내용이 바뀌어 다시 승인이 필요해요.</p>}
    {mismatch && <details className="preview-note mail-mismatch"><summary>미리보기가 저장된 초안과 달라요. 실제 초안 보기</summary><pre>{`제목: ${person.subject}\n\n${person.body}`}</pre></details>}
  </div>;
}

/** 자동 입력 값을 칩(안을 못 고침)으로 다루는 작은 입력칸. 적용하면 칩을 {이름} 같은 글자로 되돌려 돌려줌 */
function TokenEditor({ initial, tokens, knownTokens, singleLine, label, onCancel, onApply }: { initial: string; tokens: string[]; knownTokens: string[]; singleLine: boolean; label: string; onCancel: () => void; onApply: (text: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const range = useRef<Range | null>(null);

  useLayoutEffect(() => {
    const root = ref.current;
    if (!root) return;
    root.replaceChildren(...initial.split(TOKEN_RE).filter(Boolean).map((part) => knownTokens.includes(part) ? chip(part) : document.createTextNode(part)));
    root.focus();
    const selection = window.getSelection();
    const end = document.createRange();
    end.selectNodeContents(root);
    end.collapse(false);
    selection?.removeAllRanges();
    selection?.addRange(end);
    range.current = end.cloneRange();
  }, [initial, knownTokens]);

  useEffect(() => {
    function remember() {
      const selection = window.getSelection();
      if (selection?.rangeCount && ref.current?.contains(selection.anchorNode)) range.current = selection.getRangeAt(0).cloneRange();
    }
    document.addEventListener("selectionchange", remember);
    return () => document.removeEventListener("selectionchange", remember);
  }, []);

  function insertNode(node: Node) {
    const root = ref.current;
    if (!root) return;
    root.focus();
    const target = range.current && root.contains(range.current.startContainer) ? range.current : (() => { const r = document.createRange(); r.selectNodeContents(root); r.collapse(false); return r; })();
    target.deleteContents();
    target.insertNode(node);
    const after = document.createRange();
    after.setStartAfter(node);
    after.collapse(true);
    const selection = window.getSelection();
    selection?.removeAllRanges();
    selection?.addRange(after);
    range.current = after.cloneRange();
  }

  return <div className="token-editor">
    <div ref={ref} className={`token-editor-input ${singleLine ? "single-line" : ""}`} contentEditable suppressContentEditableWarning role="textbox" aria-multiline={!singleLine} aria-label={label}
      onKeyDown={(e) => {
        if (e.key === "Escape") { e.preventDefault(); onCancel(); }
        else if (e.key === "Enter") { e.preventDefault(); if (!singleLine) insertNode(document.createElement("br")); }
      }}
      onPaste={(e) => { e.preventDefault(); const text = e.clipboardData.getData("text/plain"); insertNode(document.createTextNode(singleLine ? text.replace(/\n+/g, " ") : text)); }}
      onDrop={(e) => e.preventDefault()} />
    <div className="template-tokens"><span>자동 입력 항목</span>{tokens.map((token) => <button className="template-token" type="button" key={token} onMouseDown={(e) => e.preventDefault()} onClick={() => insertNode(chip(token))}>+ {tokenLabel(token)}</button>)}</div>
    <div className="token-editor-actions"><button className="secondary-button compact-button" type="button" onClick={onCancel}>취소</button><button className="secondary-button compact-button token-editor-apply" type="button" onClick={() => ref.current && onApply(serialize(ref.current))}>적용</button></div>
  </div>;
}

function chip(token: string) {
  const span = document.createElement("span");
  span.className = "mail-token";
  span.contentEditable = "false";
  span.dataset.token = token;
  span.textContent = tokenLabel(token);
  return span;
}

/** 편집기 내용 → 템플릿 글자 (칩 → {이름}, 줄바꿈 → \n, 줄 나눔 div → \n) */
function serialize(root: Node): string {
  let out = "";
  root.childNodes.forEach((child) => {
    if (child.nodeType === Node.TEXT_NODE) out += child.textContent ?? "";
    else if (child instanceof HTMLElement) {
      if (child.dataset.token) out += child.dataset.token;
      else if (child.tagName === "BR") out += "\n";
      else { if (/^(DIV|P)$/.test(child.tagName) && out && !out.endsWith("\n")) out += "\n"; out += serialize(child); }
    }
  });
  return out.replace(/ /g, " ");
}
