"""매칭 규칙 단위 테스트.  실행: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from edu.matcher import (AUTO, AUTO_FIXED, AUTO_NAME, DUPLICATE, EXCLUDED, REVIEW, REVIEWED, UNSIGNED,
                         build_records, match_records)
from edu.normalize import dept_match, id_distance, normalize_date, normalize_id
from edu.roster import Roster
from edu.schema import PageExtraction

ID_CFG = {"length": 8, "numeric_only": True}
CFG = {"employee_id": ID_CFG, "filename_date_pattern": r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})"}
COLS = {"employee_id": "사번", "name": "성명", "department": "소속", "status": "재직구분"}


def roster():
    df = pd.DataFrame([
        {"사번": "10000001", "성명": "김철수", "소속": "생산본부 당진사업부 제강실", "재직구분": "재직"},
        {"사번": "10000002", "성명": "이영희", "소속": "생산본부 인천사업부 품질관리실", "재직구분": "재직"},
        {"사번": "20000003", "성명": "박민수", "소속": "생산본부 당진사업부 제강실", "재직구분": "재직"},
        {"사번": "20000004", "성명": "박민수", "소속": "경영지원본부 IT사업부 IT운영실", "재직구분": "재직"},
        {"사번": "00123456", "성명": "최지우", "소속": "경영지원본부 경영관리사업부 인사실", "재직구분": "재직"},
        {"사번": "30000005", "성명": "정퇴직", "소속": "경영지원본부 경영관리사업부 인사실", "재직구분": "퇴직"},
    ])
    return Roster(df, COLS, ["퇴직"], ID_CFG)


def run(rows, date="2026-03-05", decisions=None, pdf="교육.pdf"):
    page = PageExtraction.model_validate({"is_sign_sheet": True, "course_name": "안전교육",
                                          "training_date": date, "rows": rows})
    recs, _ = build_records([(pdf, 1, page, None)], CFG)
    return match_records(recs, roster(), CFG, decisions)


def row(eid, name, signed="yes", dept=None, conf="high"):
    return {"employee_id": eid, "name": name, "department": dept, "signed": signed, "confidence": conf}


class TestNormalize(unittest.TestCase):
    def test_id(self):
        self.assertEqual(normalize_id("１０００-０００１", **ID_CFG), "10000001")  # 전각, 하이픈
        self.assertEqual(normalize_id("1OOOOOO1", **ID_CFG), "10000001")       # O → 0
        self.assertEqual(normalize_id("123456", **ID_CFG), "00123456")         # 앞자리 0
        self.assertEqual(normalize_id(10000001.0, **ID_CFG), "10000001")       # 엑셀 숫자
        self.assertIsNone(normalize_id("", **ID_CFG))

    def test_distance(self):
        self.assertEqual(id_distance("10000001", "10000007"), 1)
        self.assertEqual(id_distance("12345678", "12354678"), 1)  # 인접 자리 뒤바뀜
        self.assertEqual(id_distance("1000001", "10000001"), 1)   # 한 자리 빠짐
        self.assertEqual(id_distance("10000001", "10000077"), 2)

    def test_dept(self):
        full = "생산본부 당진사업부 안전환경실"
        self.assertTrue(dept_match("안전환경실", full))
        self.assertTrue(dept_match("당진사업부 안전환경실", full))
        self.assertTrue(dept_match("생산본부/당진사업부/안전환경실", full))
        self.assertTrue(dept_match("생산본부당진사업부안전환경실", full))
        self.assertFalse(dept_match("인천사업부 안전환경실", full))
        self.assertFalse(dept_match("안전환경", full))

    def test_roster_dept_columns(self):
        df = pd.DataFrame([{"사번": "1", "본부": "생산본부", "사업부": "당진사업부", "실": "제강실", "성명": "가나다",
                            "직급": "과장", "직책": None}])
        r = Roster(df, {"employee_id": "사번", "name": "성명", "department": ["본부", "사업부", "실"],
                        "status": None}, [], ID_CFG)
        p = r.get("00000001")
        self.assertEqual(p["department"], "생산본부 당진사업부 제강실")
        self.assertFalse(p["inactive"])

    def test_date(self):
        for s in ["2026-03-05", "2026.3.5", "2026년 3월 5일", "26.03.05", "20260305"]:
            self.assertEqual(normalize_date(s), "2026-03-05", s)
        self.assertIsNone(normalize_date("3월 초"))


class TestMatch(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(run([row("10000001", "김철수")])[0].status, AUTO)

    def test_name_missing_high_conf(self):
        self.assertEqual(run([row("10000001", None)])[0].status, AUTO)
        self.assertEqual(run([row("10000001", None, conf="low")])[0].status, REVIEW)

    def test_id_name_mismatch(self):
        r = run([row("10000001", "이영희")])[0]
        self.assertEqual(r.status, REVIEW)
        self.assertIn("불일치", r.reason)
        self.assertEqual(len(r.candidates), 2)  # 사번의 주인 + 이름이 같은 사람

    def test_id_fixed(self):
        r = run([row("10000007", "김철수")])[0]
        self.assertEqual((r.status, r.employee_id), (AUTO_FIXED, "10000001"))

    def test_unknown_id(self):
        self.assertEqual(run([row("99999999", "김철수")])[0].status, REVIEW)

    def test_no_id_homonym(self):
        self.assertEqual(run([row(None, "박민수")])[0].status, REVIEW)
        self.assertEqual(run([row(None, "박민수", dept="제강실")])[0].employee_id, "20000003")
        r = run([row(None, "박민수", dept="IT운영실")])[0]
        self.assertEqual((r.status, r.employee_id), (AUTO_NAME, "20000004"))

    def test_signature(self):
        self.assertEqual(run([row("10000001", "김철수", signed="no")])[0].status, UNSIGNED)
        self.assertEqual(run([row("10000001", "김철수", signed="unclear")])[0].status, REVIEW)

    def test_inactive(self):
        self.assertEqual(run([row("30000005", "정퇴직")])[0].status, REVIEW)

    def test_duplicate(self):
        recs = run([row("10000001", "김철수"), row("10000001", "김철수")])
        self.assertEqual([r.status for r in recs], [AUTO, DUPLICATE])

    def test_date_from_filename(self):
        r = run([row("10000001", "김철수")], date=None, pdf="2026-05-01_교육.pdf")[0]
        self.assertEqual((r.status, r.date), (AUTO, "2026-05-01"))
        r = run([row("10000001", "김철수")], date=None, pdf="교육.pdf")[0]
        self.assertEqual(r.status, REVIEW)

    def test_review_decisions(self):
        key = "교육.pdf|1|1"
        r = run([row(None, "박민수")], decisions={key: {"결정": "이수", "확정사번": "20000003"}})[0]
        self.assertEqual((r.status, r.employee_id), (REVIEWED, "20000003"))
        r = run([row(None, "박민수")], decisions={key: {"결정": "제외"}})[0]
        self.assertEqual(r.status, EXCLUDED)
        r = run([row(None, "박민수")], decisions={key: {"결정": "이수", "확정사번": "11111111"}})[0]
        self.assertEqual(r.status, REVIEW)


if __name__ == "__main__":
    unittest.main()
