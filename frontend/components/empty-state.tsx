import type { ReactNode } from "react";

/** children: 빈 상태 아래에 놓는 행동 (예: [분석하기]) */
export function EmptyState({ message, children }: { message: string; children?: ReactNode }) { return <div className="empty-state">{message}{children}</div>; }
