"use client";

/** 데이터 관리 › 행사 표의 칸 (감사 메일·맞춤 메일 현황). 값은 GET /events 가 감사 메일·맞춤 메일 화면과 같은 함수로 계산한 것이고,
 *  단계 이름·색·기한 지남·발송 늦음 판정은 두 메일 화면과 같은 mail-common 의 함수를 쓴다. */
import { StatusText } from "@/components/status-text";
import { STAGE_LABEL, STAGE_TONE, isOverdue, isPastTarget, md, mdTime, stageOf } from "@/components/mail-common";
import type { StatusTone } from "@/lib/dashboard-data";
import type { EventRow } from "@/lib/data-management-data";

type Row = Record<string, unknown>;
const asEvent = (row: Row) => row as unknown as EventRow;

/** 칸 안 줄 (배지 줄 + 보조 글 줄들). 글자로 쓸 때(검색·내보내기·상세)는 줄을 " · "로 이음 */
type Cell = { badges: { tone: StatusTone; label: string }[]; lines: string[] };

function thanksCell(row: EventRow): Cell | null {
  const mail = row.thanksMail;
  if (!mail) return null;
  const stage = stageOf(mail);
  const badges: Cell["badges"] = [{ tone: STAGE_TONE[stage], label: STAGE_LABEL[stage] }];
  if (isOverdue(mail)) badges.push({ tone: "danger", label: "기한 지남" });
  const line = mail.status === "sent" ? `발송 ${md(mail.sentAt ?? row.thanksMailDate)}` : mail.sendBy ? `기한 ${mdTime(mail.sendBy)}` : "";
  return { badges, lines: line ? [line] : [] };
}

function personalCell(row: EventRow): Cell | null {
  const mail = row.personalMail;
  if (!mail) return null;
  const stage = stageOf(mail);
  const badges: Cell["badges"] = [{ tone: STAGE_TONE[stage], label: STAGE_LABEL[stage] }];
  if (isOverdue(mail)) badges.push({ tone: "danger", label: "기한 지남" });
  else if (isPastTarget(mail)) badges.push({ tone: "warning", label: "발송 늦음" });
  const lines: string[] = [];
  if (mail.phase === "after" && mail.attendanceUploaded) lines.push(`발송 ${mail.sentCount} / 대상 ${mail.finalCount}`);
  if (mail.targetBy && mail.sendBy) lines.push(`목표 ${md(mail.targetBy)} · 기한 ${md(mail.sendBy)}`);
  return { badges, lines };
}

function CellView({ cell }: { cell: Cell | null }) {
  if (!cell) return <>—</>;
  return <span className="data-status-cell"><span className="data-status-badges">{cell.badges.map((badge) => <StatusText key={badge.label} tone={badge.tone}>{badge.label}</StatusText>)}</span>{cell.lines.map((line) => <small key={line}>{line}</small>)}</span>;
}

const cellText = (cell: Cell | null) => (cell ? [cell.badges.map((badge) => badge.label).join(" "), ...cell.lines].join(" · ") : "—");

export const ThanksMailCell = ({ row }: { row: Row }) => <CellView cell={thanksCell(asEvent(row))} />;
export const PersonalMailCell = ({ row }: { row: Row }) => <CellView cell={personalCell(asEvent(row))} />;
export const thanksMailText = (row: Row) => cellText(thanksCell(asEvent(row)));
export const personalMailText = (row: Row) => cellText(personalCell(asEvent(row)));

export function EventNameCell({ row }: { row: Row }) {
  const event = asEvent(row);
  return <span className="data-status-cell"><strong>{event.eventName}</strong><small>{[event.eventId, event.eventType].filter(Boolean).join(" · ")}</small></span>;
}
export const eventNameText = (row: Row) => { const event = asEvent(row); return `${event.eventName} (${[event.eventId, event.eventType].filter(Boolean).join(" · ")})`; };
export const attendanceText = (row: Row) => { const event = asEvent(row); return `${event.attendedCount ?? "—"} / ${event.appliedCount ?? "—"}`; };
