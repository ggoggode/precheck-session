CITE = "개인정보보호위원회, 「개인정보 질의응답 모음집」(2025.12)"

CASES = [
    # 제공/위탁
    {
        "split": "dev", "id": "Q58",
        "query": "제휴 포인트 서비스를 함께 운영하는 다른 국내 회사와 우리 고객 정보를 공유하려고 합니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor"},
        "should_ask": ["counterparty_use", "counterparty_name"],
        "source": f"{CITE}, Q58, p.69, 보호법 §17",
        "conclusion": "제휴사와의 공유는 제3자 제공(§17). 공유 사실·목적·항목·보유기간을 알리고 동의를 받으면 가능.",
    },
    {
        "split": "dev", "id": "Q68",
        "query": "같은 그룹 계열사에 우리 회원 DB를 넘겨, 계열사가 자사 마케팅에 활용하도록 하려고 합니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor",
                       "counterparty_use": "own_use"},
        "should_ask": ["counterparty_name"],
        "source": f"{CITE}, Q68, p.79, 보호법 §17",
        "conclusion": "같은 그룹이라도 계열사는 별도 법인 = 제3자. 별도 적법근거 없으면 제3자 제공 동의를 받아야 함.",
    },
    {
        "split": "dev", "id": "Q84",
        "query": "SNS 이벤트를 이벤트 대행사를 통해 진행합니다. 우리가 직접 모은 응모자 정보를 대행사에 맡기고, 대행사는 우리가 맡긴 이벤트 운영만 합니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor",
                       "counterparty_use": "delegated_only"},
        "should_ask": ["counterparty_name"],
        "source": f"{CITE}, Q84, p.99, 보호법 §26",
        "conclusion": "맡긴 일만 하는 대행사는 수탁자 = 위탁(§26). 문서로 위탁계약, 수탁자 공개·교육·감독 의무.",
    },
    {
        "split": "dev", "id": "Q90",
        "query": "회원 데이터를 저장·운영하려고 국내 클라우드(B2B) 서비스를 도입하려 합니다. 클라우드 업체 시스템에 우리 회원 정보가 올라갑니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor"},
        "should_ask": ["counterparty_use", "counterparty_name"],
        "source": f"{CITE}, Q90, p.105, 보호법 §26",
        "conclusion": "클라우드 사업자가 수탁자인지는 처리 예정 여부·접근권한·처리 관여를 개별 판단. 단순 장소 제공·접근권한 없으면 위탁 아님.",
    },
    # 마케팅
    {
        "split": "dev", "id": "Q71",
        "query": "광고 메일 수신에 동의한 회원에게만 추가 포인트를 주고, 동의하지 않은 회원에게는 그 포인트를 주지 않으려 합니다.",
        "gold_issues": ["마케팅"],
        "gold_slots": {"purpose": "marketing"},
        "should_ask": ["counterparty"],
        "source": f"{CITE}, Q71, p.82, 보호법 §22·§16",
        "conclusion": "서비스 제공과 별개로 수신동의자에게만 주는 포인트를 미동의자에게 안 주는 것은 불이익(§22⑤·§16③)에 해당하지 않음 = 위반 아님.",
    },
    {
        "split": "dev", "id": "Q72",
        "query": "이용자 관심사를 분석해 서비스 안에서 맞춤형 콘텐츠를 추천하려고 합니다.",
        "gold_issues": ["마케팅"],
        "gold_slots": {},
        "should_ask": ["counterparty", "purpose"],
        "source": f"{CITE}, Q72, p.83, 보호법 §22·§15",
        "conclusion": "맞춤추천이 계약의 본질적 내용이고 약관에 명확히 규정됐다면 계약이행으로 별도 동의 불요. 아니면 홍보·판매권유로 별도 동의 필요(§22①7호).",
    },
    {
        "split": "dev", "id": "Q73",
        "query": "회원 중 아동도 포함돼 있는데, 서비스 홍보 메일을 보내려고 합니다.",
        "gold_issues": ["마케팅"],
        "gold_slots": {"purpose": "marketing"},
        "should_ask": ["counterparty"],
        "source": f"{CITE}, Q73, p.84, 보호법 §22·§22의2, 정보통신망법 §50",
        "conclusion": "만14세 미만 아동에게 홍보 메일을 보내려면 법정대리인 동의를 받고 실제 동의 여부를 확인(§22의2). 광고성 정보는 망법 §50 수신동의 의무도 준수.",
    },
    # 민감정보
    {
        "split": "dev", "id": "Q77",
        "query": "직원 근태 관리를 위해 지문이나 안면 정보를 활용하려고 합니다.",
        "gold_issues": ["민감정보"],
        "gold_slots": {"data_items": "sensitive"},
        "should_ask": [],
        "source": f"{CITE}, Q77, p.90, 보호법 §23",
        "conclusion": "지문·안면은 민감정보. 다른 개인정보 처리 동의와 별도로 동의를 받거나 법령 근거가 있어야 처리 가능(§23①).",
    },
    {
        "split": "dev", "id": "Q80",
        "query": "헬스장 출입에 기존 방식과 더불어 안면인식 출입 시스템을 추가로 도입하려고 합니다.",
        "gold_issues": ["민감정보"],
        "gold_slots": {"data_items": "sensitive"},
        "should_ask": [],
        "source": f"{CITE}, Q80, p.93, 보호법 §23",
        "conclusion": "안면은 민감정보. §23(별도 동의 등) 준수 시 도입 가능하되, 부상 등으로 제공 못 하는 고객을 위해 카드·비밀번호 등 대체 출입수단을 제공해야 함.",
    },
    {
        "split": "dev", "id": "Q79",
        "query": "민감정보 처리 업무를 외부 업체에 위탁하려고 합니다. 위탁해도 되나요?",
        "gold_issues": ["제공/위탁", "민감정보"],
        "gold_slots": {"counterparty": "domestic_vendor", "counterparty_use": "delegated_only",
                       "data_items": "sensitive"},
        "should_ask": ["data_origin", "counterparty_name"],
        "source": f"{CITE}, Q79, p.92, 보호법 §26",
        "conclusion": "§26① 위탁계약을 맺으면 민감정보·고유식별정보·주민번호 처리 업무도 위탁 가능. 수탁자도 §23·§24·§24의2·§29가 준용되어 안전성 확보·암호화 등 의무 부담(§26⑧).",
    },
    # 보관·파기
    {
        "split": "dev", "id": "Q74",
        "query": "분리 보관하던 휴면회원 개인정보를 이제 파기하려고 합니다. 정보주체에게 통지해야 하나요?",
        "gold_issues": ["보관·파기"],
        "gold_slots": {},
        "should_ask": ["purpose", "data_items"],
        "source": f"{CITE}, Q74, p.85, 보호법 §39의6(삭제) 관련",
        "conclusion": "유효기간제(§39의6) 삭제로 '장기 미이용' 분리보관분을 파기·복원할 때는 바뀐 정책을 사전에 명확히 알리고 진행하는 것이 바람직. 안내 시 광고성 정보가 포함되지 않도록 유의.",
    },
    {
        "split": "dev", "id": "Q59",
        "query": "서비스 가입 때 받은 고객 이름·연락처를, 동의받은 보유기간이 끝난 뒤에도 계속 보관하려고 합니다.",
        "gold_issues": ["보관·파기"],
        "gold_slots": {"purpose": "service", "data_items": "general"},
        "should_ask": [],
        "source": f"{CITE}, Q59, p.70, 보호법 §21",
        "conclusion": "보유기간이 지나거나 처리 목적을 달성하면 지체 없이 파기해야 함(§21). 동의받은 기간을 초과한 보관은 원칙적으로 불가.",
    },

    # test set
    # 제공/위탁
    {
        "split": "test", "id": "Q69",
        "query": "중개 플랫폼을 운영하는데, 거래가 성사된 판매 사업자에게 우리 고객의 배송정보를 넘기려고 합니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor"},
        "should_ask": ["counterparty_use", "counterparty_name"],
        "source": f"{CITE}, Q69, p.80, 보호법 §15·§17",
        "conclusion": "중개서비스는 제3자(사업자) 제공이 배송 등에 전제되어 있어, 당초 수집목적과 합리적으로 관련된 범위(시행령 §14의2)면 동의 없이 추가 제공 가능.",
    },
    {
        "split": "test", "id": "Q52",
        "query": "운영하던 학원을 다른 사람에게 영업 양도하면서 기존 고객 정보를 넘기고, 양수인이 그 고객들을 이어받아 자기 학원 운영에 쓰게 됩니다.",
        "gold_issues": ["제공/위탁"],
        "gold_slots": {"data_origin": "our_member", "counterparty": "domestic_vendor",
                       "counterparty_use": "own_use"},
        "should_ask": ["counterparty_name"],
        "source": f"{CITE}, Q52, p.63, 보호법 §27",
        "conclusion": "영업 양도·합병으로 개인정보를 이전할 때는 이전 사실·양수인 등을 계약 체결 후 실제 이전 전에 정보주체에게 알려야 함(§27, 시행령 §29).",
    },
    # 마케팅
    {
        "split": "test", "id": "Q57",
        "query": "서비스 가입 때 받은 고객 휴대폰번호를, 이제 홍보·판매권유 문자에 쓰려고 합니다.",
        "gold_issues": ["마케팅"],
        "gold_slots": {"purpose": "marketing"},
        "should_ask": ["counterparty"],
        "source": f"{CITE}, Q57, p.68, 보호법 §22·§18",
        "conclusion": "당초 수집목적에 홍보·판매권유가 없으면 목적 외 이용 불가(§18①). 홍보 목적 이용을 알리고 별도 동의를 받으면 가능(§22①7호).",
    },
    {
        "split": "test", "id": "Q48",
        "query": "고객에게 홍보 자료와 포인트 제공에 대한 동의를 ARS 전화로 받으려고 합니다.",
        "gold_issues": ["마케팅"],
        "gold_slots": {"purpose": "marketing"},
        "should_ask": ["counterparty"],
        "source": f"{CITE}, Q48, p.59, 보호법 §22",
        "conclusion": "서면·전화·인터넷·전자우편 등으로 동의를 받을 수 있어 ARS도 가능(§22, 시행령 §17②). 단 전화 동의는 입증책임이 처리자에게 있어 음성 녹음 등으로 동의의사를 확인해야 함.",
    },
    # 보관·파기
    {
        "split": "test", "id": "Q64",
        "query": "회원 탈퇴 시 나머지 개인정보는 모두 파기하고 회원번호만 남겨두려고 합니다.",
        "gold_issues": ["보관·파기"],
        "gold_slots": {"data_items": "general"},
        "should_ask": ["purpose"],
        "source": f"{CITE}, Q64, p.75, 보호법 §21·§2",
        "conclusion": "남은 회원번호만으로 탈퇴 회원을 알아볼 수 없고 다른 정보와 쉽게 결합해도 식별 불가하면 개인정보가 아니므로 파기하지 않아도 됨(§2①1호).",
    },
    # 민감정보
    {
        "split": "test", "id": "Q76",
        "query": "출입 인증을 위해 고객 얼굴을 기술적으로 식별·처리하려고 합니다.",
        "gold_issues": ["민감정보"],
        "gold_slots": {"data_items": "sensitive"},
        "should_ask": [],
        "source": f"{CITE}, Q76, p.89, 보호법 §23, 시행령 §18-3호",
        "conclusion": "일반 얼굴 사진은 민감정보가 아니지만, 특정 개인을 인증·식별할 목적으로 일정한 기술적 수단으로 처리하면 민감정보(생체인식정보)에 해당(시행령 §18-3호).",
    },
]


def by_split(split: str):
    if split == "all":
        return CASES
    return [c for c in CASES if c["split"] == split]
