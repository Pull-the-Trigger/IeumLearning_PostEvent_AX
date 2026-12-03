"use client";

import { useEffect, useState } from "react";
import { formatDotDate, getHealth } from "@/lib/dashboard-data";

/** 상단바 기준일 칩. 백엔드 /health 의 today 를 쓰고, 불러오지 못하면 그리지 않는다 (DESIGN_RULES 6-1: 기준일은 상단바에 한 번만). */
export function DemoDateChip() {
  const [today, setToday] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    getHealth().then((health) => { if (alive && health.today) setToday(health.today); }).catch(() => { if (alive) setToday(null); });
    return () => { alive = false; };
  }, []);
  if (!today) return null;
  return <span className="header-date-chip">기준일 {formatDotDate(today)}</span>;
}
