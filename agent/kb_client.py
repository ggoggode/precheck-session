import os
import time
import uuid

import httpx2

KB_URL = os.getenv("KB_URL", "").rstrip("/")  
KB_TIMEOUT = float(os.getenv("KB_TIMEOUT", "120"))
TOP_K = int(os.getenv("KB_TOP_K", "5"))          

_client = httpx2.Client(timeout=KB_TIMEOUT, headers={"Accept-Encoding": "identity"})


class KBError(Exception):
    def __init__(self, code: str, message: str, request_id: str = ""):
        self.code = code
        self.message = message
        self.request_id = request_id
        super().__init__(f"[{code}] {message}")


def _raise_for_error(resp) -> None:
    if resp.status_code >= 400:
        try:
            err = resp.json().get("error")
        except Exception:
            err = None
        if not isinstance(err, dict):
            err = {}
        raise KBError(err.get("code", f"HTTP_{resp.status_code}"),
                      err.get("message", resp.text[:200]),
                      err.get("request_id", ""))


_REQUIRED_EV_FIELDS = ("chunk_id", "source_type", "status")


def _validate_evidences(payload) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("evidences"), list):
        raise KBError("MALFORMED_RESPONSE", "응답에 evidences 배열이 없습니다")
    out = []
    for e in payload["evidences"]:
        if not isinstance(e, dict) or any(f not in e for f in _REQUIRED_EV_FIELDS):
            raise KBError("MALFORMED_RESPONSE",
                          f"근거에 필수 필드 누락: {_REQUIRED_EV_FIELDS}")
        out.append(e)
    return out


def search(query: str, slots: dict, top_k: int = TOP_K, request_id: str = "") -> list[dict]:
    if not KB_URL:
        from tests.sample_evidences import sample_evidences
        return sample_evidences(query, slots)

    body = {
        "query": query,
        "slots": slots,
        "top_k_per_source": top_k,
        "request_id": request_id or f"session-{uuid.uuid4().hex[:8]}",
    }
    last = None
    for attempt in range(3):
        try:
            resp = _client.post(f"{KB_URL}/search", json=body)
            if resp.status_code == 502 and attempt < 2:
                last = resp
                time.sleep(1 * (attempt + 1))
                continue
            _raise_for_error(resp)
            return _validate_evidences(resp.json())   # 순서 유지, 깨진 응답은 거름
        except httpx2.HTTPError as e:
            last = e
            if attempt < 2:
                time.sleep(1 * (attempt + 1))
                continue
            raise KBError("TRANSPORT_ERROR", str(e))
    if isinstance(last, Exception):
        raise KBError("TRANSPORT_ERROR", str(last))
    _raise_for_error(last)
    return []