"use client";

import { useRef, useState, type ReactNode } from "react";
import { Info, Upload } from "lucide-react";

type UploadSchemaKey = "participation" | "surveys" | "interactions";
type CardDefinition = { key: UploadSchemaKey; title: string; description: string };

type PeopleRegistrationCardProps = {
  onSchema: (key: UploadSchemaKey) => void;
  onHistory: () => void;
  onFiles: (key: UploadSchemaKey, files: File[]) => void;
  onInteraction: () => void;
  /** 업로드 결과 줄 (✕로 닫기) */
  results?: ReactNode;
};

const CARDS: CardDefinition[] = [
  { key: "participation", title: "참가자 명단", description: "명단(01)을 업로드하면 감사 메일 초안이 함께 만들어져요." },
  { key: "surveys", title: "만족도 설문", description: "설문 응답 파일(02)을 업로드해요. 기준일 뒤 응답은 넣지 않아요." },
  { key: "interactions", title: "후속 연락 기록", description: "담당자 연락 기록(04)을 업로드하거나 한 건씩 남겨요." },
];

/** 업로드 카드 하나: 제목 + ⓘ 입력 양식, 설명, 끌어 놓기 칸, [파일 선택] (후속 연락 카드만 [연락 기록 직접 등록] 추가) */
function UploadCard({ card, onSchema, onFiles, onInteraction }: { card: CardDefinition; onSchema: () => void; onFiles: (key: UploadSchemaKey, files: File[]) => void; onInteraction?: () => void }) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const openFilePicker = () => inputRef.current?.click();

  return (
    <div className="registration-card">
      <div className="registration-card-heading">
        <strong>{card.title}</strong>
        <button className="text-button" type="button" onClick={onSchema}><Info size={13} aria-hidden="true" /> 입력 양식</button>
      </div>
      <small>{card.description}</small>
      <div
        className={`registration-dropzone${dragging ? " dragging" : ""}`}
        role="button"
        tabIndex={0}
        aria-label={`${card.title} 파일 끌어 놓기`}
        onClick={openFilePicker}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            openFilePicker();
          }
        }}
        onDragEnter={(event) => { event.preventDefault(); setDragging(true); }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          onFiles(card.key, [...event.dataTransfer.files]);
        }}
      >
        <Upload size={20} aria-hidden="true" />
        <span>파일을 끌어다 놓으세요</span>
        <em>엑셀 파일 (.xlsx)</em>
      </div>
      <input
        ref={inputRef}
        className="registration-file-input"
        type="file"
        multiple
        accept=".xlsx,.xls,.csv"
        aria-label={`${card.title} 파일 선택`}
        onChange={(event) => { const files = [...(event.target.files ?? [])]; event.target.value = ""; onFiles(card.key, files); }}
      />
      <div className="registration-card-actions">
        <button className="secondary-button" type="button" onClick={openFilePicker}><Upload size={14} /> 파일 선택</button>
        {onInteraction && <button className="secondary-button" type="button" onClick={onInteraction}>연락 기록 직접 등록</button>}
      </div>
    </div>
  );
}

export function PeopleRegistrationCard({ onSchema, onHistory, onFiles, onInteraction, results }: PeopleRegistrationCardProps) {
  return (
    <section className="mail-card data-registration-card">
      <div className="card-heading">
        <div>
          <span className="card-kicker">01</span>
          <h2>참가자 데이터 등록</h2>
        </div>
        <div className="data-management-actions">
          <button className="secondary-button" type="button" onClick={onHistory}>등록 이력</button>
        </div>
      </div>
      <div className="registration-grid">
        {CARDS.map((card) => (
          <UploadCard key={card.key} card={card} onSchema={() => onSchema(card.key)} onFiles={onFiles} onInteraction={card.key === "interactions" ? onInteraction : undefined} />
        ))}
      </div>
      {results}
    </section>
  );
}
