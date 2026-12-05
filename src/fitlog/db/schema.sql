-- fitlog 데이터베이스 스키마 (SQLite)
-- 앱 시작 시 db/connection.py 의 connect() 가 이 파일을 실행한다.
-- 모든 문장은 IF NOT EXISTS / INSERT OR IGNORE 이므로 여러 번 실행해도 안전하다(멱등).

-- 1) 근육 부위 (코드값 테이블). target_ratio 는 "이상적인 볼륨 비율(%)" 이며
--    부위별 균형 리포트에서 실제 비율과 비교하는 기준이 된다. (합계 100)
CREATE TABLE IF NOT EXISTS muscle_groups (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT    NOT NULL UNIQUE,
    name         TEXT    NOT NULL,
    target_ratio REAL    NOT NULL DEFAULT 0
                 CHECK (target_ratio >= 0 AND target_ratio <= 100)
);

-- 2) 운동 종목 DB
CREATE TABLE IF NOT EXISTS exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    muscle_group_id INTEGER NOT NULL REFERENCES muscle_groups(id),
    equipment       TEXT    NOT NULL DEFAULT 'barbell'
                    CHECK (equipment IN ('barbell','dumbbell','machine','cable','bodyweight','other')),
    is_compound     INTEGER NOT NULL DEFAULT 0 CHECK (is_compound IN (0, 1)),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 3) 운동 세션 (하루의 한 번의 운동)
CREATE TABLE IF NOT EXISTS workout_sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_date TEXT    NOT NULL,           -- 'YYYY-MM-DD'
    title        TEXT    NOT NULL DEFAULT '',
    note         TEXT,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 4) 세트 기록 (중량 x 횟수). 세션이 지워지면 세트도 함께 지워진다(CASCADE).
-- 세트 번호는 세션·종목 쌍 안에서만 고유하다. 다른 종목의 1세트와 충돌하지 않는다.
CREATE TABLE IF NOT EXISTS workout_sets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES workout_sessions(id) ON DELETE CASCADE,
    exercise_id   INTEGER NOT NULL REFERENCES exercises(id),
    set_no        INTEGER NOT NULL CHECK (set_no >= 1),
    weight_kg     REAL    NOT NULL CHECK (weight_kg >= 0),
    reps          INTEGER NOT NULL CHECK (reps BETWEEN 1 AND 100),
    rpe           REAL    CHECK (rpe IS NULL OR (rpe >= 1 AND rpe <= 10)),
    is_warmup     INTEGER NOT NULL DEFAULT 0 CHECK (is_warmup IN (0, 1)),
    estimated_1rm REAL    NOT NULL DEFAULT 0,  -- Epley 추정치 (저장 시 계산)
    created_at    TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE (session_id, exercise_id, set_no)
);

-- 5) 개인 최고기록(PR). 종목 x 기록종류 당 1행.
-- 최고기록을 실제 세트에 연결해서 어떤 운동 기록에서 나왔는지 따라갈 수 있다. 삭제 뒤 서비스가 남은 세트로 결과를 재계산한다.
CREATE TABLE IF NOT EXISTS personal_records (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id   INTEGER NOT NULL REFERENCES exercises(id),
    record_type   TEXT    NOT NULL CHECK (record_type IN ('1RM','MAX_WEIGHT','SET_VOLUME')),
    value         REAL    NOT NULL,
    set_id        INTEGER REFERENCES workout_sets(id) ON DELETE CASCADE,
    achieved_date TEXT    NOT NULL,
    UNIQUE (exercise_id, record_type)
);

CREATE INDEX IF NOT EXISTS idx_sessions_date  ON workout_sessions(session_date);
CREATE INDEX IF NOT EXISTS idx_sets_session   ON workout_sets(session_id);
CREATE INDEX IF NOT EXISTS idx_sets_exercise  ON workout_sets(exercise_id);

-- 코드값 초기 데이터 (근육 부위 6종, 목표 비율 합 100)
INSERT OR IGNORE INTO muscle_groups (code, name, target_ratio) VALUES
    ('CHEST',     '가슴', 20),
    ('BACK',      '등',   25),
    ('LEGS',      '하체', 30),
    ('SHOULDERS', '어깨', 10),
    ('ARMS',      '팔',   10),
    ('CORE',      '코어',  5);
