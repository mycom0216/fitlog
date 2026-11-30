# fitlog - 헬스 운동 기록·분석 CLI

운동 종목 DB, 세션/세트(중량·횟수) 기록, **1RM 추정(Epley)**, **총 볼륨 계산**, **개인 최고기록(PR) 자동 감지**, **주간 요약**, **부위별 균형 리포트**를 제공하는 Python 명령줄 도구입니다. 외부 패키지 없이 **표준 라이브러리(sqlite3, argparse, unittest 등)만** 사용합니다.

## 설치 / 실행

요구사항: Python 3.10 이상 (패키지 설치 불필요)

```bash
git clone <저장소 주소>
cd fitlog
python main.py seed          # 샘플 종목 17종 + 샘플 세션 10개 입력
python main.py weekly        # 이번 주 요약
# 또는 패키지로 실행
set PYTHONPATH=src           # (Linux/macOS: export PYTHONPATH=src)
python -m fitlog balance
```

- DB 파일은 기본 `fitlog.db`(현재 폴더)이며 첫 실행 시 스키마가 자동 생성됩니다. `--db 경로` 옵션이나 환경변수 `FITLOG_DB` 로 바꿀 수 있습니다.
- 테스트: `python -m unittest discover -s tests`

## 명령어

| 명령 | 설명 |
|------|------|
| `init` | DB 초기화(스키마 생성) |
| `seed` | 샘플 종목/세션 입력(여러 번 실행해도 중복 없음) |
| `exercises [--muscle CHEST]` | 종목 목록 |
| `add-exercise 이름 부위 [--equipment] [--compound]` | 종목 추가 |
| `session-start [--date] [--title] [--note]` | 세션 시작 |
| `log 종목 중량 횟수 [--session] [--date] [--rpe] [--warmup]` | 세트 기록 + PR 감지 |
| `sessions [--limit]` / `show 세션id` | 세션 목록 / 상세 |
| `1rm 중량 횟수` | 1RM 계산기 |
| `prs [--exercise]` | 개인 최고기록 |
| `history 종목 [--limit]` | 종목별 추이 |
| `weekly [--date]` | 주간 요약 (월~일) |
| `balance [--start] [--end]` | 부위별 균형 리포트 (기본 최근 28일) |
| `delete-set 세트id` / `delete-session 세션id` | 삭제 + PR 재계산 |

## 실행 예시 (실제 출력, 샘플 데이터 기준일 2026-11-30)

```text
$ python main.py seed
시드 완료: 종목 17개, 세션 10개, 세트 87개 추가

$ python main.py 1rm 100 5
100kg x 5회 -> 추정 1RM 116.67kg (볼륨 500kg)

$ python main.py log 벤치프레스 70 5
기록: 세션 #10 벤치프레스 4세트 70kg x 5회 | 볼륨 350kg | 추정 1RM 81.67kg
  ** 신기록! 벤치프레스 최대 중량: 70 (이전 67.5)

$ python main.py weekly --date 2026-11-23
주간 요약 2026-11-23 ~ 2026-11-29
세션 3회 | 세트 26개 | 총 볼륨 10870kg
직전 주 대비: -11.9% (직전 주 12345kg)
  - 루마니안 데드리프트 (하체) 3세트 | 볼륨 1800kg | 최고 1RM 80kg
  - 바벨 로우 (등) 3세트 | 볼륨 1650kg | 최고 1RM 73.33kg
  ...

$ python main.py balance
부위 | 볼륨(kg) | 실제% | 목표% | 판정
가슴 | 7915 | 22.0 | 20 | 적정 ####
등 | 8325 | 23.1 | 25 | 적정 #####
하체 | 13280 | 36.8 | 30 | 적정 #######
어깨 | 2050 | 5.7 | 10 | 부족 #
팔 | 3120 | 8.7 | 10 | 적정 ##
코어 | 1350 | 3.7 | 5 | 적정 #
```

## 폴더 구조

```text
fitlog/
├─ main.py                  # python main.py <명령> 진입점
├─ src/fitlog/
│  ├─ __main__.py           # python -m fitlog 진입점
│  ├─ cli.py                # argparse 명령/출력
│  ├─ service.py            # 비즈니스 로직 (1RM, 볼륨, PR, 주간, 균형)
│  ├─ models.py             # dataclass 모델
│  ├─ seed.py               # 샘플 데이터 입력
│  └─ db/
│     ├─ connection.py      # 연결 + 스키마 자동 적용
│     └─ schema.sql         # 테이블 5개 DDL
├─ data/sample_data.json    # 샘플 종목/세션
├─ tests/                   # unittest (22개)
└─ docs/                    # 요구사항/데이터/순서도/포트폴리오 문서
```

## 문서

1. [요구사항 분석서](docs/01-요구사항분석서.md)
2. [요구사항 명세서](docs/02-요구사항명세서.md)
3. [데이터 정의서 (ERD)](docs/03-데이터정의서.md)
4. [순서도](docs/04-순서도.md)
5. [포트폴리오](docs/05-포트폴리오.md)

## 알려진 한계

- 맨몸 운동(중량 0)은 볼륨/1RM 이 0 으로 계산됩니다.
- Epley 추정은 12회 초과의 고반복에서 정확도가 떨어지는 근사치입니다.
- 단일 사용자 로컬 도구입니다 (로그인/동기화 없음).

## 라이선스

MIT (LICENSE 참조)
