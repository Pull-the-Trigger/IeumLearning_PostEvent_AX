"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { getVisibleItems, navigationGroups, type NavigationItem } from "@/lib/navigation";

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

/** variant link: 아이콘 + 이름 (홈·설정) / sub: 소제목, 아이콘은 좁은 화면에서만 보인다 */
function MenuLink({ item, pathname, variant }: { item: NavigationItem; pathname: string; variant: "link" | "sub" }) {
  const Icon = item.icon;
  const active = isActive(pathname, item.href);
  return <Link className={`${variant === "link" ? "menu-link" : "menu-item"}${active ? " active" : ""}`} href={item.href} aria-current={active ? "page" : undefined} title={item.label}>
    {Icon ? <Icon size={16} className={variant === "sub" ? "menu-compact-icon" : undefined} aria-hidden /> : null}
    <span className="menu-label">{item.label}</span>
  </Link>;
}

export function Sidebar() {
  const pathname = usePathname();
  const asideRef = useRef<HTMLElement>(null);
  // 데이터 관리(/data/...)로 이동하면 그 메뉴가 보이게 사이드바를 스크롤. 경로가 바뀔 때만 실행 → 같은 페이지에서 직접 스크롤한 건 그대로
  useEffect(() => {
    if (!pathname.startsWith("/data/")) return;
    asideRef.current?.querySelector<HTMLElement>("nav .active")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [pathname]);
  return (
    <aside className="sidebar" ref={asideRef}>
      <nav aria-label="주 메뉴">
        {navigationGroups.map((group) => {
          const items = getVisibleItems(group);
          if (items.length === 0) return null;
          const GroupIcon = group.icon;
          return <div className={`menu-group menu-group-${group.kind}${group.divider ? " menu-divider" : ""}`} key={group.id}>
            {group.kind === "task" && <div className="menu-group-title"><GroupIcon size={16} aria-hidden /><span className="menu-label">{group.label}</span></div>}
            {group.kind === "task"
              ? <div className="menu-sub">{items.map((item) => <MenuLink item={item} pathname={pathname} variant="sub" key={item.href} />)}</div>
              : items.map((item) => <MenuLink item={item} pathname={pathname} variant="link" key={item.href} />)}
          </div>;
        })}
      </nav>
    </aside>
  );
}
