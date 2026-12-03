"use client";

/** 데이터 관리 › 행사 표의 칸 (감사 메일·맞춤 메일 현황). 값은 GET /events 가 감사 메일·맞춤 메일 화면과 같은 함수로 계산한 것이고,
 *  단계 이름·색·기한 지남·발송 늦음 판정은 두 메일 화면과 같은 mail-common 의 함수를 쓴다.
 *  한 줄 표라서 배지 대신 같은 tone 색 글자(status-text is-plain)로 보여 준다. */
import { STAGE_LABEL, STAGE_TONE, isOverdue, isPastTarget, md, mdTime, stageOf } from "@/components/mail-common";
import type { StatusTone } from "@/lib/dashboard-data";
import type { EventRow } from "@/lib/data-management-data";

type Row = Record<string, unknown>;
const asEvent = (row: Row) => row as unknown as EventRow;

/** 칸 한 줄: 앞 글(prefix, 예 "55/55") + 색 글자(label · detail). tip 은 마우스를 올리면 나오는 날짜, text 는 검색·내보내기·상세용 */
type Cell = { tone: StatusTone; prefix?: string; label: string; detail?: string; tip?: string; text: string };

function thanksCell(row: EventRow): Cell | null {
  const mail = row.thanksMail;
  if (!mail) return null;
  const stage = stageOf(mail);
  if (stage === "before") return { tone: STAGE_TONE[stage], label: STAGE_LABEL[stage], text: STAGE_LABEL[stage] };
  if (mail.status === "sent") { const detail = md(mail.sentAt ?? row.thanksMailDate); return { tone: "complete", label: STAGE_LABEL[stage], detail, text: `${STAGE_LABEL[stage]} · ${detail}` }; }
  const overdue = isOverdue(mail);
  const label = overdue ? "기한 지남" : STAGE_LABEL[stage];
  const detail = mail.sendBy ? (overdue ? mdTime(mail.sendBy) : `기한 ${mdTime(mail.sendBy)}`) : undefined;
  return { tone: overdue ? "danger" : STAGE_TONE[stage], label, detail, text: detail ? `${label} · ${detail}` : label };
}

function personalCell(row: EventRow): Cell | null {
  const mail = row.personalMail;
  if (!mail) return null;
  const stage = stageOf(mail);
  const overdue = isOverdue(mail);
  const late = !overdue && isPastTarget(mail);
  const label = overdue ? "기한 지남" : late ? "발송 늦음" : STAGE_LABEL[stage];
  const tone: StatusTone = overdue ? "danger" : late ? "warning" : STAGE_TONE[stage];
  const prefix = mail.phase === "after" && mail.attendanceUploaded ? `${mail.sentCount}/${mail.finalCount}` : undefined;
  const dates = [mail.targetBy ? `목표 ${md(mail.targetBy)}` : "", mail.sendBy ? `기한 ${md(mail.sendBy)}` : ""].filter(Boolean).join(" · ");
  return { tone, prefix, label, tip: dates || undefined, text: [prefix ? `${prefix} ${label}` : label, dates].filter(Boolean).join(" · ") };
}

function CellView({ cell }: { cell: Cell | null }) {
  if (!cell) return <>—</>;
  return <span className="data-inline-status" title={cell.tip}>{cell.prefix && <span className="data-inline-prefix">{cell.prefix}</span>}<span className={`status-text status-${cell.tone} is-plain`}>{cell.detail ? `${cell.label} · ${cell.detail}` : cell.label}</span></span>;
}

const cellText = (cell: Cell | null) => (cell ? cell.text : "—");

export const ThanksMailCell = ({ row }: { row: Row }) => <CellView cell={thanksCell(asEvent(row))} />;
export const PersonalMailCell = ({ row }: { row: Row }) => <CellView cell={personalCell(asEvent(row))} />;
export const thanksMailText = (row: Row) => cellText(thanksCell(asEvent(row)));
export const personalMailText = (row: Row) => cellText(personalCell(asEvent(row)));

export function EventNameCell({ row }: { row: Row }) {
  const event = asEvent(row);
  return <span className="data-name-cell"><strong>{event.eventName}</strong><small>{[event.eventId, event.eventType].filter(Boolean).join(" · ")}</small></span>;
}
export const eventNameText = (row: Row) => { const event = asEvent(row); return `${event.eventName} (${[event.eventId, event.eventType].filter(Boolean).join(" · ")})`; };
/** 참석 / 신청 ("38 / 47"). 신청 값이 비면 참석만 */
export const attendanceText = (row: Row) => {
  const event = asEvent(row) as { attendedCount?: number | string | null; appliedCount?: number | string | null };
  const has = (value: unknown) => value !== null && value !== undefined && value !== "";
  if (!has(event.attendedCount)) return has(event.appliedCount) ? `— / ${event.appliedCount}` : "—";
  return has(event.appliedCount) ? `${event.attendedCount} / ${event.appliedCount}` : String(event.attendedCount);
};
