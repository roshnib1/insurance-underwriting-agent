import uuid
from contextlib import asynccontextmanager
from typing import Optional, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import BaseModel, Field

from workflow import root_agent
from schema import HumanDecisionResult
from utils.pdf_extractor import extract_text_from_pdf
from callbacks import get_audit_log

load_dotenv()

APP_NAME = "underwriting_app"

# ---------------------------
# FIX: DO NOT use App wrapper
# ---------------------------
_runnable_app = root_agent


# ---------------------------
# In-memory storage
# ---------------------------
_APPLICATIONS = {}


# ---------------------------
# Models
# ---------------------------
class AgentStep(BaseModel):
    agent: str
    output: str


class ApplicationResponse(BaseModel):
    application_id: str
    status: str
    steps: list[AgentStep]
    final_letter: Optional[str] = None
    pending_review: Optional[dict] = None


class HumanDecisionRequest(BaseModel):
    # FIX: was a bare `str` — a typo like "MAYBE" would flow past this
    # model, into HumanDecisionResult.decision, and human_decision_router's
    # `if node_input.decision == "APPROVED"` check would silently treat it
    # as a rejection instead of surfacing a validation error. Literal makes
    # FastAPI 422 on anything else.
    decision: Literal["APPROVED", "REJECTED"] = Field(description="APPROVED | REJECTED")
    reviewer_name: str
    reviewer_comments: str = ""


class AuditLogEntry(BaseModel):
    application_id: str
    agent_name: str
    action: str
    status: str
    timestamp: str


# ---------------------------
# Runner lifecycle
# ---------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runner = InMemoryRunner(agent=_runnable_app, app_name=APP_NAME)
    yield


app = FastAPI(title="Insurance API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
def health():
    return {"status": "ok"}


# ---------------------------
# Pause detection
# ---------------------------
def _event_is_pause_request(event):
    req = getattr(event, "request_input", None)
    if not req:
        return None
    return getattr(req, "payload", None) or {}


# ---------------------------
# Upload + run workflow
# ---------------------------
@app.post("/applications", response_model=ApplicationResponse)
async def submit_application(file: UploadFile = File(...), user_id: str = Form(default=None)):
    runner = app.state.runner

    user_id = user_id or str(uuid.uuid4())
    application_id = str(uuid.uuid4())

    pdf_bytes = await file.read()
    extracted_text = extract_text_from_pdf(pdf_bytes)

    if not extracted_text:
        raise HTTPException(
            status_code=422,
            detail="No text found in PDF. Upload a digital (non-scanned) PDF.",
        )

    full_text = f"Application ID: {application_id}\n\n{extracted_text}"

    session = await runner.session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id
    )

    user_message = types.Content(
        role="user",
        parts=[types.Part(text=full_text)]
    )

    steps = []
    pending_payload = None

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=user_message
    ):
        payload = _event_is_pause_request(event)

        if payload is not None:
            pending_payload = payload
            break

        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    steps.append(AgentStep(agent=event.author, output=part.text))

    status = "PENDING_REVIEW" if pending_payload else "COMPLETED"

    _APPLICATIONS[application_id] = {
        "user_id": user_id,
        "session_id": session.id,
        "status": status,
        "steps": [s.model_dump() for s in steps],
        "pending_payload": pending_payload,
    }

    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None
    )

    return ApplicationResponse(
        application_id=application_id,
        status=status,
        steps=steps,
        final_letter=final_letter,
        pending_review=pending_payload,
    )


# ---------------------------
# Get status
# ---------------------------
@app.get("/applications/{application_id}", response_model=ApplicationResponse)
async def get_application(application_id: str):
    record = _APPLICATIONS.get(application_id)

    if not record:
        raise HTTPException(status_code=404, detail="Not found")

    steps = [AgentStep(**s) for s in record["steps"]]

    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None
    )

    return ApplicationResponse(
        application_id=application_id,
        status=record["status"],
        steps=steps,
        final_letter=final_letter,
        pending_review=record["pending_payload"],
    )


# ---------------------------
# NEW: Get audit log
#
# callbacks.py already builds a real AuditLog entry per agent step
# (before + after every agent run) and stores it in-memory, keyed by
# application_id. This was previously unexposed — nothing in server.py
# read it back out. Wiring it up here so the "audit every decision"
# requirement from the original design actually surfaces somewhere.
# ---------------------------
@app.get("/applications/{application_id}/audit-log", response_model=list[AuditLogEntry])
async def get_application_audit_log(application_id: str):
    if application_id not in _APPLICATIONS:
        raise HTTPException(status_code=404, detail="Not found")

    entries = get_audit_log(application_id)
    return [AuditLogEntry(**e) for e in entries]


# ---------------------------
# Resume workflow
# ---------------------------
@app.post("/applications/{application_id}/decision", response_model=ApplicationResponse)
async def submit_human_decision(application_id: str, request: HumanDecisionRequest):

    record = _APPLICATIONS.get(application_id)
    if not record:
        raise HTTPException(status_code=404, detail="Not found")

    if record["status"] != "PENDING_REVIEW":
        raise HTTPException(status_code=409, detail="Not pending review")

    runner = app.state.runner
    pending = record["pending_payload"] or {}

    decision = HumanDecisionResult(
        application_id=application_id,
        applicant_name=pending.get("applicant_name") or "UNKNOWN",
        applicant_email=pending.get("applicant_email") or "UNKNOWN",
        review_id=pending.get("review_id", f"REV-{application_id}"),
        decision=request.decision,
        reviewer_name=request.reviewer_name,
        reviewer_comments=request.reviewer_comments,
    )

    resume_message = types.Content(
        role="user",
        parts=[types.Part(text=decision.model_dump_json())]
    )

    steps = [AgentStep(**s) for s in record["steps"]]
    pending_payload = None

    async for event in runner.run_async(
        user_id=record["user_id"],
        session_id=record["session_id"],
        new_message=resume_message
    ):
        payload = _event_is_pause_request(event)

        if payload is not None:
            pending_payload = payload
            break

        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    steps.append(AgentStep(agent=event.author, output=part.text))

    status = "PENDING_REVIEW" if pending_payload else "COMPLETED"

    record["status"] = status
    record["steps"] = [s.model_dump() for s in steps]
    record["pending_payload"] = pending_payload

    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None
    )

    return ApplicationResponse(
        application_id=application_id,
        status=status,
        steps=steps,
        final_letter=final_letter,
        pending_review=pending_payload,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)