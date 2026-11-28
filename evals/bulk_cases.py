"""대량 검증 세트: 사내 가상 데이터(action app/db/seed.py)의 조합으로 질문을 자동으로 만들고,
기대 판정은 action 판정 규칙(app/judgment/rules.py)을 그대로 따라 계산한다.

무엇을 재나
- 질문을 제대로 알아듣고(추출) → 근거를 찾고(kb) → 쟁점을 정하고(kb) → 사내 데이터로 판정(action)하는
  연결이 조합 전체에서 안정적으로 맞는지. 규칙 자체가 법적으로 맞는지는 재지 않는다(그건 사람이 만든 홀드아웃 세트로 본다).
- 문장은 틀(템플릿)로 만들어 실제 질문보다 단조롭다. 그래서 '처음 보는 질문' 홀드아웃 수치와 따로 보고한다.

규칙
- 업체 이름은 개발 세트·홀드아웃·프롬프트 예시에 없는 이름만 쓴다.
- 되묻기에는 질문 속 사실과 같은 값으로 답한다(실제 사용자처럼).
- 이 세트를 보고 프롬프트·코드를 고치지 않는다. 고치면 다시 만들어야 한다(seed를 바꿔서).
"""
from __future__ import annotations

import random

# ---- 사내 가상 데이터 (action app/db/seed.py, 2026-11-28 기준) ----
# 이름: (서비스, 재위탁 조건, 계약상 국외 이전 허용, 계약상 AI 학습 허용, 재위탁 업무 예시)
VENDORS = {
    "A고객센터": ("고객센터", "허용", True, True, ["상담 내용 요약", "야간 상담 응대", "상담 녹취 분석"]),
    "B고객센터": ("고객센터", "사전 서면 동의", False, False, ["주말 상담 응대", "콜백 업무", "상담 내용 요약"]),
    "C고객센터": ("고객센터", "허용", False, False, ["상담 품질 분석", "상담 내용 요약", "채팅 상담 응대"]),
    "D문자": ("문자 발송", "금지", False, False, ["대량 문자 발송", "알림톡 발송"]),
    "E택배": ("배송", "사전 서면 동의", False, False, ["도서 지역 배송", "반품 회수", "새벽 배송"]),
    "F결제": ("결제", "금지", False, False, ["정산 업무", "카드 승인 처리"]),
}
# 등록 수탁사에 맡기는 일 (서비스 목적)
ENTRUST_TASKS = {
    "A고객센터": "회원 문의 상담", "B고객센터": "주문 문의 상담", "C고객센터": "반품 문의 상담",
    "D문자": "주문 완료 알림 문자 발송", "E택배": "주문 상품 배송", "F결제": "주문 결제 처리",
}
CHANNELS = {"회원가입": True, "이벤트 응모": True, "비회원 주문": False}  # 마케팅 수신 동의 여부
SELLER_OK = ["주문 상품 배송", "교환 상품 발송"]                           # 고객 제공 동의 목적(배송·교환) 안
SELLER_OUT = ["자기 쇼핑몰 신상품 홍보", "자기 브랜드 만족도 설문", "자기 멤버십 가입 권유", "자기 상품 추천"]

# 처음 쓰는 업체 이름
NEW_NAMES = ["파인콜", "모아CS", "이음AI", "바른요약", "클로버봇", "누리물류", "새벽로지스", "다온메시지",
             "하나로톡", "페이온", "정산플러스", "비전에이아이", "큐브AI", "리프클라우드", "가온데이터", "솔빛CS",
             "마루봇", "온페이", "빛나래물류", "아토AI", "해솔콜", "라온텍", "미르데이터", "별하AI"]

ORDER = {"불가": 3, "판단 불가": 2, "조건부 가능": 1, "가능": 0}


def _has_batchim(word: str) -> bool:
    ch = word.strip()[-1]
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def obj(word: str) -> str:
    """목적격 조사: 받침 있으면 을, 없으면(영문 끝 포함) 를."""
    return word + ("을" if _has_batchim(word) else "를")


def named(word: str) -> str:
    """'~(이)라는': 받침 있으면 이라는."""
    return word + ("이라는" if _has_batchim(word) else "라는")


def worst(*vs: str) -> str:
    return max(vs, key=ORDER.__getitem__)


# ---- 기대 판정 (action rules.py와 같은 순서·조건) ----
def expect_re_entrust(vendor: str, foreign: bool, training: bool) -> str:
    _, cond, overseas_ok, ai_ok, _ = VENDORS[vendor]
    re_v = {"금지": "불가", "사전 서면 동의": "조건부 가능", "허용": "가능"}[cond]
    ov = ("조건부 가능" if overseas_ok else "불가") if foreign else "가능"
    ai = ("조건부 가능" if ai_ok else "불가") if training else "가능"
    return worst(re_v, ov, ai)


def expect_marketing(channel: str | None) -> str:
    if channel is None:  # 대상 경로를 안 정함 → 전체 경로: 동의 없는 경로(비회원 주문) 제외 조건
        return "조건부 가능"
    return "가능" if CHANNELS[channel] else "조건부 가능"


# ---- 문장 틀 ----
RE_TEMPLATES = [
    "{V}가 {T} {S}에 재위탁하겠다고 동의를 요청했어요. {ST} {TR}",
    "{V} 쪽에서 {R} 일부를 {S}에 다시 맡기려고 한대요. {ST} {TR}",
    "{SN} 업체에 {V}가 {T} 넘기겠다고 승인 요청이 왔습니다. {ST} {TR}",
    "{V}에서 {T} 하위 업체 {S}에 맡겨도 되는지 물어봐요. {ST} {TR}",
]
STORAGE_TXT = {False: ["그 업체는 국내 서버를 쓴대요.", "데이터는 국내에서만 처리한대요."],
               True: ["그 업체는 해외 클라우드에 저장한대요.", "해외 데이터센터를 쓴다고 합니다."]}
TRAIN_TXT = {False: ["AI 학습에는 안 쓴대요.", "받은 정보로 학습은 하지 않는답니다."],
             True: ["받은 고객 정보로 AI 모델 학습도 한대요.", "그 데이터를 AI 학습에도 쓴다고 해요."]}
ENTRUST_TEMPLATES = [
    "{V}에 {T} 맡기면서 회원 정보를 넘겨도 되나요? 맡긴 일만 해요.",
    "{R} 때문에 {V}한테 우리 회원 정보를 넘기려고 합니다. 그 일만 대신 해 줘요.",
]
NEW_VENDOR_TEMPLATES = [
    ("새로 계약한 국내 업체 {S}에 회원 정보로 {T} 맡기려고 해요. 맡긴 일만 해요.", False),
    ("아직 위탁 현황에 없는 {S}에 {T} 맡기려고 회원 정보를 넘기려 합니다. 그 일만 해요.", False),
    ("해외 업체 {S}에 회원 정보를 넘겨서 {T} 맡기려고요. 학습은 안 하고 맡긴 일만 해요.", True),
]
NEW_TASKS = ["고객 문의 상담", "주문 상품 포장", "배송 알림 발송", "회원 데이터 백업 보관"]
AD_MEDIA = ["문자", "이메일", "앱 푸시"]
AD_TEMPLATES = [
    "{C} 고객들한테 이번 주 할인 행사 광고 {M} 우리가 직접 보내도 되나요?",
    "{C} 고객에게 신상품 홍보 {M} 직접 보내려고 해요.",
]
AD_ALL_TEMPLATES = ["전체 고객에게 연말 세일 광고 {M} 우리가 직접 보내도 될까요?"]
AD_VIA_TEMPLATES = ["{V} 통해서 {C} 고객에게 할인 쿠폰 광고 문자를 보내려고 해요. 발송만 맡겨요."]
SELLER_TEMPLATES = [
    "{P}가 {U} 때문에 구매자 연락처랑 주소를 달래요. 우리 회원 정보예요.",
    "{U} 하겠다고 {P}가 고객 정보를 요청했어요. 우리 회원이에요.",
]


def build_cases(seed: int = 20261128) -> list[dict]:
    rnd = random.Random(seed)
    names = iter(NEW_NAMES * 10)
    cases: list[dict] = []

    def add(group: str, query: str, verdict: str, answers: dict, **exp) -> None:
        cases.append({"id": f"B{len(cases) + 1:03d}", "group": group, "query": query,
                      "answers": answers, "expect": {**exp, "verdict": verdict}})

    # 1) 재위탁: 6개 수탁사 × 보관(국내/해외) × AI 학습(안 함/함) × 문장 틀 2개 = 48
    for vendor, (_, _, _, _, tasks) in VENDORS.items():
        for foreign in (False, True):
            for training in (False, True):
                for tmpl in rnd.sample(RE_TEMPLATES, 2):
                    sub = next(names)
                    task = rnd.choice(tasks)
                    q = tmpl.format(V=vendor, S=sub, SN=named(sub), T=obj(task), R=task,
                                    ST=rnd.choice(STORAGE_TXT[foreign]), TR=rnd.choice(TRAIN_TXT[training]))
                    add("재위탁", q, expect_re_entrust(vendor, foreign, training),
                        {"storage_location": "foreign" if foreign else "domestic", "ai_training": "yes" if training else "no",
                         "counterparty_use": "delegated_only", "data_origin": "our_member"},
                        counterparty_name=vendor, sub_vendor_name=sub)

    # 2) 위탁(등록·공개 수탁사, 서비스 목적) → 가능: 6 × 2 = 12
    for vendor, task in ENTRUST_TASKS.items():
        for tmpl in ENTRUST_TEMPLATES:
            add("위탁", tmpl.format(V=vendor, T=obj(task), R=task), "가능",
                {"counterparty_use": "delegated_only", "data_origin": "our_member"}, counterparty_name=vendor)
    # 2-2) 위탁 현황에 없는 업체 → 계약·등록 조건(해외는 국외 이전 고지도) → 조건부: 3 × 4 = 12
    for tmpl, foreign in NEW_VENDOR_TEMPLATES:
        for task in NEW_TASKS:
            name = next(names)
            add("위탁", tmpl.format(S=name, T=obj(task)), "조건부 가능",
                {"counterparty_use": "delegated_only", "data_origin": "our_member",
                 "storage_location": "foreign" if foreign else "domestic", "ai_training": "no"},
                counterparty_name=name)

    # 3) 광고 직접 발송: 경로 3개 × 매체 3개 × 틀 1개(번갈아) + 전체 고객 3 = 12
    for channel in CHANNELS:
        for i, medium in enumerate(AD_MEDIA):
            q = AD_TEMPLATES[i % 2].format(C=channel, M=obj(medium))
            add("광고", q, expect_marketing(channel), {"data_origin": "our_member"})
    for medium in AD_MEDIA:
        add("광고", AD_ALL_TEMPLATES[0].format(M=obj(medium)), expect_marketing(None), {"data_origin": "our_member"})
    # 3-2) 광고 대행: 등록 수탁사 D문자(위탁 가능) / 미등록 G신규문자(위탁 조건부) × 경로 3 = 6
    for vendor, entrust_v in (("D문자", "가능"), ("G신규문자", "조건부 가능")):
        for channel in CHANNELS:
            add("광고", AD_VIA_TEMPLATES[0].format(V=obj(vendor), C=channel), worst(entrust_v, expect_marketing(channel)),
                {"data_origin": "our_member", "counterparty_use": "delegated_only"}, counterparty_name=vendor)

    # 4) 입점 판매자 제3자 제공: 판매자X·Y × (동의 목적 안 2 + 밖 4) = 12
    for seller in ("판매자X", "판매자Y"):
        for i, use in enumerate(SELLER_OK + SELLER_OUT):
            q = SELLER_TEMPLATES[i % 2].format(P=seller, U=use if i % 2 == 0 else obj(use))
            add("제3자 제공", q, "가능" if use in SELLER_OK else "불가",
                {"counterparty_use": "own_use", "data_origin": "our_member"}, counterparty_name=seller)
    return cases


BULK = build_cases()

if __name__ == "__main__":  # 문항 미리 보기: python -m evals.bulk_cases
    from collections import Counter
    for c in BULK:
        print(c["id"], c["group"], c["expect"]["verdict"], "|", c["query"])
    print(Counter(c["group"] for c in BULK), Counter(c["expect"]["verdict"] for c in BULK), len(BULK))
