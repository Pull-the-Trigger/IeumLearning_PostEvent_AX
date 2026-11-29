"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { getVisibleItems, navigationGroups, type NavigationItem } from "@/lib/navigation";

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

/** variant link: 아이콘 + 이름 (홈·데이터 관리·설정) / sub: 소제목, 아이콘은 좁은 화면에서만 보인다 */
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
  return (
    <aside className="sidebar">
      <nav aria-label="주 메뉴">
        {navigationGroups.map((group) => {
          const items = getVisibleItems(group);
          if (items.length === 0) return null;
          const GroupIcon = group.icon;
          return <div className={`menu-group menu-group-${group.kind}${group.divider ? " menu-divider" : ""}`} key={group.id}>
            {group.kind === "task" && <div className="menu-group-title"><GroupIcon size={16} aria-hidden /><span className="menu-label">{group.label}</span></div>}
            {group.kind === "data" && <p className="menu-section-label">{group.label}</p>}
            {group.kind === "task"
              ? <div className="menu-sub">{items.map((item) => <MenuLink item={item} pathname={pathname} variant="sub" key={item.href} />)}</div>
              : items.map((item) => <MenuLink item={item} pathname={pathname} variant="link" key={item.href} />)}
          </div>;
        })}
      </nav>
    </aside>
  );
}
