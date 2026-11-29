from agent.registry import Registry
from agent.slot_guard import ground_name, normalize
from common.schemas import Slots


def test_truncated_name_restored_from_query():
    q = "장바구니에 담고 결제 안 한 고객한테 D문자로 할인 쿠폰 문자 보내도 되나요?"
    assert ground_name("D", q) == "D문자"


def test_name_with_particle_kept_whole():
    q = "A고객센터가 상담 내용 요약을 위해 알파AI에 재위탁하겠다고 동의를 요청했어요."
    assert ground_name("A고객센터", q) == "A고객센터"
    assert ground_name("알파AI", q) == "알파AI"


def test_name_not_in_query_dropped():
    assert ground_name("베타AI", "A고객센터가 알파AI에 재위탁하려 해요") is None


def test_counterparty_none_with_vendor_name_becomes_vendor():
    q = "판매자X가 자기 신상품 홍보 문자를 보내겠다고 고객 연락처를 달라고 해요. 우리 회원 정보인데 넘겨도 되나요?"
    s, notes = normalize(Slots(counterparty="none", counterparty_name="판매자X", data_origin="our_member"), q)
    assert s.counterparty == "domestic_vendor"
    assert s.data_origin == "our_member"
    assert notes


def test_foreign_word_makes_foreign_vendor():
    q = "해외 챗봇 업체 Z봇에 상담 내용을 넘겨도 되나요?"
    s, _ = normalize(Slots(counterparty=None, counterparty_name="Z봇"), q)
    assert s.counterparty == "foreign_vendor"


def test_customer_center_vendor_is_not_internal_dept():
    q = "A고객센터가 알파AI에 재위탁하겠다고 해요"
    s, _ = normalize(Slots(counterparty="internal_dept", counterparty_name="A고객센터"), q)
    assert s.counterparty == "domestic_vendor"


def test_real_department_stays_internal():
    q = "신사업팀에 회원 정보를 공유해도 되나요?"
    s, _ = normalize(Slots(counterparty="internal_dept", counterparty_name="신사업팀"), q)
    assert s.counterparty == "internal_dept"


def test_data_origin_without_evidence_is_cleared():
    q = "B고객센터가 상담 내용 요약을 위해 베타AI에 재위탁하겠다고 동의를 요청했어요."
    s, notes = normalize(Slots(data_origin="third_party", counterparty_name="B고객센터"), q)
    assert s.data_origin is None
    assert any("data_origin" in n for n in notes)


def test_data_origin_with_evidence_kept():
    q = "우리 쇼핑몰 회원 정보예요. D문자는 발송만 대행해요."
    s, _ = normalize(Slots(data_origin="our_member"), q)
    assert s.data_origin == "our_member"


def test_storage_word_alone_does_not_add_retention_issue():
    q = "B고객센터가 베타AI에 재위탁하겠다고 해요. 데이터는 국내 서버에 보관하고 AI 학습에는 쓰지 않는대요."
    s, _ = normalize(Slots(issue_type=["제공/위탁", "보관·파기"]), q)
    assert s.issue_type == ["제공/위탁"]


def test_retention_issue_kept_when_asked():
    q = "탈퇴 회원 정보를 보유기간이 지나도 계속 보관해도 되나요?"
    s, _ = normalize(Slots(issue_type=["보관·파기"]), q)
    assert s.issue_type == ["보관·파기"]

def test_particle_fragment_inside_extracted_name_is_removed():
    assert ground_name("시그마CS라", "외부 업체 시그마CS라는 곳에 맡긴대요") == "시그마CS"
    assert ground_name("한국가스", "한국가스에 맡겨요") == "한국가스"  # 이름 끝 글자가 조사처럼 보여도 자르지 않음


# 사내 기준 데이터 대조 (테스트용 가상 이름)
REG = Registry(vendors={"K센터": ("오메가봇",), "L택배": ()}, partners=("판매자Q",), channels=("이벤트 응모", "회원가입"))


def test_registry_fixes_swapped_roles_in_re_entrustment():
    q = "K센터가 상담 요약을 시그널AI에 다시 맡기겠다고 승인을 요청했어요"
    s, notes = normalize(Slots(counterparty_name="시그널AI", counterparty="domestic_vendor"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("K센터", "시그널AI")
    assert notes


def test_registry_fixes_roles_when_order_is_reversed():
    q = "오메가봇한테 K센터가 일을 다시 맡긴대요"
    s, _ = normalize(Slots(counterparty_name="오메가봇"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("K센터", "오메가봇")


def test_registered_sub_vendor_maps_to_its_vendor():
    q = "오메가봇이 재위탁을 받는다는데 괜찮나요"
    s, _ = normalize(Slots(counterparty_name="오메가봇"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("K센터", "오메가봇")


def test_registered_vendor_filled_when_name_missing():
    s, _ = normalize(Slots(counterparty_name=None), "L택배에 배송을 맡겨요", REG)
    assert s.counterparty_name == "L택배"


def test_plain_entrustment_keeps_extracted_name():
    """재위탁 맥락이 아니면 다른 이름을 재수탁 업체로 바꾸지 않는다."""
    s, _ = normalize(Slots(counterparty_name="판매자Q"), "판매자Q가 연락처를 달래요", REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("판매자Q", None)


def test_collection_channel_from_registry_sets_origin():
    q = "이벤트 응모했던 고객들한테 할인 안내 문자를 직접 보내려고 해요"
    s, _ = normalize(Slots(data_origin=None), q, REG)
    assert s.collection_channel == "이벤트 응모"
    assert s.data_origin == "our_member"


def test_quote_ending_removed_from_name():
    assert ground_name("노바AI래요", "하위 업체가 노바AI래요. 해외를 쓴답니다") == "노바AI"
    assert ground_name("시그널봇", "시그널봇이라던데 괜찮나요") == "시그널봇"


def test_combined_storage_follows_location_and_training_slots():
    """kb는 storage, action은 storage_location·ai_training을 본다. 서로 어긋나지 않게 맞춘다."""
    s, _ = normalize(Slots(storage_location="foreign", ai_training="no"), "해외 서버를 쓴대요")
    assert s.storage == "foreign"
    s, _ = normalize(Slots(storage="domestic_no_train", storage_location="foreign", ai_training="yes"), "해외에서 학습까지 한대요")
    assert s.storage == "ai_training"
    s, _ = normalize(Slots(storage_location="domestic", ai_training="no"), "국내 서버고 학습 안 해요")
    assert s.storage == "domestic_no_train"
    s, _ = normalize(Slots(storage=None, storage_location=None, ai_training=None), "맡겨요")
    assert s.storage is None


def test_empty_registry_changes_nothing_extra():
    q = "K센터가 상담 요약을 시그널AI에 다시 맡기겠대요"
    s, _ = normalize(Slots(counterparty_name="시그널AI", counterparty="domestic_vendor"), q)
    assert s.counterparty_name == "시그널AI"


def test_registered_vendor_as_actor_handing_to_other_firm_is_re_entrustment():
    """등록 수탁자가 주어로 나오고 받는 곳이 등록되지 않은 다른 업체면 재위탁 ('재위탁' 낱말이 없어도)."""
    q = "L택배가 야간 배송 일부를 별빛물류에 넘기려는데 저희 동의가 필요하대요"
    s, _ = normalize(Slots(counterparty_name="별빛물류", counterparty="domestic_vendor"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("L택배", "별빛물류")
    q = "K센터 쪽에서 상담 일부를 플럭스콜로 돌려도 되냐고 묻네요"
    s, _ = normalize(Slots(counterparty_name="플럭스콜", counterparty="domestic_vendor"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("K센터", "플럭스콜")


def test_vendor_replacement_or_object_is_not_re_entrustment():
    q = "L택배 대신 별빛물류에 배송을 맡기려고 해요"
    s, _ = normalize(Slots(counterparty_name="별빛물류", counterparty="domestic_vendor"), q, REG)
    assert (s.counterparty_name, s.sub_vendor_name) == ("별빛물류", None)
    q = "L택배에 맡기던 배송을 별빛물류에도 맡기려고요"
    s, _ = normalize(Slots(counterparty_name="별빛물류", counterparty="domestic_vendor"), q, REG)
    assert s.sub_vendor_name is None


def test_unregistered_foreign_vendor_means_foreign_storage():
    q = "해외 업체 코랄클라우드에 주문 정보를 맡기려고요"
    s, _ = normalize(Slots(counterparty_name="코랄클라우드", counterparty="foreign_vendor"), q, REG)
    assert s.storage_location == "foreign"
    # 등록 업체는 사내 데이터가 보관 위치를 정한다
    s, _ = normalize(Slots(counterparty_name="L택배", counterparty="foreign_vendor"), "L택배에 맡겨요", REG)
    assert s.storage_location is None


def test_marketing_issue_dropped_for_analysis_without_ads():
    q = "영업본부 마케팅팀이 주문 이력을 분석해서 재고 계획에 쓰려고요"
    s, _ = normalize(Slots(issue_type=["마케팅"], purpose="analytics"), q, REG)
    assert "마케팅" not in s.issue_type
    q = "구매 이력을 분석해서 맞춤 할인 쿠폰 문자를 보내려고요"
    s, _ = normalize(Slots(issue_type=["마케팅"], purpose="analytics"), q, REG)
    assert "마케팅" in s.issue_type


def test_delegated_feature_without_ads_is_not_marketing():
    q = "상품 추천 기능 때문에 라임추천에 주문 내역을 넘겨요. 추천 기능만 맡아요"
    s, _ = normalize(Slots(purpose="marketing", counterparty_use="delegated_only", issue_type=["제공/위탁", "마케팅"]), q, REG)
    assert s.purpose == "service" and "마케팅" not in s.issue_type
    # 광고·발송을 맡기면 그대로 마케팅
    for q in ("라임문자로 회원에게 신상품 홍보를 맡겨요", "라임문자에 회원 대상 알림 문자 발송을 맡겨요"):
        s, _ = normalize(Slots(purpose="marketing", counterparty_use="delegated_only"), q, REG)
        assert s.purpose == "marketing"
    # 상대가 자기 목적으로 쓰는 경우는 건드리지 않는다
    s, _ = normalize(Slots(purpose="marketing", counterparty_use="own_use"), "판매자가 자기 상품 추천을 하겠대요", REG)
    assert s.purpose == "marketing"


def test_registered_vendor_storage_comes_from_registry_when_not_stated():
    reg = Registry(vendors={"라임클라우드": (), "L택배": ()}, vendor_locations={"라임클라우드": "해외", "L택배": "국내"})
    # 문장에 위치가 없으면 사내 기록
    s, _ = normalize(Slots(counterparty_name="라임클라우드", storage="domestic_no_train"), "라임클라우드에 보관만 맡겨요", reg)
    assert s.storage_location == "foreign" and s.storage == "foreign"
    s, _ = normalize(Slots(counterparty_name="L택배", storage="foreign"), "L택배에 배송을 맡겨요", reg)
    assert s.storage_location == "domestic" and s.storage != "foreign"
    # 문장이 위치를 말하면 문장을 따른다 (2-0·2-1 규칙의 몫)
    s, _ = normalize(Slots(counterparty_name="라임클라우드", storage_location="domestic"), "라임클라우드 국내 리전에 보관해요", reg)
    assert s.storage_location == "domestic"
    # 재위탁은 재수탁 업체의 위치를 따로 묻는다
    s, _ = normalize(Slots(counterparty_name="라임클라우드", sub_vendor_name="별빛백업"), "라임클라우드가 별빛백업에 다시 맡겨요", reg)
    assert s.storage_location is None


def test_registered_vendor_analysis_is_delegated_service():
    reg = Registry(vendors={"라임추천": ()})
    q = "라임추천에 리뷰 분석을 맡기려고 주문 내역을 넘겨요. 그 일만 해요"
    s, _ = normalize(Slots(purpose="analytics", counterparty_name="라임추천", counterparty_use="delegated_only"), q, reg)
    assert s.purpose == "service"
    # 등록되지 않은 업체의 분석은 그대로 둔다
    s, _ = normalize(Slots(purpose="analytics", counterparty_name="모르는분석", counterparty_use="delegated_only"), q.replace("라임추천", "모르는분석"), reg)
    assert s.purpose == "analytics"


def test_re_entrustment_asks_storage_and_training():
    from agent.slot_config import compute_missing
    s = Slots(issue_type=["제공/위탁"], counterparty="domestic_vendor", counterparty_name="L택배",
              sub_vendor_name="별빛물류", data_origin="our_member", counterparty_use="delegated_only")
    assert {"storage_location", "ai_training"} <= set(compute_missing(s))
    s.sub_vendor_name = None
    assert "storage_location" not in compute_missing(s)


def test_country_name_in_re_entrustment_means_foreign_storage():
    q = "K센터가 상담 녹취 변환을 일본 업체 하루톡에 재위탁한대요. 학습은 안 해요"
    s, _ = normalize(Slots(counterparty_name="K센터", sub_vendor_name="하루톡"), q, REG)
    assert s.storage_location == "foreign"
    # 국내 보관을 말하면 건드리지 않는다
    q = "K센터가 미국 본사 업체 하루톡에 재위탁하는데 데이터는 국내 서버에 둔대요"
    s, _ = normalize(Slots(counterparty_name="K센터", sub_vendor_name="하루톡"), q, REG)
    assert s.storage_location is None
    # '상품 인도'는 나라 이름이 아니다
    q = "L택배가 상품 인도 업무를 별빛물류에 다시 맡긴대요"
    s, _ = normalize(Slots(counterparty_name="L택배", sub_vendor_name="별빛물류"), q, REG)
    assert s.storage_location is None


def test_registered_domestic_vendor_not_marked_foreign_in_overseas_re_entrustment():
    reg = Registry(vendors={"K센터": ()}, vendor_locations={"K센터": "국내"})
    q = "K센터가 상담 요약을 싱가포르 업체 하루톡에 재위탁한대요"
    s, _ = normalize(Slots(counterparty_name="K센터", counterparty="foreign_vendor", sub_vendor_name="하루톡"), q, reg)
    assert s.counterparty == "domestic_vendor"
    assert s.storage_location == "foreign"  # 해외는 재수탁 업체의 보관 위치로 남는다
    assert s.storage == "foreign"


def test_answers_update_combined_storage():
    from agent.nodes import apply_answers
    slots = Slots(issue_type=["제공/위탁"], counterparty="domestic_vendor", counterparty_name="K센터",
                  sub_vendor_name="하루톡", data_origin="our_member", counterparty_use="delegated_only")
    out = apply_answers({"slots": slots, "answers": {"storage_location": "foreign", "ai_training": "no"}, "ask_count": 0})
    assert out["slots"].storage == "foreign"
    out = apply_answers({"slots": slots, "answers": {"storage_location": "domestic", "ai_training": "yes"}, "ask_count": 0})
    assert out["slots"].storage == "ai_training"


def test_registered_seller_name_restored_when_extraction_drops_it():
    q = "판매자Q가 자기 신상품 홍보하려고 회원 연락처를 달래요"
    s, _ = normalize(Slots(issue_type=["마케팅"], counterparty="domestic_vendor", counterparty_name=None), q, REG)
    assert s.counterparty_name == "판매자Q"
    assert s.counterparty_relation == "seller"


def test_marketing_with_counterparty_asks_name():
    from agent.slot_config import compute_missing
    s = Slots(issue_type=["마케팅"], counterparty="domestic_vendor", data_origin="our_member", purpose="marketing")
    assert "counterparty_name" in compute_missing(s)
    s = Slots(issue_type=["마케팅"], counterparty="none", data_origin="our_member", purpose="marketing")
    assert "counterparty_name" not in compute_missing(s)


def test_known_channel_restores_origin_after_unsupported_third_party():
    q = "이벤트 응모 고객한테 할인 광고 문자를 직접 보내려고요"
    s, _ = normalize(Slots(data_origin="third_party"), q, REG)
    assert s.collection_channel == "이벤트 응모"
    assert s.data_origin == "our_member"


def test_precedent_warning_lists_amended_articles_from_all_excerpts():
    from agent.nodes import validate
    law = lambda key, amd: {"chunk_id": f"{key}@v1", "article_key": key, "amended_date": amd, "source_type": "law",
                            "status": "current"}
    prec = lambda part, arts: {"chunk_id": f"QA:A:{part}@v1", "decision_date": "2020-01-01", "cited_articles": arts,
                               "source_type": "precedent", "status": "current"}
    evs = [law("PIPA:17:1", "2023-03-14"), law("PIPA:26:1", "2023-03-14"),
           prec("r01", ["PIPA:17:1"]), prec("r02", ["PIPA:26:1"])]
    labeled = validate({"evidences": evs})["labeled"]
    warns = [w for e in labeled if e["chunk_id"].startswith("QA:A") for w in e["warnings"]]
    assert len(warns) == 1
    assert "PIPA:17:1" in warns[0] and "PIPA:26:1" in warns[0]


def test_case_of_groups_excerpts_by_precedent():
    from agent.nodes import _case_of
    assert _case_of("PREC:2016do13263:r05@v1") == "PREC:2016do13263"
    assert _case_of("PIPC_DEC:2026-011-075:o01@v1") == "PIPC_DEC:2026-011-075"
    assert _case_of("QA-A:r01") == _case_of("QA-A:r02") == "QA-A"


def test_sensitive_issue_needs_sensitive_words():
    q = "해외 업체 코랄AI에 상담 녹취를 넘겨 요약을 맡기려고요"
    s, _ = normalize(Slots(issue_type=["제공/위탁", "민감정보"], data_items="sensitive"), q, REG)
    assert "민감정보" not in s.issue_type and s.data_items is None
    q = "L택배에 넘기는 상담 녹취에 고객 건강 상담 내용이 들어 있어요"
    s, _ = normalize(Slots(issue_type=["제공/위탁", "민감정보"], data_items="sensitive"), q, REG)
    assert "민감정보" in s.issue_type and s.data_items == "sensitive"

