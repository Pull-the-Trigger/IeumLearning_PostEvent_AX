import { InquiryFlowProvider } from "@/components/inquiry-flow-provider";

/** 문의 처리 세 화면이 API 실패 때 쓰는 예시 데이터 상태 (예시 모드에서 화면을 옮겨도 이어짐, 새로고침하면 처음으로) */
export default function RequestsLayout({ children }: { children: React.ReactNode }) {
  return <InquiryFlowProvider>{children}</InquiryFlowProvider>;
}
