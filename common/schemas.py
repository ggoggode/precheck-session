from typing import Literal, Optional
from pydantic import BaseModel, Field


# 슬롯
class Slots(BaseModel):
    issue_type: list[Literal["제공/위탁", "마케팅", "민감정보", "국외·AI", "보관·파기"]] = Field(default_factory=list)
    data_origin: Optional[Literal["our_member", "third_party", "unknown"]] = None
    counterparty: Optional[Literal["domestic_vendor", "foreign_vendor", "internal_dept", "none", "unknown"]] = None
    counterparty_use: Optional[Literal["delegated_only", "own_use", "unknown"]] = None
    purpose: Optional[Literal["service", "marketing", "event", "analytics", "legal", "unknown"]] = None
    data_items: Optional[Literal["general", "sensitive", "unique_id", "financial", "unknown"]] = None
    storage: Optional[Literal["domestic_no_train", "foreign", "ai_training", "unknown"]] = None
    counterparty_name: Optional[str] = None          # 상대 업체/판매자 이름 (사내 DB 조회 키)
    sub_vendor_name: Optional[str] = None             # 재위탁 시 하위 업체 이름
    storage_location: Optional[Literal["domestic", "foreign", "unknown"]] = None
    ai_training: Optional[Literal["yes", "no", "unknown"]] = None
    purpose_detail: Optional[str] = None              # 구체적 목적 (자유 입력)
    counterparty_relation: Optional[Literal["vendor", "sub_vendor", "seller", "third_party", "unknown"]] = None
    collection_channel: Optional[str] = None          # 고객 정보 수집 경로 (사내 기준 데이터와 대조해 채움, 예: 회원가입)
    law_area: list[Literal["pipa", "network", "safety_notice"]] = Field(default_factory=lambda: ["pipa"])


# LLM 추출 (unknown 없음, 질문에 없으면 null)
class ExtractedSlots(BaseModel):
    issue_type: list[Literal["제공/위탁", "마케팅", "민감정보", "국외·AI", "보관·파기"]] = Field(default_factory=list)
    data_origin: Optional[Literal["our_member", "third_party"]] = Field(
        None, description="질문에 '우리 회원/고객 정보' 또는 '타사에서 받은 정보'라고 명시된 경우만. 아니면 null")
    counterparty: Optional[Literal["domestic_vendor", "foreign_vendor", "internal_dept", "none"]] = Field(
        None, description="정보를 넘기는 상대가 명시된 경우만")
    counterparty_use: Optional[Literal["delegated_only", "own_use"]] = Field(
        None, description="상대방이 '자기 사업·마케팅에 쓴다'고 명시되면 own_use, '우리 일만 대행한다'고 명시되면 delegated_only. 애매하면 반드시 null")
    purpose: Optional[Literal["service", "marketing", "event", "analytics", "legal"]] = None
    data_items: Optional[Literal["general", "sensitive", "unique_id", "financial"]] = Field(
        None, description="주민번호·건강·결제 등 정보 항목이 명시된 경우만")
    storage: Optional[Literal["domestic_no_train", "foreign", "ai_training"]] = Field(
        None, description="해외 보관·AI 학습 여부가 명시된 경우만")
    counterparty_name: Optional[str] = Field(
        None, description="상대 업체·판매자 이름이 명시된 경우만 (예: B고객센터, 판매자X)")
    sub_vendor_name: Optional[str] = Field(
        None, description="재위탁 시 다시 맡기는 업체 이름이 명시된 경우만 (예: 베타AI)")
    storage_location: Optional[Literal["domestic", "foreign"]] = Field(
        None, description="보관 위치(국내/해외)가 명시된 경우만")
    ai_training: Optional[Literal["yes", "no"]] = Field(
        None, description="AI 학습 사용 여부가 명시된 경우만")
    purpose_detail: Optional[str] = Field(
        None, description="구체적 목적이 명시된 경우만 (예: 리뷰 이벤트, 상담 내용 요약)")
    counterparty_relation: Optional[Literal["vendor", "sub_vendor", "seller", "third_party"]] = Field(
        None, description="상대와의 관계가 명시된 경우만")
    law_area: list[Literal["pipa", "network", "safety_notice"]] = Field(default_factory=lambda: ["pipa"])


# 근거 (search 결과)
class Evidence(BaseModel):
    chunk_id: str
    text: str
    source_type: str                       # law | decree | notice | guide | qa | decision | dispute | precedent | internal
    source_title: str
    law_area: Optional[str] = None
    article: Optional[str] = None
    article_key: Optional[str] = None
    section_path: Optional[str] = None
    effective_date: Optional[str] = None
    amended_date: Optional[str] = None
    published_date: Optional[str] = None
    decision_date: Optional[str] = None
    cited_articles: list[str] = Field(default_factory=list)
    status: str = "current"                 # current | repealed | pending | superseded
    processing_types: list[str] = Field(default_factory=list)
    obligated_parties: list[str] = Field(default_factory=list)
    outcome: Optional[str] = None
    score: Optional[float] = None
    url: Optional[str] = None


# 검증 라벨 근거
class LabeledEvidence(Evidence):
    binding: str                            # mandatory | recommended | reference | cert_req | internal
    warnings: list[str] = Field(default_factory=list)
    is_valid: bool = True