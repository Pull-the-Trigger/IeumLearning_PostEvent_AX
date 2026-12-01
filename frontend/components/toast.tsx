import { X } from "lucide-react";

/** 오른쪽 아래 알림. 닫기 버튼을 눌러야 사라짐 */
export function Toast({ message, onClose }: { message: string; onClose: () => void }) {
  return <div className="app-toast" role="status"><span>{message}</span><button type="button" className="toast-close" onClick={onClose} aria-label="알림 닫기"><X size={14} /></button></div>;
}
