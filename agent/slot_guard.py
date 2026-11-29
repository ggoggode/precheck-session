"""LLM 추출 슬롯 검증 (slot guard).

LLM은 슬롯을 '제안'하고, 질문 원문으로 확인할 수 있는 것만 코드가 받아들인다.
- 업체 이름: 질문에 실제로 적힌 단어여야 한다. 잘린 이름은 원문 단어로 되돌리고(D → D문자), 없는 이름은 버린다.
- 넘기는 상대: 상대 업체 이름이 있는데 '안 넘김'·미정이면 업체로 맞춘다. 부서 이름이 아니면 '사내 부서'로 두지 않는다.
- 보관·파기 쟁점: 파기·보유기간 같은 표현이 없으면 뺀다("국내 서버에 보관"만으로는 붙이지 않음).
- 정보 출처: 질문에 근거가 되는 표현이 없으면 비워서 되묻게 한다(추측 금지 원칙을 코드로 보장).
- 사내 기준 데이터(registry): 질문 속 이름을 등록된 위탁 업체·재수탁 업체·수집 경로와 대조해 역할을 정한다.

추출 직후(extract 노드)에만 적용한다. 되묻기 답은 사용자가 직접 고른 값이라 건드리지 않는다.
"""
from __future__ import annotations

import re

from agent.registry import EMPTY, Registry
from common.schemas import Slots

# 이름 뒤에 붙는 조사 (긴 것부터 떼어 낸다)
_PARTICLES = sorted(["으로부터", "로부터", "에게서", "한테서", "이라는", "이라고", "이랑", "에게", "한테", "께서", "으로", "에서",
                     "라는", "라고", "이란", "쪽에서", "측에서",
                     "로", "에", "가", "이", "는", "은", "를", "을", "와", "과", "의", "랑", "께", "도", "만"],
                    key=len, reverse=True)
# 이름 뒤에 붙어 '전해 들은 말'을 만드는 어미. 이름의 일부일 수 없어 이름 자체에서도 뗀다 ("노바AI래요" → "노바AI")
_QUOTE_ENDINGS = sorted(["이래요", "래요", "이라던데", "라던데", "이라네요", "라네요", "이랍니다", "랍니다", "이라는데", "라는데",
                         "이래서", "래서"], key=len, reverse=True)
_ENDINGS = sorted(set(_PARTICLES) | set(_QUOTE_ENDINGS), key=len, reverse=True)
_TOKEN = re.compile(r"[0-9A-Za-z가-힣]+")

_DEPT_SUFFIXES = ("팀", "부서", "본부", "사업부")
# 나라·지역 이름도 해외로 본다 ("싱가포르 업체"). '인도'는 '상품 인도'와 헷갈려 넣지 않는다.
_COUNTRY_WORDS = ("미국", "중국", "일본", "싱가포르", "베트남", "독일", "영국", "프랑스", "캐나다", "호주", "홍콩", "대만",
                  "필리핀", "아일랜드", "유럽", "동남아")
_FOREIGN_WORDS = ("해외", "국외", "외국", "글로벌") + _COUNTRY_WORDS
_DOMESTIC_STORAGE_WORDS = ("국내 서버", "국내에서", "국내 보관", "국내 데이터센터", "국내 클라우드", "국내 리전")

_OUR_MEMBER_WORDS = ("회원", "우리 고객", "자사 고객", "우리 쇼핑몰", "주문 고객", "구매 고객", "우리 회사 고객")
_THIRD_PARTY_WORDS = ("타사", "다른 회사", "고객사", "받은 정보", "제공받은", "넘겨받은")
# 보관·파기 쟁점은 파기·보유기간을 따로 물을 때만 (외부 이동 맥락의 '보관·저장'만으로는 붙이지 않는다)
# 재위탁 맥락 (kb text_only 규칙 re_entrust_stated와 같은 낱말)
_RE_ENTRUST_WORDS = ("재위탁", "다시 위탁", "다시 맡", "재수탁", "하위 수탁", "하위 위탁")
_AD_WORDS = ("광고", "홍보", "판촉", "쿠폰", "할인", "세일", "특가", "프로모션", "신상품 소식")
# 고객에게 무언가를 보내는 표현. 광고 표현과 함께 광고성 정보 전송 쟁점의 근거가 된다
_SEND_WORDS = ("문자", "알림톡", "메시지", "푸시", "이메일", "메일", "발송", "카톡", "DM", "전송")
# 등록 위탁 업체가 '하는 쪽'(주어)으로 나오는 표현: "F결제가 …", "D문자 쪽에서 …". 뒤에 글자가 붙으면 아님 ("F결제가능").
_ACTOR_TAIL = r"(?:\s*(?:쪽|측))?\s*(?:가|이|에서|은|는)(?![가-힣])"
# 민감정보(개인정보 보호법 제23조·시행령 제18조): 사상·신념, 노조·정당, 정치적 견해, 건강·성생활, 유전정보, 범죄경력,
# 개인 식별용 생체인식정보, 인종·민족. 상담 녹취·구매 이력처럼 이 표현이 없는 정보는 민감정보로 보지 않는다.
_SENSITIVE_WORDS = ("건강", "질병", "병력", "진료", "진단", "치료", "병원", "의료", "처방", "임신", "장애",
                    "종교", "신념", "사상", "정치", "정당", "노조", "노동조합", "성생활", "성적 지향",
                    "유전", "생체", "지문", "홍채", "안면 인식", "얼굴 인식", "음성 인식", "성문", "범죄", "전과",
                    "인종", "민족")
_RETENTION_WORDS = ("파기", "삭제", "보유기간", "보유 기간", "보존기간", "보존 기간", "분리보관", "분리 보관", "휴면")


def _strip_particle(word: str, name: str) -> str:
    """원문 단어에서 끝의 조사를 뗀다. 이름 자체가 끝나는 지점보다 앞까지는 자르지 않는다."""
    for p in _ENDINGS:
        if word.endswith(p) and len(word) - len(p) >= len(name):
            return word[: -len(p)]
    return word


def _strip_any(word: str) -> str:
    """끝의 조사를 하나 뗀다 (두 글자 이상 남을 때만)."""
    for p in _ENDINGS:
        if word.endswith(p) and len(word) - len(p) >= 2:
            return word[: -len(p)]
    return word


def ground_name(name: str | None, query: str) -> str | None:
    """이름을 질문 원문의 단어로 맞춘다. 원문에 없으면 None."""
    if not name or not name.strip():
        return None
    name = name.strip()
    for e in _QUOTE_ENDINGS:
        if name.endswith(e) and len(name) - len(e) >= 2:
            name = name[: -len(e)]
            break
    candidates = []
    for m in _TOKEN.finditer(query):
        word = m.group()
        if word == name:
            return name
        core = _strip_any(word)
        if core == name:
            return name
        rest = name[len(core):] if name.startswith(core) else None
        if rest and any(p.startswith(rest) for p in _PARTICLES):
            return core  # 모델이 조사 일부까지 이름에 붙인 경우 ("시그마CS라는" → "시그마CS라" → "시그마CS")
        if word.startswith(name):
            candidates.append(_strip_particle(word, name))
    if candidates:
        return min(candidates, key=len)  # 조사를 뗀 가장 짧은 원문 단어
    return name if name in query else None  # 띄어쓰기가 있는 이름 (예: "알파 AI")


def _mentions(query: str, words: tuple[str, ...]) -> bool:
    return any(w in query for w in words)


def _named_in(query: str, names) -> list[str]:
    """기준 데이터 이름 중 질문에 나온 것 (긴 이름 먼저: 'G신규문자'가 있으면 '문자' 같은 짧은 이름보다 우선)."""
    return [n for n in sorted(names, key=len, reverse=True) if n and n in query]


def _vendor_acts(query: str, vendor: str) -> bool:
    """등록 위탁 업체가 문장에서 '맡기는 쪽'인가. "X 대신 Y"(업체 교체)는 아니다."""
    return bool(re.search(re.escape(vendor) + _ACTOR_TAIL, query)) and f"{vendor} 대신" not in query


def _resolve_with_registry(s: Slots, query: str, reg: Registry, notes: list[str]) -> None:
    """질문 속 이름을 등록된 이름과 대조해 상대 업체·재수탁 업체를 정한다."""
    vendors_in_q = _named_in(query, reg.vendors)
    subs = reg.sub_vendors
    re_entrust = _mentions(query, _RE_ENTRUST_WORDS) or bool(s.sub_vendor_name) or s.counterparty_relation == "sub_vendor"

    if len(vendors_in_q) == 1:
        vendor = vendors_in_q[0]
        other = s.counterparty_name if s.counterparty_name not in (None, vendor) else None
        # 등록 위탁 업체(수탁자)가 주어로 나오고 정보를 받는 곳은 등록되지 않은 다른 업체 → 수탁자가 다시 맡기는 것(재위탁)
        if (other and not re_entrust and other in query and other not in reg.vendors and other not in reg.partners
                and _vendor_acts(query, vendor)):
            re_entrust = True
            notes.append(f"재위탁으로 봄: 등록 위탁 업체 {vendor!r}가 {other!r}에 맡기는 문장")
        if other and (re_entrust or other in subs):
            # 위탁 업체 자리에 다른 이름(재수탁 업체)이 들어간 경우: 등록된 위탁 업체로 바로잡고 그 이름은 재수탁 업체로
            if not s.sub_vendor_name:
                s.sub_vendor_name = other
            notes.append(f"counterparty_name: {other!r} -> {vendor!r} (등록 위탁 업체), sub_vendor_name={s.sub_vendor_name!r}")
            s.counterparty_name = vendor
        elif s.counterparty_name is None:
            s.counterparty_name = vendor
            notes.append(f"counterparty_name: None -> {vendor!r} (등록 위탁 업체)")
        if re_entrust and not s.sub_vendor_name:
            registered = [n for n in _named_in(query, reg.vendors.get(vendor, ())) if n != vendor]
            if registered:
                s.sub_vendor_name = registered[0]
                notes.append(f"sub_vendor_name: None -> {registered[0]!r} (등록 재수탁 업체)")

    # 재수탁 업체 이름이 위탁 업체 자리에 들어갔고 위탁 업체 이름은 질문에 없는 경우: 등록 관계로 위탁 업체를 찾는다
    if s.counterparty_name in subs and not vendors_in_q and re_entrust:
        parent = subs[s.counterparty_name]
        notes.append(f"counterparty_name: {s.counterparty_name!r} -> {parent!r} (등록 재수탁 관계)")
        s.sub_vendor_name = s.sub_vendor_name or s.counterparty_name
        s.counterparty_name = parent

    # 입점 판매자: 상대 이름이 비었고 등록된 판매자가 질문에 하나만 나오면 그 이름
    sellers_in_q = _named_in(query, reg.partners)
    if s.counterparty_name is None and len(sellers_in_q) == 1:
        s.counterparty_name = sellers_in_q[0]
        notes.append(f"counterparty_name: None -> {sellers_in_q[0]!r} (등록 판매자)")
        if s.counterparty_relation is None:
            s.counterparty_relation = "seller"

    # 고객 정보 수집 경로: 등록된 경로가 질문에 나오면 그 경로, 그리고 우리가 직접 모은 정보
    channel = next((c for c in _named_in(query, reg.channels)), None)
    if channel and not s.collection_channel:
        s.collection_channel = channel
        notes.append(f"collection_channel: None -> {channel!r}")
    if channel and s.data_origin is None:
        s.data_origin = "our_member"
        notes.append(f"data_origin: None -> 'our_member' (수집 경로 {channel!r})")


def sync_storage(s: Slots, notes: list[str] | None = None) -> None:
    """합쳐진 보관·학습 슬롯(storage)을 따로 받은 보관 위치·AI 학습 슬롯과 맞춘다.
    kb 쟁점 판정은 storage를, action 사내 판정은 storage_location·ai_training을 본다 → 둘이 어긋나면 결과가 갈린다.
    추출 직후와 되묻기 답을 반영한 뒤 모두 부른다."""
    derived = _storage_from(s.storage_location, s.ai_training)
    if derived and s.storage != derived:
        if notes is not None:
            notes.append(f"storage: {s.storage!r} -> {derived!r} (보관 위치·AI 학습 슬롯 기준)")
        s.storage = derived


def _storage_from(location: str | None, training: str | None) -> str | None:
    """보관 위치·AI 학습 → 합쳐진 storage 값. AI 학습이 가장 중요한 사실이라 먼저 본다."""
    if training == "yes":
        return "ai_training"
    if location == "foreign":
        return "foreign"
    if location == "domestic" and training == "no":
        return "domestic_no_train"
    return None


def normalize(slots: Slots, query: str, registry: Registry = EMPTY) -> tuple[Slots, list[str]]:
    """추출 슬롯을 원문과 사내 기준 데이터로 바로잡는다. (고친 슬롯, 바꾼 내용 설명) 을 돌려준다."""
    s = slots.model_copy(deep=True)
    notes: list[str] = []

    # 1) 업체 이름은 원문 단어로
    for key in ("counterparty_name", "sub_vendor_name"):
        before = getattr(s, key)
        after = ground_name(before, query)
        if after != before:
            setattr(s, key, after)
            notes.append(f"{key}: {before!r} -> {after!r}")

    # 1-2) 등록된 이름과 대조 (위탁 업체·재수탁 업체·수집 경로)
    _resolve_with_registry(s, query, registry, notes)

    # 2) 상대 업체가 있는데 '안 넘김'·미정·사내 부서로 잡힌 경우
    name = s.counterparty_name
    is_dept = bool(name) and name.endswith(_DEPT_SUFFIXES)
    if name and not is_dept and s.counterparty in (None, "none", "internal_dept"):
        fixed = "foreign_vendor" if _mentions(query, _FOREIGN_WORDS) else "domestic_vendor"
        notes.append(f"counterparty: {s.counterparty!r} -> {fixed!r} (상대 업체 {name!r})")
        s.counterparty = fixed

    # 2-0) 등록된 위탁 업체는 사내 데이터의 보관 위치를 따른다. 재위탁 문장의 '해외'는 재수탁 업체 이야기라
    #      등록된 국내 수탁사를 해외 업체로 잡지 않는다.
    if (s.counterparty == "foreign_vendor" and s.counterparty_name
            and registry.vendor_locations.get(s.counterparty_name) == "국내"):
        s.counterparty = "domestic_vendor"
        notes.append(f"counterparty: 'foreign_vendor' -> 'domestic_vendor' (등록 수탁사 {s.counterparty_name!r} 국내 보관)")

    # 2-1) 등록되지 않은 해외 업체에 직접 맡기면 그 업체가 처리하는 곳이 국외다 (국외 사업자에 처리 위탁 = 국외 이전).
    #      등록 업체는 사내 데이터의 보관 위치를, 재위탁은 재수탁 업체의 위치를 따로 물어야 하므로 건드리지 않는다.
    if (s.counterparty == "foreign_vendor" and s.storage_location is None and not s.sub_vendor_name
            and s.counterparty_name and s.counterparty_name not in registry.vendors):
        s.storage_location = "foreign"
        notes.append(f"storage_location: None -> 'foreign' (해외 업체 {s.counterparty_name!r})")

    # 2-1b) 재위탁에서 문장이 해외(나라 이름 포함)를 말하고 국내 보관 표현이 없으면 재수탁 업체의 처리 위치는 국외다.
    if (s.sub_vendor_name and s.storage_location is None and _mentions(query, _FOREIGN_WORDS)
            and not _mentions(query, _DOMESTIC_STORAGE_WORDS)):
        s.storage_location = "foreign"
        notes.append(f"storage_location: None -> 'foreign' (재수탁 업체 {s.sub_vendor_name!r}, 해외 표현)")

    # 2-1c) 등록 위탁 업체에 직접 맡길 때 문장이 보관 위치(국내·해외)를 말하지 않으면 사내 데이터의 보관 위치를 쓴다
    #       ("H클라우드에 보관만 맡겨요" → 사내 기록상 해외 보관). 재위탁은 재수탁 업체의 위치를 따로 묻는다.
    registered_loc = registry.vendor_locations.get(s.counterparty_name or "")
    if (registered_loc and not s.sub_vendor_name
            and not _mentions(query, _FOREIGN_WORDS) and not _mentions(query, ("국내",))):
        fixed = "foreign" if registered_loc == "해외" else "domestic"
        if s.storage_location != fixed:
            notes.append(f"storage_location: {s.storage_location!r} -> {fixed!r} (등록 수탁사 {s.counterparty_name!r} {registered_loc} 보관)")
            s.storage_location = fixed
        if s.storage == "foreign" and fixed == "domestic":
            notes.append("storage: 'foreign' -> None (등록 수탁사 국내 보관)")
            s.storage = None

    # 2-2) 합쳐진 보관·학습 슬롯(storage)
    sync_storage(s, notes)

    # 2-3) '마케팅' 쟁점은 고객에게 광고성 정보를 보내는 것. 목적이 분석·통계이고 문장에 광고 표현이 없으면 뺀다
    #      ("마케팅팀이 구매 이력을 분석" → 부서 이름일 뿐 광고 발송이 아님).
    if "마케팅" in s.issue_type and s.purpose == "analytics" and not _mentions(query, _AD_WORDS):
        s.issue_type = [t for t in s.issue_type if t != "마케팅"]
        notes.append("issue_type: '마케팅' 제거 (분석 목적, 광고 표현 없음)")

    # 2-3b) 업체에 맡기는 일이 광고·발송이 아니면 마케팅 목적이 아니다
    #       ("상품 추천 기능을 J추천에 맡김" → 서비스 기능 위탁이지 광고성 정보 전송이 아님).
    #       등록 위탁 업체가 맡은 일만 하면 분석이라도 우리 서비스 업무를 대신 하는 것이다.
    no_ads = not _mentions(query, _AD_WORDS) and not _mentions(query, _SEND_WORDS)
    registered = (s.counterparty_name or "") in registry.vendors
    if (s.counterparty_use == "delegated_only" and no_ads
            and (s.purpose == "marketing" or (s.purpose == "analytics" and registered))):
        notes.append(f"purpose: {s.purpose!r} -> 'service' (맡기는 일에 광고·발송 표현 없음)")
        s.purpose = "service"
        s.issue_type = [t for t in s.issue_type if t != "마케팅"]

    # 2-4) 민감정보 쟁점·항목은 원문에 민감정보 표현이 있을 때만
    if not _mentions(query, _SENSITIVE_WORDS):
        if "민감정보" in s.issue_type:
            s.issue_type = [t for t in s.issue_type if t != "민감정보"]
            notes.append("issue_type: '민감정보' 제거 (민감정보 표현 없음)")
        if s.data_items == "sensitive":
            s.data_items = None
            notes.append("data_items: 'sensitive' -> None (민감정보 표현 없음)")

    # 3) 보관·파기 쟁점은 원문에 파기·보유기간 표현이 있을 때만
    if "보관·파기" in s.issue_type and not _mentions(query, _RETENTION_WORDS):
        s.issue_type = [t for t in s.issue_type if t != "보관·파기"]
        notes.append("issue_type: '보관·파기' 제거 (파기·보유기간 표현 없음)")

    # 4) 정보 출처는 원문에 근거가 있을 때만
    if s.data_origin == "our_member" and not _mentions(query, _OUR_MEMBER_WORDS) and not s.collection_channel:
        notes.append("data_origin: 'our_member' -> None (원문 근거 없음)")
        s.data_origin = None
    elif s.data_origin == "third_party" and not _mentions(query, _THIRD_PARTY_WORDS):
        # 등록된 수집 경로가 질문에 나왔으면 우리가 직접 모은 정보다
        fixed = "our_member" if s.collection_channel else None
        notes.append(f"data_origin: 'third_party' -> {fixed!r} (원문 근거 없음)")
        s.data_origin = fixed

    return s, notes