"""db 패키지.

목적: 데이터베이스 연결과 스키마 관리를 모아 둔다.
역할: connect() 를 외부에 노출한다.
사용처: fitlog.cli, tests.
"""

from .connection import connect, SCHEMA_PATH

__all__ = ["connect", "SCHEMA_PATH"]
