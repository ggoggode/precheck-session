import os
import uuid
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from agent.graph import build_graph, sqlite_checkpointer
from agent.session_store import SessionStore
from agent.kb_client import KBError
from agent.action_client import ActionError
from agent import followup

import logging

app = FastAPI(title="개인정보 사전 검토 - 되묻기·검증")

_cors_origins = [o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# 세션 상태는 LangGraph 체크포인터(SQLite 파일)에 남는다. 서버가 재시작돼도 되묻기를 이어서 할 수 있다
SESSION_DB_PATH = os.getenv("SESSION_DB_PATH", "sessions.sqlite3")
graph = build_graph(sqlite_checkpointer(SESSION_DB_PATH))
store = SessionStore(graph, SESSION_DB_PATH)

INIT = {"session_id": "", "slots": None, "answers": {}, "missing": [], "questions": [],
        "ask_count": 0, "evidences": [], "labeled": [], "classify_result": {},
        "verdict": {}, "review_skipped": False, "final": {}, "step": ""
        }

_log = logging.getLogger("precheck.session")


@app.exception_handler(KBError)
@app.exception_handler(ActionError)
def _upstream_error(request, exc):
    req_id = getattr(exc, "request_id", "")
    _log.warning("upstream error: code=%s detail=%s request_id=%s",
                 exc.code, exc.message, req_id)
    return JSONResponse(
        status_code=502,
        content={"error": {"code": "UPSTREAM_ERROR",
                           "message": "연동 서비스 처리 중 오류가 발생했습니다.",
                           "request_id": req_id}},
    )


# 요청 바디
class MessageBody(BaseModel):
    message: str

class AnswerBody(BaseModel):
    answers: dict


# 응답 만들기
def to_response(sid: str, s: dict) -> dict:
    if s["step"] in ("asking",):
        return {"session_id": sid, "type": "question",
                "slots": s["slots"].model_dump(),
                "questions": s["questions"]}
    # 검증·판정까지 끝난 경우
    resp = {"session_id": sid, "type": "validated",
            "slots": s["slots"].model_dump(),
            "labeled": s["labeled"]}
    if s.get("classify_result"):
        resp["classify_result"] = s["classify_result"]
    if s.get("verdict"):
        resp["verdict"] = s["verdict"]
    elif s.get("review_skipped"):
        resp["review_status"] = "skipped"
    return resp


# 세션 생성 API
@app.post("/sessions")
def create_session():
    sid = f"sess_{uuid.uuid4().hex[:8]}"
    store.create(sid)
    return {"session_id": sid}


# 질문 입력 API
@app.post("/sessions/{sid}/messages")
def post_message(sid: str, body: MessageBody):
    if not store.exists(sid):
        raise HTTPException(404, "세션 없음")
    s = store.start(sid, {**INIT, "session_id": sid, "query": body.message})
    return to_response(sid, s)


# 되묻기 답 API (멈춘 자리에서 이어 간다)
@app.post("/sessions/{sid}/answers")
def post_answers(sid: str, body: AnswerBody):
    if not store.exists(sid):
        raise HTTPException(404, "세션 없음")
    if not store.waiting_answers(sid):
        raise HTTPException(409, "되묻기 중인 세션이 아님")
    s = store.resume(sid, body.answers)
    return to_response(sid, s)


# 현재 상태 API
@app.get("/sessions/{sid}/state")
def get_state(sid: str):
    s = store.state(sid) if store.exists(sid) else None
    if s is None:
        raise HTTPException(404, "세션 없음")
    return {"session_id": sid, "step": s["step"],
            "slots": s["slots"].model_dump() if s["slots"] else None,
            "missing": s["missing"]}


# 추가 질의응답 API (판정이 끝난 검토에 담당자가 더 묻는 질문)
@app.post("/sessions/{sid}/followups")
def post_followup(sid: str, body: followup.FollowupBody):
    if not body.question.strip():
        raise HTTPException(422, "질문이 비어 있음")
    state = store.state(sid) if store.exists(sid) else None
    if state is not None:
        ctx = followup.context_from_session(state)
        if ctx is None:
            raise HTTPException(409, "아직 판정이 끝나지 않은 세션")
    elif body.context is not None:
        ctx = followup.context_from_body(body.context)   # 서버 재시작 등으로 세션이 없을 때
    else:
        raise HTTPException(404, "세션 없음")
    return {"session_id": sid, **followup.answer(ctx, body, request_id=sid)}
