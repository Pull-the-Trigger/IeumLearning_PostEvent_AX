"use client";

import Link from "next/link";
import { ChevronDown, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/empty-state";
import { SectionHeader } from "@/components/section-header";
import { StatusText } from "@/components/status-text";
import { formatLongDate, formatMonthDay, formatShortDate, getDashboard, type DashboardEvent, type DashboardResponse, type DashboardSchedule, type DashboardTask, type DashboardTaskKey } from "@/lib/dashboard-data";
import { getNavigationGroup, getNavigationLabel } from "@/lib/navigation";

type LoadState = { status: "loading" } | { status: "error" } | { status: "ready"; data: DashboardResponse };

/** 메뉴 이름이 아닌 할 일 이름 (부서 회신 모아보기의 '반영 필요' 카드 수, 감사 메일 중 참석 명단을 기다리는 행사 수) */
const TASK_LABEL_OVERRIDE: Partial<Record<DashboardTaskKey, string>> = { thanksDraft: "감사 메일 작성 대기", departmentReplies: "부서 회신 반영 필요" };

const TASK_CARDS: { title: () => string; titleHref?: string; keys: DashboardTaskKey[] }[] = [
  { title: () => getNavigationGroup("followUp").label, keys: ["thanks", "thanksDraft", "personalMail"] },
  { title: () => getNavigationGroup("broadcast").label, keys: ["newsletter", "personalContent"] },
  { title: () => getNavigationGroup("requests").label, keys: ["inquiryReplies", "departmentReplies"] },
  // 부서마다 한 줄 (task.team, 확인중 요청 수)
  { title: () => getNavigationLabel("/requests/collaboration"), titleHref: "/requests/collaboration", keys: ["departmentRequests"] },
];

export function DashboardHome() {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const fetchDashboard = useCallback(() => getDashboard().then((data) => setState({ status: "ready", data })).catch(() => setState({ status: "error" })), []);
  useEffect(() => { void fetchDashboard(); }, [fetchDashboard]);
  const load = () => { setState({ status: "loading" }); void fetchDashboard(); };

  const data = state.status === "ready" ? state.data : null;
  return <div className="dashboard-page">
    <header className="home-head"><h1>업무 현황</h1>{data ? <p>{formatLongDate(data.today)}</p> : state.status === "loading" ? <span className="skeleton skeleton-text" aria-hidden /> : null}</header>
    {state.status === "error" && <div className="home-load-error" role="alert"><StatusText tone="danger">데이터를 불러오지 못했습니다</StatusText><button type="button" className="secondary-button" onClick={load}>다시 시도하기</button></div>}
    {state.status === "loading" && <HomeSkeleton />}
    {data && <>
      <section aria-label="처리 대기"><div className="home-task-grid">{TASK_CARDS.map((card) => <TaskCard key={card.title()} card={card} tasks={data.tasks} />)}</div></section>
      <div className="home-columns">
        <section><SectionHeader title="행사별 후속 진행" meta={`${data.events.total}개 중 ${data.events.items.length}개`} href="/data/events" /><EventTable events={data.events.items} /></section>
        <section><SectionHeader title="다가오는 일정" /><ScheduleList items={data.schedules} /></section>
      </div>
    </>}
  </div>;
}

function TaskCard({ card, tasks }: { card: (typeof TASK_CARDS)[number]; tasks: DashboardTask[] }) {
  const title = card.title();
  const rows = card.keys.flatMap((key) => tasks.filter((task) => task.key === key));
  return <article className="home-task-card">
    <h3>{card.titleHref ? <Link href={card.titleHref}>{title}</Link> : title}</h3>
    <div className="home-task-rows">{rows.map((task) => <TaskRow task={task} key={`${task.key}-${task.team ?? ""}`} />)}</div>
  </article>;
}

function TaskRow({ task }: { task: DashboardTask }) {
  const label = task.team ?? TASK_LABEL_OVERRIDE[task.key] ?? getNavigationLabel(task.href.split("?")[0]); // href 에 ?event= · ?dept= 가 붙을 수 있음
  const showProgress = task.ready && task.total !== undefined && task.done !== undefined;
  return <Link className="home-task-row" href={task.href}>
    <span className="home-task-label">{label}</span>
    <span className="home-task-value">
      {task.ready && task.count !== null ? <StatusText tone={task.tone}>{`${task.count}${task.unit ?? ""}`}</StatusText> : <StatusText tone="muted">준비 중</StatusText>}
      {showProgress && <small className="home-task-sub">{task.done} / {task.total}명 완료</small>}
    </span>
    <ChevronRight className="home-row-arrow" size={16} aria-hidden />
  </Link>;
}

function EventTable({ events }: { events: DashboardEvent[] }) {
  if (!events.length) return <EmptyState message="후속 연락이 남은 행사가 없습니다. 새 행사가 끝나면 여기에 표시됩니다." />;
  return <div className="home-event-table" role="table" aria-label="행사별 후속 진행">
    <div className="home-event-row home-event-head" role="row"><span role="columnheader">행사</span><span role="columnheader">감사 메일</span><span role="columnheader">만족도 설문</span><span role="columnheader">맞춤 메일</span></div>
    {events.map((event) => <div className="home-event-row" role="row" key={event.eventId}>
      <Link className="home-event-cell home-event-cell-link home-event-name" href="/data/events" role="cell"><strong>{event.eventName}</strong><small>{formatShortDate(event.eventDate)} 개최 · 참석 {event.attendedCount}명</small></Link>
      <Link className="home-event-cell home-event-cell-link" href={`/follow-up/thank-you?event=${encodeURIComponent(event.eventId)}`} role="cell" aria-label={`${event.eventName} 감사 메일: ${event.thanks.label}`}><StatusText tone={event.thanks.tone}>{event.thanks.label}</StatusText></Link>
      <span className="home-event-cell home-event-survey" role="cell">{event.survey.label}</span>
      <Link className="home-event-cell home-event-cell-link" href={`/follow-up/personal-mail?event=${encodeURIComponent(event.eventId)}`} role="cell" aria-label={`${event.eventName} 맞춤 메일: ${event.personalMail.label}`}><StatusText tone={event.personalMail.tone}>{event.personalMail.label}</StatusText></Link>
    </div>)}
  </div>;
}

function ScheduleList({ items }: { items: DashboardSchedule[] }) {
  const [open, setOpen] = useState(false);
  const overdue = items.filter((item) => item.overdue);
  const upcoming = items.filter((item) => !item.overdue);
  if (!items.length) return <div className="home-schedule-card"><EmptyState message="다가오는 일정이 없습니다." /></div>;
  return <div className="home-schedule-card">
    {overdue.length > 0 && <>
      <button type="button" className="home-schedule-overdue" aria-expanded={open} aria-controls="home-overdue-list" onClick={() => setOpen(!open)}>
        <StatusText tone="danger">{`기한 지남 ${overdue.length}건`}</StatusText><span className="home-schedule-toggle-label">{open ? "접기" : "펼쳐 보기"}</span><ChevronDown size={16} className={open ? "is-open" : undefined} aria-hidden />
      </button>
      {open && <div id="home-overdue-list" className="home-schedule-group">{overdue.map((item) => <ScheduleRow item={item} key={scheduleKey(item)} />)}</div>}
    </>}
    {upcoming.length ? upcoming.map((item) => <ScheduleRow item={item} key={scheduleKey(item)} />) : <p className="home-schedule-empty">오늘 이후 일정이 없습니다.</p>}
  </div>;
}

function scheduleKey(item: DashboardSchedule) { return `${item.kind}-${item.date}-${item.eventId ?? ""}-${item.department ?? ""}`; }

function ScheduleRow({ item }: { item: DashboardSchedule }) {
  const date = formatMonthDay(item.date);
  return <Link className="home-schedule-row" href={item.href}>
    <span className="date-box"><span>{date.month}</span><strong>{date.day}</strong></span>
    <span className="home-schedule-copy"><strong>{item.title}</strong>{item.eventName ? <span>{item.eventName}</span> : item.count ? <span>{`확인중 ${item.count}건`}</span> : null}</span>
    <StatusText tone={item.tone}>{item.label}</StatusText>
    <ChevronRight className="home-row-arrow" size={16} aria-hidden />
  </Link>;
}

function HomeSkeleton() {
  return <div aria-busy="true" aria-label="불러오는 중…">
    <div className="home-task-grid">{[0, 1, 2, 3].map((n) => <div className="home-task-card" key={n}><span className="skeleton skeleton-title" /><span className="skeleton skeleton-line" /><span className="skeleton skeleton-line" /></div>)}</div>
    <div className="home-columns"><div className="home-skeleton-block skeleton" /><div className="home-skeleton-block skeleton" /></div>
  </div>;
}
