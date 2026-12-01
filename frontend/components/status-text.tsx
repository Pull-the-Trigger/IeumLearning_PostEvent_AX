import { Info } from "lucide-react";
import type { StatusTone } from "@/lib/dashboard-data";

export function StatusText({ children, tone }: { children: React.ReactNode; tone: StatusTone }) {
  return <span className={`status-text status-${tone}`}>{children}</span>;
}

/** 시뮬레이션 배지 (DESIGN_RULES 7장): warning + ⓘ 아이콘 + 마우스를 올리면 설명. 발송 시뮬레이션(화면 머리)·연결 시뮬레이션(응답 시트)이 같이 씀 */
export function SimulationBadge({ label, tip }: { label: string; tip: string }) {
  return <span className="page-badge-simulation" title={tip} aria-label={`${label}: ${tip}`}><StatusText tone="warning"><Info size={13} aria-hidden="true" /> {label}</StatusText></span>;
}
