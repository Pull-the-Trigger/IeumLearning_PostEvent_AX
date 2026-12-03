"use client";

import { useEffect, useRef } from "react";

/**
 * 창(모달) 닫기 공통 규칙 (DESIGN_RULES 6-5). 모든 창이 이 훅을 쓴다.
 * - 바깥(배경) 클릭으로는 어떤 창도 닫히지 않음. [닫기]·[취소] 버튼은 각 창이 그대로 가짐.
 * - Esc 로 닫음 (onClose). 확인창은 onClose 에 [취소]와 같은 함수를 넘김.
 *   · 한글 등 조합 중인 Esc(isComposing, keyCode 229)는 무시
 *   · 포커스가 입력칸(input·textarea·select·contenteditable) 안이면 첫 Esc 는 blur 만, 다음 Esc 에서 닫힘
 *   · busy 면 닫지 않음, 창이 겹치면 맨 위 창만, 다른 곳(날짜 선택기 등)이 처리한 키(defaultPrevented)는 무시
 * - open=false 면 스택에 넣지 않음 (같은 컴포넌트 안에서 조건부로 그리는 확인창용).
 * 사용: useModalClose({ onClose, busy });
 */
type Options = { onClose: () => void; busy?: boolean; open?: boolean };

const openModals: symbol[] = [];

function isEditable(el: Element | null): el is HTMLElement {
  if (!(el instanceof HTMLElement)) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

export function useModalClose({ onClose, busy = false, open = true }: Options) {
  const latest = useRef({ onClose, busy });
  useEffect(() => { latest.current = { onClose, busy }; });

  useEffect(() => {
    if (!open) return;
    const id = Symbol("modal");
    openModals.push(id);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (openModals[openModals.length - 1] !== id) return;
      event.preventDefault();
      const focused = document.activeElement;
      if (isEditable(focused)) { focused.blur(); return; }
      if (latest.current.busy) return;
      latest.current.onClose();
    };
    window.addEventListener("keydown", onKeyDown); // window: document 에 붙은 날짜 선택기 등이 먼저 처리(preventDefault)하게
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      const index = openModals.indexOf(id);
      if (index >= 0) openModals.splice(index, 1);
    };
  }, [open]);
}
