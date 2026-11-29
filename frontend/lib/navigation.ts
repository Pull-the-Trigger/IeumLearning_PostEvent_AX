import { BookOpen, CalendarDays, Database, FileText, Home, Inbox, Mail, Mails, MessageCircle, MessageSquareReply, MessagesSquare, Newspaper, NotebookTabs, Presentation, Settings, Target, TrendingUp, Users } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type TaskMenuGroupId = "followUp" | "broadcast" | "requests" | "sales";
/** hidden: 라우트·화면은 남겨두고 사이드바에서만 숨김 */
export type NavigationItem = { label: string; href: string; icon?: LucideIcon; hidden?: boolean };
/** single: 아이콘 + 이름 한 줄 (홈·설정) / task: 큰 제목(아이콘 + 진한 글씨) + 소제목 (업무 그룹·데이터 관리) */
export type NavigationGroupKind = "single" | "task";
export type NavigationGroup = { id: string; label: string; icon: LucideIcon; kind: NavigationGroupKind; items: NavigationItem[]; divider?: boolean; taskGroupId?: TaskMenuGroupId };

// 메뉴 이름은 이 파일에서만 관리한다. 다른 곳에서는 getNavigationLabel(href) 로 가져다 쓴다.
export const navigationGroups: NavigationGroup[] = [
  { id: "home", label: "홈", icon: Home, kind: "single", items: [{ label: "홈", href: "/", icon: Home }] },
  { id: "followUp", label: "행사 후속 연락", icon: Mails, kind: "task", taskGroupId: "followUp", items: [{ label: "감사 메일", href: "/follow-up/thank-you", icon: Mail }, { label: "맞춤 메일", href: "/follow-up/personal-mail", icon: MessageCircle }] },
  { id: "broadcast", label: "콘텐츠 발송", icon: Newspaper, kind: "task", taskGroupId: "broadcast", items: [{ label: "뉴스레터", href: "/broadcast/newsletter", icon: NotebookTabs }, { label: "맞춤 콘텐츠", href: "/broadcast/personal-content", icon: BookOpen }] },
  { id: "requests", label: "문의 처리", icon: MessagesSquare, kind: "task", taskGroupId: "requests", items: [{ label: "문의 답변", href: "/requests/replies", icon: MessageCircle }, { label: "부서별 요청함", href: "/requests/collaboration", icon: Inbox }, { label: "부서 회신 모아보기", href: "/requests/department-replies", icon: MessageSquareReply }] },
  { id: "sales", label: "성과", icon: TrendingUp, kind: "task", taskGroupId: "sales", items: [{ label: "행사 성과", href: "/sales/event-performance", icon: Presentation }, { label: "영업 관리", href: "/sales/pipeline", icon: Target, hidden: true }] },
  { id: "data", label: "데이터 관리", icon: Database, kind: "task", divider: true, items: [{ label: "행사", href: "/data/events", icon: CalendarDays }, { label: "참가자", href: "/data/people", icon: Users }, { label: "콘텐츠·자료", href: "/data/content", icon: FileText }] },
  { id: "settings", label: "설정", icon: Settings, kind: "single", divider: true, items: [{ label: "설정", href: "/settings", icon: Settings }] },
];

export function getNavigationGroup(id: TaskMenuGroupId) {
  return navigationGroups.find((group) => group.taskGroupId === id)!;
}

export function getVisibleItems(group: NavigationGroup) {
  return group.items.filter((item) => !item.hidden);
}

export function getNavigationItem(href: string) {
  for (const group of navigationGroups) {
    const item = group.items.find((entry) => entry.href === href);
    if (item) return item;
  }
  return undefined;
}

export function getNavigationLabel(href: string) {
  const item = getNavigationItem(href);
  if (!item) throw new Error(`navigation.ts 에 없는 메뉴 주소입니다: ${href}`);
  return item.label;
}

/** href 가 들어 있는 그룹 (숨긴 항목 포함) */
export function getNavigationGroupByHref(href: string) {
  return navigationGroups.find((group) => group.items.some((item) => item.href === href));
}
