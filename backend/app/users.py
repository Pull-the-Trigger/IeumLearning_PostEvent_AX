"""현재 사용자 (승인자 기록 등에 씀).

지금은 로그인이 없어 데모용 사용자 한 명: config.json sender 에서 '<이메일>' 을 뺀 값 (예: '이음러닝 마케팅본부장 한서윤').
나중에 사용자 전환(문의 처리 화면)을 넣을 때 이 함수만 바꾸면 됩니다.
"""
import re

from backend.thanks_mail import build_thanks as bt


def current_user_name():
    return re.sub(r"\s*<[^>]*>\s*$", "", (bt.read_config().get("sender") or "").strip())
