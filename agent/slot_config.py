REQUIRED = {
    "제공/위탁": ["data_origin", "counterparty", "counterparty_use"],
    "마케팅": ["data_origin", "counterparty", "purpose"],  # data_origin: 사내 판정(action)이 우리 역할을 정하는 데 필요
    "민감정보": ["data_items"],
    "국외·AI": ["counterparty", "storage_location", "ai_training"],
    "보관·파기": ["purpose", "data_items"],
}

def _re_entrust(s) -> bool:
    return bool(s.sub_vendor_name) or s.counterparty_relation == "sub_vendor"


CONDITIONAL = {
    "counterparty_name": {
        "issues": {"제공/위탁", "국외·AI", "마케팅"},
        "when": lambda s: s.counterparty not in (None, "none", "unknown"),
    },
    # 재위탁은 재수탁 업체가 어디에 보관하는지·학습에 쓰는지로 국외 이전·AI 학습 판정이 갈린다 → 모르면 묻는다
    "storage_location": {"issues": {"제공/위탁"}, "when": _re_entrust},
    "ai_training": {"issues": {"제공/위탁"}, "when": _re_entrust},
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
    "counterparty_name": {
        "text": "상대 업체(또는 판매자) 이름이 무엇인가요?",
        "input": "text", "placeholder": "예: B고객센터, 판매자X",
    },
    "sub_vendor_name": {
        "text": "(재위탁이면) 다시 맡기는 업체 이름이 무엇인가요?",
        "input": "text", "placeholder": "예: 베타AI",
    },
    "purpose_detail": {
        "text": "구체적인 목적이 무엇인가요?",
        "input": "text", "placeholder": "예: 리뷰 이벤트, 상담 내용 요약",
    },
    "storage_location": {
        "text": "보관 위치가 국내인가요, 해외인가요?",
        "options": [
            {"value": "domestic", "label": "국내"},
            {"value": "foreign", "label": "해외"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "ai_training": {
        "text": "AI 학습에 사용하나요?",
        "options": [
            {"value": "no", "label": "사용 안 함"},
            {"value": "yes", "label": "사용함"},
            {"value": "unknown", "label": "모름"},
        ],
    },
    "counterparty_relation": {
        "text": "상대방이 어떤 관계인가요?",
        "options": [
            {"value": "vendor", "label": "수탁사"},
            {"value": "sub_vendor", "label": "수탁사의 하위 업체"},
            {"value": "seller", "label": "입점 판매자"},
            {"value": "third_party", "label": "제3자"},
            {"value": "unknown", "label": "모름"},
        ],
    },
}


def compute_missing(slots) -> list[str]:
    required = set()
    for issue in slots.issue_type:
        required.update(REQUIRED.get(issue, []))
    for slot, rule in CONDITIONAL.items():
        if rule["issues"] & set(slots.issue_type) and rule["when"](slots):
            required.add(slot)
    return [s for s in required if getattr(slots, s) is None]