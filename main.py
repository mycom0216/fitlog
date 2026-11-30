"""루트 실행 스크립트.

목적: 패키지를 설치하지 않고 `python main.py <명령>` 으로 바로 실행하게 한다.
역할: src/ 를 import 경로에 추가한 뒤 fitlog.cli.main() 을 호출한다.
사용처: 사용자 터미널.
"""

import sys
from pathlib import Path

# src 레이아웃이라 설치 없이 실행하려면 src 폴더를 직접 경로에 넣어야 한다.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from fitlog.cli import main  # noqa: E402  (경로 설정 이후에 import 해야 하므로)

if __name__ == "__main__":
    sys.exit(main())
