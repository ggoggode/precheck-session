REQUIRED = {
    "제공/위탁": ["data_origin", "counterparty", "counterparty_use"],
    "마케팅": ["counterparty", "purpose"],
    "민감정보": ["data_items"],
    "국외·AI": ["counterparty", "storage"],
    "보관·파기": ["purpose", "data_items"],
}

QUESTIONS = {
    "data_origin": {
        "text": "우리 회원 정보인가요, 다른 회사한테 받은 정보인가요?",
        "options": [
            {"value": "our_member", "label": "우리 회원 정보"},
            {"value": "third_party", "label": "타사에서 받은 정보"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "counterparty": {
        "text": "누구한테 넘기나요?",
        "options": [
            {"value": "domestic_vendor", "label": "국내 업체"},
            {"value": "foreign_vendor", "label": "해외 업체"},
            {"value": "internal_dept", "label": "사내 부서"},
            {"value": "none", "label": "안 넘김"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "counterparty_use": {
        "text": "상대방이 우리가 맡긴 일만 하나요, 자기 마케팅에도 쓰나요?",
        "options": [
            {"value": "delegated_only", "label": "맡긴 일만 함"},
            {"value": "own_use", "label": "자기 용도로도 씀"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "purpose": {
        "text": "무슨 목적으로 쓰나요?",
        "options": [
            {"value": "service", "label": "서비스 제공"},
            {"value": "marketing", "label": "마케팅"},
            {"value": "event", "label": "이벤트·경품"},
            {"value": "analytics", "label": "통계·분석"},
            {"value": "legal", "label": "법령 의무"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "data_items": {
        "text": "주민번호, 건강정보, 결제정보가 포함되나요?",
        "options": [
            {"value": "general", "label": "이름·연락처 등 일반"},
            {"value": "sensitive", "label": "민감정보"},
            {"value": "unique_id", "label": "고유식별정보"},
            {"value": "financial", "label": "결제·신용정보"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "storage": {
        "text": "해외에 저장하거나 AI 학습에 쓰나요?",
        "options": [
            {"value": "domestic_no_train", "label": "국내 보관, 학습 안 함"},
            {"value": "foreign", "label": "해외 보관"},
            {"value": "ai_training", "label": "AI 학습에 사용"},
            {"value": "unknown", "label": "모름"},
        ],
    },
}


def compute_missing(slots) -> list[str]:
    required = set()
    for issue in slots.issue_type:
        required.update(REQUIRED.get(issue, []))
    return [s for s in required if getattr(slots, s) is None]