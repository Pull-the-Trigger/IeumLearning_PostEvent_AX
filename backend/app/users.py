"""현재 사용자 (승인자 기록 등에 씀).

지금은 로그인이 없어 데모용 사용자 한 명: config.json sender (예: '이음러닝 마케팅본부장 한서윤 <sy.han@…>').
- current_user_display(): '<이메일>' 을 뺀 발신자 표시 (회사·직함 포함, 예: '이음러닝 마케팅본부장 한서윤')
- current_user_name(): 사람 이름만 (표시 값의 마지막 낱말, 예: '한서윤'). 승인자 기록(approved_by)에 씀
나중에 사용자 전환(문의 처리 화면)을 넣을 때 이 두 함수만 바꾸면 됩니다.
"""
import re

from backend.thanks_mail import build_thanks as bt


def current_user_display():
    return re.sub(r"\s*<[^>]*>\s*$", "", (bt.read_config().get("sender") or "").strip())


def current_user_name():
    words = current_user_display().split()
    return words[-1] if words else ""
