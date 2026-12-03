import Link from "next/link";
import { ChevronRight } from "lucide-react";

/** 대시보드 섹션 머리. 제목 바로 옆에 meta(예: "5개 중 3개")와 전체 보기 링크를 한 덩어리로 둔다 (DESIGN_RULES 6-3). 서비스 안 링크라 › 를 쓴다. */
export function SectionHeader({ title, description, href, meta, linkLabel = "전체 보기" }: { title: string; description?: string; href?: string; meta?: string; linkLabel?: string }) {
  return <div className="section-header"><div>
    <div className="section-header-title"><h2>{title}</h2>{(meta || href) && <span className="section-header-aside">{meta && <span className="section-header-meta">{meta}</span>}{meta && href && <span className="section-header-dot" aria-hidden>·</span>}{href && <Link className="text-link" href={href}>{linkLabel}<ChevronRight size={14} aria-hidden /></Link>}</span>}</div>
    {description && <p>{description}</p>}
  </div></div>;
}
