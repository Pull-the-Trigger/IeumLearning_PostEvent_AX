-- 이음러닝 행사 후속 관리 SQLite 설계도
-- 열 이름은 docs/data-schema.md 와 backend/data/build_profile.py 결과 CSV(data/processed/*.csv)와 같습니다.
--
-- - 여러 번 실행해도 됩니다 (CREATE ... IF NOT EXISTS).
-- - 외래 키는 SQLite 연결마다 켜야 합니다:  PRAGMA foreign_keys = ON;
-- - 데이터 넣는 순서: events → companies → customers → participation → surveys → interactions, contents → mail_drafts
-- - load.py 가 비우지 않는 표: mail_approvals, thanks_exclusions, thanks_settings, event_uploads, event_mail_settings, survey_connections,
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
    email          TEXT REFERENCES customers (email)                        -- 행사+이름+회사로 찾음, 못 찾으면 NULL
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
