"""도메인 모델(dataclass) 정의.

목적: DB 행(row)과 분석 결과를 타입이 있는 객체로 표현한다.
역할: 서비스 계층이 반환하는 값의 모양을 한곳에 모은다.
사용처: fitlog.service, fitlog.cli, tests.
"""

from dataclasses import dataclass, field
from typing import List, Optional

# 허용되는 기구 종류 (schema.sql 의 CHECK 와 동일해야 한다)
EQUIPMENTS = ("barbell", "dumbbell", "machine", "cable", "bodyweight", "other")

# PR 기록 종류 (schema.sql 의 CHECK 와 동일해야 한다)
RECORD_1RM = "1RM"                # 추정 1RM 최고치
RECORD_MAX_WEIGHT = "MAX_WEIGHT"  # 최대 중량
RECORD_SET_VOLUME = "SET_VOLUME"  # 한 세트 최대 볼륨(중량 x 횟수)
RECORD_TYPES = (RECORD_1RM, RECORD_MAX_WEIGHT, RECORD_SET_VOLUME)


@dataclass
class MuscleGroup:
    """근육 부위. id, code(예: CHEST), name(예: 가슴), target_ratio(목표 볼륨 %)."""

    id: int
    code: str
    name: str
    target_ratio: float


@dataclass
class Exercise:
    """운동 종목. muscle_code/muscle_name 은 JOIN 으로 채워지는 편의 필드."""

    id: int
    name: str
    muscle_group_id: int
    muscle_code: str
    muscle_name: str
    equipment: str
    is_compound: bool


@dataclass
class WorkoutSession:
    """운동 세션(하루의 한 번의 운동). session_date 는 'YYYY-MM-DD'."""

    id: int
    session_date: str
    title: str
    note: Optional[str]


@dataclass
# 세트는 저장된 추정 1RM과 입력 중량·횟수를 함께 갖는다. 개인 최고기록 판정과 달리 이 객체 자체는 워밍업도 표현한다.
class WorkoutSet:
    """세트 기록 한 건. estimated_1rm 은 Epley 추정값, is_warmup 이면 분석에서 제외."""

    id: int
    session_id: int
    exercise_id: int
    exercise_name: str
    set_no: int
    weight_kg: float
    reps: int
    rpe: Optional[float]
    is_warmup: bool
    estimated_1rm: float

    @property
    def volume(self) -> float:
        """이 세트의 볼륨(중량 x 횟수, kg)."""
        return round(self.weight_kg * self.reps, 2)


@dataclass
class PersonalRecord:
    """개인 최고기록 한 건 (종목 x 기록종류)."""

    id: int
    exercise_id: int
    exercise_name: str
    record_type: str
    value: float
    set_id: Optional[int]
    achieved_date: str


@dataclass
# 저장 결과의 새 기록 알림용 모델이다. DB에 유지되는 PersonalRecord와 달리 이전 값도 전달할 수 있다.
class PRHit:
    """세트 기록 직후 감지된 신기록. previous 가 None 이면 해당 종류의 첫 기록."""

    exercise_name: str
    record_type: str
    value: float
    previous: Optional[float]


@dataclass
class LogResult:
    """log_set 의 결과: 저장된 세트 + 이번에 갱신된 PR 목록."""

    workout_set: WorkoutSet
    new_prs: List[PRHit] = field(default_factory=list)


@dataclass
class SessionDetail:
    """세션 상세: 세션 정보 + 전체 세트 + 총 볼륨(워밍업 제외)."""

    session: WorkoutSession
    sets: List[WorkoutSet]
    total_volume: float


@dataclass
class ExerciseSummary:
    """주간 요약 안의 종목별 집계(워밍업 제외)."""

    name: str
    muscle_name: str
    sets: int
    volume: float
    best_1rm: float


@dataclass
# 서비스가 주간 조회에서 만들어 내는 읽기 모델이다. CLI는 여러 SQL 결과를 다시 모으지 않고 이 응답을 표시한다.
class WeeklySummary:
    """주간 요약. 주는 월요일~일요일. volume_change_pct 는 직전 주 대비 증감률(%)."""

    week_start: str
    week_end: str
    session_count: int
    set_count: int
    total_volume: float
    prev_volume: float
    volume_change_pct: Optional[float]
    exercises: List[ExerciseSummary]
    prs: List[PersonalRecord]


@dataclass
class BalanceRow:
    """부위별 균형 리포트 한 줄. status 는 '부족' / '적정' / '과다' / '-'."""

    muscle_code: str
    muscle_name: str
    volume: float
    actual_pct: float
    target_pct: float
    status: str


@dataclass
class HistoryPoint:
    """종목 히스토리: 날짜별 최고 추정 1RM, 총 볼륨, 세트 수."""

    session_date: str
    best_1rm: float
    volume: float
    sets: int
