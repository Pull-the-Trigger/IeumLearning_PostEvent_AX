import { Suspense } from "react";
import { PersonalMailPage } from "@/components/personal-mail-page";

// 선택한 행사를 ?event=E05 로 유지하므로 useSearchParams 를 쓰는 화면을 Suspense 로 감쌈 (Next 16: 빌드 시 필요, 감사 메일과 같음)
export default function PersonalMailRoute() {
  return <Suspense fallback={null}><PersonalMailPage /></Suspense>;
}
