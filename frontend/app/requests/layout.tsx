import { InquiryFlowProvider } from "@/components/inquiry-flow-provider";

/** 문의 처리 세 화면이 예시 데이터 상태를 같이 씀 (화면을 옮겨도 이어짐, 새로고침하면 처음으로) */
export default function RequestsLayout({ children }: { children: React.ReactNode }) {
  return <InquiryFlowProvider>{children}</InquiryFlowProvider>;
}
