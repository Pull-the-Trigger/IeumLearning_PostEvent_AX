import Link from "next/link";
import { Fragment } from "react";
import { Info } from "lucide-react";
import { StatusText } from "@/components/status-text";
import { getNavigationGroupByHref, getNavigationLabel } from "@/lib/navigation";

/** DESIGN_RULES 7장: 머리 배지는 이 두 가지만 쓴다. 예시 데이터 = muted, 발송 시뮬레이션 = warning + 아이콘 + 설명 */
export type PageBadge = "예시 데이터" | "발송 시뮬레이션";
/** 한 화면 안의 하위 화면 경로. 마지막 항목이 현재 위치, onClick 이 있으면 그 위치로 돌아가는 버튼 */
export type PageTrailItem = { label: string; onClick?: () => void };

type PageHeaderProps = {
  /** lib/navigation.ts 의 메뉴 주소. 경로·제목 이름을 여기서 찾는다 */
  href: string;
  description?: string;
  actions?: React.ReactNode;
  badge?: PageBadge;
  trail?: PageTrailItem[];
  /** trail 이 있을 때 메뉴 이름을 눌렀을 때의 동작 (목록으로 돌아가기). 없으면 href 링크 */
  onMenuClick?: () => void;
  /** h1 을 메뉴 이름 대신 이 값으로 (하위 화면용) */
  title?: string;
};

function Crumb({ label, onClick, href, current }: { label: string; onClick?: () => void; href?: string; current: boolean }) {
  if (current) return <strong aria-current="page">{label}</strong>;
  if (onClick) return <button type="button" className="page-breadcrumb-link" onClick={onClick}>{label}</button>;
  if (href) return <Link className="page-breadcrumb-link" href={href}>{label}</Link>;
  return <span>{label}</span>;
}

export function PageHeader({ href, description, actions, badge, trail = [], onMenuClick, title }: PageHeaderProps) {
  const menuLabel = getNavigationLabel(href);
  const group = getNavigationGroupByHref(href);
  const crumbs: { label: string; onClick?: () => void; href?: string }[] = [{ label: "홈", href: "/" }];
  if (group && group.kind !== "single") crumbs.push({ label: group.label });
  crumbs.push({ label: menuLabel, onClick: trail.length ? onMenuClick : undefined, href: trail.length && !onMenuClick ? href : undefined });
  crumbs.push(...trail);
  const hasSide = Boolean(badge || actions);
  return <header className="page-head">
    <nav className="page-breadcrumb" aria-label="현재 위치">
      {crumbs.map((crumb, index) => <Fragment key={`${index}-${crumb.label}`}>{index > 0 && <span className="page-breadcrumb-sep" aria-hidden>/</span>}<Crumb {...crumb} current={index === crumbs.length - 1} /></Fragment>)}
    </nav>
    <div className="page-title-row">
      <div className="page-title-text"><h1>{title ?? menuLabel}</h1>{description && <p>{description}</p>}</div>
      {hasSide && <div className="page-header-side">{badge && <PageBadgeText badge={badge} />}{actions}</div>}
    </div>
  </header>;
}

function PageBadgeText({ badge }: { badge: PageBadge }) {
  if (badge === "예시 데이터") return <StatusText tone="muted">{badge}</StatusText>;
  return <span className="page-badge-simulation" title="실제 메일은 발송되지 않아요" aria-label="발송 시뮬레이션: 실제 메일은 발송되지 않아요"><StatusText tone="warning"><Info size={13} aria-hidden="true" /> {badge}</StatusText></span>;
}
