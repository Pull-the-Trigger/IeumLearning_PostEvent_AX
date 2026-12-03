-- 이음러닝 행사 후속 관리 SQLite 설계도
-- 열 이름은 docs/data-schema.md 와 backend/data/build_profile.py 결과 CSV(data/processed/*.csv)와 같습니다.
--
-- - 여러 번 실행해도 됩니다 (CREATE ... IF NOT EXISTS).
-- - 외래 키는 SQLite 연결마다 켜야 합니다:  PRAGMA foreign_keys = ON;
-- - 데이터 넣는 순서: events → companies → customers → participation → surveys → interactions, contents → mail_drafts
-- - load.py 가 비우지 않는 표: mail_approvals, thanks_exclusions, thanks_settings, event_uploads, upload_history, event_mail_settings, survey_connections, inquiries, inquiry_messages, department_requests,
--   surveys(처음 한 번만 초기 적재), 화면에서 업로드한 행사의 participation(그대로 다시 넣음)
-- - 날짜는 TEXT 'YYYY-MM-DD', Y/N 값은 TEXT 'Y' / 'N' (빈 값은 NULL)

-- 행사 (00_행사목록)
CREATE TABLE IF NOT EXISTS events (
    event_id         TEXT PRIMARY KEY CHECK (event_id GLOB 'E[0-9][0-9]*'),  -- E01~
    event_name       TEXT NOT NULL,
    event_date       TEXT,
    event_type       TEXT,
    applied_count    INTEGER,
    attended_count   INTEGER,
    thanks_mail_date TEXT,                                                  -- 발송 못 했으면 NULL
    thanks_mail_sent TEXT CHECK (thanks_mail_sent IN ('Y', 'N')),
    survey_count     INTEGER,
    note             TEXT
);

-- 회사 (customers 에서 생성, 1개 회사 1행). industry_* 는 내부용 (고객 메일 문장에 쓰지 않음)
CREATE TABLE IF NOT EXISTS companies (
    company_key     TEXT PRIMARY KEY,                                       -- 정규화된 회사명
    company_name    TEXT,
    domain          TEXT,
    industry_major  TEXT,                                                   -- KSIC 대분류 (예: 'C 제조업')
    industry_mid    TEXT,                                                   -- KSIC 중분류
    industry_source TEXT CHECK (industry_source IN ('manual', 'llm'))      -- NULL = 미분류
);

-- 사람 (1명 1행, 이메일이 고객 ID)
CREATE TABLE IF NOT EXISTS customers (
    email          TEXT PRIMARY KEY,                                        -- 소문자·공백 제거
    name           TEXT,
    company        TEXT,
    company_key    TEXT REFERENCES companies (company_key),
    title          TEXT,
    consent        TEXT CHECK (consent IN ('Y', 'N')),
    first_event_id TEXT REFERENCES events (event_id),
    last_event_id  TEXT REFERENCES events (event_id)
);

-- 신청 1건 1행 (01_참가자명단_E0X)
CREATE TABLE IF NOT EXISTS participation (
    event_id     TEXT NOT NULL REFERENCES events (event_id),
    email        TEXT NOT NULL REFERENCES customers (email),
    name         TEXT NOT NULL,
    company      TEXT,                                                      -- 정규화
    company_raw  TEXT,                                                      -- 원본
    title        TEXT,
    pre_question TEXT,
    attended     TEXT NOT NULL CHECK (attended IN ('Y', 'N')),
    consent      TEXT CHECK (consent IN ('Y', 'N')),
    note         TEXT,
    source_file  TEXT,
    source_row   INTEGER,
    is_test      INTEGER NOT NULL DEFAULT 0 CHECK (is_test IN (0, 1)),
    PRIMARY KEY (event_id, email)
);

-- 만족도 설문 응답 (02_만족도설문, 응답 시트). load.py 는 처음 한 번만 초기 적재(응답일 <= config survey_until),
-- 그 뒤엔 화면의 가져오기·파일 업로드로만 추가. 새로 들어온 응답의 survey_id = 'R' + 내용 해시 10자리
CREATE TABLE IF NOT EXISTS surveys (
    survey_id          TEXT PRIMARY KEY,                                    -- S001~
    event_id           TEXT REFERENCES events (event_id),
    response_date      TEXT,
    q1_satisfaction    INTEGER CHECK (q1_satisfaction BETWEEN 1 AND 5),
    q2_helpfulness     INTEGER CHECK (q2_helpfulness BETWEEN 1 AND 5),
    q3_recommend       INTEGER CHECK (q3_recommend BETWEEN 0 AND 10),
    q4_helpful_content TEXT,
    q5_wanted_topic    TEXT,
    q6_adoption        TEXT CHECK (q6_adoption IN ('Y', 'REVIEW', 'N')),
    q7_contact_wish    TEXT CHECK (q7_contact_wish IN ('Y', 'N')),
    email              TEXT REFERENCES customers (email),                   -- NULL = 익명 응답
    matched            TEXT CHECK (matched IN ('Y', 'N'))
);

-- 후속 연락 기록 (04_후속연락기록)
CREATE TABLE IF NOT EXISTS interactions (
    interaction_id TEXT PRIMARY KEY,                                        -- I001~
    event_id       TEXT REFERENCES events (event_id),
    name           TEXT,
    company        TEXT,                                                    -- 정규화
    contact_date   TEXT,
    method         TEXT,
    memo           TEXT,
    result         TEXT,
    email          TEXT REFERENCES customers (email),                       -- 행사+이름+회사로 찾음, 못 찾으면 NULL
    source_event_id TEXT                                                    -- 원본의 행사 ID. 행사가 아직 등록 전이면 event_id 는 NULL
);

-- 발행 글 (03_발행글목록)
CREATE TABLE IF NOT EXISTS contents (
    content_id     TEXT PRIMARY KEY,                                        -- C001~
    published_date TEXT,
    channel        TEXT,
    title          TEXT,
    topic          TEXT,
    audience       TEXT,
    url            TEXT
);

-- 메일 초안 (감사·맞춤 메일·맞춤 콘텐츠 공통)
-- draft_id = "{mail_type}:{event_id 또는 content_id}:{email}"  예: thanks:E01:user001@co07chem.example
-- 같은 메일은 다시 만들어도 같은 ID. load.py 는 mail_type='thanks' 행만 지우고 다시 넣음
CREATE TABLE IF NOT EXISTS mail_drafts (
    draft_id   TEXT PRIMARY KEY,
    mail_type  TEXT NOT NULL CHECK (mail_type IN ('thanks', 'custom', 'content')),
    event_id   TEXT REFERENCES events (event_id),                           -- content 메일은 NULL 가능
    email      TEXT NOT NULL,
    name       TEXT,
    company    TEXT,
    title      TEXT,
    sender     TEXT,
    subject    TEXT,
    body       TEXT,
    send_by    TEXT,                                                        -- 'YYYY-MM-DD HH:MM'
    body_hash  TEXT NOT NULL,                                               -- sha256(subject + "\n" + body)
    extra      TEXT,                                                        -- JSON 문자열 (메일 종류별 정보)
    created_at TEXT NOT NULL                                                -- 'YYYY-MM-DD HH:MM:SS'
);

-- 메일 승인 기록 (초안과 분리). draft_id 는 mail_drafts 와 같은 ID
-- 외래 키를 걸지 않음: 초안을 다시 만들 때 지워져도 승인 기록은 남아야 함. load.py 는 이 표를 절대 비우지 않음
-- body_hash(승인 당시)가 현재 초안의 body_hash 와 다르면 승인 무효
CREATE TABLE IF NOT EXISTS mail_approvals (
    draft_id     TEXT PRIMARY KEY,
    status       TEXT NOT NULL CHECK (status IN ('scheduled', 'sent', 'excluded')),
    body_hash    TEXT,
    approved_at  TEXT,
    scheduled_at TEXT,
    sent_at      TEXT,
    approved_by  TEXT                                                       -- 승인한 사람 이름 (backend/app/users.py current_user_name). 예전 기록은 NULL
);

-- 감사 메일 발송 대상 제외 (화면 [적용] 때 저장, 행사·이메일당 1행). 승인 때 이 목록을 씀
-- 명단을 수정해도 지우지 않고 읽을 때 지금 초안에 있는 사람만 씀. 외래 키 없음, load.py 는 이 표를 절대 비우지 않음
CREATE TABLE IF NOT EXISTS thanks_exclusions (
    event_id   TEXT NOT NULL,
    email      TEXT NOT NULL,
    updated_at TEXT NOT NULL,                                               -- 'YYYY-MM-DD HH:MM:SS'
    PRIMARY KEY (event_id, email)
);

-- 감사 메일 행사별 문안 (화면에서 고친 값, 행사당 1행, 저장할 때마다 덮어씀). 없으면 template.txt 기본값
-- 외래 키를 걸지 않음: load.py 가 events 를 비웠다 다시 넣어도 남아야 함. load.py 는 이 표를 절대 비우지 않음
-- load.py 는 이 표에 줄이 있는 행사의 감사 메일 초안을 이 문안으로 다시 만들어 넣음
CREATE TABLE IF NOT EXISTS thanks_settings (
    event_id         TEXT PRIMARY KEY,
    subject_template TEXT NOT NULL,                                         -- 자리 표시: {이름} {직함} {행사명} {M월 D일}
    body_template    TEXT NOT NULL,                                         -- 서명 앞까지. + {자료 문단} {설문 문단}
    survey_ask_block TEXT NOT NULL,                                         -- {설문 문단} 자리에 들어갈 설문 요청 문단. + {설문 링크}
    slides_url       TEXT NOT NULL,                                         -- 읽지 않음 (링크는 event_mail_settings). 저장 때 같은 값을 적어 둠
    survey_url       TEXT NOT NULL,                                         -- 읽지 않음 (위와 같음)
    updated_at       TEXT NOT NULL                                          -- 'YYYY-MM-DD HH:MM:SS'
);

-- 행사별 참석 명단·설문 응답 업로드 기록 (업로드할 때마다 1행, 이력 보존). 그 (행사, 종류) 행이 있으면 '업로드됨'
-- source='initial_load': load.py 가 config.json initial_uploads 행사에 처음 한 번 넣은 행 (원본 엑셀을 처음 적재한 것으로 봄)
-- 외래 키를 걸지 않음: load.py 가 events 를 비웠다 다시 넣어도 남아야 함. load.py 는 이 표를 절대 비우지 않음
CREATE TABLE IF NOT EXISTS event_uploads (
    upload_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('attendance', 'survey')),    -- 참석 명단 / 설문 응답
    file_name   TEXT,
    row_count   INTEGER,                                                    -- 업로드한 파일의 데이터 행 수
    uploaded_at TEXT NOT NULL,                                              -- 'YYYY-MM-DD HH:MM:SS'
    source      TEXT NOT NULL CHECK (source IN ('initial_load', 'upload'))
);

-- 행사별 감사 메일 자료·설문 설정 (행사당 1행, 저장할 때마다 덮어씀)
-- load.py 가 행이 없는 행사에만 config.json links 로 처음 한 번 넣음 (자료 공유 'Y'). 이 표를 절대 비우지 않음, 외래 키 없음
CREATE TABLE IF NOT EXISTS event_mail_settings (
    event_id        TEXT PRIMARY KEY,
    survey_url      TEXT NOT NULL,
    slides_url      TEXT,                                                   -- 미공유면 비어도 됨
    slides_shared   TEXT NOT NULL CHECK (slides_shared IN ('Y', 'N')),
    unshared_reason TEXT CHECK (unshared_reason IN ('instructor', 'other')),  -- 강사 요청 / 기타. 공유(Y)면 NULL
    updated_at      TEXT NOT NULL,                                          -- 'YYYY-MM-DD HH:MM:SS'
    personal_mail_record_sent TEXT NOT NULL DEFAULT 'N' CHECK (personal_mail_record_sent IN ('Y', 'N')),  -- 맞춤 메일을 기존 기록상 발송 완료로 봄
    CHECK ((slides_shared = 'Y' AND unshared_reason IS NULL) OR (slides_shared = 'N' AND unshared_reason IS NOT NULL))
);

-- 행사별 설문 응답 시트 연결 (구글 응답 시트 시뮬레이션). 행사당 1행. load.py 는 이 표를 절대 비우지 않음, 외래 키 없음
-- 가져오기는 실제 구글 대신 원본 data/raw/02_만족도설문_문항과응답.xlsx 에서 그 행사·기준일까지의 응답을 읽음
CREATE TABLE IF NOT EXISTS survey_connections (
    event_id       TEXT PRIMARY KEY,
    connected      TEXT NOT NULL CHECK (connected IN ('Y', 'N')),
    sheet_url      TEXT,                                                    -- 응답 시트 주소 (http/https, '@' 없음)
    connected_at   TEXT,                                                    -- 'YYYY-MM-DD HH:MM:SS'
    last_synced_at TEXT,                                                    -- 마지막으로 가져온 시각
    last_new_count INTEGER,                                                 -- 마지막 가져오기의 새 응답 수
    updated_at     TEXT NOT NULL
);

-- 조회용 인덱스
CREATE INDEX IF NOT EXISTS idx_event_uploads_event   ON event_uploads (event_id, kind);
CREATE INDEX IF NOT EXISTS idx_customers_company_key ON customers (company_key);
CREATE INDEX IF NOT EXISTS idx_participation_email   ON participation (email);
CREATE INDEX IF NOT EXISTS idx_surveys_event_id      ON surveys (event_id);
CREATE INDEX IF NOT EXISTS idx_surveys_email         ON surveys (email);
CREATE INDEX IF NOT EXISTS idx_interactions_event_id ON interactions (event_id);
CREATE INDEX IF NOT EXISTS idx_interactions_email    ON interactions (email);
CREATE INDEX IF NOT EXISTS idx_mail_drafts_type_event ON mail_drafts (mail_type, event_id);

-- Q4/Q5 free-text topic analysis. These tables are intentionally outside the
-- core reload set in backend/db/load.py so a data reload does not erase analysis.
CREATE TABLE IF NOT EXISTS survey_analysis_runs (
    run_id TEXT PRIMARY KEY,
    analysis_version TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'partial', 'failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    analyzed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS survey_topics (
    topic_id TEXT PRIMARY KEY,
    question_code TEXT NOT NULL CHECK (question_code IN ('Q4', 'Q5')),
    topic_key TEXT NOT NULL,
    topic_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL,
    last_seen_run_id TEXT REFERENCES survey_analysis_runs (run_id),
    UNIQUE (question_code, normalized_name)
);

CREATE TABLE IF NOT EXISTS survey_analysis_items (
    response_key TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES events (event_id),
    question_code TEXT NOT NULL CHECK (question_code IN ('Q4', 'Q5')),
    survey_id TEXT,
    response_hash TEXT NOT NULL,
    successful_hash TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'completed', 'failed', 'empty')),
    stable_identity INTEGER NOT NULL DEFAULT 1 CHECK (stable_identity IN (0, 1)),
    run_id TEXT NOT NULL REFERENCES survey_analysis_runs (run_id),
    error TEXT,
    analyzed_at TEXT,
    PRIMARY KEY (response_key, question_code)
);

CREATE TABLE IF NOT EXISTS survey_response_topics (
    response_key TEXT NOT NULL,
    question_code TEXT NOT NULL CHECK (question_code IN ('Q4', 'Q5')),
    response_hash TEXT NOT NULL,
    topic_id TEXT NOT NULL REFERENCES survey_topics (topic_id),
    confidence REAL,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    run_id TEXT NOT NULL REFERENCES survey_analysis_runs (run_id),
    PRIMARY KEY (response_key, question_code, response_hash, topic_id),
    FOREIGN KEY (response_key, question_code)
        REFERENCES survey_analysis_items (response_key, question_code)
);

CREATE INDEX IF NOT EXISTS idx_survey_analysis_items_event_question
    ON survey_analysis_items (event_id, question_code, status);
CREATE INDEX IF NOT EXISTS idx_survey_response_topics_topic
    ON survey_response_topics (topic_id);

-- Deterministic Q01~Q08 pre-question classification. These tables are outside
-- the core reload set so classification history survives data reloads.
CREATE TABLE IF NOT EXISTS question_analysis_runs (
    run_id TEXT PRIMARY KEY,
    analysis_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    classified_count INTEGER NOT NULL DEFAULT 0,
    unclassified_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS question_analysis_items (
    response_key TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES events (event_id),
    email_hash TEXT NOT NULL,
    question_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','completed','unclassified','failed','empty')),
    stable_identity INTEGER NOT NULL DEFAULT 1 CHECK (stable_identity IN (0,1)),
    run_id TEXT NOT NULL REFERENCES question_analysis_runs (run_id),
    error TEXT,
    analyzed_at TEXT
);
CREATE TABLE IF NOT EXISTS question_response_types (
    response_key TEXT NOT NULL REFERENCES question_analysis_items (response_key),
    question_code TEXT NOT NULL CHECK (question_code IN ('Q01','Q02','Q03','Q04','Q05','Q06','Q07','Q08')),
    question_hash TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('rule','llm')),
    run_id TEXT NOT NULL REFERENCES question_analysis_runs (run_id),
    PRIMARY KEY (response_key, question_code, question_hash)
);

-- 뉴스레터 STEP 01 키워드 후보군. 원천 분석 테이블과 분리하고 재생성 시 비활성 이력을 보존한다.
CREATE TABLE IF NOT EXISTS newsletter_keyword_candidates (
    keyword_id       TEXT PRIMARY KEY,
    keyword_name     TEXT NOT NULL,
    normalized_name  TEXT NOT NULL UNIQUE,
    active           INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    occurrence_count INTEGER NOT NULL DEFAULT 0,
    build_version    TEXT NOT NULL,
    last_run_id      TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS newsletter_keyword_evidence (
    keyword_id        TEXT NOT NULL REFERENCES newsletter_keyword_candidates(keyword_id),
    source_type       TEXT NOT NULL CHECK (source_type IN ('event','pre_question','survey_q4','survey_q5','content')),
    source_record_key TEXT NOT NULL,
    evidence_text     TEXT NOT NULL,
    occurrence_count  INTEGER NOT NULL DEFAULT 1,
    last_run_id       TEXT NOT NULL,
    PRIMARY KEY (keyword_id, source_type, source_record_key)
);

CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_active ON newsletter_keyword_candidates(active, keyword_name);
CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_evidence_source ON newsletter_keyword_evidence(source_type, source_record_key);

CREATE TABLE IF NOT EXISTS newsletter_keyword_source_analysis (
    source_type TEXT NOT NULL,
    source_record_key TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    analysis_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','completed','no_match','failed','stale')),
    method TEXT NOT NULL CHECK(method IN ('rule','llm','fixture')),
    keywords_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    run_id TEXT NOT NULL,
    analyzed_at TEXT,
    PRIMARY KEY(source_type, source_record_key, analysis_version)
);
CREATE INDEX IF NOT EXISTS idx_newsletter_keyword_source_status
    ON newsletter_keyword_source_analysis(status, analysis_version);

CREATE TABLE IF NOT EXISTS newsletter_keyword_refinement_runs (
    run_id TEXT PRIMARY KEY,
    analysis_version TEXT NOT NULL,
    model TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('estimate','fixture','llm')),
    status TEXT NOT NULL CHECK(status IN ('estimated','completed','partial','failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    pending_count INTEGER NOT NULL DEFAULT 0,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_cost_usd REAL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS newsletter_keyword_refinement_items (
    run_id TEXT NOT NULL REFERENCES newsletter_keyword_refinement_runs(run_id),
    item_type TEXT NOT NULL CHECK(item_type IN ('extraction','merge_proposal')),
    source_type TEXT,
    source_record_key TEXT,
    payload_json TEXT NOT NULL,
    validated INTEGER NOT NULL CHECK(validated IN (0,1)),
    applied INTEGER NOT NULL DEFAULT 0 CHECK(applied IN (0,1)),
    PRIMARY KEY(run_id, item_type, source_type, source_record_key)
);
CREATE INDEX IF NOT EXISTS idx_question_items_event_status
    ON question_analysis_items (event_id, status);
CREATE INDEX IF NOT EXISTS idx_question_types_code
    ON question_response_types (question_code);

-- 영업 후보 및 처리 이력. 생성 결과와 운영 처리 상태를 분리한다.
-- SALES_MANAGEMENT_SCHEMA_START
CREATE TABLE IF NOT EXISTS sales_candidates (
    candidate_id TEXT PRIMARY KEY,
    event_id TEXT REFERENCES events (event_id),
    customer_email TEXT REFERENCES customers (email),
    company_key TEXT REFERENCES companies (company_key),
    source_type TEXT NOT NULL,
    sales_status_raw TEXT NOT NULL,
    contact_mode_raw TEXT NOT NULL,
    contact_due_raw TEXT,
    assigned_staff_raw TEXT,
    staff_email_raw TEXT,
    previous_event TEXT,
    previous_candidate_id TEXT REFERENCES sales_candidates (candidate_id),
    past_contacts_raw TEXT,
    sent_article_raw TEXT,
    sales_triggers_raw TEXT NOT NULL,
    prerequisite_status TEXT NOT NULL CHECK (prerequisite_status IN ('waiting','reviewable','hold')) DEFAULT 'waiting',   -- 저장 값은 읽지 않음: 맞춤 메일 발송 여부로 읽을 때 계산 (backend/app/sales.py)
    handoff_status TEXT NOT NULL CHECK (handoff_status IN ('review_pending','transferred','excluded')) DEFAULT 'review_pending',
    contact_status TEXT NOT NULL CHECK (contact_status IN ('not_applicable','reply_pending','contact_pending','contact_completed')) DEFAULT 'not_applicable',
    current_assignee TEXT,
    current_contact_due TEXT,
    transferred_at TEXT,
    contacted_at TEXT,
    exclusion_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (event_id, customer_email)
);

CREATE TABLE IF NOT EXISTS sales_candidate_evidence (
    evidence_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES sales_candidates (candidate_id),
    source_type TEXT NOT NULL CHECK (source_type IN ('pre_question','survey_adoption','survey_contact_wish','interaction','inquiry','manual')),
    source_record_key TEXT,
    reason_text TEXT NOT NULL,
    response_hash TEXT NOT NULL,
    source_payload_json TEXT,
    source_response_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (candidate_id, source_type, response_hash)
);

CREATE TABLE IF NOT EXISTS sales_evidence_types (
    evidence_id TEXT NOT NULL REFERENCES sales_candidate_evidence (evidence_id) ON DELETE CASCADE,
    type_code TEXT NOT NULL CHECK (type_code IN ('S01','S02','S03','S04','S05','S06')),
    classification_status TEXT NOT NULL CHECK (classification_status IN ('pending','classified','unclassified')) DEFAULT 'pending',
    classification_method TEXT CHECK (classification_method IN ('rule','llm','manual')),
    classification_reason TEXT,
    classified_at TEXT,
    PRIMARY KEY (evidence_id, type_code)
);

-- SALES_DEMAND_ANALYSIS_SCHEMA_START
-- S01~S06 분석 실행과 응답별 상태를 매핑 테이블과 분리해 보존한다.
CREATE TABLE IF NOT EXISTS sales_demand_analysis_runs (
    run_id TEXT PRIMARY KEY,
    analysis_version TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running','completed','partial','failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    rule_count INTEGER NOT NULL DEFAULT 0,
    llm_count INTEGER NOT NULL DEFAULT 0,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    completed_count INTEGER NOT NULL DEFAULT 0,
    no_match_count INTEGER NOT NULL DEFAULT 0,
    needs_review_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    error TEXT
);

CREATE TABLE IF NOT EXISTS sales_demand_analysis_items (
    analysis_item_id TEXT PRIMARY KEY,
    evidence_id TEXT NOT NULL REFERENCES sales_candidate_evidence (evidence_id),
    response_hash TEXT NOT NULL,
    analysis_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','completed','no_match','needs_review','failed')),
    classification_method TEXT NOT NULL CHECK (classification_method IN ('rule','llm','manual')),
    run_id TEXT NOT NULL REFERENCES sales_demand_analysis_runs (run_id),
    type_codes_json TEXT NOT NULL DEFAULT '[]',
    classification_reason TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (evidence_id, analysis_version, response_hash)
);

CREATE INDEX IF NOT EXISTS idx_sales_demand_items_status
    ON sales_demand_analysis_items (status, analysis_version);
CREATE INDEX IF NOT EXISTS idx_sales_demand_items_evidence
    ON sales_demand_analysis_items (evidence_id, response_hash);

CREATE TABLE IF NOT EXISTS sales_activities (
    activity_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES sales_candidates (candidate_id),
    activity_type TEXT NOT NULL CHECK (activity_type IN ('review','assign','handoff','exclude','reopen','customer_reply','new_inquiry','due_date_changed','contact_completed')),
    occurred_at TEXT NOT NULL,
    actor TEXT,
    contact_method TEXT,
    body TEXT,
    result TEXT,
    previous_status TEXT,
    new_status TEXT,
    execution_mode TEXT NOT NULL CHECK (execution_mode IN ('actual','mock')),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sales_candidates_event_status
    ON sales_candidates (event_id, handoff_status, prerequisite_status);
CREATE INDEX IF NOT EXISTS idx_sales_candidates_customer
    ON sales_candidates (customer_email);
CREATE INDEX IF NOT EXISTS idx_sales_evidence_candidate
    ON sales_candidate_evidence (candidate_id);
CREATE INDEX IF NOT EXISTS idx_sales_activities_candidate_time
    ON sales_activities (candidate_id, occurred_at);

-- 맞춤 메일 받는 사람별 상태 (backend/app/personal_mail.py). 행사·이메일당 1행, 처음 승인·제외·편집할 때 만듦
-- 초안 문장은 custom_mail_rows 원본을 쓰고, 직접 고친 값만 subject_edited·body_edited 에 둠 (NULL = 원본)
-- approved_hash(승인 당시 body_hash)가 지금 제목·본문의 body_hash 와 다르면 '다시 승인 필요'
-- 외래 키 없음, load.py 는 이 표를 절대 비우지 않음. 서버 시작 때 event_data.ensure_schema 가 만듦
CREATE TABLE IF NOT EXISTS personal_mail_drafts (
    event_id       TEXT NOT NULL,
    email          TEXT NOT NULL,                                           -- 소문자·공백 제거
    status         TEXT NOT NULL DEFAULT 'review' CHECK (status IN ('review', 'scheduled', 'sent')),  -- 읽을 때 scheduled_at <= 지금이면 sent
    approved       INTEGER NOT NULL DEFAULT 0 CHECK (approved IN (0, 1)),
    approved_by    TEXT,                                                    -- backend/app/users.py current_user_name()
    approved_at    TEXT,                                                    -- 'YYYY-MM-DD HH:MM:SS'
    approved_hash  TEXT,
    excluded       INTEGER NOT NULL DEFAULT 0 CHECK (excluded IN (0, 1)),
    subject_edited TEXT,
    body_edited    TEXT,
    request_send   INTEGER CHECK (request_send IN (0, 1)),                 -- 부서 요청함에 보낼지. NULL = 답변 방식 기본값
    request_dept   TEXT,                                                    -- NULL = 답변 방식 기본값
    request_due    TEXT,                                                    -- 회신 기한 'YYYY-MM-DD'. NULL 이거나 발송일보다 이르면 발송일 + 3영업일
    scheduled_at   TEXT,                                                    -- 예약 발송 시각 'YYYY-MM-DD HH:MM:SS'
    sent_at        TEXT,                                                    -- 지금 발송 시각 (예약은 NULL, 예약 시각이 지나면 발송으로 봄)
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (event_id, email)
);

-- 맞춤 메일 초안 (backend/custom_mail/store.py). row_json = build_mails 의 custom_mails.csv 한 행.
-- input_hash = 만들 때의 입력 지문 (NULL = CSV 에서 옮긴 행, '' = AI 실패로 다시 만들 행). 외래 키 없음, load.py 는 비우지 않음
CREATE TABLE IF NOT EXISTS custom_mail_rows (
    event_id     TEXT NOT NULL,
    email        TEXT NOT NULL,                                             -- 소문자·공백 제거
    row_json     TEXT NOT NULL,
    input_hash   TEXT,
    generated_at TEXT NOT NULL,                                             -- 'YYYY-MM-DD HH:MM:SS'
    PRIMARY KEY (event_id, email)
);

-- 질문 사전에 없는 질문의 AI 분류·글 고르기 결과 (backend/custom_mail/generate.py). 같은 입력이면 AI 를 다시 부르지 않음
CREATE TABLE IF NOT EXISTS custom_mail_ai_cache (
    kind       TEXT NOT NULL,                                               -- 'classify' | 'article'
    key        TEXT NOT NULL,
    value_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (kind, key)
);

-- 문의 (문의 답변 화면, backend/app/inquiries.py). 고객 회신을 들여오거나(backend/inquiry/import_replies.py) 화면에서 등록
-- 상태·분류 값은 화면(frontend/lib/inquiry-data.ts) 코드값 그대로. 목록·JSON 칸은 JSON 배열 문자열
-- 외래 키 없음 (load.py 가 customers·events 를 비우고 다시 넣기 때문). load.py 는 문의 표 세 개를 비우지 않음
CREATE TABLE IF NOT EXISTS inquiries (
    inquiry_id             TEXT PRIMARY KEY,                                -- 들여온 건 = 회신 ID(R01), 화면 등록 건 = N001…
    source_reply_id        TEXT UNIQUE,                                     -- 원본 회신 ID (같은 회신 두 번 안 들어가게). 화면 등록 건은 NULL
    email                  TEXT NOT NULL,                                   -- 소문자. customers.email
    name                   TEXT,                                            -- 접수 때 customers 값 복사
    company                TEXT,
    title                  TEXT,
    event_id               TEXT,                                            -- 회신한 메일의 행사 (events.event_id)
    channel                TEXT NOT NULL CHECK (channel IN ('감사 메일', '맞춤 메일', '뉴스레터', '기타')),  -- 접수 경로
    subject                TEXT,
    body                   TEXT NOT NULL,
    received_at            TEXT NOT NULL,                                   -- 'YYYY-MM-DD HH:MM'
    category               TEXT NOT NULL,                                   -- 영업 문의 / 자료 요청 / 사실 확인 / 담당자 확인 / 수신 거부 / 자동 회신 / 감사 인사
    classified_by          TEXT CHECK (classified_by IN ('rule', 'llm', 'manual')),  -- 규칙 / AI / 화면에서 사람이 고름
    confidence             REAL,
    ai_reasons             TEXT NOT NULL DEFAULT '[]',                      -- JSON: 분류 근거
    ai_todo                TEXT NOT NULL DEFAULT '[]',                      -- JSON: 할 일
    ai_checks              TEXT NOT NULL DEFAULT '[]',                      -- JSON: 확인 항목 (승인 방식·담당자 확인·수신 미동의 등)
    recommended_department TEXT,                                            -- backend/config/org.json 부서 이름
    draft_subject          TEXT,
    draft_body             TEXT NOT NULL DEFAULT '',
    draft_attachments      TEXT NOT NULL DEFAULT '[]',                      -- JSON [{id, name, size}] (파일 이름·크기만, 실제 업로드 없음)
    status                 TEXT NOT NULL DEFAULT 'answer_pending'
                           CHECK (status IN ('answer_pending', 'review', 'department', 'answered', 'no_reply')),
                           -- 미확인 / 검토 대기 / 부서 확인중 / 답변 완료 / 답변 불필요
    revision_note          TEXT,                                            -- 안 씀 (revision_at 도). 예전 DB 와 맞추려고 남김
    revision_at            TEXT,
    interim_sent_at        TEXT,                                            -- 중간 답변 보낸 시각 (한 번만)
    answered_at            TEXT,                                            -- 승인 후 발송 시각 (발송 시뮬레이션)
    answered_by            TEXT,                                            -- backend/app/users.py current_user_name()
    created_at             TEXT NOT NULL,                                   -- 'YYYY-MM-DD HH:MM:SS'
    updated_at             TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inquiries_email ON inquiries (email);

-- 문의별 주고받은 내용 (이전에 보낸 메일 + 받은 문의 + 중간 답변·답변)
CREATE TABLE IF NOT EXISTS inquiry_messages (
    message_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id   TEXT NOT NULL,                                             -- inquiries.inquiry_id
    direction    TEXT NOT NULL CHECK (direction IN ('in', 'out')),          -- 받음 / 보냄
    kind         TEXT NOT NULL CHECK (kind IN ('thanks_mail', 'custom_mail', 'newsletter', 'inquiry', 'interim', 'answer')),
                 -- 감사 메일 / 맞춤 메일 / 뉴스레터 / 고객 문의 / 중간 답변 / 답변
    subject      TEXT,
    body         TEXT NOT NULL,
    sent_at      TEXT NOT NULL,                                             -- 'YYYY-MM-DD HH:MM'
    attachments  TEXT NOT NULL DEFAULT '[]',                                -- JSON [{id, name, size}]
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inquiry_messages_inquiry ON inquiry_messages (inquiry_id, sent_at);

-- 부서 확인 요청 (문의 답변의 [부서 확인 요청], 맞춤 메일의 [부서 ▾] 요청함에 보내기)
-- 만들기 = backend/app/inquiries.py, 열람·회신·이관 = backend/app/department_requests.py (부서별 요청함),
-- 답변에 반영·답변 완료(closure_kind) = backend/app/inquiries.py, 맞춤 메일 건 확인 완료 = backend/app/department_replies.py.
-- 맞춤 메일 건은 그 메일이 발송될 때 만듦 (backend/app/personal_mail.py). 규칙은 backend/inquiry/department_requests.py
-- closure_kind 'confirmed' 는 나중에 더한 값: 예전 DB 는 서버 시작 때 event_data.ensure_schema 가 표를 한 번 다시 만듦
CREATE TABLE IF NOT EXISTS department_requests (
    request_id       TEXT PRIMARY KEY,                                      -- Q001…
    inquiry_id       TEXT,                                                  -- 문의 답변에서 보낸 요청 (inquiries.inquiry_id)
    case_id          TEXT,                                                  -- 맞춤 메일에서 보낸 요청 'PM-<행사ID>-<이메일>' (backend/app/personal_mail.py case_id)
    origin           TEXT NOT NULL CHECK (origin IN ('문의 답변', '맞춤 메일')),
    requester        TEXT NOT NULL,                                         -- 예: '마케팅 · 한서윤'
    department       TEXT NOT NULL,                                         -- org.json 부서 이름
    ask              TEXT NOT NULL,                                         -- 요청 사항
    due_date         TEXT NOT NULL,                                         -- 회신 기한 'YYYY-MM-DD'
    requested_at     TEXT NOT NULL,                                         -- 요청일 'YYYY-MM-DD HH:MM:SS'
    status           TEXT NOT NULL DEFAULT 'checking' CHECK (status IN ('checking', 'replied', 'transferred')),  -- 확인중 / 회신 완료 / 이관됨
    unread           INTEGER NOT NULL DEFAULT 1 CHECK (unread IN (0, 1)),  -- 1 = 요청함에서 안 열어 봄 (빨간 N)
    reply_mode       TEXT CHECK (reply_mode IN ('marketing', 'direct')),   -- 마케팅 팀에 회신 / 고객에게 직접 연락
    reply_text       TEXT,                                                  -- 마케팅 팀에 회신한 내용
    contacted_at     TEXT,                                                  -- 직접 연락한 날 'YYYY-MM-DD'
    contact_result   TEXT,                                                  -- 안내 완료 / 추가 진행 예정 / 연락 안 닿음
    sales_lead       INTEGER CHECK (sales_lead IN (0, 1)),                 -- 안 씀 (예전 영업 문의 체크박스. 더 이상 저장·표시하지 않음. 기존 DB 호환으로 열만 둠)
    contact_memo     TEXT,
    replied_at       TEXT,
    replied_by       TEXT,                                                  -- 회신한 사람. 로그인 전까지 '<부서> 담당자' (backend/inquiry/department_requests.py replier_name)
    transferred_to   TEXT,                                                  -- 이관한 부서 (이 행은 transferred)
    transferred_from TEXT,                                                  -- 이관받은 요청이면 원래 부서
    transfer_reason  TEXT,
    closure_kind     TEXT CHECK (closure_kind IN ('reflected', 'direct', 'confirmed')), -- 답변에 반영 / 답변 완료(직접 연락으로 끝) / 확인 완료(맞춤 메일 건)
    closed_at        TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    CHECK (inquiry_id IS NOT NULL OR case_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_department_requests_inquiry ON department_requests (inquiry_id);

-- 뉴스레터 (backend/app/newsletters.py). record_json = 화면의 NewsletterRecord 통째, 나머지 칸은 목록용.
-- load.py 는 이 표를 비우지 않습니다. 지난 호는 서버 시작 때 넣고(INSERT OR IGNORE) 날짜·인원이 NULL 입니다.
CREATE TABLE IF NOT EXISTS newsletters (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL DEFAULT '',
    issue           TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL CHECK (status IN ('draft', 'review', 'scheduled', 'sent')),
    historical      INTEGER NOT NULL DEFAULT 0 CHECK (historical IN (0, 1)),
    recipient_count INTEGER,          -- 저장할 때 audience 로 계산
    scheduled_at    TEXT,             -- 'YYYY-MM-DD HH:MM'
    sent_at         TEXT,
    created_at      TEXT,             -- 기준일 today()
    updated_at      TEXT,
    record_json     TEXT NOT NULL
);

-- 맞춤 콘텐츠 메일 초안 (backend/app/personal_content_drafts.py). draft_json = 화면의 ContentMailDraft 통째, 나머지 칸은 조회·집계용.
-- recommendation_id = "글 ID:받는 사람 이메일" 이라 데이터를 다시 불러와도 같음. load.py 는 이 표를 비우지 않습니다.
CREATE TABLE IF NOT EXISTS content_mail_drafts (
    recommendation_id TEXT PRIMARY KEY,
    publication_id    TEXT NOT NULL,
    customer_email    TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('draft', 'review', 'scheduled', 'sent')),
    reviewed          INTEGER NOT NULL DEFAULT 0 CHECK (reviewed IN (0, 1)),
    excluded          INTEGER NOT NULL DEFAULT 0 CHECK (excluded IN (0, 1)),
    scheduled_at      TEXT,             -- 'YYYY-MM-DD HH:MM'
    sent_at           TEXT,             -- 서버가 정함 (기준일 + 실제 시각)
    updated_at        TEXT NOT NULL,
    draft_json        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_content_mail_drafts_email ON content_mail_drafts (customer_email);

-- 백그라운드 분석 작업 상태 (backend/app/auto_analysis.py). load.py 는 이 표를 비우지 않음, 외래 키 없음
CREATE TABLE IF NOT EXISTS analysis_jobs (
    job_id          TEXT PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('keywords', 'survey_ai', 'custom_mails', 'sales_ai')),  -- 키워드 후보 / 설문 AI 분석 / 맞춤 메일 초안 / 영업 수요 분석
    event_id        TEXT,                                                     -- survey_ai · sales_ai 만
    status          TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    requested_count INTEGER NOT NULL DEFAULT 0,
    result_json     TEXT,
    error           TEXT,
    started_at      TEXT NOT NULL,                                            -- 'YYYY-MM-DD HH:MM:SS'
    completed_at    TEXT
);

-- 데이터 관리 업로드 기록 (파일을 저장할 때마다 1행, 이력 보존. backend/app/upload_history.py). load.py 는 이 표를 비우지 않음, 외래 키 없음
-- 행사·참석 명단·설문·후속 연락 기록·발행 글 업로드 모두. 참석 명단·설문은 event_uploads 에도 따로 남음 (감사 메일이 '업로드됨' 판정에 씀)
-- new/changed/same_rows 가 NULL 이면 그 종류는 구분하지 않은 기록 (결과 글에 '저장됨 · n행')
CREATE TABLE IF NOT EXISTS upload_history (
    upload_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    kind         TEXT NOT NULL CHECK (kind IN ('events', 'attendance', 'survey', 'interactions', 'contents')),
    event_id     TEXT,                                                         -- 참석 명단·설문만
    file_name    TEXT,
    file_rows    INTEGER NOT NULL DEFAULT 0,                                   -- 파일의 데이터 행 수
    new_rows     INTEGER,
    changed_rows INTEGER,
    same_rows    INTEGER,
    skipped_rows INTEGER NOT NULL DEFAULT 0,                                   -- 넣지 않은 행 (기준일 뒤 등)
    uploaded_at  TEXT NOT NULL                                                 -- 'YYYY-MM-DD HH:MM:SS'
);
CREATE INDEX IF NOT EXISTS idx_upload_history_kind ON upload_history (kind, uploaded_at);
