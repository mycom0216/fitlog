"""테스트 공용 도우미.

목적: src 레이아웃의 fitlog 패키지를 import 할 수 있게 경로를 잡고, 메모리 DB 서비스를 만든다.
역할: 각 테스트 파일이 `import helpers` 로 한 줄만 쓰면 되게 한다.
사용처: tests/test_*.py
"""

import sys
from pathlib import Path

# `python -m unittest discover -s tests` 는 src 를 경로에 넣지 않으므로 직접 추가한다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fitlog.db import connect  # noqa: E402
from fitlog.service import FitlogService  # noqa: E402


def make_service() -> FitlogService:
    """메모리 DB 위에 종목 3개(벤치프레스/스쿼트/풀업)가 등록된 서비스를 만든다.

    반환값: FitlogService. 테스트마다 새 DB 라서 서로 영향을 주지 않는다.
    """
    svc = FitlogService(connect(":memory:"))
    svc.add_exercise("벤치프레스", "CHEST", "barbell", True)
    svc.add_exercise("스쿼트", "LEGS", "barbell", True)
    svc.add_exercise("풀업", "BACK", "bodyweight", True)
    return svc
