"""비즈니스 로직(서비스) 모듈.

목적: 운동 종목/세션/세트 기록, 1RM 추정, 볼륨 계산, PR 감지, 주간 요약, 부위 균형 리포트.
역할: SQL 과 계산 규칙을 모두 이 모듈에 두고, CLI 는 입출력만 담당하게 한다.
사용처: fitlog.cli, fitlog.seed, tests.
"""

import math
import sqlite3
from datetime import date, timedelta
from typing import List, Optional, Union

from .models import (
    RECORD_1RM, RECORD_MAX_WEIGHT, RECORD_SET_VOLUME, RECORD_TYPES, EQUIPMENTS,
    BalanceRow, Exercise, ExerciseSummary, HistoryPoint, LogResult, MuscleGroup,
    PersonalRecord, PRHit, SessionDetail, WeeklySummary, WorkoutSession, WorkoutSet,
)

# 균형 리포트 판정 기준: 실제/목표 비율이 이 값 미만이면 부족, 초과하면 과다.
BALANCE_LOW = 0.7
BALANCE_HIGH = 1.3


class FitlogError(ValueError):
    """사용자 입력/상태가 잘못되었을 때 서비스가 던지는 예외. CLI 가 메시지만 출력한다."""


# --------------------------------------------------------------------------
# 순수 계산 함수 (DB 와 무관 -> 테스트하기 쉽다)
# --------------------------------------------------------------------------
# 무게와 반복 횟수는 입력뿐 아니라 곱셈에 안전한지도 검증한다. 계산 함수가 DB를 거치지 않고 쓰일 때도 이 제약을 유지한다.
def _validate_weight_reps(weight_kg: float, reps: int) -> None:
    """중량/횟수 입력을 검증한다.

    인자: weight_kg(0 이상), reps(1~100 정수).
    예외: FitlogError - 범위를 벗어난 경우. DB CHECK 와 같은 규칙을 먼저 검사해
          사용자에게 이해하기 쉬운 메시지를 주기 위함이다.
    """
    if not math.isfinite(weight_kg) or weight_kg < 0:
        raise FitlogError("중량은 0 이상의 유한한 수여야 합니다.")
    if not isinstance(reps, int) or reps < 1 or reps > 100:
        raise FitlogError("횟수는 1~100 사이의 정수여야 합니다.")
    # For reps >= 2 the volume is at least as large as the Epley estimate.
    if not math.isfinite(weight_kg * reps):
        raise FitlogError("중량과 횟수가 계산 가능한 범위를 초과합니다.")


# 여기서 계산하는 1RM은 반복 횟수와 무게를 이용한 추정값입니다. 실제 한 번 들어 올린 기록과 같은 값이 아닙니다.
# 볼륨은 운동량을 집계하는 별도 지표이므로, 실제 측정·추정치·집계값을 화면에서 구분하세요.
def estimate_1rm(weight_kg: float, reps: int) -> float:
    """Epley 공식으로 1RM(1회 최대 중량)을 추정한다.

    공식: 1RM = 중량 x (1 + 횟수/30). 단, 1회 수행이면 이미 1RM 이므로 중량 그대로.
    인자: weight_kg 중량(kg), reps 횟수.
    반환값: 소수 둘째 자리로 반올림한 추정 1RM. 중량 0(맨몸 운동)이면 0.0.
    예외: FitlogError - 입력이 잘못된 경우.
    참고: 횟수가 12회를 넘으면 오차가 커지는 것으로 알려져 있다(근사치일 뿐).
    """
    _validate_weight_reps(weight_kg, reps)
    if reps == 1:
        # reps=1 에 공식을 쓰면 w*(31/30) 로 과대평가되므로 예외 처리한다.
        return round(float(weight_kg), 2)
    return round(weight_kg * (1 + reps / 30), 2)


def set_volume(weight_kg: float, reps: int) -> float:
    """한 세트의 볼륨(중량 x 횟수)을 계산한다. 반환값은 kg 단위, 소수 둘째 자리 반올림."""
    _validate_weight_reps(weight_kg, reps)
    return round(weight_kg * reps, 2)


def parse_date(value: Union[None, str, date]) -> date:
    """날짜 입력을 date 로 변환한다.

    인자: None(오늘), date 객체, 'YYYY-MM-DD' 문자열.
    예외: FitlogError - 형식이 틀린 경우.
    """
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise FitlogError(f"날짜 형식이 잘못되었습니다(YYYY-MM-DD): {value}")


def week_start(d: date) -> date:
    """주어진 날짜가 속한 주의 월요일을 반환한다 (weekday(): 월=0)."""
    return d - timedelta(days=d.weekday())


# --------------------------------------------------------------------------
# 서비스 클래스
# --------------------------------------------------------------------------
class FitlogService:
    """fitlog 의 모든 기능을 제공하는 서비스.

    인자: conn - db.connect() 로 만든 sqlite3.Connection.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---------------- 종목 / 부위 ----------------
    def list_muscle_groups(self) -> List[MuscleGroup]:
        """근육 부위 전체를 id 순으로 반환한다."""
        rows = self.conn.execute(
            "SELECT id, code, name, target_ratio FROM muscle_groups ORDER BY id").fetchall()
        return [MuscleGroup(r["id"], r["code"], r["name"], r["target_ratio"]) for r in rows]

    _EXERCISE_SELECT = (
        "SELECT e.id, e.name, e.muscle_group_id, m.code AS muscle_code, m.name AS muscle_name, "
        "e.equipment, e.is_compound FROM exercises e "
        "JOIN muscle_groups m ON m.id = e.muscle_group_id "
    )

    @staticmethod
    def _to_exercise(r: sqlite3.Row) -> Exercise:
        """sqlite3.Row 를 Exercise 로 변환한다(내부용)."""
        return Exercise(r["id"], r["name"], r["muscle_group_id"], r["muscle_code"],
                        r["muscle_name"], r["equipment"], bool(r["is_compound"]))

    def add_exercise(self, name: str, muscle_code: str, equipment: str = "barbell",
                     is_compound: bool = False) -> Exercise:
        """운동 종목을 추가한다.

        인자: name 종목명(중복 불가), muscle_code 부위 코드(CHEST 등, 대소문자 무관),
              equipment 기구 종류, is_compound 복합관절 운동 여부.
        반환값: 생성된 Exercise.
        예외: FitlogError - 이름이 비었거나 중복, 부위/기구 코드가 잘못된 경우.
        """
        name = name.strip()
        if not name:
            raise FitlogError("종목 이름이 비어 있습니다.")
        if equipment not in EQUIPMENTS:
            raise FitlogError(f"기구 종류는 {', '.join(EQUIPMENTS)} 중 하나여야 합니다.")
        group = self.conn.execute(
            "SELECT id FROM muscle_groups WHERE code = ?", (muscle_code.upper(),)).fetchone()
        if group is None:
            raise FitlogError(f"알 수 없는 부위 코드입니다: {muscle_code}")
        try:
            cur = self.conn.execute(
                "INSERT INTO exercises (name, muscle_group_id, equipment, is_compound) "
                "VALUES (?, ?, ?, ?)", (name, group["id"], equipment, int(is_compound)))
        except sqlite3.IntegrityError:
            # name UNIQUE 제약 위반 -> 이미 있는 종목
            raise FitlogError(f"이미 등록된 종목입니다: {name}")
        self.conn.commit()
        return self.get_exercise(cur.lastrowid)

    def get_exercise(self, name_or_id: Union[str, int]) -> Exercise:
        """종목을 이름(문자열) 또는 id(정수/숫자 문자열)로 찾는다.

        예외: FitlogError - 존재하지 않는 경우.
        """
        row = None
        if isinstance(name_or_id, int):
            row = self.conn.execute(self._EXERCISE_SELECT + "WHERE e.id = ?",
                                    (name_or_id,)).fetchone()
        else:
            # 이름 우선 조회: 종목명이 숫자인 경우를 대비해 먼저 이름으로 찾는다.
            row = self.conn.execute(self._EXERCISE_SELECT + "WHERE e.name = ?",
                                    (name_or_id,)).fetchone()
            if row is None and str(name_or_id).isdigit():
                row = self.conn.execute(self._EXERCISE_SELECT + "WHERE e.id = ?",
                                        (int(name_or_id),)).fetchone()
        if row is None:
            raise FitlogError(f"등록되지 않은 종목입니다: {name_or_id}")
        return self._to_exercise(row)

    def list_exercises(self, muscle_code: Optional[str] = None) -> List[Exercise]:
        """종목 목록. muscle_code 를 주면 해당 부위만 반환한다."""
        sql = self._EXERCISE_SELECT
        params: tuple = ()
        if muscle_code:
            sql += "WHERE m.code = ? "
            params = (muscle_code.upper(),)
        sql += "ORDER BY m.id, e.name"
        return [self._to_exercise(r) for r in self.conn.execute(sql, params).fetchall()]

    # ---------------- 세션 ----------------
    @staticmethod
    def _to_session(r: sqlite3.Row) -> WorkoutSession:
        """sqlite3.Row 를 WorkoutSession 으로 변환한다(내부용)."""
        return WorkoutSession(r["id"], r["session_date"], r["title"], r["note"])

    def start_session(self, on_date: Union[None, str, date] = None, title: str = "",
                      note: Optional[str] = None) -> WorkoutSession:
        """새 운동 세션을 만든다. on_date 가 없으면 오늘. 반환값: WorkoutSession."""
        d = parse_date(on_date)
        cur = self.conn.execute(
            "INSERT INTO workout_sessions (session_date, title, note) VALUES (?, ?, ?)",
            (d.isoformat(), title.strip(), note))
        self.conn.commit()
        return self.get_session(cur.lastrowid)

    def get_session(self, session_id: int) -> WorkoutSession:
        """세션 한 건 조회. 예외: FitlogError - 없는 세션."""
        r = self.conn.execute(
            "SELECT id, session_date, title, note FROM workout_sessions WHERE id = ?",
            (session_id,)).fetchone()
        if r is None:
            raise FitlogError(f"존재하지 않는 세션입니다: {session_id}")
        return self._to_session(r)

    def list_sessions(self, limit: int = 20) -> List[WorkoutSession]:
        """최근 세션부터 최대 limit 건을 반환한다 (날짜 내림차순, 같은 날은 id 내림차순)."""
        rows = self.conn.execute(
            "SELECT id, session_date, title, note FROM workout_sessions "
            "ORDER BY session_date DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [self._to_session(r) for r in rows]

    def delete_session(self, session_id: int) -> int:
        """세션과 그 세트를 삭제하고, 영향받은 종목의 PR 을 다시 계산한다.

        반환값: 삭제된 세트 수. 예외: FitlogError - 없는 세션.
        """
        self.get_session(session_id)  # 존재 확인(없으면 예외)
        # 삭제 전에 영향받을 종목을 저장한다. CASCADE 뒤에는 어떤 종목의 세트가 삭제됐는지 같은 조회로 알 수 없다.
        exercise_ids = [r["exercise_id"] for r in self.conn.execute(
            "SELECT DISTINCT exercise_id FROM workout_sets WHERE session_id = ?",
            (session_id,)).fetchall()]
        n_sets = self.conn.execute(
            "SELECT COUNT(*) AS c FROM workout_sets WHERE session_id = ?",
            (session_id,)).fetchone()["c"]
        # ON DELETE CASCADE 로 세트와 그 세트를 가리키던 PR 행도 함께 지워진다.
        self.conn.execute("DELETE FROM workout_sessions WHERE id = ?", (session_id,))
        for ex_id in exercise_ids:
            # 지워진 세트가 PR 이었다면 다음으로 좋은 기록이 PR 이 되어야 하므로 재계산.
            self._recompute_prs(ex_id)
        self.conn.commit()
        return n_sets

    # ---------------- 세트 ----------------
    _SET_SELECT = (
        "SELECT s.id, s.session_id, s.exercise_id, e.name AS exercise_name, s.set_no, "
        "s.weight_kg, s.reps, s.rpe, s.is_warmup, s.estimated_1rm "
        "FROM workout_sets s JOIN exercises e ON e.id = s.exercise_id "
    )

    @staticmethod
    def _to_set(r: sqlite3.Row) -> WorkoutSet:
        """sqlite3.Row 를 WorkoutSet 으로 변환한다(내부용)."""
        return WorkoutSet(r["id"], r["session_id"], r["exercise_id"], r["exercise_name"],
                          r["set_no"], r["weight_kg"], r["reps"], r["rpe"],
                          bool(r["is_warmup"]), r["estimated_1rm"])

    def log_set(self, exercise: Union[str, int], weight_kg: float, reps: int,
                session_id: Optional[int] = None, rpe: Optional[float] = None,
                is_warmup: bool = False,
                on_date: Union[None, str, date] = None) -> LogResult:
        """세트 하나를 기록하고 PR 을 검사한다.

        인자:
            exercise: 종목명 또는 id.
            weight_kg, reps: 중량/횟수.
            session_id: 기록할 세션. None 이면 on_date(기본 오늘)의 가장 최근 세션을 쓰고,
                        없으면 새로 만든다.
            rpe: 자각 강도(1~10, 선택). is_warmup: 워밍업 세트 여부(분석/PR 제외).
        반환값: LogResult(저장된 세트, 이번에 갱신된 PR 목록).
        예외: FitlogError - 입력 오류, 없는 종목/세션.
        """
        _validate_weight_reps(weight_kg, reps)
        if rpe is not None and not (1 <= rpe <= 10):
            raise FitlogError("RPE 는 1~10 사이여야 합니다.")
        ex = self.get_exercise(exercise)

        # 세션을 지정한 경우는 정확한 ID를 사용하고, 아니면 날짜의 가장 최근 세션을 찾아 기록한다.
        if session_id is not None:
            session = self.get_session(session_id)
        else:
            d = parse_date(on_date)
            row = self.conn.execute(
                "SELECT id, session_date, title, note FROM workout_sessions "
                "WHERE session_date = ? ORDER BY id DESC LIMIT 1", (d.isoformat(),)).fetchone()
            session = self._to_session(row) if row else self.start_session(d)

        # 세트 번호는 같은 세션/종목 안에서 (현재 최대값 + 1). 삭제로 빈 번호가 생겨도 충돌 없음.
        set_no = self.conn.execute(
            "SELECT COALESCE(MAX(set_no), 0) + 1 AS n FROM workout_sets "
            "WHERE session_id = ? AND exercise_id = ?", (session.id, ex.id)).fetchone()["n"]
        e1rm = estimate_1rm(weight_kg, reps)
        cur = self.conn.execute(
            "INSERT INTO workout_sets (session_id, exercise_id, set_no, weight_kg, reps, "
            "rpe, is_warmup, estimated_1rm) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session.id, ex.id, set_no, weight_kg, reps, rpe, int(is_warmup), e1rm))
        set_id = cur.lastrowid

        # 세트 자체와 그 세트에서 갱신한 최고기록은 함께 커밋한다. 워밍업은 기록하되 최고기록 갱신에 포함하지 않는다.
        hits: List[PRHit] = []
        if not is_warmup:  # 워밍업은 PR 대상이 아니다.
            hits = self._check_prs(ex, set_id, weight_kg, reps, e1rm, session.session_date)
        self.conn.commit()
        row = self.conn.execute(self._SET_SELECT + "WHERE s.id = ?", (set_id,)).fetchone()
        return LogResult(self._to_set(row), hits)

    def delete_set(self, set_id: int) -> None:
        """세트를 삭제하고 해당 종목의 PR 을 재계산한다. 예외: FitlogError - 없는 세트."""
        row = self.conn.execute(
            "SELECT exercise_id FROM workout_sets WHERE id = ?", (set_id,)).fetchone()
        if row is None:
            raise FitlogError(f"존재하지 않는 세트입니다: {set_id}")
        self.conn.execute("DELETE FROM workout_sets WHERE id = ?", (set_id,))
        self._recompute_prs(row["exercise_id"])
        self.conn.commit()

    def session_detail(self, session_id: int) -> SessionDetail:
        """세션 상세(세트 목록 + 워밍업 제외 총 볼륨). 예외: FitlogError - 없는 세션."""
        session = self.get_session(session_id)
        rows = self.conn.execute(
            self._SET_SELECT + "WHERE s.session_id = ? ORDER BY s.exercise_id, s.set_no",
            (session_id,)).fetchall()
        sets = [self._to_set(r) for r in rows]
        # 워밍업은 훈련 자극이 적으므로 총 볼륨에서 제외한다.
        total = round(sum(s.volume for s in sets if not s.is_warmup), 2)
        return SessionDetail(session, sets, total)

    # ---------------- PR ----------------
    @staticmethod
    def _record_values(weight_kg: float, reps: int, e1rm: float) -> dict:
        """한 세트에서 각 PR 종류의 값을 계산한다(내부용)."""
        return {
            RECORD_1RM: e1rm,
            RECORD_MAX_WEIGHT: float(weight_kg),
            RECORD_SET_VOLUME: set_volume(weight_kg, reps),
        }

    def _check_prs(self, ex: Exercise, set_id: int, weight_kg: float, reps: int,
                   e1rm: float, achieved_date: str) -> List[PRHit]:
        """방금 저장한 세트가 PR 을 갱신했는지 검사하고 personal_records 를 갱신한다.

        규칙: 기존 기록보다 '엄격히 클 때'만 갱신(동률은 PR 아님). 값이 0 이면(맨몸 운동의
        중량/1RM 등) 의미가 없으므로 건너뛴다.
        """
        hits: List[PRHit] = []
        for rtype, value in self._record_values(weight_kg, reps, e1rm).items():
            if value <= 0:
                continue
            old = self.conn.execute(
                "SELECT value FROM personal_records WHERE exercise_id = ? AND record_type = ?",
                (ex.id, rtype)).fetchone()
            if old is not None and value <= old["value"]:
                continue
            # UPSERT: 기록이 없으면 INSERT, 있으면 값/세트/날짜 갱신
            self.conn.execute(
                "INSERT INTO personal_records (exercise_id, record_type, value, set_id, "
                "achieved_date) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(exercise_id, record_type) DO UPDATE SET "
                "value = excluded.value, set_id = excluded.set_id, "
                "achieved_date = excluded.achieved_date",
                (ex.id, rtype, value, set_id, achieved_date))
            hits.append(PRHit(ex.name, rtype, value, old["value"] if old else None))
        return hits

    def _recompute_prs(self, exercise_id: int) -> None:
        """한 종목의 PR 을 전체 세트로부터 처음부터 다시 계산한다(삭제 후 정합성 유지).

        날짜/id 오름차순으로 훑으며 '엄격히 큰' 값만 갱신하므로 동률이면 먼저 달성한 기록이 남는다.
        """
        self.conn.execute("DELETE FROM personal_records WHERE exercise_id = ?", (exercise_id,))
        rows = self.conn.execute(
            "SELECT s.id, s.weight_kg, s.reps, s.estimated_1rm, w.session_date "
            "FROM workout_sets s JOIN workout_sessions w ON w.id = s.session_id "
            "WHERE s.exercise_id = ? AND s.is_warmup = 0 "
            "ORDER BY w.session_date, s.id", (exercise_id,)).fetchall()
        # 시간순으로 읽고 더 큰 값만 교체해 최고값이 같은 여러 세트 중 첫 달성 세트를 보존한다.
        best: dict = {}
        for r in rows:
            vals = self._record_values(r["weight_kg"], r["reps"], r["estimated_1rm"])
            for rtype, value in vals.items():
                if value > 0 and (rtype not in best or value > best[rtype][0]):
                    best[rtype] = (value, r["id"], r["session_date"])
        for rtype, (value, set_id, d) in best.items():
            self.conn.execute(
                "INSERT INTO personal_records (exercise_id, record_type, value, set_id, "
                "achieved_date) VALUES (?, ?, ?, ?, ?)", (exercise_id, rtype, value, set_id, d))

    def list_personal_records(self, exercise: Union[None, str, int] = None) -> List[PersonalRecord]:
        """PR 목록(종목 id, 기록 종류 순). exercise 를 주면 해당 종목만."""
        sql = ("SELECT p.id, p.exercise_id, e.name AS exercise_name, p.record_type, p.value, "
               "p.set_id, p.achieved_date FROM personal_records p "
               "JOIN exercises e ON e.id = p.exercise_id ")
        params: tuple = ()
        if exercise is not None:
            sql += "WHERE p.exercise_id = ? "
            params = (self.get_exercise(exercise).id,)
        sql += "ORDER BY e.name, p.record_type"
        return [PersonalRecord(r["id"], r["exercise_id"], r["exercise_name"], r["record_type"],
                               r["value"], r["set_id"], r["achieved_date"])
                for r in self.conn.execute(sql, params).fetchall()]

    # ---------------- 분석 ----------------
    def _volume_between(self, start: date, end: date) -> float:
        """[start, end] 기간의 총 볼륨(워밍업 제외)을 반환한다(내부용)."""
        r = self.conn.execute(
            "SELECT COALESCE(SUM(s.weight_kg * s.reps), 0) AS v FROM workout_sets s "
            "JOIN workout_sessions w ON w.id = s.session_id "
            "WHERE s.is_warmup = 0 AND w.session_date BETWEEN ? AND ?",
            (start.isoformat(), end.isoformat())).fetchone()
        return round(r["v"], 2)

    def weekly_summary(self, ref_date: Union[None, str, date] = None) -> WeeklySummary:
        """ref_date 가 속한 주(월~일)의 요약을 만든다.

        내용: 세션 수, 세트 수, 총 볼륨, 직전 주 대비 증감률, 종목별 집계, 그 주에 달성한 PR.
        직전 주 볼륨이 0 이면 증감률은 None(0 으로 나눌 수 없음).
        """
        ws = week_start(parse_date(ref_date))
        we = ws + timedelta(days=6)
        s_iso, e_iso = ws.isoformat(), we.isoformat()

        session_count = self.conn.execute(
            "SELECT COUNT(*) AS c FROM workout_sessions WHERE session_date BETWEEN ? AND ?",
            (s_iso, e_iso)).fetchone()["c"]
        rows = self.conn.execute(
            "SELECT e.name AS name, m.name AS muscle_name, COUNT(*) AS sets, "
            "SUM(s.weight_kg * s.reps) AS volume, MAX(s.estimated_1rm) AS best "
            "FROM workout_sets s JOIN workout_sessions w ON w.id = s.session_id "
            "JOIN exercises e ON e.id = s.exercise_id "
            "JOIN muscle_groups m ON m.id = e.muscle_group_id "
            "WHERE s.is_warmup = 0 AND w.session_date BETWEEN ? AND ? "
            "GROUP BY e.id ORDER BY volume DESC", (s_iso, e_iso)).fetchall()
        exercises = [ExerciseSummary(r["name"], r["muscle_name"], r["sets"],
                                     round(r["volume"], 2), r["best"]) for r in rows]
        total = round(sum(x.volume for x in exercises), 2)
        prev = self._volume_between(ws - timedelta(days=7), ws - timedelta(days=1))
        change = round((total - prev) / prev * 100, 1) if prev > 0 else None

        prs = [p for p in self.list_personal_records() if s_iso <= p.achieved_date <= e_iso]
        return WeeklySummary(s_iso, e_iso, session_count, sum(x.sets for x in exercises),
                             total, prev, change, exercises, prs)

    def balance_report(self, start: Union[None, str, date] = None,
                       end: Union[None, str, date] = None) -> List[BalanceRow]:
        """기간 내 부위별 볼륨 비율을 목표 비율과 비교한다.

        기본 기간: 오늘 포함 최근 28일. 판정: 실제/목표 < 0.7 부족, > 1.3 과다, 그 외 적정.
        목표가 0 인 부위는 판정하지 않고 '-' 로 둔다. 총 볼륨이 0 이면 모든 비율 0(부족).
        예외: FitlogError - 시작일이 종료일보다 늦은 경우.
        """
        end_d = parse_date(end)
        start_d = parse_date(start) if start else end_d - timedelta(days=27)
        if start_d > end_d:
            raise FitlogError("시작일이 종료일보다 늦습니다.")
        # LEFT JOIN 으로 기록이 전혀 없는 부위도 0 으로 보여 준다(편중 발견이 목적이므로).
        rows = self.conn.execute(
            "SELECT m.code, m.name, m.target_ratio, "
            "COALESCE(SUM(CASE WHEN s.is_warmup = 0 AND w.session_date BETWEEN ? AND ? "
            "THEN s.weight_kg * s.reps END), 0) AS volume "
            "FROM muscle_groups m "
            "LEFT JOIN exercises e ON e.muscle_group_id = m.id "
            "LEFT JOIN workout_sets s ON s.exercise_id = e.id "
            "LEFT JOIN workout_sessions w ON w.id = s.session_id "
            "GROUP BY m.id ORDER BY m.id", (start_d.isoformat(), end_d.isoformat())).fetchall()
        total = sum(r["volume"] for r in rows)
        result: List[BalanceRow] = []
        for r in rows:
            actual = round(r["volume"] / total * 100, 1) if total > 0 else 0.0
            target = r["target_ratio"]
            if target <= 0:
                status = "-"
            else:
                ratio = actual / target
                status = "부족" if ratio < BALANCE_LOW else ("과다" if ratio > BALANCE_HIGH else "적정")
            result.append(BalanceRow(r["code"], r["name"], round(r["volume"], 2), actual,
                                     target, status))
        return result

    # 이 조회는 종목별 시간 흐름을 보기 위한 것이다. 세션/부위 요약과 별도로 종목 기록을 모은다.
    def exercise_history(self, exercise: Union[str, int], limit: int = 10) -> List[HistoryPoint]:
        """종목의 날짜별 최고 추정 1RM/볼륨/세트 수를 최근 날짜부터 limit 건 반환한다."""
        ex = self.get_exercise(exercise)
        rows = self.conn.execute(
            "SELECT w.session_date AS d, MAX(s.estimated_1rm) AS best, "
            "SUM(s.weight_kg * s.reps) AS vol, COUNT(*) AS n "
            "FROM workout_sets s JOIN workout_sessions w ON w.id = s.session_id "
            "WHERE s.exercise_id = ? AND s.is_warmup = 0 "
            "GROUP BY w.session_date ORDER BY w.session_date DESC LIMIT ?",
            (ex.id, limit)).fetchall()
        return [HistoryPoint(r["d"], r["best"], round(r["vol"], 2), r["n"]) for r in rows]
