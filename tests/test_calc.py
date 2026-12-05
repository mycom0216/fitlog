"""순수 계산 함수 테스트: Epley 1RM, 볼륨, 날짜/주 계산, 입력 검증."""

import unittest
from datetime import date

import helpers  # noqa: F401  (경로 설정)
from fitlog.service import FitlogError, estimate_1rm, parse_date, set_volume, week_start


# 중량·반복 횟수 계산을 DB 없이 확인한다. 실제 저장과 무관한 수치 경계 오류를 독립적으로 잡는다.
class CalcTest(unittest.TestCase):
    """계산 함수 테스트 모음."""

    def test_epley_basic(self):
        """100kg x 5회 -> 100 * (1 + 5/30) = 116.67"""
        self.assertEqual(estimate_1rm(100, 5), 116.67)

    def test_epley_single_rep_is_weight(self):
        """1회 수행은 공식 없이 중량 그대로."""
        self.assertEqual(estimate_1rm(100, 1), 100.0)

    def test_epley_bodyweight_zero(self):
        """중량 0(맨몸)은 1RM 0."""
        self.assertEqual(estimate_1rm(0, 10), 0.0)

    def test_volume(self):
        """62.5kg x 8회 = 500kg."""
        self.assertEqual(set_volume(62.5, 8), 500.0)

    def test_invalid_input(self):
        """횟수 0, 음수 중량, 101회는 거부."""
        for w, r in ((50, 0), (-1, 5), (50, 101)):
            with self.assertRaises(FitlogError):
                estimate_1rm(w, r)

    def test_week_start_is_monday(self):
        """일요일(2026-11-08)이 속한 주의 시작은 월요일 2026-11-02."""
        self.assertEqual(week_start(date(2026, 11, 8)), date(2026, 11, 2))

    def test_parse_date_error(self):
        """잘못된 날짜 형식은 FitlogError."""
        with self.assertRaises(FitlogError):
            parse_date("2026/11/02")


if __name__ == "__main__":
    unittest.main()
