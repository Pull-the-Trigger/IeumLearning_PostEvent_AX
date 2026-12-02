"""문의 기한 값이 한 곳(org.json)에서 오고, 프론트 예시 데이터용 사본(inquiry-data.ts)과 같은지 확인."""
import re
import unittest
from pathlib import Path

from backend.inquiry import rules

ROOT = Path(__file__).resolve().parents[2]


class DeadlineSyncTest(unittest.TestCase):
    def test_frontend_constant_matches_org_json(self):
        text = (ROOT / "frontend" / "lib" / "inquiry-data.ts").read_text(encoding="utf-8")
        m = re.search(r"INQUIRY_DEADLINE\s*=\s*\{\s*lateBusinessDays:\s*(\d+),\s*overdueBusinessDays:\s*(\d+)\s*\}", text)
        self.assertIsNotNone(m, "inquiry-data.ts 에서 INQUIRY_DEADLINE 을 못 찾음")
        dl = rules.deadline_rules()
        self.assertEqual((int(m.group(1)), int(m.group(2))), (dl["late"], dl["overdue"]))

    def test_inquiry_and_personal_mail_use_same_two_steps(self):
        from backend.app import mail_approvals as ma
        dl = rules.deadline_rules()
        self.assertEqual((dl["late"], dl["overdue"]), (3, 5))
        self.assertEqual((ma.PERSONAL_MAIL_TARGET_BUSINESS_DAYS, ma.PERSONAL_MAIL_BUSINESS_DAYS), (dl["late"], dl["overdue"]))


if __name__ == "__main__":
    unittest.main()
