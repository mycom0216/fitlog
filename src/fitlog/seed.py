"""샘플 데이터 시드 모듈.

목적: data/sample_data.json 의 종목 카탈로그와 샘플 운동 세션을 DB 에 넣는다.
역할: 처음 실행하는 사용자가 분석 명령(weekly, balance, prs)을 바로 체험하게 한다.
사용처: `python -m fitlog seed` 명령, tests.
"""

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, Optional

from .service import FitlogError, FitlogService

# 저장소 루트의 data/ 폴더 (src/fitlog/seed.py 기준으로 두 단계 위)
DEFAULT_DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "sample_data.json"


# 샘플은 사용자 기록을 덮어쓰는 가져오기 기능이 아니다. 초기 학습용 데이터만 추가하고 이미 있는 기록을 보호한다.
def seed_database(service: FitlogService, data_path: Optional[Path] = None,
                  today: Optional[date] = None) -> Dict[str, int]:
    """샘플 데이터를 넣는다. 여러 번 실행해도 중복 생성되지 않는다(멱등).

    인자:
        service: FitlogService.
        data_path: JSON 경로(기본 data/sample_data.json).
        today: 'days_ago' 계산 기준일(기본 오늘, 테스트에서 고정하기 위함).
    반환값: {'exercises': 새로 추가한 종목 수, 'sessions': 추가한 세션 수, 'sets': 세트 수}.
    예외: FitlogError - 파일이 없거나 JSON 이 잘못된 경우.
    """
    path = Path(data_path) if data_path else DEFAULT_DATA_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise FitlogError(f"시드 파일을 읽을 수 없습니다: {path} ({e})")
    base = today or date.today()
    counts = {"exercises": 0, "sessions": 0, "sets": 0}

    # 1) 종목: 이미 있는 이름이면 건너뛴다.
    for name, muscle, equipment, compound in data["exercises"]:
        try:
            service.add_exercise(name, muscle, equipment, bool(compound))
            counts["exercises"] += 1
        except FitlogError:
            pass  # 중복 종목 -> 멱등성을 위해 무시

    # 2) 세션: 이미 세션이 하나라도 있으면 사용자 데이터를 보호하려고 넣지 않는다.
    if service.list_sessions(limit=1):
        return counts
    # 오래된 세션부터 넣어야 PR 이 시간 순서대로 갱신된다.
    for sess in sorted(data["sessions"], key=lambda s: -s["days_ago"]):
        d = base - timedelta(days=sess["days_ago"])
        session = service.start_session(d, sess["title"])
        counts["sessions"] += 1
        for name, weight, reps, warmup in sess["sets"]:
            service.log_set(name, weight, reps, session_id=session.id, is_warmup=bool(warmup))
            counts["sets"] += 1
    return counts
