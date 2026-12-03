# Newsletter title generation

STEP 01 calls `POST /newsletter/title/generate` when confirmed keywords need an
initial title or the user explicitly requests regeneration. Direct title editing,
title confirmation, keyword recommendation, draft restore, and page entry do not
call the LLM.

## Grounding and editorial policy

Each request contains:

- one to five confirmed keywords;
- the previous title only for regeneration;
- every publication in the connected database, limited to ID, title, topic, and
  audience;
- every non-test event (`E07` excluded), limited to ID, name, type, and date;
- the shared Q01-Q08 customer-interest taxonomy as optional editorial reference.

Participant questions, raw survey answers, customer profiles, contact history,
sales handoff records, URLs, and unavailable content bodies are never included.
Customer-interest categories are not audience filters and are not linked to STEP 04.

The managed system prompt in `backend/newsletter_title.py` was verified against the
local company reference documents `00_자료설명서.docx`, `05_과거발송문안.docx`, and
`06_글쓰기기준.docx`. Runtime operation does not require those DOCX files. The prompt
uses the two verified historical titles and the company's restrained writing rules,
including official product names and prohibited exaggeration or urgency language.

The model now treats the title as the result of newsletter planning rather than as
a label for a preselected content bundle. In one model call it interprets the
keywords, surveys all metadata without fixing a bundle, explores concrete editorial
subjects with Q01-Q08 as perspective prompts, validates each subject against content,
selects one supported plan, writes the title, and reviews the final grounding.

A ready result requires two or three distinct evidence items and at least one
publication. One publication is valid only when one event is also selected, and no
plan can contain more than one event. A distinctive technology, legal issue,
industry application, or cost topic must not be broadened into generic AI adoption,
education, or organization content when direct metadata support is absent. A broad
generic keyword such as AI can instead be narrowed to one concrete subtopic that
the metadata directly supports.

The confirmed keywords are planning candidates rather than a requirement to use
every selected value. A ready plan may use any non-empty supported subset. An
unsupported keyword is omitted when another selected keyword can still form a
coherent, grounded plan; `insufficient_content` is returned only when no selected
keyword or supported subset can meet the composition and grounding rules. The
actual `usedKeywords` values must always come from the selected set and their core
meaning must be supported by the evidence metadata.

## Response and validation

A ready response contains:

- `title`;
- `usedKeywords`, copied from the input keyword set;
- `editorialAngle`;
- optional `interestTypes` containing only Q01-Q08 codes;
- `evidence`, with two or three existing publication/event IDs, their type, and a
  short metadata-grounded reason;
- model, source counts, attempt count, and token usage.

The backend rejects unknown IDs, duplicate evidence, invalid composition, invented
keywords, invalid interest codes, missing editorial angle, and malformed titles.
An insufficient result returns an empty evidence set. Regeneration receives up to
six prior plans for the current exact keyword selection: the generated title,
selected and used keywords, concrete editorial angle, interest types, and evidence
IDs. History is diversity guidance rather than an exclusion list. Regeneration
prefers a new grounded topic, then a different work question or execution angle,
and finally a natural alternative title for the same grounded topic. Limited
diversity alone never causes `insufficient_content`; exact title repetition still
permits at most one retry.

The final prompt uses this priority order: factual evidence, valid content
composition, fit with the actually used selected keywords, one coherent editorial
topic, natural company writing, and then regeneration diversity. Before returning
`ready`, it checks semantic alignment among the title's core promise,
`editorialAngle`, `usedKeywords`, and the evidence combination. A distinctive legal,
technical, industry, or operating-cost modifier must be stated by the supplied
metadata rather than inferred from an adjacent broad topic or introduced only in an
evidence explanation.

The frontend stores successful grounding data and optional `planningHistory` in the
existing newsletter draft `titleGeneration` state. History is scoped to the exact
selected keyword set and resets when a changed keyword set is confirmed. This makes
the current evidence available to STEP 02 without changing the STEP 02 UI or
recommendation algorithm. Directly editing the generated title sets
`validForTitle=false`; the manual title is not presented to the model as an earlier
LLM plan, confirmation does not make stale grounding valid, and no extra LLM call is
made. Older local drafts remain compatible because all new fields are optional.

## Setup

```powershell
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Required and optional variables:

- `OPENAI_API_KEY` is required for title generation.
- `OPENAI_MODEL` is optional and defaults to `gpt-5.4-mini`.
- `OPENAI_BASE_URL` is optional.
- `OPENAI_PREFER_PROJECT_ENV` defaults to process-environment priority. Set it to
  `1` only for local recovery when the project `.env` is intentionally preferred.
- `DB_PATH` is optional and defaults to `data/processed/ieum.db`.

Deployment-injected environment variables win by default. Secrets are not logged.

## Run and evaluate

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
.venv\Scripts\python.exe .tmp\evaluate_newsletter_titles_editorial_v2.py
```

The second editorial-quality comparison on 2026-11-30 uses 14 final cases: three
three-step generation sequences, three content-relevance checks, and two mixed
keyword checks against 36 publications and six non-test events. A focused three-call
supplement replaced only a regressed broad-`AI` sequence; the other final cases were
not repeated. The final dataset contains nine ready results and five
`insufficient_content` results, with no API errors, retries, or structural failures.
It used 56,303 input tokens and 2,835 output tokens. The UTF-8 report is stored at
`.tmp/newsletter-title-evaluation-editorial-v2-20261130.json`; the first prompt draft
is preserved separately.

## Final policy verification (2026-11-30)

The final-policy baseline made eight service API requests with the real model and
the complete 36-publication/six-event metadata set. It verified partial keyword use,
three successive grounded generations, title/evidence alignment, and three
unsupported-concept regressions. Seven responses were initially `ready` and one was
`insufficient_content`; manual semantic review correctly identified that the
copyright and operating-cost responses had generalized adjacent security/roadmap
metadata beyond its meaning.

Following the evaluation policy, the full suite was not repeated. Only directly
affected cases were re-run in separately versioned UTF-8 reports. The mixed
AI-education/quantum case remained grounded in `AI 교육`, quantum computing remained
insufficient, operating-cost optimization became insufficient after the grounding
clarification, and the remaining copyright case became insufficient after the final
factual gate. These reports are intentionally separate and must not be interpreted
as one same-prompt eight-case run:

- `.tmp/newsletter-title-evaluation-final-policy-initial-20261130.json`
- `.tmp/newsletter-title-evaluation-final-policy-supplement-20261130.json`
- `.tmp/newsletter-title-evaluation-final-policy-failures-20261130.json`
- `.tmp/newsletter-title-evaluation-final-policy-copyright-20261130.json`
