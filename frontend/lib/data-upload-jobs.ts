/** 데이터 관리에 올린 파일 → 미리보기·저장 창(components/data-upload-dialog.tsx)에 넘길 일.
 *  참가자 명단·설문 응답은 감사 메일 업로드 API 를 그대로 씀 (행사 단위). */
import * as XLSX from "xlsx";
import type { UploadPlan, UploadSection } from "@/components/data-upload-dialog";
import { getEventRows } from "@/lib/data-management-data";
import { previewContentsFile, previewEventsFile, previewInteractionsFile, saveContentsFile, saveEventsFile, saveInteractionsFile, type RecordsFilePreview, type RowsPreview } from "@/lib/data-upload-api";
import { previewAttendance, previewSurveyFile, saveAttendance, saveSurveyFile, type AutoAnalysis, type SurveyFilePreview } from "@/lib/thanks-api";

export type UploadKind = "events" | "participation" | "surveys" | "interactions" | "contents";
export type ReloadKey = "events" | "customers" | "participation" | "surveys" | "interactions" | "contents";
export type UploadJob = { file: File; title: string; prepare: (eventId: string) => Promise<UploadPlan>; reloads: ReloadKey[]; needsEvent?: boolean };

const CHANGE_LABEL = { new: "새로 등록", update: "갱신", same: "변화 없음" } as const;
const errorMessage = (error: unknown) => (error instanceof Error ? error.message : String(error));

async function eventsPlan(file: File): Promise<UploadPlan> {
  const preview = await previewEventsFile(file);
  return {
    facts: [["행 수", `${preview.rowCount}행`], ["새 행사", `${preview.newEvents}건`], ["갱신", `${preview.updatedEvents}건`], ["변화 없음", `${preview.unchangedEvents}건`]],
    errors: preview.errors, warnings: preview.warnings, canSave: preview.canSave,
    table: { head: ["행사 ID", "행사명", "개최일", "처리"], rows: preview.rows.map((row) => [row.eventId, row.eventName, row.eventDate, CHANGE_LABEL[row.change]]) },
    save: async () => { const saved = await saveEventsFile(file); return { lines: [`행사 ${saved.newEvents}건 새로 등록, ${saved.updatedEvents}건 갱신했어요.`, ...saved.warnings], failed: false }; },
  };
}

/** 행 단위 안내 (참가자 명단·후속 연락 기록·발행 글 공통): 숫자 칸과 새·바뀐·넣지 않는 행 표 */
const FILE_FACTS = (rows: RowsPreview): [string, string][] => [["파일 행", `${rows.fileRows}행`], ["새로 들어옴", `${rows.newRows}행`], ["바뀜", `${rows.changedRows}행`], ["그대로", `${rows.sameRows}행`], ["넣지 않음", `${rows.skippedRows}행`]];
const changeText = (changes: { field: string; before: string; after: string }[]) => (changes.length ? changes.map((change) => `${change.field} ${change.before || "빈 칸"} → ${change.after || "빈 칸"}`).join(", ") : "—");
function rowSections(rows: RowsPreview): UploadSection[] {
  const more = (shown: number, total: number) => (total > shown ? [[`… 외 ${total - shown}행`, ""]] : []);
  return [
    { title: "새로 들어오는 행", head: ["줄", "내용"], rows: [...rows.newSamples.map((item) => [`${item.line}행`, item.label]), ...more(rows.newSamples.length, rows.newRows)] },
    { title: "바뀌는 행", head: ["줄", "내용", "바뀌는 칸"], rows: [...rows.changedSamples.map((item) => [`${item.line}행`, item.label, changeText(item.changes)]), ...more(rows.changedSamples.length, rows.changedRows).map((row) => [...row, ""])] },
    { title: "넣지 않는 행", head: ["줄", "내용", "이유"], rows: [...rows.skipped.map((item) => [`${item.line}행`, item.label, item.reason]), ...more(rows.skipped.length, rows.skippedRows).map((row) => [...row, ""])] },
  ];
}
/** 저장 결과 줄에도 같은 숫자를 씀 (미리보기와 저장 결과가 같은 분석 함수의 값) */
const savedText = (label: string, rows: RowsPreview | undefined, fallback: string) => (rows ? `${label} ${rows.saveRows}행을 저장했어요 (새로 ${rows.newRows}, 바뀜 ${rows.changedRows}, 그대로 ${rows.sameRows}${rows.skippedRows ? `, 넣지 않음 ${rows.skippedRows}` : ""}).` : fallback);

function recordsPlan<P extends RecordsFilePreview>(preview: P, label: string, save: () => Promise<P & { autoAnalysis?: AutoAnalysis }>, extra: [string, string][] = []): UploadPlan {
  const rows = preview.rowsPreview;
  return {
    facts: rows ? [...FILE_FACTS(rows), ...extra] : [["행 수", `${preview.rowCount}행`], ["새 기록", `${preview.newRows}건`], ["갱신", `${preview.updatedRows}건`], ["변화 없음", `${preview.unchangedRows}건`], ...extra],
    errors: preview.errors, warnings: preview.warnings, canSave: preview.canSave,
    sections: rows ? rowSections(rows) : undefined, saveCount: rows?.saveRows,
    save: async () => { const saved = await save(); return { lines: [savedText(label, saved.rowsPreview, `${label} ${saved.newRows}건 추가, ${saved.updatedRows}건 갱신했어요.`), ...(saved.autoAnalysis?.lines ?? [])], failed: false }; },
  };
}

async function attendancePlan(file: File, eventId: string): Promise<UploadPlan> {
  const preview = await previewAttendance(eventId, file);
  const rows = preview.rowsPreview;
  return {
    facts: [...(rows ? FILE_FACTS(rows) : [["행 수", `${preview.rowCount}행`], ["저장할 행", `${preview.validRows}행`]] as [string, string][]), ["출석", `${preview.attendedCount}명`], ["수신 동의", `${preview.consentCount}명`], ["처음 보는 참가자", `${preview.newPeople}명`]],
    errors: preview.errors, warnings: preview.warnings, canSave: preview.canSave,
    sections: rows ? rowSections(rows) : undefined, saveCount: rows?.saveRows,
    save: async () => { const saved = await saveAttendance(eventId, file); return { lines: [savedText(`${eventId} 참가자 명단`, saved.rowsPreview, `${eventId} 참가자 명단 ${saved.validRows}행을 저장했어요.`), ...saved.warnings, ...saved.autoAnalysis.lines], failed: false }; },
  };
}

/** '응답' 시트의 행사 ID 열에 있는 행사들 */
async function surveyFileEvents(file: File) {
  const workbook = XLSX.read(await file.arrayBuffer(), { type: "array" });
  const sheet = workbook.Sheets["응답"];
  if (!sheet) throw new Error("'응답' 시트를 찾지 못했어요.");
  const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(sheet, { defval: "" });
  const ids = [...new Set(rows.map((row) => String(row["행사 ID"] ?? "").trim()).filter(Boolean))].sort();
  if (!ids.length) throw new Error("'응답' 시트에서 행사 ID 열을 찾지 못했어요.");
  return ids;
}

/** 파일에 있는 등록된 행사마다 설문 업로드 API 를 차례로 부름 */
async function surveyPlan(file: File): Promise<UploadPlan> {
  const [ids, registered] = await Promise.all([surveyFileEvents(file), getEventRows()]);
  const known = new Set(registered.map((event) => event.eventId));
  const previews: SurveyFilePreview[] = [];
  for (const id of ids.filter((value) => known.has(value))) previews.push(await previewSurveyFile(id, file));
  const targets = previews.filter((preview) => preview.canSave && preview.newRows > 0);
  const missing = ids.filter((id) => !known.has(id));
  const warnings = missing.length ? [`등록되지 않은 행사(${missing.join(", ")}) 응답은 넣지 않아요.`] : [];
  const errors: string[] = [];
  if (!previews.length) errors.push("파일의 행사가 하나도 등록되어 있지 않아요. 데이터 관리 › 행사에서 먼저 등록해 주세요.");
  else if (!targets.length) {
    const blocked = [...new Set(previews.flatMap((preview) => preview.errors))];
    if (blocked.length) errors.push(...blocked); else warnings.push("새로 넣을 응답이 없어요.");
  }
  const total = (pick: (preview: SurveyFilePreview) => number) => targets.reduce((sum, preview) => sum + pick(preview), 0);
  return {
    facts: [["저장할 행사", `${targets.length}개`], ["새 응답", `${total((preview) => preview.newRows)}건`], ["익명 처리", `${total((preview) => preview.unknownEmailRows)}건`]],
    errors, warnings, canSave: targets.length > 0,
    table: { head: ["행사", "새 응답", "이미 있음", "기준일 뒤", "처리"], rows: previews.map((preview) => [preview.eventId, `${preview.newRows}건`, `${preview.duplicateRows}건`, `${preview.futureRows}건`, preview.canSave ? (preview.newRows ? "저장" : "새 응답 없음") : preview.errors.join(" ")]) },
    save: async () => {
      const lines: string[] = [];
      const auto = new Set<string>();   // 행사마다 같은 안내가 오므로 한 번씩만
      let added = 0;
      let failed = false;
      for (const target of targets) {
        try {
          const saved = await saveSurveyFile(target.eventId, file);
          added += saved.newResponses;
          lines.push(`${target.eventId} 응답 ${saved.newResponses}건 저장`);
          saved.autoAnalysis.lines.forEach((line) => auto.add(line));
        } catch (error) {
          failed = true;
          lines.push(`${target.eventId} 저장 실패: ${errorMessage(error)}`);
        }
      }
      return { lines: [`설문 응답 ${added}건을 저장했어요.`, ...lines, ...auto], failed };
    },
  };
}

export function uploadJob(kind: UploadKind, file: File): UploadJob {
  if (kind === "events") return { file, title: "행사 목록 업로드", reloads: ["events"], prepare: () => eventsPlan(file) };
  if (kind === "participation") return { file, title: "참가자 명단 업로드", reloads: ["participation", "customers", "events", "interactions"], needsEvent: true, prepare: (eventId) => attendancePlan(file, eventId) };
  if (kind === "surveys") return { file, title: "만족도 설문 업로드", reloads: ["surveys", "events", "customers"], prepare: () => surveyPlan(file) };
  if (kind === "interactions") return { file, title: "후속 연락 기록 업로드", reloads: ["interactions"], prepare: async () => { const preview = await previewInteractionsFile(file); return recordsPlan(preview, "후속 연락 기록", () => saveInteractionsFile(file), [["고객 연결", `${preview.linkedRows}건`]]); } };
  return { file, title: "발행 글 목록 업로드", reloads: ["contents"], prepare: async () => recordsPlan(await previewContentsFile(file), "발행 글", () => saveContentsFile(file)) };
}
