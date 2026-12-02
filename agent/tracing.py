"""Langfuse 추적. LANGFUSE_PUBLIC_KEY와 LANGFUSE_SECRET_KEY가 있을 때만 켜지고, 없으면 아무것도 붙이지 않는다.

LLM 호출에 콜백을 붙여 한 검토 세션의 호출을 Langfuse에서 같은 세션으로 묶는다.
"""
import os


def enabled() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def run_config(name: str, session_id: str | None = None, user_id: str | None = None) -> dict:
    """invoke에 넘길 config 조각 (callbacks, metadata, run_name). 꺼져 있으면 빈 dict"""
    if not enabled():
        return {}
    from langfuse.langchain import CallbackHandler

    metadata: dict = {"langfuse_tags": [name]}
    if session_id:
        metadata["langfuse_session_id"] = session_id
    if user_id:
        metadata["langfuse_user_id"] = user_id
    return {"callbacks": [CallbackHandler()], "metadata": metadata, "run_name": name}
