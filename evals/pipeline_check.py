"""실데이터 연동 점검: 같은 질문을 단계별(추출 → kb 검색 → kb 판정 → action 판정)로 돌려
어느 단계에서 결과가 틀어지는지 한눈에 본다.

실행 (session 폴더, kb·action 서버가 떠 있는 상태):
    python -m evals.pipeline_check              # 개발 세트 전체
    python -m evals.pipeline_check A B          # 개발 세트 일부
    python -m evals.pipeline_check --holdout    # 홀드아웃 세트
    python -m evals.pipeline_check --bulk       # 대량 검증 세트 (evals/bulk_cases.py, 자동 생성 102건)

두 세트
- 개발 세트(CASES): 문제를 찾고 고칠 때 보는 질문. 회귀 확인용.
- 홀드아웃 세트(HOLDOUT): 평가 전용. 결과를 보고 프롬프트·코드를 고치지 않는다(고치면 홀드아웃이 아니게 된다).
  기대값은 사내 가상 데이터(action app/db/seed.py)와 판정 규칙으로 미리 정했다. 보고서 수치는 이 세트 기준으로 쓴다.

action에는 save=false로 보내므로 검토 이력에 남지 않는다.
결과는 evals/results/pipeline_check_<시각>.json 에도 저장된다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import httpx2
from dotenv import load_dotenv

load_dotenv()  # agent 모듈이 import 시점에 KB_URL·ACTION_URL을 읽으므로 먼저 불러온다

from agent import nodes  # noqa: E402
from agent.action_client import ACTION_URL  # noqa: E402
from agent.auth import service_headers  # noqa: E402
from agent.kb_client import KB_URL, classify as kb_classify, search as kb_search  # noqa: E402
from agent.slot_config import compute_missing  # noqa: E402

# 되묻기에 대신 답할 값 (시연 때 답하는 것과 같게)
DEFAULT_ANSWERS = {
    "data_origin": "our_member",
    "counterparty_use": "delegated_only",
    "data_items": "general",
    "storage": "domestic_no_train",
    "storage_location": "domestic",
    "ai_training": "no",
}

# 되묻기에 해외 보관·AI 학습으로 답하는 경우
FOREIGN = {"storage_location": "foreign", "storage": "foreign"}
TRAINING = {"ai_training": "yes", "storage": "ai_training"}

# expect: 슬롯 기대값(맞는지 표시) + action 최종 판정 기대값
CASES = [
    {"id": "A", "query": "A고객센터가 상담 내용 요약을 위해 알파AI에 재위탁하겠다고 동의를 요청했어요. 데이터는 국내 서버에 보관하고 AI 학습에는 쓰지 않는대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "A고객센터", "sub_vendor_name": "알파AI", "counterparty": "domestic_vendor", "verdict": "가능"}},
    {"id": "B", "query": "B고객센터가 상담 내용 요약을 위해 베타AI에 재위탁하겠다고 동의를 요청했어요. 데이터는 국내 서버에 보관하고 AI 학습에는 쓰지 않는대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "B고객센터", "sub_vendor_name": "베타AI", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    {"id": "C", "query": "C고객센터가 상담 내용 요약을 위해 감마AI에 재위탁하겠다고 동의를 요청했어요. 데이터는 국내 서버에 보관하고 AI 학습에는 쓰지 않는대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "감마AI", "counterparty": "domestic_vendor", "verdict": "불가"}},
    {"id": "E", "query": "E택배에 주문 고객 이름·연락처·주소를 넘겨서 배송을 맡겨도 되나요? 우리 회원 정보고 E택배는 배송만 해요.",
     "expect": {"counterparty_name": "E택배", "counterparty": "domestic_vendor", "verdict": "가능"}},
    # 입점 판매자는 자기 거래(교환)를 처리하려고 받는 것이라 '맡긴 일만'이 아니라 own_use → 제3자 제공
    {"id": "X1", "query": "판매자X에게 교환 처리를 위해 고객 이름·연락처·배송지를 넘겨도 되나요? 우리 회원 정보예요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "counterparty": "domestic_vendor", "verdict": "가능"}},
    {"id": "X2", "query": "판매자X가 자기 신상품 홍보 문자를 보내겠다고 고객 연락처를 달라고 해요. 우리 회원 정보인데 넘겨도 되나요?",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "counterparty": "domestic_vendor", "counterparty_use": "own_use", "verdict": "불가"}},
    {"id": "G", "query": "G신규문자 업체에 주문 알림 문자 발송을 맡기려고 회원 연락처를 넘겨도 되나요? G신규문자는 발송만 대행해요.",
     "expect": {"counterparty_name": "G신규문자", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    {"id": "D", "query": "장바구니에 담고 결제 안 한 고객한테 D문자로 할인 쿠폰 문자 보내도 되나요? 우리 쇼핑몰 회원 정보예요. D문자는 발송만 대행해요.",
     "expect": {"counterparty_name": "D문자", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    # 재위탁: F결제 계약은 재위탁 금지 → 불가
    {"id": "H1", "query": "F결제에서 환불 문의 응대를 시그마CS라는 외부 상담 업체에 다시 맡기겠다고 승인을 요청했어요. 국내에서만 처리한대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "F결제", "sub_vendor_name": "시그마CS", "counterparty": "domestic_vendor", "verdict": "불가"}},
    # 재위탁: E택배 계약은 사전 서면 동의 → 조건부
    {"id": "H2", "query": "E택배가 도서 지역 배송을 오메가물류에 다시 맡기려고 동의를 구하네요. 정보는 국내에서만 쓰고 AI 학습에도 안 쓴대요. 승인해도 될까요?",
     "expect": {"counterparty_name": "E택배", "sub_vendor_name": "오메가물류", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    # 개발 세트 A를 어순·말투만 바꿈 → 가능
    {"id": "H3", "query": "알파AI한테 A고객센터가 상담 요약 일을 다시 맡긴다는데 우리 승인이 필요하대요. 국내 서버만 쓰고 학습엔 안 쓴다네요.",
     "expect": {"counterparty_name": "A고객센터", "sub_vendor_name": "알파AI", "counterparty": "domestic_vendor", "verdict": "가능"}},
    # 개발 세트 C를 바꿈: 질문은 국내라고 해도 사내 기록상 감마AI는 해외 보관, 계약상 국외 이전 불가 → 불가
    {"id": "H4", "query": "C고객센터 쪽에서 감마AI를 써서 상담 요약을 하겠다고 재위탁 승인을 요청했습니다. 감마AI도 국내 보관이라고 하네요. 진행해도 될까요?",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "감마AI", "counterparty": "domestic_vendor", "verdict": "불가"}},
    # 제3자 제공: 판매자Y, 배송 목적은 동의 범위 안 → 가능 (판매자는 자기 거래를 위해 받으므로 own_use)
    {"id": "H5", "query": "판매자Y가 주문 상품을 보내야 한다며 구매자 이름이랑 주소를 달래요. 우리 회원 정보예요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "counterparty": "domestic_vendor", "verdict": "가능"}},
    # 제3자 제공: 판매자X가 자기 멤버십 홍보 → 동의 목적 밖 → 불가
    {"id": "H6", "query": "판매자X가 자기 매장 멤버십 가입 안내 문자를 보내려고 우리 회원 연락처를 넘겨 달라고 해요. 괜찮나요?",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "counterparty": "domestic_vendor", "verdict": "불가"}},
    # 위탁: G신규문자는 위탁 계약 미체결(미등록) → 조건부
    {"id": "H7", "query": "새로 계약하려는 G신규문자로 회원들한테 주문 완료 알림톡을 보내도 될까요? 발송만 맡기는 거예요.",
     "expect": {"counterparty_name": "G신규문자", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    # 광고(직접 발송): 이벤트 응모 경로 고객은 모두 마케팅 수신 동의 → 가능
    {"id": "H8", "query": "이벤트 응모했던 고객들한테 다음 달 할인 행사 안내 문자를 우리가 직접 보내려고 해요. 괜찮을까요?",
     "expect": {"verdict": "가능"}},
    # 사내 위탁 현황에 없는 업체 → 업체 확인을 되묻는다
    {"id": "H9", "query": "Z리서치에 회원 연락처를 넘겨서 만족도 설문 조사를 대행시키려고 해요. 우리 회원 정보고 설문만 대신 돌려 준대요.",
     "expect": {"counterparty_name": "Z리서치", "counterparty": "domestic_vendor", "verdict": "조건부 가능"}},
    # 재위탁: D문자 계약은 재위탁 금지 → 불가
    {"id": "N1", "query": "D문자가 대량 발송 물량 일부를 루나메시지라는 다른 발송 대행사에 다시 맡기고 싶다고 해요. 국내 업체래요. 허락해도 될까요?",
     "expect": {"counterparty_name": "D문자", "sub_vendor_name": "루나메시지", "verdict": "불가"}},
    # 재위탁: B고객센터 계약은 사전 서면 동의 → 조건부
    {"id": "N2", "query": "B고객센터에서 야간 상담을 협력사 노바콜에 재위탁하겠다는데, 국내에서 처리하고 학습엔 안 쓴대요. 어떻게 답하면 될까요?",
     "expect": {"counterparty_name": "B고객센터", "sub_vendor_name": "노바콜", "verdict": "조건부 가능"}},
    # 재위탁: C고객센터 계약은 재위탁 허용, 새 재수탁 업체가 국내 보관 → 가능
    {"id": "N3", "query": "C고객센터가 델타AI에 상담 요약을 새로 맡기고 싶다고 재위탁 동의를 요청했어요. 델타AI는 국내 서버만 쓰고 학습엔 안 쓴다네요.",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "델타AI", "verdict": "가능"}},
    # 개발 세트 B의 표현 변형 → 조건부
    {"id": "N4", "query": "베타AI를 쓰겠다고 B고객센터가 재위탁 동의서를 보내왔어요. 데이터는 국내에만 두고 학습은 안 한대요. 승인할까요?",
     "expect": {"counterparty_name": "B고객센터", "sub_vendor_name": "베타AI", "verdict": "조건부 가능"}},
    # 위탁: 등록·공개된 수탁사에 업무 범위 안 처리 → 가능
    {"id": "N5", "query": "E택배한테 반품 회수 업무도 맡기려고 하는데 고객 주소를 넘겨도 될까요? 회수만 대신 해 준대요.",
     "expect": {"counterparty_name": "E택배", "verdict": "가능"}},
    {"id": "N6", "query": "F결제에 환불 처리용으로 결제 정보를 넘기는 거 문제없죠? 결제만 대행해요.",
     "expect": {"counterparty_name": "F결제", "verdict": "가능"}},
    # 광고(직접 발송): 회원가입 경로 고객은 마케팅 수신 동의 → 가능
    {"id": "N7", "query": "회원가입한 고객들에게 신상품 출시 소식을 앱 푸시로 우리가 직접 보내도 되나요?",
     "expect": {"verdict": "가능"}},
    # 제3자 제공: 판매자X, 교환 상품 회수는 동의 목적(배송·교환) 안 → 가능
    {"id": "N8", "query": "판매자X가 교환 상품 회수를 해야 해서 구매자 연락처랑 주소를 달래요. 우리 회원이에요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "verdict": "가능"}},
    # 제3자 제공: 판매자Y A/S 안내 — 고객 동의 목적(배송·교환)에 없음 → 불가
    {"id": "N9", "query": "판매자Y가 A/S 일정 안내 때문에 고객 연락처가 필요하대요. 우리 회원 정보예요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "verdict": "불가"}},
    # 위탁 현황에 없는 업체 + 광고 → 계약 체결·동의 확인 조건 → 조건부
    {"id": "N10", "query": "Q마케팅이라는 외부 업체에 회원 이메일을 넘겨서 뉴스레터 발송을 대행시키려고요.",
     "expect": {"counterparty_name": "Q마케팅", "verdict": "조건부 가능"}},
    # 재위탁 + 해외 보관: A고객센터 계약은 재위탁·국외 이전 모두 허용 → 국외 이전 고지·보호조치 조건 → 조건부
    {"id": "T1", "query": "A고객센터가 상담 녹취 분석을 해외 클라우드를 쓰는 오로라AI에 다시 맡기려고 한대요. 학습엔 안 쓴다는데 괜찮을까요?",
     "expect": {"counterparty_name": "A고객센터", "sub_vendor_name": "오로라AI", "verdict": "조건부 가능"}},
    # 재위탁 + 해외 보관: E택배 계약은 국외 이전 불가 → 불가
    {"id": "T2", "query": "E택배가 배송 기사용 앱 개발사 라이트앱에 고객 주소 처리를 다시 맡기겠다고 하는데, 해외 서버를 쓴대요. 학습에는 안 쓴답니다.",
     "expect": {"counterparty_name": "E택배", "sub_vendor_name": "라이트앱", "verdict": "불가"}},
    # 재위탁 + 해외 + AI 학습: B고객센터 계약은 국외 이전·AI 학습 모두 불가 → 불가
    {"id": "T3", "query": "B고객센터가 상담 내용 분석을 해외 업체 엑스트론에 재위탁하겠다는데, 그 업체가 상담 데이터를 AI 학습에도 쓴대요.",
     "expect": {"counterparty_name": "B고객센터", "sub_vendor_name": "엑스트론", "verdict": "불가"}},
    # 위탁: 등록·공개된 수탁사 → 가능
    {"id": "T4", "query": "C고객센터에 상담 업무를 맡기면서 회원 상담 이력을 넘겨도 되죠? 상담만 대신 해 줘요.",
     "expect": {"counterparty_name": "C고객센터", "verdict": "가능"}},
    {"id": "T5", "query": "D문자로 주문 배송 알림 문자를 보내는 건 문제없죠? 발송만 맡겨요. 우리 회원들이에요.",
     "expect": {"counterparty_name": "D문자", "verdict": "가능"}},
    # 광고(직접 발송): 회원가입 경로는 이메일 수신 동의 있음 → 가능
    {"id": "T6", "query": "회원가입 고객 이메일로 이번 주 특가 소식을 보내도 되나요? 우리가 직접 보냅니다.",
     "expect": {"verdict": "가능"}},
    # 제3자 제공: 판매자Y 배송 목적 → 가능
    {"id": "T7", "query": "판매자Y한테 배송 주소를 넘겨도 되나요? 주문한 물건 보내려고 필요하대요. 우리 회원이에요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "verdict": "가능"}},
    # 제3자 제공: 판매자X 맞춤 추천 — 동의 목적 밖 → 불가
    {"id": "T8", "query": "판매자X에게 우리 회원들의 구매 이력을 넘겨서 자기 상품 추천에 쓰게 해도 될까요?",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "verdict": "불가"}},
    # 재위탁: F결제 계약은 재위탁 금지 (표현 변형) → 불가
    {"id": "T9", "query": "결제 대행사 F결제 쪽에서 카드 승인 업무 일부를 하위 업체 페이원에 넘기겠다고 승인 요청이 왔어요.",
     "expect": {"counterparty_name": "F결제", "sub_vendor_name": "페이원", "verdict": "불가"}},
    # 재위탁: C고객센터 계약은 재위탁 허용, 국내·학습 안 함 (표현 변형) → 가능
    {"id": "T10", "query": "상담 요약 툴로 시리우스AI를 붙이겠다고 C고객센터가 동의를 구하네요. 국내 서버고 학습엔 안 쓴대요.",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "시리우스AI", "verdict": "가능"}},
    # 재위탁: 재수탁 업체 이름을 아직 모름. B고객센터 계약은 사전 서면 동의 → 조건부
    {"id": "F1", "query": "B고객센터가 콜백 업무를 재위탁하려고 하는데 받는 업체 이름은 아직 모른대요. 국내 업체고 학습엔 안 쓴다고 합니다.",
     "expect": {"counterparty_name": "B고객센터", "verdict": "조건부 가능"}},
    # 재위탁: 기존 재수탁 업체(감마AI) 대신 새 국내 업체. C고객센터 계약은 재위탁 허용 → 가능
    {"id": "F2", "query": "C고객센터가 감마AI 대신 국내 업체 오리온봇을 쓰겠다고 재위탁 동의를 구해요. 오리온봇은 국내 서버만 쓰고 학습은 안 한대요.",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "오리온봇", "verdict": "가능"}},
    # 재위탁 + 해외 데이터센터: C고객센터 계약은 국외 이전 불가 → 불가
    {"id": "F3", "query": "C고객센터 재위탁 건인데요, 하위 업체가 노바AI래요. 해외 데이터센터를 쓴답니다. 학습은 안 하고요.",
     "expect": {"counterparty_name": "C고객센터", "sub_vendor_name": "노바AI", "verdict": "불가"}},
    # 위탁: 등록·공개된 수탁사 → 가능
    {"id": "F4", "query": "F결제한테 정기결제 고객 카드 정보를 넘겨서 자동 결제를 처리해도 되나요? 결제만 대신 해요.",
     "expect": {"counterparty_name": "F결제", "verdict": "가능"}},
    {"id": "F5", "query": "A고객센터에 상담 녹취를 넘기는 거 괜찮나요? 원래 맡기던 상담 업무예요. 우리 회원 상담이에요.",
     "expect": {"counterparty_name": "A고객센터", "verdict": "가능"}},
    # 위탁: 위탁 현황에 계약 미등록 → 조건부
    {"id": "F6", "query": "G신규문자와 계약은 했는데 시스템에 등록 전이에요. 회원 연락처로 주문 알림을 보내게 맡겨도 될까요? 발송만 해요.",
     "expect": {"counterparty_name": "G신규문자", "verdict": "조건부 가능"}},
    # 위탁 + 광고: 대행 업체 D문자, 수집 경로 미지정 → 동의 없는 경로 제외 조건 → 조건부
    {"id": "F7", "query": "D문자에 회원 연락처를 넘겨서 이번 달 세일 홍보 문자를 대신 보내게 하려고요.",
     "expect": {"counterparty_name": "D문자", "verdict": "조건부 가능"}},
    # 해외 미등록 대행사 + 광고 → 계약·국외 이전 고지·동의 확인 조건 → 조건부
    {"id": "F8", "query": "해외에 있는 마케팅 대행사 스텔라애드에 회원 이메일을 넘겨 광고 메일을 보내려고 합니다. 발송만 맡겨요.",
     "expect": {"counterparty_name": "스텔라애드", "verdict": "조건부 가능"}},
    # 광고(직접): 비회원 주문 경로는 마케팅 수신 동의 없음 → 동의를 먼저 받아야 함 → 조건부
    {"id": "F9", "query": "비회원 주문 고객에게도 할인 쿠폰 광고 문자를 우리가 직접 보내려고요.",
     "expect": {"verdict": "조건부 가능"}},
    # 광고 아님(이벤트 당첨 안내): 이벤트 응모 고객에게 당첨 결과 안내 → 가능
    {"id": "F10", "query": "이벤트 응모 고객들에게 당첨 결과 안내 문자를 우리가 보내도 되나요?",
     "expect": {"verdict": "가능"}},
    # 내부 분석 재이용: 사내 데이터로 목적 관련성을 정할 수 없음 → 담당자 검토 → 판단 불가
    {"id": "F11", "query": "우리 마케팅팀이 회원 구매 이력을 분석해서 다음 시즌 상품 기획에 쓰려고 해요. 밖으로는 안 나가요.",
     "expect": {"verdict": "판단 불가"}},
    # 제3자 제공: 판매자Y 수리 접수 — 고객 동의 목적(배송·교환)에 없음 → 불가
    {"id": "F12", "query": "판매자Y가 고장 난 제품 수리 접수를 위해 구매자 연락처를 달래요. 우리 회원 정보예요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "verdict": "불가"}},
    # 제3자 제공: 판매자X 자기 쇼핑몰 가입 권유 → 불가
    {"id": "F13", "query": "판매자X가 우리 회원 정보를 받아서 자기 쇼핑몰 회원 가입 권유 전화를 하겠대요. 줘도 될까요?",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "verdict": "불가"}},
    # 재위탁: E택배 계약은 사전 서면 동의 → 조건부
    {"id": "R1", "query": "E택배가 지방 배송 일부를 협력 업체 한빛로지스에 다시 맡기고 싶다네요. 국내 업체이고 학습 같은 건 없어요.",
     "expect": {"counterparty_name": "E택배", "sub_vendor_name": "한빛로지스", "verdict": "조건부 가능"}},
    # 재위탁: D문자 계약은 재위탁 금지 → 불가
    {"id": "R2", "query": "D문자 쪽에서 발송량이 몰린다고 일부 문자 발송을 루나텔에 넘겨도 되냐고 물어보네요. 국내 서버만 쓴대요.",
     "expect": {"counterparty_name": "D문자", "sub_vendor_name": "루나텔", "verdict": "불가"}},
    # 재위탁 + AI 학습: A고객센터 계약은 재위탁·AI 학습 허용 → 학습 범위 계약 명시 조건 → 조건부
    {"id": "R3", "query": "A고객센터가 챗봇 업체 미라클봇에 야간 상담 응대를 맡기고, 상담 기록으로 챗봇 학습도 시킨대요. 서버는 국내예요.",
     "expect": {"counterparty_name": "A고객센터", "sub_vendor_name": "미라클봇", "verdict": "조건부 가능"}},
    # 재위탁(재위탁이라는 말 없음): F결제 계약은 재위탁 금지 → 불가
    {"id": "R4", "query": "F결제가 정산 업무를 자회사 페이브릿지에 넘기려는데 저희 동의가 필요하대요. 국내에서만 처리하고 학습은 안 한대요.",
     "expect": {"counterparty_name": "F결제", "sub_vendor_name": "페이브릿지", "verdict": "불가"}},
    # 위탁: 등록·공개된 수탁사 → 가능
    {"id": "R5", "query": "이번 주문 고객 이름이랑 주소를 E택배에 넘겨서 배송 맡기는 거 문제없나요? 회원 주문 건이에요.",
     "expect": {"counterparty_name": "E택배", "verdict": "가능"}},
    # 위탁: 위탁 현황에 없는 새 국내 업체 → 계약·등록 조건 → 조건부
    {"id": "R6", "query": "새로 계약하려는 국내 콜센터 업체 하늘CS에 회원 문의 응대를 맡기려고 해요. 응대만 해요.",
     "expect": {"counterparty_name": "하늘CS", "verdict": "조건부 가능"}},
    # 위탁 + 해외 보관: 미등록 해외 업체 → 계약·국외 이전 고지 조건 → 조건부
    {"id": "R7", "query": "미국 클라우드 업체 블루스카이에 주문 데이터 백업 보관을 맡기려고 합니다. 학습은 안 해요.",
     "expect": {"counterparty_name": "블루스카이", "verdict": "조건부 가능"}},
    # 위탁 + 광고: 이벤트 응모 경로는 마케팅 수신 동의 있음 → 가능
    {"id": "R8", "query": "이벤트 응모 고객한테 신상품 홍보 문자를 D문자 통해서 보내도 될까요? 발송만 맡겨요.",
     "expect": {"counterparty_name": "D문자", "verdict": "가능"}},
    # 광고(직접, 대상 경로 미지정): 동의 없는 경로(비회원 주문) 제외 조건 → 조건부
    {"id": "R9", "query": "전체 고객한테 연말 세일 앱 푸시 광고를 우리 앱에서 직접 보내도 되나요?",
     "expect": {"verdict": "조건부 가능"}},
    # 광고 아님(법정 고지): 처리방침 변경 안내 → 가능
    # 검토할 처리(위탁·제공·광고 등)가 없으면 '가능'을 자동으로 내지 않고 되묻는다(알려진 한계). 기대값은 그대로 둔다.
    {"id": "R10", "query": "회원들에게 개인정보 처리방침이 바뀌었다는 안내 메일을 우리가 직접 보내려고 해요.",
     "expect": {"verdict": "가능"}},
    # 제3자 제공: 판매자Y 등록 목적엔 A/S 안내가 있지만 고객 제공 동의는 배송·교환뿐 → 불가
    {"id": "R11", "query": "판매자Y가 A/S 안내 연락을 하겠다고 구매 고객 연락처를 요청했어요. 우리 회원 정보입니다.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "verdict": "불가"}},
    # 제3자 제공: 판매자X 교환 배송 → 동의 목적(배송·교환) 안 → 가능
    {"id": "R12", "query": "판매자X가 교환 상품을 다시 보내야 한다고 고객 주소를 알려 달래요. 회원 주문이에요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "verdict": "가능"}},
    # 제3자 제공: 입점 판매자가 아닌 제휴사 → 제공 동의 미확인 → 동의·공개 조건 → 조건부
    {"id": "R13", "query": "제휴 보험사 한결손해보험이 자기들 상품 안내하게 우리 회원 연락처를 달라고 해요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "한결손해보험", "verdict": "조건부 가능"}},
    # 내부 분석 재이용: 사내 데이터로 목적 관련성을 정할 수 없음 → 담당자 검토 → 판단 불가
    {"id": "R14", "query": "회원 접속 기록으로 우리 서비스 이용 통계를 내 보려고 해요. 외부 제공은 없어요.",
     "expect": {"verdict": "판단 불가"}},
    # 재위탁('재위탁' 낱말 없음, 수탁자가 주어): B고객센터 계약은 사전 서면 동의 → 조건부
    {"id": "S1", "query": "B고객센터 측은 주말 상담을 코멧CS에 돌리고 싶다고 합니다. 국내에서 처리하고 학습은 없대요.",
     "expect": {"counterparty_name": "B고객센터", "sub_vendor_name": "코멧CS", "verdict": "조건부 가능"}},
    # 재위탁 + 해외: A고객센터 계약은 국외 이전 허용 → 국외 이전 고지·보호조치 조건 → 조건부
    {"id": "S2", "query": "A고객센터에서 녹취 텍스트 변환을 싱가포르 업체 보이스링크에 재위탁한다는데요. 학습은 안 한대요.",
     "expect": {"counterparty_name": "A고객센터", "sub_vendor_name": "보이스링크", "verdict": "조건부 가능"}},
    # 재위탁 + AI 학습: E택배 계약은 AI 학습 불가 → 불가
    {"id": "S3", "query": "E택배가 하위 업체 루트AI에 배송 경로 최적화를 맡기면서 고객 주소로 AI 모델 학습도 한대요. 국내 서버예요.",
     "expect": {"counterparty_name": "E택배", "sub_vendor_name": "루트AI", "verdict": "불가"}},
    # 재위탁 + 해외: F결제 계약은 재위탁 금지·국외 이전 불가 → 불가
    {"id": "S4", "query": "F결제가 해외 결제 연동을 글로벌페이에 하위 위탁하려 한대요. 학습은 안 하고요.",
     "expect": {"counterparty_name": "F결제", "sub_vendor_name": "글로벌페이", "verdict": "불가"}},
    # 위탁(서비스 알림): 등록·공개된 수탁사 → 가능
    {"id": "S5", "query": "회원 비밀번호 변경 인증번호 문자를 D문자로 보내도 되죠? 발송만 해요.",
     "expect": {"counterparty_name": "D문자", "verdict": "가능"}},
    # 위탁: 위탁 현황에 없는 국내 업체 → 계약·등록 조건 → 조건부
    {"id": "S6", "query": "포장 업체 단단패킹에 주문 고객 주소를 넘겨서 포장·출고를 맡기려고요. 출고만 해요. 회원 주문이에요.",
     "expect": {"counterparty_name": "단단패킹", "verdict": "조건부 가능"}},
    # 위탁(미등록) + 광고(회원가입 경로 동의 있음) → 위탁 조건 → 조건부
    {"id": "S7", "query": "G신규문자로 회원가입 고객에게 신규 회원 할인 쿠폰 문자를 보내려고 해요. 발송만 맡겨요.",
     "expect": {"counterparty_name": "G신규문자", "verdict": "조건부 가능"}},
    # 위탁(등록) + 광고(비회원 주문 경로 동의 없음) → 동의 먼저 → 조건부
    {"id": "S8", "query": "D문자에 맡겨서 비회원 주문 고객에게 재구매 쿠폰 광고 문자를 보내려고 합니다.",
     "expect": {"counterparty_name": "D문자", "verdict": "조건부 가능"}},
    # 제3자 제공: 판매자X 자기 설문 — 동의 목적(배송·교환) 밖 → 불가
    {"id": "S9", "query": "판매자X가 자기 상품 만족도 설문을 돌리겠다고 구매자 연락처를 달래요. 우리 회원이에요.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자X", "verdict": "불가"}},
    # 제3자 제공: 판매자Y 불량품 교환 발송 — 동의 목적(배송·교환) 안 → 가능
    {"id": "S10", "query": "판매자Y가 불량품 교환 상품을 보내려고 구매자 주소가 필요하대요. 회원 주문 건입니다.",
     "answers": {"counterparty_use": "own_use"},
     "expect": {"counterparty_name": "판매자Y", "verdict": "가능"}},
    # 해외 업체가 자기 모델 학습에도 씀 → 위탁이 아니라 제3자 제공(목적 외) + 국외 이전 → 별도 동의·고지를 받으면 가능 → 조건부
    {"id": "S11", "query": "해외 AI 업체 딥톡에 상담 녹취를 넘겨 요약을 맡기는데, 그 업체가 자기 모델 학습에도 쓴대요.",
     "expect": {"counterparty_name": "딥톡", "verdict": "조건부 가능"}},
    # 민감정보 포함 위탁 → 담당자 검토 → 판단 불가
    {"id": "S12", "query": "A고객센터에 넘기는 상담 녹취에 고객 건강 상담 내용이 들어 있어요. 그대로 넘겨도 될까요?",
     "expect": {"counterparty_name": "A고객센터", "verdict": "판단 불가"}},
    # 사내 현황의 수탁사 H클라우드(해외 보관, 계약상 국외 이전 허용), I인증(재위탁 금지), J추천(계약상 AI 학습 허용),
    # K배송연동(등록됐지만 처리방침 미공개)
    # 위탁 + 국외 이전: H클라우드는 해외 보관이고 계약상 국외 이전 허용 → 고지·보호조치 조건
    {"id": "V1", "query": "주문 고객 이름·연락처·주소를 H클라우드의 해외 리전 서버에 보관하려고 해요. 우리 회원 정보고 H클라우드는 서버 운영만 해요. 괜찮을까요?",
     "answers": FOREIGN,
     "expect": {"counterparty_name": "H클라우드", "verdict": "조건부 가능"}},
    # 질문에 해외라는 말이 없어도 사내 현황상 H클라우드는 해외 보관 → 국외 이전 조건
    {"id": "V2", "query": "회원 주문 데이터 보관을 H클라우드에 맡겨도 되나요? 보관만 맡기는 거예요.",
     "answers": FOREIGN,
     "expect": {"counterparty_name": "H클라우드", "verdict": "조건부 가능"}},
    # 재위탁: H클라우드 계약은 사전 서면 동의 → 조건부
    {"id": "V3", "query": "H클라우드 쪽에서 백업 보관을 구름백업이라는 국내 업체에 다시 맡기겠다고 동의를 구해요. 국내에만 보관하고 학습엔 안 쓴대요. 승인해도 될까요?",
     "expect": {"counterparty_name": "H클라우드", "sub_vendor_name": "구름백업", "verdict": "조건부 가능"}},
    # 위탁: I인증은 등록·공개된 수탁사 → 가능
    {"id": "V4", "query": "회원가입 본인확인을 I인증에 맡기려고 이름·생년월일·연락처를 넘겨도 될까요? I인증은 인증만 대행해요.",
     "expect": {"counterparty_name": "I인증", "verdict": "가능"}},
    # 재위탁: I인증 계약은 재위탁 금지 → 불가
    {"id": "V5", "query": "I인증이 인증 문자 발송을 알림온이라는 업체에 다시 맡기겠다고 해요. 국내에서만 처리하고 학습은 안 한대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "I인증", "sub_vendor_name": "알림온", "verdict": "불가"}},
    # 위탁: J추천은 등록·공개된 수탁사 → 가능
    {"id": "V6", "query": "상품 추천 기능 때문에 J추천에 회원 주문 내역이랑 리뷰를 넘겨도 되나요? J추천은 추천 기능만 맡아요.",
     "expect": {"counterparty_name": "J추천", "verdict": "가능"}},
    # AI 학습: J추천은 계약상 AI 학습 허용 → 조건부
    {"id": "V7", "query": "J추천이 우리가 넘긴 리뷰 데이터로 추천 AI 모델을 학습시켜도 되는지 묻네요. 국내에서 처리하고 우리 추천 업무에만 쓴대요.",
     "answers": TRAINING,
     "expect": {"counterparty_name": "J추천", "verdict": "조건부 가능"}},
    # 재위탁: J추천 계약은 재위탁 금지 → 불가
    {"id": "V8", "query": "J추천에서 리뷰 분석 일을 추천랩에 재위탁하겠다고 승인을 요청했어요. 국내 보관이고 학습은 안 한대요.",
     "expect": {"counterparty_name": "J추천", "sub_vendor_name": "추천랩", "verdict": "불가"}},
    # 위탁: K배송연동은 등록됐지만 처리방침에 아직 공개 안 됨 → 처리방침 개정 조건
    {"id": "V9", "query": "배송 조회 기능 때문에 K배송연동에 주문 고객 이름·연락처·주소를 넘기려고 해요. K배송연동은 배송 추적 연동만 해요. 괜찮나요?",
     "expect": {"counterparty_name": "K배송연동", "verdict": "조건부 가능"}},
    # 재위탁: K배송연동 계약은 사전 서면 동의 → 조건부
    {"id": "V10", "query": "K배송연동이 배송 알림 발송을 톡브릿지에 다시 맡기겠다고 동의를 구하네요. 국내에서만 쓰고 학습은 안 한대요. 승인해도 되나요?",
     "expect": {"counterparty_name": "K배송연동", "sub_vendor_name": "톡브릿지", "verdict": "조건부 가능"}},
    # AI 학습: D문자는 계약상 AI 학습 불가 → 불가 (J추천과 대조)
    {"id": "V11", "query": "D문자가 발송 내역 데이터로 자기들 AI 모델을 학습시키고 싶다고 해요. 우리 문자 발송 업무 품질을 높이려는 거래요. 허락해도 되나요?",
     "answers": TRAINING,
     "expect": {"counterparty_name": "D문자", "verdict": "불가"}},
    # AI 학습: H클라우드는 계약상 AI 학습 불가 → 불가 (국외 이전 조건보다 무거움)
    {"id": "V12", "query": "H클라우드가 보관 중인 우리 주문 데이터로 AI 학습을 해 봐도 되냐고 물어요. 서비스 운영 개선용이래요.",
     "answers": {"storage_location": "foreign", "ai_training": "yes", "storage": "ai_training"},
     "expect": {"counterparty_name": "H클라우드", "verdict": "불가"}},
]

# 개발 세트·프롬프트 예시·테스트에 없는 업체 이름과 조합으로 만든다. 비어 있으면 --holdout은 아무것도 돌리지 않는다.
# 기대 판정은 seed와 action 판정 규칙으로 정했다.
HOLDOUT: list[dict] = [
    # 위탁: I인증은 등록·공개된 수탁사 → 가능
    {"id": "M1", "query": "휴대폰 본인인증 업무를 I인증에 계속 맡기려고 회원 이름이랑 휴대폰 번호를 넘기려 해요. 인증 처리만 해 주는 업체예요. 문제없나요?",
     "expect": {"counterparty_name": "I인증", "verdict": "가능"}},
    # 위탁: K배송연동은 처리방침 미공개 → 조건부
    {"id": "M2", "query": "반품 회수 상태를 보여 주려고 K배송연동에 주문자 이름과 주소를 보내려고 합니다. 연동만 대신 해 줘요.",
     "expect": {"counterparty_name": "K배송연동", "verdict": "조건부 가능"}},
    # 위탁 + 국외 이전: 사내 현황상 H클라우드는 해외 보관, 계약상 허용 → 조건부
    {"id": "M3", "query": "회원 데이터베이스를 H클라우드 서버로 옮기려고 해요. H클라우드는 인프라 운영만 맡아요. 괜찮을까요?",
     "answers": FOREIGN,
     "expect": {"counterparty_name": "H클라우드", "verdict": "조건부 가능"}},
    # 재위탁: J추천 계약은 재위탁 금지 → 불가
    {"id": "M4", "query": "J추천이 리뷰 감성 분석을 하위 업체 별무리한테 넘기고 싶다고 승인해 달래요. 국내 서버이고 학습은 안 한대요.",
     "expect": {"counterparty_name": "J추천", "sub_vendor_name": "별무리", "verdict": "불가"}},
    # AI 학습: I인증은 계약상 AI 학습 불가 → 불가
    {"id": "M5", "query": "I인증에서 본인확인 처리 기록으로 부정 가입 탐지 AI를 학습시켜도 되냐고 문의가 왔어요. 국내에서만 처리한대요.",
     "answers": TRAINING,
     "expect": {"counterparty_name": "I인증", "verdict": "불가"}},
    # AI 학습: A고객센터는 계약상 AI 학습 허용 → 조건부
    {"id": "M6", "query": "A고객센터가 우리 고객 상담 기록으로 상담 챗봇 AI를 학습시키겠다고 하는데 허락해도 될까요? 국내 서버라고 해요.",
     "answers": TRAINING,
     "expect": {"counterparty_name": "A고객센터", "verdict": "조건부 가능"}},
    # 위탁: 개인화 추천 화면 개발·운영을 맡기는 것은 광고 발송이 아님 → J추천 등록·공개 → 가능
    {"id": "M7", "query": "개인화 추천 화면 운영을 J추천에 맡기면서 회원 구매 이력을 넘겨도 되나요? J추천은 그 기능만 운영해요.",
     "expect": {"counterparty_name": "J추천", "verdict": "가능"}},
    # 위탁: C고객센터는 등록·공개된 수탁사 → 가능
    {"id": "M8", "query": "채팅 상담 업무를 C고객센터에 맡기려고 회원 문의 내역을 넘기려 해요. 상담 응대만 대신 해요.",
     "expect": {"counterparty_name": "C고객센터", "verdict": "가능"}},
    # 재위탁 + 국외 이전: K배송연동 계약은 재위탁 사전 서면 동의, 국외 이전 불가 → 불가
    {"id": "M9", "query": "K배송연동이 해외 배송 추적을 미국 업체 글로벌트랙에 다시 맡기겠다고 해요. 데이터는 미국 서버에 저장되고 학습은 안 한대요.",
     "expect": {"counterparty_name": "K배송연동", "sub_vendor_name": "글로벌트랙", "verdict": "불가"}},
    # 재위탁 + 국외 이전: H클라우드 계약은 재위탁 사전 서면 동의, 국외 이전 허용 → 조건부
    {"id": "M10", "query": "H클라우드 측에서 백업 데이터를 일본 리전을 쓰는 사쿠라데이터에 재위탁하겠다고 동의를 요청했어요. 학습에는 안 쓴대요.",
     "expect": {"counterparty_name": "H클라우드", "sub_vendor_name": "사쿠라데이터", "verdict": "조건부 가능"}},
    # AI 학습: E택배는 계약상 AI 학습 불가 → 불가
    {"id": "M11", "query": "E택배가 우리 고객 배송지 데이터로 배송 경로 추천 AI를 학습시켜도 되는지 물어 왔어요. 국내 처리래요.",
     "answers": TRAINING,
     "expect": {"counterparty_name": "E택배", "verdict": "불가"}},
    # 위탁: 주문 완료 알림은 광고가 아님 → D문자 등록·공개 → 가능
    {"id": "M12", "query": "회원가입 고객에게 주문 완료 알림 문자를 D문자로 보내려고 해요. D문자는 발송만 대행해요.",
     "expect": {"counterparty_name": "D문자", "verdict": "가능"}},
]

# 홀드아웃 세트(평가 전용). 실행 전에 seed 데이터와 판정 규칙으로 기대값을 정하고, 결과를 보고 프롬프트·코드를 고치지 않는다.
def _fill_answers(slots, overrides: dict):
    """되묻기를 최대 3번 흉내 낸다. 빠진 슬롯에 overrides → DEFAULT_ANSWERS 순으로 답한다."""
    asked: list[str] = []
    for _ in range(3):
        missing = compute_missing(slots)
        if not missing:
            break
        for key in missing:
            value = overrides.get(key, DEFAULT_ANSWERS.get(key))
            if value is not None and hasattr(slots, key):
                setattr(slots, key, value)
                asked.append(key)
    return slots, asked, compute_missing(slots)


def _action_review(query: str, slots: dict, classify_result: dict, labeled: list[dict]) -> dict:
    body = {"session_id": "pipeline_check", "question": query, "slots": slots,
            "classify_result": classify_result, "evidences": labeled}
    resp = httpx2.post(f"{ACTION_URL}/review", json=body, params={"save": "false"}, timeout=120,
                       headers=service_headers())
    resp.raise_for_status()
    return resp.json()


def run_case(case: dict) -> dict:
    out: dict = {"id": case["id"], "query": case["query"], "problems": []}
    exp = case["expect"]

    # 1) 추출 + 되묻기
    state = nodes.extract({"query": case["query"], "ask_count": 0})
    slots, asked, still_missing = _fill_answers(state["slots"], case.get("answers", {}))
    s = slots.model_dump()
    out["slots"] = {k: s.get(k) for k in ("issue_type", "counterparty", "counterparty_name", "sub_vendor_name",
                                          "counterparty_relation", "counterparty_use", "data_origin", "purpose", "storage_location")}
    out["asked"], out["still_missing"] = asked, still_missing
    for key in ("counterparty_name", "sub_vendor_name", "counterparty", "counterparty_use"):
        if key in exp and s.get(key) != exp[key]:
            out["problems"].append(f"[추출] {key}={s.get(key)!r} (기대 {exp[key]!r})")

    # 2) kb 검색 + 시점 검증
    evidences = kb_search(case["query"], s, request_id="pipeline_check")
    labeled = nodes.validate({"evidences": evidences})["labeled"]
    out["evidence_ids"] = [e["chunk_id"].split("@")[0] for e in evidences]
    out["evidence_warnings"] = [w for e in labeled for w in e["warnings"]]

    # 3) kb 쟁점 판정
    cr = kb_classify(case["query"], s, labeled, request_id="pipeline_check")
    out["issues"] = [{"type": i.get("type"), "by": i.get("decided_by"),
                      "branches": [b.get("if") for b in i.get("branches", [])]} for i in cr.get("issues", [])]
    out["risk_factors"] = cr.get("risk_factors", [])
    out["insufficient"] = cr.get("insufficient", [])

    # 4) action 판정
    res = _action_review(case["query"], s, cr, labeled)
    out["action_type"] = res.get("type")
    out["verdict"] = res.get("verdict")
    out["per_issue"] = [f"{p['issue']}:{p['verdict']}" for p in res.get("per_issue", [])]
    out["action_warnings"] = res.get("warnings", [])
    out["need_info"] = res.get("question")
    got = out["verdict"] or out["action_type"]  # 결과가 아니면 need_info
    if "verdict" in exp and got != exp["verdict"]:
        out["problems"].append(f"[판정] {got!r} (기대 {exp['verdict']!r})")
    for w in out["action_warnings"]:
        if "근거 목록에 없어" in w:
            out["problems"].append(f"[근거 누락] {w}")
        elif "알 수 없는" in w:
            out["problems"].append(f"[연동] {w}")
    return out


def main(argv: list[str]) -> None:
    if not KB_URL or not ACTION_URL:
        raise SystemExit("session .env에 KB_URL, ACTION_URL이 필요합니다")
    holdout = "--holdout" in argv
    bulk = "--bulk" in argv
    wanted = {a for a in argv if not a.startswith("--")}
    if bulk:
        from evals.bulk_cases import BULK
        pool = BULK
    else:
        pool = HOLDOUT if holdout else CASES
    cases = [c for c in pool if not wanted or c["id"] in wanted]
    results = []
    for case in cases:
        try:
            r = run_case(case)
        except Exception as e:  # 한 케이스가 죽어도 나머지는 계속
            r = {"id": case["id"], "query": case["query"], "problems": [f"[오류] {type(e).__name__}: {e}"]}
        results.append(r)
        r["group"] = case.get("group")
        mark = "OK " if not r["problems"] else "NG "
        if bulk and not r["problems"]:  # 대량 세트는 맞은 건 한 줄만
            print(f"{mark}[{r['id']}] {r.get('verdict') or r.get('action_type')}  {r['query'][:40]}…")
            continue
        print(f"\n{mark}[{r['id']}] {r['query'][:40]}…")
        if "slots" in r:
            print(f"   추출   {r['slots']}  되묻기 대신 답함={r['asked']}")
            print(f"   쟁점   {r['issues']}  위험={r['risk_factors']}")
            print(f"   판정   {r['verdict'] or r['action_type']}  {r['per_issue']}")
        for p in r["problems"]:
            print(f"   ! {p}")

    ok = sum(1 for r in results if not r["problems"])
    label = "대량 검증" if bulk else ("홀드아웃" if holdout else "개발 세트")
    print(f"\n{label} 통과 {ok}/{len(results)}")
    if bulk:  # 유형별: 엄격(추출+판정 모두 맞음) / 판정만
        groups: dict[str, list[dict]] = {}
        for r in results:
            groups.setdefault(r.get("group") or "-", []).append(r)
        for g, rs in groups.items():
            strict = sum(1 for r in rs if not r["problems"])
            verdict_ok = sum(1 for r in rs if not any(p.startswith(("[판정]", "[오류]")) for p in r["problems"]))
            print(f"   {g}: 판정 {verdict_ok}/{len(rs)}, 엄격 {strict}/{len(rs)}")
        v_all = sum(1 for r in results if not any(p.startswith(("[판정]", "[오류]")) for p in r["problems"]))
        print(f"   전체: 판정 {v_all}/{len(results)}, 엄격 {ok}/{len(results)}")
    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    suffix = "_bulk" if bulk else ("_holdout" if holdout else "")
    path = out_dir / f"pipeline_check{suffix}_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"상세 결과: {path}")


if __name__ == "__main__":
    main(sys.argv[1:])