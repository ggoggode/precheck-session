import os
import time

import httpx2

from agent.auth import service_headers

ACTION_URL = os.getenv("ACTION_URL", "").rstrip("/") 
ACTION_TIMEOUT = float(os.getenv("ACTION_TIMEOUT", "120"))

_client = httpx2.Client(timeout=ACTION_TIMEOUT, headers={"Accept-Encoding": "identity"})


class ActionError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


def review(session_id: str, question: str, slots: dict,
           classify_result: dict, labeled: list[dict], actor_id: str | None = None) -> dict | None:
    if not ACTION_URL:
        return None

    body = {
        "session_id": session_id,
        "question": question,
        "slots": slots,
        "classify_result": classify_result,
        "evidences": labeled,
    }
    last = None
    for attempt in range(3):
        try:
            resp = _client.post(f"{ACTION_URL}/review", json=body, params={"save": "true"},
                                headers=service_headers(actor_id))
            if resp.status_code >= 500 and attempt < 2:
                last = resp
                time.sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                raise ActionError(f"HTTP_{resp.status_code}", resp.text[:200])
            return resp.json()
        except httpx2.HTTPError as e:
            last = e
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise ActionError("TRANSPORT_ERROR", str(e))
    if isinstance(last, Exception):
        raise ActionError("TRANSPORT_ERROR", str(last))
    raise ActionError("UNKNOWN", "review 호출 실패")