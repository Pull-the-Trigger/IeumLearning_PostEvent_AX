import React from "react";
import { AlertCircle } from "lucide-react";
import type { NewsletterAudience, NewsletterRecord } from "@/lib/newsletter-data";
import type { NewsletterAudienceOption, NewsletterAudienceOptions, NewsletterAudienceProfile } from "@/lib/newsletter-api";
import type { CustomerProfile } from "@/lib/thank-you-mail-data";

type Props = { record: NewsletterRecord; result: { status: "ready" | "loading" | "error" | "no_match" | "unavailable"; profiles: Array<NewsletterAudienceProfile | CustomerProfile>; count: number | null }; options: NewsletterAudienceOptions | null; onChange: (audience: NewsletterAudience) => void; onRetry?: () => void };
type GroupKey = "roles" | "industries" | "interests";
type Group = { key: GroupKey; label: string; options: NewsletterAudienceOption[] };

export function NewsletterAudienceStep({ record, result, options, onChange, onRetry }: Props) {
  const [search, setSearch] = React.useState("");
  const groups: Group[] = [
    { key: "roles", label: "직무 및 직책", options: options?.roles ?? [] },
    { key: "industries", label: "산업군", options: options?.industries ?? [] },
    { key: "interests", label: "고객 관심 주제", options: options?.interests ?? [] },
  ];
  const audience = record.audience;
  const allValues = (group: Group) => group.options.map((option) => option.value);
  const hasConditions = groups.some((group) => audience[group.key].length > 0);
  const updateGroup = (key: GroupKey, values: string[]) => onChange({ ...audience, mode: values.length || hasConditions ? "conditions" : "all-consent", [key]: values });
  const toggle = (group: Group, value: string) => updateGroup(group.key, audience[group.key].includes(value) ? audience[group.key].filter((item) => item !== value) : [...audience[group.key], value]);
  const selectAll = (group: Group) => updateGroup(group.key, allValues(group));
  const clearGroup = (group: Group) => updateGroup(group.key, []);
  const selectEverything = () => onChange({ mode: "conditions", roles: allValues(groups[0]), industries: allValues(groups[1]), companySizes: [], interests: allValues(groups[2]) });
  const clearEverything = () => onChange({ mode: "all-consent", roles: [], industries: [], companySizes: [], interests: [] });
  const query = search.trim().toLowerCase();
  const visibleProfiles = result.profiles.filter((person) => !query || [person.name, person.company, person.email].some((value) => value.toLowerCase().includes(query)));
  const labelFor = (group: Group, value: string) => group.options.find((option) => option.value === value)?.label ?? value;
  const summary = (group: Group) => audience[group.key].length === group.options.length && group.options.length ? "전체 선택" : audience[group.key].length ? audience[group.key].map((value) => labelFor(group, value)).join(", ") : "선택 없음 · 전체 허용";
  const selectedAll = (group: Group) => group.options.length > 0 && audience[group.key].length === group.options.length;
  const warning = (group: Group) => {
    if (selectedAll(group)) return null;
    const noCustomers = group.options.filter((option) => audience[group.key].includes(option.value) && option.totalCustomerCount === 0).map((option) => option.label);
    const noEligible = group.options.filter((option) => audience[group.key].includes(option.value) && option.totalCustomerCount > 0 && option.eligibleCustomerCount === 0).map((option) => option.label);
    if (!noCustomers.length && !noEligible.length) return null;
    return <div className="newsletter-audience-warning"><AlertCircle size={14} />{noCustomers.length > 0 && <span>현재 등록된 고객이 없는 항목: {noCustomers.join(", ")}</span>}{noEligible.length > 0 && <span>현재 발송 가능한 고객이 없는 항목: {noEligible.join(", ")}</span>}</div>;
  };
  const message = result.status === "loading" ? "고객 데이터를 조회하고 있습니다." : result.status === "error" ? "고객 데이터 조회에 실패했습니다." : result.status === "unavailable" ? "고객 분류 정보가 현재 데이터에 연결되어 있지 않습니다." : result.status === "no_match" ? "선택한 조건을 모두 충족하는 고객이 없습니다." : query && !visibleProfiles.length ? "검색 결과가 없습니다." : "";
  const countLabel = result.status === "loading" ? "조회 중" : result.status === "error" ? "조회 실패" : `${result.count ?? 0}명`;
  const noTarget = result.status === "ready" && result.count === 0;
  return <section className="newsletter-audience-step"><div className="newsletter-audience-layout">
    <section className="newsletter-audience-panel newsletter-audience-conditions">
      <div className="newsletter-audience-panel-heading"><div><strong>수신 조건 설정</strong></div><div className="newsletter-audience-bulk-actions"><button className="text-button" type="button" onClick={selectEverything}>전체 선택</button><button className="text-button" type="button" onClick={clearEverything}>전체 초기화</button></div></div>
      <p className="newsletter-audience-guide">각 항목의 인원은 전체 마케팅 수신 동의 및 유효 이메일 고객을 기준으로 표시됩니다.</p>
      {groups.map((group) => <div className="newsletter-audience-condition-card" key={group.key}><div className="newsletter-audience-condition-heading"><strong>{group.label}</strong><span>{audience[group.key].length} / {group.options.length}</span><button className="text-button" type="button" onClick={() => selectAll(group)}>전체 선택</button><button className="text-button" type="button" onClick={() => clearGroup(group)}>초기화</button></div><div className="newsletter-audience-chips">{group.options.map((option) => <button key={option.value} type="button" className={`${audience[group.key].includes(option.value) ? "active" : ""} ${option.eligibleCustomerCount === 0 ? "is-empty" : ""}`} onClick={() => toggle(group, option.value)}><span>{option.label}</span><small>{option.eligibleCustomerCount}명</small></button>)}</div>{warning(group)}</div>)}
    </section>
    <section className="newsletter-audience-panel newsletter-audience-preview">
      <div className="newsletter-audience-panel-heading"><div><strong>발송 대상 확인</strong><small>마케팅 수신 동의 고객만 표시합니다.</small></div><div className={`newsletter-audience-count ${result.status === "error" || noTarget ? "is-unavailable" : ""}`}><b>{countLabel}</b><span>{result.status === "error" ? "실제 대상 수를 확인할 수 없음" : "예상 발송 대상"}</span></div></div>
      <div className="newsletter-audience-summary-grid">{groups.map((group) => <div key={group.key}><span>{group.label}</span><strong>{summary(group)}</strong></div>)}</div>
      {noTarget && <div className="newsletter-audience-warning newsletter-audience-warning-global"><AlertCircle size={14} /><span>선택한 조건을 모두 충족하는 고객이 없습니다. 조건의 선택 범위를 조정해 주세요.</span></div>}
      <div className="newsletter-audience-list-heading"><strong>수신 대상 고객 목록</strong><span>{countLabel}</span><input aria-label="고객 검색" value={search} placeholder="이름·회사명·이메일 검색" onChange={(event) => setSearch(event.target.value)} /></div>
      {message ? <p className="newsletter-audience-state">{message}{result.status === "error" && onRetry && <button className="text-button" type="button" onClick={onRetry}>다시 조회</button>}</p> : <div className="newsletter-audience-table-wrap"><table className="newsletter-audience-table"><thead><tr><th>이름</th><th>소속</th><th>직무</th><th>수신 동의</th></tr></thead><tbody>{visibleProfiles.map((person) => <tr key={person.id}><td>{person.name}</td><td>{person.company}</td><td>{person.title || "미확인"}</td><td>동의</td></tr>)}</tbody></table></div>}
    </section>
  </div></section>;
}
