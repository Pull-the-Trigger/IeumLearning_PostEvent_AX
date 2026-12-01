"use client";

import React from "react";
import { FileText, Paperclip, Pencil, RefreshCw, Trash2, Upload } from "lucide-react";
import { AiMark } from "@/components/ai-mark";
import { EmptyState } from "@/components/empty-state";
import type { NewsletterCopyBlock, NewsletterRecord, Publication } from "@/lib/newsletter-data";

type CopyEditorProps = {
  record: NewsletterRecord;
  selectedContents: Publication[];
  onGenerate: () => void;
  onChange: (patch: Partial<NewsletterRecord>) => void;
  onUpdateBlock: (publicationId: string, next: Partial<NewsletterCopyBlock>) => void;
  onUpdateClosing: (closing: string) => void;
  onAttach: (event: React.ChangeEvent<HTMLInputElement>) => void;
  onRemoveAttachment: (id: string) => void;
  readOnly?: boolean;
  showToolbar?: boolean;
  showAttachments?: boolean;
  generating?: boolean;
  /** 원고 카드 위에 보여 줄 한 줄 (생성 실패·지난 발송 문안) */
  emptyMessage?: string;
};

function InlineEditable({ value, className, label, multiline = false, placeholder, onChange }: {
  value: string;
  className: string;
  label: string;
  multiline?: boolean;
  placeholder: string;
  onChange: (value: string) => void;
}) {
  const ref = React.useRef<HTMLElement>(null);

  React.useEffect(() => {
    if (ref.current && document.activeElement !== ref.current && ref.current.innerText !== value) {
      ref.current.innerText = value;
    }
  }, [value]);

  const handlePaste = (event: React.ClipboardEvent<HTMLElement>) => {
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain");
    document.execCommand("insertText", false, text);
  };

  const props = {
    ref: (node: HTMLElement | null) => { ref.current = node; },
    className,
    contentEditable: true,
    suppressContentEditableWarning: true,
    role: "textbox",
    "aria-label": label,
    "data-placeholder": placeholder,
    onInput: (event: React.FormEvent<HTMLElement>) => onChange(event.currentTarget.innerText ?? ""),
    onPaste: handlePaste,
  };

  return <div className="newsletter-editable">
    {multiline ? <div {...props} /> : <span {...props} />}
    <span className="newsletter-editable-hint" aria-hidden="true"><Pencil size={14} /></span>
  </div>;
}

function formatBytes(size?: number) {
  if (typeof size !== "number") return "";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.round(size / 1024)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export function NewsletterCopyEditor({ record, selectedContents, onGenerate, onChange, onUpdateBlock, onUpdateClosing, onAttach, onRemoveAttachment, readOnly = false, showToolbar = true, showAttachments = true, generating = false, emptyMessage }: CopyEditorProps) {
  const [zoom, setZoom] = React.useState<number | "fit">(0.75);
  const [fitZoom, setFitZoom] = React.useState(0.75);
  const [fitHeight, setFitHeight] = React.useState<number | undefined>(undefined);
  const toolbarRef = React.useRef<HTMLDivElement>(null);
  const viewportRef = React.useRef<HTMLDivElement>(null);
  const documentRef = React.useRef<HTMLElement>(null);
  const blocks = selectedContents.map((item) => record.copyBlocks?.find((block) => block.publicationId === item.id) ?? { publicationId: item.id, title: item.title, intro: "" });
  const serialize = (intro: string, currentBlocks: NewsletterCopyBlock[], closing: string) => [intro, ...currentBlocks.map((block) => {
    const content = selectedContents.find((item) => item.id === block.publicationId);
    return `## ${block.title}\n${block.intro}${content ? `\n${content.link}` : ""}`;
  }), closing].filter(Boolean).join("\n\n");

  const updateIntro = (intro: string) => onChange({ intro, body: serialize(intro, blocks, record.closing || ""), copyConfirmed: false });
  const updateBlock = (publicationId: string, next: Partial<NewsletterCopyBlock>) => {
    const nextBlocks = blocks.map((block) => block.publicationId === publicationId ? { ...block, ...next } : block);
    onUpdateBlock(publicationId, next);
    onChange({ body: serialize(record.intro, nextBlocks, record.closing || ""), copyConfirmed: false });
  };
  const updateClosing = (closing: string) => {
    onUpdateClosing(closing);
    onChange({ body: serialize(record.intro, blocks, closing), copyConfirmed: false });
  };
  const regenerate = () => {
    if ((record.intro.trim() || record.closing?.trim() || record.copyBlocks?.some((block) => block.title.trim() || block.intro.trim())) && !window.confirm("현재 원고를 새 원고로 덮어쓸까요?")) return;
    onGenerate();
  };

  const effectiveZoom = zoom === "fit" ? fitZoom : zoom;
  const copyFingerprint = record.copyBlocks?.map((block) => block.publicationId + ":" + block.title + ":" + block.intro).join("|") ?? "";
  React.useEffect(() => {
    if (zoom !== "fit") return;
    const viewport = viewportRef.current;
    const documentElement = documentRef.current;
    const toolbar = toolbarRef.current;
    if (!viewport || !documentElement || !toolbar) return;
    const card = viewport.closest<HTMLElement>(".newsletter-wizard-card");
    if (!card) return;
    const calculate = () => {
      const availableWidth = Math.max(320, viewport.clientWidth - 8);
      const availableHeight = Math.max(240, card.clientHeight - toolbar.offsetHeight - 14);
      const baseWidth = Math.max(1, documentElement.offsetWidth);
      const baseHeight = Math.max(1, documentElement.offsetHeight);
      const next = Math.min(1, availableWidth / baseWidth, availableHeight / baseHeight);
      setFitZoom(Math.max(0.5, Number(next.toFixed(2))));
      setFitHeight(availableHeight + 8);
    };
    calculate();
    const observer = new ResizeObserver(calculate);
    observer.observe(card);
    observer.observe(documentElement);
    window.addEventListener("resize", calculate);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", calculate);
    };
  }, [zoom, record.intro, record.closing, record.title, record.issue, selectedContents.length, copyFingerprint]);

  const renderText = (value: string, className: string, placeholder: string) => readOnly ? <div className={className}>{value || placeholder}</div> : null;
  return <section className={`newsletter-wizard-section newsletter-copy-step ${readOnly ? "newsletter-copy-readonly" : ""}`}>
    {showToolbar && <div ref={toolbarRef} className="newsletter-copy-toolbar">
      <p className="newsletter-copy-edit-help">제목이나 문구를 클릭하여 직접 편집하세요.</p>
      <div className="newsletter-copy-toolbar-actions">
        <label className="newsletter-zoom-control">문서 배율
          <select value={zoom} onChange={(event) => setZoom(event.target.value === "fit" ? "fit" : Number(event.target.value))}>
            <option value="fit">전체 보기</option>
            <option value="0.5">50%</option>
            <option value="0.75">75%</option>
            <option value="1">100%</option>
            <option value="1.25">125%</option>
          </select>
        </label>
        <button className="secondary-button" type="button" disabled={generating} onClick={regenerate}><RefreshCw size={14} /> {generating ? "원고 생성 중" : "원고 다시 생성"} <AiMark /></button>
      </div>
    </div>}
    {emptyMessage && !generating && <EmptyState message={emptyMessage} />}
    <div ref={viewportRef} className="newsletter-document-viewport" style={{ height: zoom === "fit" ? fitHeight : undefined }}>
    <article ref={documentRef} className="newsletter-document" style={{ zoom: effectiveZoom }} aria-label="뉴스레터 원고 편집기">
      <header className="newsletter-document-header">
        <strong>이음러닝 뉴스레터</strong>
        <span>{record.issue || "호수 미설정"}</span>
        <h1>{record.title || "뉴스레터 제목 미작성"}</h1>
      </header>
      <div className="newsletter-document-intro-divider" />
      {readOnly ? renderText(record.intro, "newsletter-document-intro", "도입부가 없습니다.") : <InlineEditable value={record.intro} className="newsletter-document-intro" label="뉴스레터 도입부" multiline placeholder="도입부를 입력하세요." onChange={updateIntro} />}
      <div className="newsletter-document-section-divider newsletter-document-major-divider" />
      {selectedContents.map((item, index) => <React.Fragment key={item.id}>
        <section className="newsletter-document-content">
          {readOnly ? renderText(blocks[index].title, "newsletter-document-content-title", item.title) : <InlineEditable value={blocks[index].title} className="newsletter-document-content-title" label={`${item.title} 소개 제목`} placeholder="콘텐츠 소개 제목을 입력하세요." onChange={(title) => updateBlock(item.id, { title })} />}
          {readOnly ? renderText(blocks[index].intro, "newsletter-document-content-body", "콘텐츠 소개글이 없습니다.") : <InlineEditable value={blocks[index].intro} className="newsletter-document-content-body" label={`${item.title} 소개글`} multiline placeholder="콘텐츠 소개글을 입력하세요." onChange={(intro) => updateBlock(item.id, { intro })} />}
          <a className="newsletter-document-link" href={item.link} target="_blank" rel="noreferrer">{item.link}</a>
        </section>
        {index < selectedContents.length - 1 && <div className="newsletter-document-section-divider" />}
      </React.Fragment>)}
      <div className="newsletter-document-section-divider newsletter-document-major-divider" />
      {readOnly ? renderText(record.closing || "", "newsletter-document-closing", "마무리 문구가 없습니다.") : <InlineEditable value={record.closing || ""} className="newsletter-document-closing" label="뉴스레터 마무리 문구" multiline placeholder="마무리 문구를 입력하세요." onChange={updateClosing} />}
    </article>
    </div>
    {showAttachments && <section className="newsletter-copy-attachments" aria-label="관련 파일 첨부">
      <div className="newsletter-copy-attachments-heading">
        <strong><Paperclip size={16} /> 관련 파일 첨부 ({record.attachments.length})</strong>
        <div className="newsletter-copy-attachment-actions">
          {/* [등록 자료 선택]은 미구현이라 숨김 (등록 자료 목록 API 가 생기면 추가) */}
          <label className="secondary-button newsletter-file-input-label"><Upload size={14} /> PC에서 첨부<input hidden type="file" multiple onChange={onAttach} /></label>
        </div>
      </div>
      <p className="newsletter-copy-attachments-help">첨부한 파일은 뉴스레터 발송 시 메일에 함께 첨부됩니다.</p>
      {record.attachments.length > 0 && <div className="newsletter-copy-attachment-list">
        {record.attachments.map((file) => <div className="newsletter-copy-attachment-item" key={file.id}>
          <FileText size={17} />
          <span><strong>{file.name}</strong><small>{file.source}{file.size === undefined ? "" : ` · ${formatBytes(file.size)}`}</small></span>
          <button className="icon-button" type="button" aria-label={`${file.name} 첨부파일 삭제`} onClick={() => onRemoveAttachment(file.id)}><Trash2 size={14} /></button>
        </div>)}
      </div>}
    </section>}
  </section>;
}
