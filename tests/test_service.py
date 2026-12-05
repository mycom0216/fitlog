"""서비스 테스트: 종목/세트 기록, PR 감지, 주간 요약, 균형 리포트, 삭제 재계산, 시드, CLI."""

import contextlib
import io
import os
import tempfile
import unittest
from datetime import date

import helpers
from fitlog.cli import main
from fitlog.seed import seed_database
from fitlog.service import FitlogError


# SQLite를 통과하는 저장·조회·삭제를 검증한다. PR 재계산 등 여러 테이블에 걸친 규칙은 이 층에서 확인한다.
class ServiceTest(unittest.TestCase):
    """서비스 계층 테스트 모음 (테스트마다 새 메모리 DB)."""

    def setUp(self):
        self.svc = helpers.make_service()

    def test_first_log_creates_three_prs(self):
        """첫 기록은 1RM/최대중량/세트볼륨 PR 3개를 모두 만든다(previous=None)."""
        r = self.svc.log_set("벤치프레스", 100, 5, on_date="2026-11-02")
        self.assertEqual(len(r.new_prs), 3)
        self.assertTrue(all(h.previous is None for h in r.new_prs))

    def test_pr_updates_only_when_strictly_greater(self):
        """더 무거우면 PR, 같거나 가벼우면 PR 아님."""
        self.svc.log_set("벤치프레스", 100, 5, on_date="2026-11-02")
        heavier = self.svc.log_set("벤치프레스", 105, 5, on_date="2026-11-02")
        self.assertTrue(any(h.record_type == "MAX_WEIGHT" and h.previous == 100
                            for h in heavier.new_prs))
        self.assertEqual(self.svc.log_set("벤치프레스", 105, 5, on_date="2026-11-02").new_prs, [])
        self.assertEqual(self.svc.log_set("벤치프레스", 90, 5, on_date="2026-11-02").new_prs, [])

    def test_warmup_excluded(self):
        """워밍업은 PR 도 총 볼륨도 만들지 않는다."""
        s = self.svc.start_session("2026-11-02")
        w = self.svc.log_set("벤치프레스", 40, 10, session_id=s.id, is_warmup=True)
        self.assertEqual(w.new_prs, [])
        self.svc.log_set("벤치프레스", 60, 10, session_id=s.id)
        self.assertEqual(self.svc.session_detail(s.id).total_volume, 600.0)
        self.assertEqual(len(self.svc.list_personal_records()), 3)

    def test_session_auto_reuse_same_day(self):
        """session 생략 시 같은 날짜의 세션을 재사용하고 세트 번호가 증가한다."""
        a = self.svc.log_set("스쿼트", 80, 5, on_date="2026-11-03")
        b = self.svc.log_set("스쿼트", 80, 5, on_date="2026-11-03")
        self.assertEqual(a.workout_set.session_id, b.workout_set.session_id)
        self.assertEqual((a.workout_set.set_no, b.workout_set.set_no), (1, 2))

    def test_weekly_summary_and_change(self):
        """이번 주 1500kg, 직전 주 1000kg -> +50.0%."""
        self.svc.log_set("벤치프레스", 100, 10, on_date="2026-10-28")  # 직전 주
        self.svc.log_set("벤치프레스", 100, 10, on_date="2026-11-02")  # 이번 주 월
        self.svc.log_set("벤치프레스", 100, 5, on_date="2026-11-04")   # 이번 주 수
        w = self.svc.weekly_summary("2026-11-08")  # 일요일 -> 같은 주
        self.assertEqual((w.week_start, w.week_end), ("2026-11-02", "2026-11-08"))
        self.assertEqual((w.session_count, w.set_count, w.total_volume), (2, 2, 1500.0))
        self.assertEqual(w.prev_volume, 1000.0)
        self.assertEqual(w.volume_change_pct, 50.0)

    def test_weekly_prev_zero_is_none(self):
        """직전 주 기록이 없으면 증감률은 None."""
        self.svc.log_set("벤치프레스", 100, 10, on_date="2026-11-02")
        self.assertIsNone(self.svc.weekly_summary("2026-11-02").volume_change_pct)

    def test_weekly_lists_prs_of_week(self):
        """그 주에 달성한 PR 만 요약에 포함된다."""
        self.svc.log_set("벤치프레스", 100, 5, on_date="2026-10-20")
        self.svc.log_set("벤치프레스", 110, 5, on_date="2026-11-03")
        w = self.svc.weekly_summary("2026-11-03")
        self.assertTrue(w.prs and all(p.achieved_date == "2026-11-03" for p in w.prs))

    def test_balance_report(self):
        """가슴/하체 각 1000kg -> 각 50%: 가슴·하체 과다, 등 부족."""
        self.svc.log_set("벤치프레스", 100, 10, on_date="2026-11-02")
        self.svc.log_set("스쿼트", 100, 10, on_date="2026-11-03")
        rows = {r.muscle_code: r for r in
                self.svc.balance_report("2026-11-01", "2026-11-30")}
        self.assertEqual(rows["CHEST"].actual_pct, 50.0)
        self.assertEqual(rows["CHEST"].status, "과다")
        self.assertEqual(rows["BACK"].status, "부족")
        self.assertEqual(rows["BACK"].volume, 0)

    def test_balance_empty_and_bad_range(self):
        """기록이 없으면 모두 0%/부족, 기간이 거꾸로면 오류."""
        rows = self.svc.balance_report("2026-11-01", "2026-11-30")
        self.assertTrue(all(r.actual_pct == 0 and r.status == "부족" for r in rows))
        with self.assertRaises(FitlogError):
            self.svc.balance_report("2026-12-01", "2026-11-01")

    def test_delete_set_recomputes_pr(self):
        """PR 세트를 지우면 다음으로 좋은 기록이 PR 이 된다."""
        s = self.svc.start_session("2026-11-02")
        self.svc.log_set("벤치프레스", 100, 5, session_id=s.id)
        top = self.svc.log_set("벤치프레스", 110, 5, session_id=s.id)
        self.svc.delete_set(top.workout_set.id)
        mw = [p for p in self.svc.list_personal_records("벤치프레스")
              if p.record_type == "MAX_WEIGHT"][0]
        self.assertEqual(mw.value, 100.0)

    def test_delete_session_cascades(self):
        """세션 삭제 시 세트와 PR 도 사라진다."""
        s = self.svc.start_session("2026-11-02")
        self.svc.log_set("벤치프레스", 100, 5, session_id=s.id)
        self.assertEqual(self.svc.delete_session(s.id), 1)
        self.assertEqual(self.svc.list_personal_records(), [])
        with self.assertRaises(FitlogError):
            self.svc.get_session(s.id)

    def test_exercise_validation(self):
        """중복 종목, 잘못된 부위, 없는 종목 기록은 오류."""
        with self.assertRaises(FitlogError):
            self.svc.add_exercise("벤치프레스", "CHEST")
        with self.assertRaises(FitlogError):
            self.svc.add_exercise("신기한운동", "WINGS")
        with self.assertRaises(FitlogError):
            self.svc.log_set("없는운동", 10, 10)

    def test_history(self):
        """히스토리는 날짜별 최고 1RM 과 볼륨을 최신순으로 준다."""
        self.svc.log_set("스쿼트", 100, 5, on_date="2026-11-02")
        self.svc.log_set("스쿼트", 100, 5, on_date="2026-11-02")
        h = self.svc.exercise_history("스쿼트")
        self.assertEqual((h[0].sets, h[0].volume, h[0].best_1rm), (2, 1000.0, 116.67))

    def test_seed_is_idempotent(self):
        """시드는 두 번 실행해도 세션이 중복되지 않는다."""
        svc = helpers.FitlogService(helpers.connect(":memory:"))
        first = seed_database(svc, today=date(2026, 11, 30))
        second = seed_database(svc, today=date(2026, 11, 30))
        self.assertEqual(first["sessions"], 10)
        self.assertEqual((second["exercises"], second["sessions"]), (0, 0))
        self.assertTrue(svc.list_personal_records())


# 사용자가 입력하는 명령과 출력 경계는 서비스 단위 테스트와 별도로 확인한다.
class CliTest(unittest.TestCase):
    """CLI 스모크 테스트(임시 DB 파일)."""

    def run_cli(self, *argv):
        """main 을 실행하고 (종료코드, stdout, stderr) 를 반환한다."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_invalid_weight_does_not_create_a_session_or_set(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "numbers.db")
            self.assertEqual(self.run_cli("--db", db, "add-exercise", "테스트", "CHEST")[0], 0)
            for bad in ("nan", "inf", "-inf", "1e308"):
                with self.subTest(weight=bad):
                    for cmd in (["1rm", "--", bad, "5"], ["log", "테스트", "--", bad, "5"]):
                        code, _, err = self.run_cli("--db", db, *cmd)
                        self.assertEqual(code, 1)
                        self.assertIn("오류", err)
            with helpers.connect(db) as conn:
                for table in ("workout_sessions", "workout_sets", "personal_records"):
                    self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

    def test_cli_flow(self):
        """1rm -> seed -> log(PR) -> 오류 코드까지 한 번에 확인한다."""
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "t.db")
            code, out, _ = self.run_cli("--db", db, "1rm", "100", "5")
            self.assertEqual((code, "116.67" in out), (0, True))
            self.assertEqual(self.run_cli("--db", db, "seed")[0], 0)
            code, out, _ = self.run_cli("--db", db, "log", "벤치프레스", "200", "1")
            self.assertIn("신기록", out)
            code, _, err = self.run_cli("--db", db, "log", "없는운동", "10", "10")
            self.assertEqual(code, 1)
            self.assertIn("오류", err)


if __name__ == "__main__":
    unittest.main()
