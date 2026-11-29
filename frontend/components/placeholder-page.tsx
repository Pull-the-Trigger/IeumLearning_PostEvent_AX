import { Construction } from "lucide-react";

export function PlaceholderPage({ path }: { path: string }) {
  return <div className="placeholder-page"><span className="placeholder-icon"><Construction size={24} /></span><h1>{path === "/" ? "홈" : "준비 중인 화면입니다"}</h1><p>이 화면은 곧 제공될 예정입니다.</p></div>;
}
