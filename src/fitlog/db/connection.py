"""DB 연결 모듈.

목적: SQLite 파일(또는 메모리) DB 연결을 만들고, 스키마(schema.sql)를 자동 적용한다.
역할: 서비스/CLI 가 DB 를 사용하기 전에 항상 이 모듈의 connect() 를 거친다.
사용처: fitlog.cli, fitlog.service(테스트 포함).
"""

import sqlite3
from pathlib import Path

# schema.sql 은 이 파일과 같은 폴더에 있다.
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(db_path: str = "fitlog.db") -> sqlite3.Connection:
    """DB 에 연결하고 스키마를 보장한다.

    인자:
        db_path: DB 파일 경로. ':memory:' 이면 메모리 DB(테스트용).
    반환값:
        row_factory 가 sqlite3.Row 로 설정된 Connection (컬럼명으로 접근 가능).
    예외:
        sqlite3.Error: 파일을 열 수 없거나 스키마 실행에 실패한 경우.
    """
    conn = sqlite3.connect(db_path)
    # 컬럼명으로 row["name"] 접근을 가능하게 한다.
    conn.row_factory = sqlite3.Row
    # SQLite 는 기본적으로 외래키 검사를 꺼 두므로, 연결마다 켜 줘야 한다.
    conn.execute("PRAGMA foreign_keys = ON")
    # 스키마는 모두 IF NOT EXISTS 라서 매번 실행해도 안전하다.
    # 현재 작업 폴더가 아니라 패키지 안의 schema.sql을 읽으므로 다른 디렉터리에서도 초기화할 수 있다.
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn
