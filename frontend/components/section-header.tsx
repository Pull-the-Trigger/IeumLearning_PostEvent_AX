import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

/** 대시보드 섹션 머리. meta: 제목 옆 작은 글자 (예: "5개 중 3개"), linkLabel: 오른쪽 링크 문구 (기본 "전체 보기") */
export function SectionHeader({ title, description, href, meta, linkLabel = "전체 보기" }: { title: string; description?: string; href?: string; meta?: string; linkLabel?: string }) {
  return <div className="section-header"><div><h2>{title}{meta && <span className="section-header-meta">{meta}</span>}</h2>{description && <p>{description}</p>}</div>{href && <Link className="text-link" href={href}>{linkLabel} <ArrowUpRight size={15} /></Link>}</div>;
}
