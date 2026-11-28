"""사내 기준 데이터 조회: 등록된 위탁 업체(와 재수탁 업체), 입점 판매자, 고객 정보 수집 경로.

추출 슬롯 검증(slot_guard)이 질문 속 이름을 '회사에 실제로 등록된 이름'과 대조하는 데 쓴다.
LLM이 문장만 보고 누가 위탁 업체이고 누가 재수탁 업체인지 맞히게 두지 않고, 기준 데이터로 확인한다.
action의 /internal 조회 API를 쓰며, 잠깐 캐시한다. action에 닿지 않으면 빈 기준 데이터로 동작한다.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field

from agent.action_client import ACTION_URL, _client
from agent.auth import service_headers

_log = logging.getLogger("precheck.registry")
_TTL = float(os.getenv("REGISTRY_TTL", "60"))


@dataclass(frozen=True)
class Registry:
    vendors: dict[str, tuple[str, ...]] = field(default_factory=dict)  # 위탁 업체 → 등록된 재수탁 업체
    partners: tuple[str, ...] = ()                                     # 입점 판매자
    channels: tuple[str, ...] = ()                                     # 고객 정보 수집 경로 (회원가입 등)
    vendor_locations: dict[str, str] = field(default_factory=dict)     # 위탁 업체 → 보관 위치 ("국내", "해외")

    @property
    def sub_vendors(self) -> dict[str, str]:
        return {s: v for v, subs in self.vendors.items() for s in subs}


EMPTY = Registry()
_cache: dict = {"at": 0.0, "data": None}


def _fetch() -> Registry:
    def get(path: str):
        resp = _client.get(f"{ACTION_URL}{path}", timeout=5, headers=service_headers())
        resp.raise_for_status()
        return resp.json()

    vendors = get("/internal/vendors")
    partners = get("/internal/partners")
    channels = get("/internal/consents/channels")
    return Registry(
        vendors={v["name"]: tuple(v.get("subcontractors") or []) for v in vendors},
        partners=tuple(p["name"] for p in partners),
        channels=tuple(channels),
        vendor_locations={v["name"]: v["storage_location"] for v in vendors if v.get("storage_location")},
    )


def load_registry() -> Registry:
    if not ACTION_URL:
        return EMPTY
    now = time.monotonic()
    if _cache["data"] is not None and now - _cache["at"] < _TTL:
        return _cache["data"]
    try:
        data = _fetch()
    except Exception as e:  # action이 꺼져 있어도 추출은 계속한다
        _log.warning("registry unavailable: %s", e)
        return _cache["data"] or EMPTY
    _cache.update(at=now, data=data)
    return data
