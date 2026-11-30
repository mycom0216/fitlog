"""`python -m fitlog` 진입점.

목적: 모듈 실행 방식으로 CLI 를 시작한다.
역할: cli.main() 을 호출하고 종료 코드를 프로세스에 전달한다.
사용처: 사용자 터미널.
"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
