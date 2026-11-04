from typing import Literal, Optional
from pydantic import BaseModel, Field

class Slots(BaseModel):
    issue_type: list[Literal["제공/위탁", "마케팅", "민감정보", "국외·AI", "보관·파기"]] = Field(default_factory=list)
    data_origin: Optional[Literal["our_member", "third_party", "unknown"]] = None
    counterparty: Optional[Literal["domestic_vendor", "foreign_vendor", "internal_dept", "none", "unknown"]] = None
    counterparty_use: Optional[Literal["delegated_only", "own_use", "unknown"]] = None
    purpose: Optional[Literal["service", "marketing", "event", "analytics", "legal", "unknown"]] = None
    data_items: Optional[Literal["general", "sensitive", "unique_id", "financial", "unknown"]] = None
    storage: Optional[Literal["domestic_no_train", "foreign", "ai_training", "unknown"]] = None
    law_area: list[Literal["pipa", "network", "safety_notice"]] = Field(default_factory=lambda: ["pipa"])

class ExtractedSlots(BaseModel):
    issue_type: list[Literal["제공/위탁", "마케팅", "민감정보", "국외·AI", "보관·파기"]] = Field(default_factory=list)
    data_origin: Optional[Literal["our_member", "third_party"]] = Field(
        None, description="질문에 '우리 회원/고객 정보' 또는 '타사에서 받은 정보'라고 명시된 경우만. 아니면 null")
    counterparty: Optional[Literal["domestic_vendor", "foreign_vendor", "internal_dept", "none"]] = Field(
        None, description="정보를 넘기는 상대가 명시된 경우만")
    counterparty_use: Optional[Literal["delegated_only", "own_use"]] = Field(
        None, description="상대방이 '자기 사업·마케팅에 쓴다'고 명시되면 own_use, '우리 일만 대행한다'고 명시되면 delegated_only. 상대방 상품을 홍보하는 등 애매하면 반드시 null")
    purpose: Optional[Literal["service", "marketing", "event", "analytics", "legal"]] = None
    data_items: Optional[Literal["general", "sensitive", "unique_id", "financial"]] = Field(
        None, description="주민번호·건강·결제 등 정보 항목이 명시된 경우만")
    storage: Optional[Literal["domestic_no_train", "foreign", "ai_training"]] = Field(
        None, description="해외 보관·AI 학습 여부가 명시된 경우만")
    law_area: list[Literal["pipa", "network", "safety_notice"]] = Field(default_factory=lambda: ["pipa"])