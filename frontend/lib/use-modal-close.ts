"use client";

import { useEffect, useRef, type MouseEvent } from "react";

/**
 * 창(모달) 닫기 공통 규칙 (DESIGN_RULES 6-5).
 * - 보기·확인 창: closeOnOutside=true → 배경 클릭·Esc 로 onClose. 확인창은 onClose 에 [취소]와 같은 함수를 넘김.
 * - 입력·편집 창: closeOnOutside=false(기본) → [닫기]/[취소] 버튼으로만 닫힘.
 * - 배경 클릭은 mousedown·click 이 둘 다 배경일 때만 (창 안에서 드래그하다 밖에서 떼도 안 닫힘).
 * - 창이 겹치면 Esc 는 맨 위 창만 처리 (맨 위가 입력 창이면 아무것도 안 닫힘). busy 면 닫지 않음.
 * - open=false 면 스택에 넣지 않음 (같은 컴포넌트 안에서 조건부로 그리는 확인창용).
 * 사용: const backdrop = useModalClose({ onClose, closeOnOutside: true }); <div className="modal-backdrop" {...backdrop}>
 */
type Options = { onClose: () => void; closeOnOutside?: boolean; busy?: boolean; open?: boolean };

const openModals: symbol[] = [];

export function useModalClose({ onClose, closeOnOutside = false, busy = false, open = true }: Options) {
  const latest = useRef({ onClose, closeOnOutside, busy });
  const pressedOnBackdrop = useRef(false);
  useEffect(() => { latest.current = { onClose, closeOnOutside, busy }; });

  useEffect(() => {
    if (!open) return;
    const id = Symbol("modal");
    openModals.push(id);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || openModals[openModals.length - 1] !== id) return;
      const current = latest.current;
      if (!current.closeOnOutside || current.busy) return;
      event.preventDefault();
      current.onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      const index = openModals.indexOf(id);
      if (index >= 0) openModals.splice(index, 1);
    };
  }, [open]);

  return {
    onMouseDown: (event: MouseEvent<HTMLElement>) => { pressedOnBackdrop.current = event.target === event.currentTarget; },
    onClick: (event: MouseEvent<HTMLElement>) => {
      const pressed = pressedOnBackdrop.current;
      pressedOnBackdrop.current = false;
      const current = latest.current;
      if (pressed && event.target === event.currentTarget && current.closeOnOutside && !current.busy) current.onClose();
    },
  };
}
