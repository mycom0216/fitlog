"""명령줄 인터페이스(CLI) 모듈.

목적: argparse 로 명령을 받아 서비스 계층을 호출하고 결과를 사람이 읽기 좋게 출력한다.
역할: 입출력/포맷팅만 담당한다. 계산과 SQL 은 service.py 에 있다.
사용처: `python -m fitlog <명령>` 또는 `python main.py <명령>`.
"""

import argparse
import os
import sys
from typing import List, Optional

from . import __version__
from .db import connect
from .models import RECORD_1RM, RECORD_MAX_WEIGHT, RECORD_SET_VOLUME, EQUIPMENTS
from .seed import seed_database
from .service import FitlogError, FitlogService, estimate_1rm, set_volume

# 기록 종류의 한글 표기
RECORD_LABEL = {RECORD_1RM: "추정 1RM", RECORD_MAX_WEIGHT: "최대 중량",
                RECORD_SET_VOLUME: "세트 볼륨"}


def _fmt(n: float) -> str:
    """숫자를 보기 좋게 출력한다: 정수값이면 소수점 없이(60.0 -> 60), 아니면 소수 둘째 자리까지."""
    return str(int(n)) if float(n).is_integer() else f"{n:.2f}".rstrip("0").rstrip(".")


# 운동 기록, 세션, 통계 명령을 파서에서 선언한다. 입력 형식을 서비스의 저장 규칙과 분리한다.
def build_parser() -> argparse.ArgumentParser:
    """argparse 파서를 만들어 반환한다 (모든 하위 명령 정의)."""
    p = argparse.ArgumentParser(prog="fitlog", description="헬스 운동 기록·분석 CLI")
    p.add_argument("--db", default=os.environ.get("FITLOG_DB", "fitlog.db"),
                   help="DB 파일 경로 (기본: fitlog.db 또는 환경변수 FITLOG_DB)")
    p.add_argument("--version", action="version", version=f"fitlog {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="DB 초기화(스키마 생성)")
    sub.add_parser("seed", help="샘플 종목/운동 기록 입력")

    s = sub.add_parser("exercises", help="종목 목록")
    s.add_argument("--muscle", help="부위 코드 필터 (예: CHEST)")

    s = sub.add_parser("add-exercise", help="종목 추가")
    s.add_argument("name")
    s.add_argument("muscle", help="CHEST/BACK/LEGS/SHOULDERS/ARMS/CORE")
    s.add_argument("--equipment", default="barbell", choices=EQUIPMENTS)
    s.add_argument("--compound", action="store_true", help="복합관절 운동")

    s = sub.add_parser("session-start", help="새 세션 시작")
    s.add_argument("--date", help="YYYY-MM-DD (기본 오늘)")
    s.add_argument("--title", default="")
    s.add_argument("--note")

    s = sub.add_parser("log", help="세트 기록 (+PR 감지)")
    s.add_argument("exercise", help="종목명 또는 id")
    s.add_argument("weight", type=float, help="중량(kg)")
    s.add_argument("reps", type=int, help="횟수")
    s.add_argument("--session", type=int, help="세션 id (생략 시 해당 날짜의 최근 세션)")
    s.add_argument("--date", help="세션 자동 선택 시 사용할 날짜")
    s.add_argument("--rpe", type=float)
    s.add_argument("--warmup", action="store_true", help="워밍업 세트(분석/PR 제외)")

    s = sub.add_parser("sessions", help="최근 세션 목록")
    s.add_argument("--limit", type=int, default=20)

    s = sub.add_parser("show", help="세션 상세")
    s.add_argument("session", type=int)

    s = sub.add_parser("1rm", help="1RM 계산기 (Epley)")
    s.add_argument("weight", type=float)
    s.add_argument("reps", type=int)

    s = sub.add_parser("prs", help="개인 최고기록(PR) 목록")
    s.add_argument("--exercise")

    s = sub.add_parser("history", help="종목별 추이")
    s.add_argument("exercise")
    s.add_argument("--limit", type=int, default=10)

    s = sub.add_parser("weekly", help="주간 요약")
    s.add_argument("--date", help="이 날짜가 속한 주 (기본 이번 주)")

    s = sub.add_parser("balance", help="부위별 균형 리포트")
    s.add_argument("--start")
    s.add_argument("--end")

    s = sub.add_parser("delete-session", help="세션 삭제")
    s.add_argument("session", type=int)
    s = sub.add_parser("delete-set", help="세트 삭제")
    s.add_argument("set_id", type=int)
    return p


def _print_hits(hits) -> None:
    """PR 갱신 목록을 출력한다."""
    for h in hits:
        prev = "첫 기록" if h.previous is None else f"이전 {_fmt(h.previous)}"
        print(f"  ** 신기록! {h.exercise_name} {RECORD_LABEL[h.record_type]}: "
              f"{_fmt(h.value)} ({prev})")


# 파싱된 명령을 FitlogService 호출로 옮기고 결과를 터미널 형식으로 출력한다. 같은 서비스는 테스트에서도 직접 호출한다.
def run(args: argparse.Namespace, svc: FitlogService) -> None:
    """파싱된 인자에 맞는 명령을 실행한다.

    예외: FitlogError - 사용자 입력 오류(상위 main 이 처리).
    """
    cmd = args.command
    if cmd == "init":
        print(f"DB 준비 완료: {args.db}")
    elif cmd == "seed":
        c = seed_database(svc)
        print(f"시드 완료: 종목 {c['exercises']}개, 세션 {c['sessions']}개, 세트 {c['sets']}개 추가")
    elif cmd == "exercises":
        for e in svc.list_exercises(args.muscle):
            kind = "복합" if e.is_compound else "고립"
            print(f"[{e.id:>2}] {e.name} | {e.muscle_name} | {e.equipment} | {kind}")
    elif cmd == "add-exercise":
        e = svc.add_exercise(args.name, args.muscle, args.equipment, args.compound)
        print(f"종목 추가: [{e.id}] {e.name} ({e.muscle_name}, {e.equipment})")
    elif cmd == "session-start":
        s = svc.start_session(args.date, args.title, args.note)
        print(f"세션 시작: #{s.id} {s.session_date} {s.title}")
    elif cmd == "log":
        r = svc.log_set(args.exercise, args.weight, args.reps, session_id=args.session,
                        rpe=args.rpe, is_warmup=args.warmup, on_date=args.date)
        w = r.workout_set
        tag = " (워밍업)" if w.is_warmup else ""
        print(f"기록: 세션 #{w.session_id} {w.exercise_name} {w.set_no}세트 "
              f"{_fmt(w.weight_kg)}kg x {w.reps}회{tag} | 볼륨 {_fmt(w.volume)}kg | "
              f"추정 1RM {_fmt(w.estimated_1rm)}kg")
        _print_hits(r.new_prs)
    elif cmd == "sessions":
        for s in svc.list_sessions(args.limit):
            d = svc.session_detail(s.id)
            print(f"#{s.id} {s.session_date} {s.title or '(제목 없음)'} | "
                  f"세트 {len(d.sets)}개 | 볼륨 {_fmt(d.total_volume)}kg")
    elif cmd == "show":
        d = svc.session_detail(args.session)
        print(f"세션 #{d.session.id} {d.session.session_date} {d.session.title}")
        for w in d.sets:
            tag = " (워밍업)" if w.is_warmup else ""
            print(f"  (세트 id {w.id}) {w.exercise_name} {w.set_no}세트: "
                  f"{_fmt(w.weight_kg)}kg x {w.reps}회{tag} -> 1RM {_fmt(w.estimated_1rm)}kg")
        print(f"총 볼륨(워밍업 제외): {_fmt(d.total_volume)}kg")
    elif cmd == "1rm":
        print(f"{_fmt(args.weight)}kg x {args.reps}회 -> 추정 1RM {_fmt(estimate_1rm(args.weight, args.reps))}kg "
              f"(볼륨 {_fmt(set_volume(args.weight, args.reps))}kg)")
    elif cmd == "prs":
        prs = svc.list_personal_records(args.exercise)
        if not prs:
            print("아직 PR 이 없습니다.")
        for p in prs:
            print(f"{p.exercise_name} | {RECORD_LABEL[p.record_type]} | {_fmt(p.value)} | {p.achieved_date}")
    elif cmd == "history":
        for h in svc.exercise_history(args.exercise, args.limit):
            print(f"{h.session_date} | 최고 1RM {_fmt(h.best_1rm)}kg | 볼륨 {_fmt(h.volume)}kg | {h.sets}세트")
    elif cmd == "weekly":
        w = svc.weekly_summary(args.date)
        print(f"주간 요약 {w.week_start} ~ {w.week_end}")
        print(f"세션 {w.session_count}회 | 세트 {w.set_count}개 | 총 볼륨 {_fmt(w.total_volume)}kg")
        if w.volume_change_pct is None:
            print(f"직전 주 대비: 비교 불가 (직전 주 볼륨 {_fmt(w.prev_volume)}kg)")
        else:
            print(f"직전 주 대비: {w.volume_change_pct:+.1f}% (직전 주 {_fmt(w.prev_volume)}kg)")
        for e in w.exercises:
            print(f"  - {e.name} ({e.muscle_name}) {e.sets}세트 | 볼륨 {_fmt(e.volume)}kg | 최고 1RM {_fmt(e.best_1rm)}kg")
        if w.prs:
            print("이번 주 달성한 PR:")
            for p in w.prs:
                print(f"  * {p.exercise_name} {RECORD_LABEL[p.record_type]} {_fmt(p.value)} ({p.achieved_date})")
    elif cmd == "balance":
        rows = svc.balance_report(args.start, args.end)
        print("부위 | 볼륨(kg) | 실제% | 목표% | 판정")
        for r in rows:
            bar = "#" * int(round(r.actual_pct / 5))  # 5% 당 막대 1칸
            print(f"{r.muscle_name} | {_fmt(r.volume)} | {r.actual_pct:.1f} | {_fmt(r.target_pct)} | {r.status} {bar}")
    elif cmd == "delete-session":
        n = svc.delete_session(args.session)
        print(f"세션 #{args.session} 삭제 (세트 {n}개), PR 재계산 완료")
    elif cmd == "delete-set":
        svc.delete_set(args.set_id)
        print(f"세트 {args.set_id} 삭제, PR 재계산 완료")


# 명령을 실행하는 동안 DB 연결을 관리하고 서비스 입력 오류는 CLI 오류로 전달한다.
def main(argv: Optional[List[str]] = None) -> int:
    """CLI 진입점. 반환값: 종료 코드(0 성공, 1 사용자 오류).

    Windows 콘솔(cp949 등)에서도 한글/기호가 깨지지 않게 stdout 을 UTF-8 로 맞춘다.
    """
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass  # 재설정 불가능한 스트림(테스트 캡처 등)은 그대로 둔다.
    args = build_parser().parse_args(argv)
    conn = connect(args.db)
    try:
        run(args, FitlogService(conn))
        return 0
    except FitlogError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
