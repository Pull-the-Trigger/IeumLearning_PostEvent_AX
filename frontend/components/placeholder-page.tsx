import { Construction } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { getNavigationItem } from "@/lib/navigation";

export function PlaceholderPage({ path }: { path: string }) {
  // 메뉴에 있는 주소면 공통 머리를 붙이고, catch-all 로 들어온 그 밖의 주소는 머리 없이 보여준다.
  const inMenu = path !== "/" && Boolean(getNavigationItem(path));
  return <div className={inMenu ? "mail-page placeholder-with-header" : undefined}>
    {inMenu && <PageHeader href={path} />}
    <div className="placeholder-page"><span className="placeholder-icon"><Construction size={24} /></span>{inMenu ? <p className="placeholder-title">준비 중인 화면입니다</p> : <h1>{path === "/" ? "홈" : "준비 중인 화면입니다"}</h1>}<p>이 화면은 곧 제공될 예정입니다.</p></div>
  </div>;
}
