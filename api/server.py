"""
server.py

FastAPI layer for the underwriting workflow.

Endpoints:
    POST /applications               — upload PDF, run workflow
    GET  /applications/{id}          — get status + steps
    GET  /applications/{id}/audit-log — full audit trail
    POST /applications/{id}/decision  — submit human approve/reject (resume workflow)
    GET  /healthz                    — health check

FIXES/ENHANCEMENTS applied:
1. HumanDecisionRequest.decision is now Literal["APPROVED","REJECTED"] —
   a typo like "MAYBE" now returns a 422 instead of silently being
   treated as REJECTED by human_decision_router's equality check.
2. GET /applications/{id}/audit-log is wired to callbacks.get_audit_log()
   — the audit trail was being built but had no endpoint to surface it.
"""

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


# ──────────────────────────────────────────────────────────────
# In-memory application store
# Replace with a real DB in production
# ──────────────────────────────────────────────────────────────
_APPLICATIONS: dict = {}


# ──────────────────────────────────────────────────────────────
# Request / Response models
# ──────────────────────────────────────────────────────────────
class AgentStep(BaseModel):
    agent:  str
    output: str


class ApplicationResponse(BaseModel):
    application_id: str
    status:         str
    steps:          list[AgentStep]
    final_letter:   Optional[str] = None
    pending_review: Optional[dict] = None


class HumanDecisionRequest(BaseModel):
    # FIX: Literal enforces valid values — typos now 422 instead of silently
    # being treated as REJECTED by human_decision_router's == "APPROVED" check
    decision:          Literal["APPROVED", "REJECTED"] = Field(description="APPROVED | REJECTED")
    reviewer_name:     str
    reviewer_comments: str = ""


class AuditLogEntry(BaseModel):
    application_id: str
    agent_name:     str
    action:         str
    status:         str
    timestamp:      str


# ──────────────────────────────────────────────────────────────
# App lifecycle — runner created once on startup
# ──────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    yield


app = FastAPI(title="Insurance Underwriting API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────────────────────
# Pause detection helper
# ──────────────────────────────────────────────────────────────
def _get_pause_payload(event) -> Optional[dict]:
    """Returns the RequestInput payload if this event is a pause, else None."""
    req = getattr(event, "request_input", None)
    if not req:
        return None
    return getattr(req, "payload", None) or {}


# ──────────────────────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────────────────────

@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.post("/applications", response_model=ApplicationResponse)
async def submit_application(
    file:    UploadFile = File(...),
    user_id: str        = Form(default=None),
):
    runner = app.state.runner
    user_id        = user_id or str(uuid.uuid4())
    application_id = str(uuid.uuid4())

    pdf_bytes      = await file.read()
    extracted_text = extract_text_from_pdf(pdf_bytes)

    if not extracted_text:
        raise HTTPException(
            status_code=422,
            detail="No text found in PDF. Upload a digital (non-scanned) PDF.",
        )

    # Inject Application ID as first line — required by IntakeExtractionAgent
    full_text = f"Application ID: {application_id}\n\n{extracted_text}"

    session = await runner.session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id,
    )

    user_message = types.Content(
        role="user",
        parts=[types.Part(text=full_text)],
    )

    steps: list[AgentStep] = []
    pending_payload: Optional[dict] = None

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=user_message,
    ):
        payload = _get_pause_payload(event)
        if payload is not None:
            pending_payload = payload
            break  # workflow paused — stop consuming events

        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    steps.append(AgentStep(agent=event.author, output=part.text))

    status = "PENDING_REVIEW" if pending_payload else "COMPLETED"

    _APPLICATIONS[application_id] = {
        "user_id":         user_id,
        "session_id":      session.id,
        "status":          status,
        "steps":           [s.model_dump() for s in steps],
        "pending_payload": pending_payload,
    }

    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None,
    )

    return ApplicationResponse(
        application_id=application_id,
        status=status,
        steps=steps,
        final_letter=final_letter,
        pending_review=pending_payload,
    )


@app.get("/applications/{application_id}", response_model=ApplicationResponse)
async def get_application(application_id: str):
    record = _APPLICATIONS.get(application_id)
    if not record:
        raise HTTPException(status_code=404, detail="Not found")

    steps = [AgentStep(**s) for s in record["steps"]]
    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None,
    )

    return ApplicationResponse(
        application_id=application_id,
        status=record["status"],
        steps=steps,
        final_letter=final_letter,
        pending_review=record["pending_payload"],
    )


@app.get("/applications/{application_id}/audit-log", response_model=list[AuditLogEntry])
async def get_application_audit_log(application_id: str):
    """
    Returns the full audit trail for an application.
    FIX: callbacks.py was building AuditLog entries but nothing was
    exposing them — wired up here so the audit-every-decision
    requirement actually surfaces somewhere.
    """
    if application_id not in _APPLICATIONS:
        raise HTTPException(status_code=404, detail="Not found")

    entries = get_audit_log(application_id)
    return [AuditLogEntry(**e) for e in entries]


@app.post("/applications/{application_id}/decision", response_model=ApplicationResponse)
async def submit_human_decision(
    application_id: str,
    request:        HumanDecisionRequest,
):
    record = _APPLICATIONS.get(application_id)
    if not record:
        raise HTTPException(status_code=404, detail="Not found")

    if record["status"] != "PENDING_REVIEW":
        raise HTTPException(status_code=409, detail="Application is not pending review")

    runner  = app.state.runner
    pending = record["pending_payload"] or {}

    # Construct HumanDecisionResult from the pending payload + reviewer input
    decision = HumanDecisionResult(
        application_id=application_id,
        applicant_name=pending.get("applicant_name") or "UNKNOWN",
        applicant_email=pending.get("applicant_email") or "UNKNOWN",
        review_id=pending.get("review_id", f"REV-{application_id}"),
        decision=request.decision,
        reviewer_name=request.reviewer_name,
        reviewer_comments=request.reviewer_comments,
    )

    # Resume the paused workflow by sending the human decision as a new message
    resume_message = types.Content(
        role="user",
        parts=[types.Part(text=decision.model_dump_json())],
    )

    steps: list[AgentStep] = [AgentStep(**s) for s in record["steps"]]
    pending_payload: Optional[dict] = None

    async for event in runner.run_async(
        user_id=record["user_id"],
        session_id=record["session_id"],
        new_message=resume_message,
    ):
        payload = _get_pause_payload(event)
        if payload is not None:
            pending_payload = payload
            break

        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    steps.append(AgentStep(agent=event.author, output=part.text))

    status = "PENDING_REVIEW" if pending_payload else "COMPLETED"

    record["status"]          = status
    record["steps"]           = [s.model_dump() for s in steps]
    record["pending_payload"] = pending_payload

    final_letter = next(
        (s.output for s in reversed(steps) if "FinalDecisionAgent" in s.agent),
        None,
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