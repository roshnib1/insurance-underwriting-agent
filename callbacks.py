"""
callbacks.py

before/after agent + model callbacks for the underwriting workflow.

FIXES applied (vs original):
1. callback_context.output doesn't reliably exist on ADK's CallbackContext.
   Replaced with a lookup into callback_context.state[output_key] using
   an explicit AGENT_OUTPUT_KEYS map. Silently-swallowed try/except removed.
2. AuditLog/CallbackResult were defined in schema.py but never constructed.
   after_agent_callback now builds a real AuditLog entry per step and
   appends it to _AUDIT_LOGS, queryable via get_audit_log(application_id).
3. before_model_callback and after_model_callback were missing required
   positional args (llm_request and llm_response respectively), causing:
       TypeError: before_model_callback() got an unexpected keyword argument 'llm_request'
   Both signatures are fixed to accept and explicitly ignore these args.
4. All callback_context attribute access is defensive (getattr with defaults)
   so a callback failure can never crash the agent run itself.
"""

import time
import logging
from datetime import datetime, timezone
from threading import Lock

from schema import AuditLog, CallbackResult

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────
# agent name → output_key map
# Must stay in sync with output_key= in agents.py
# ──────────────────────────────────────────────────────────────
AGENT_OUTPUT_KEYS: dict[str, str] = {
    "IntakeExtractionAgent":  "intake",
    "ValidationAgent":        "validation",
    "MissingInfoEmailAgent":  "missing_info_email",
    "RiskScoringAgent":       "risk",
    "AutoApprovalAgent":      "approval",
    "HumanReviewEmailAgent":  "human_review_email",
    "RejectionAgent":         "rejection",
    "FinalDecisionAgent":     "final_decision",
    "EmailNotificationAgent": "email_notification",
}


# ──────────────────────────────────────────────────────────────
# In-memory audit store
# Swap for a real DB write in production.
# ──────────────────────────────────────────────────────────────
_AUDIT_LOGS: dict[str, list[dict]] = {}
_AUDIT_LOCK = Lock()


def get_audit_log(application_id: str) -> list[dict]:
    """Returns all audit entries for a given application, in order."""
    with _AUDIT_LOCK:
        return list(_AUDIT_LOGS.get(application_id, []))


def _record_audit(entry: AuditLog) -> None:
    with _AUDIT_LOCK:
        _AUDIT_LOGS.setdefault(entry.application_id, []).append(entry.model_dump())


# ──────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────

def _extract_application_id(callback_context) -> str:
    """
    Best-effort application_id lookup across all populated output_keys.
    Falls back to "unknown" so a lookup failure never crashes the callback.
    """
    state = getattr(callback_context, "state", None) or {}
    for output_key in AGENT_OUTPUT_KEYS.values():
        value = state.get(output_key)
        if value is None:
            continue
        app_id = (
            value.get("application_id")
            if isinstance(value, dict)
            else getattr(value, "application_id", None)
        )
        if app_id:
            return app_id
    return "unknown"


def _extract_agent_output(callback_context, agent_name: str):
    """
    Pulls the structured output this agent produced from state using its
    registered output_key. Returns None rather than raising.
    """
    output_key = AGENT_OUTPUT_KEYS.get(agent_name)
    if not output_key:
        return None
    state = getattr(callback_context, "state", None) or {}
    return state.get(output_key)


# ──────────────────────────────────────────────────────────────
# Callbacks
# ──────────────────────────────────────────────────────────────

def before_agent_callback(callback_context) -> None:
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")

    try:
        callback_context.state["start_time"] = time.time()
    except Exception:
        logger.warning(f"Could not record start_time for {agent_name}")

    application_id = _extract_application_id(callback_context)

    logger.info("=" * 60)
    logger.info(f"Starting  : {agent_name} | App: {application_id}")

    _record_audit(AuditLog(
        application_id=application_id,
        agent_name=agent_name,
        action="AGENT_STARTED",
        status="STARTED",
        timestamp=datetime.now(timezone.utc).isoformat(),
    ))


def after_agent_callback(callback_context) -> None:
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    state      = getattr(callback_context, "state", None) or {}

    start_time = state.get("start_time")
    elapsed    = round(time.time() - start_time, 2) if start_time else 0

    application_id = _extract_application_id(callback_context)
    output         = _extract_agent_output(callback_context, agent_name)

    logger.info(f"Completed : {agent_name} | {elapsed}s | App: {application_id}")
    if output is not None:
        logger.info(f"Output    : {output}")
    else:
        logger.info("Output    : (not found in state — check AGENT_OUTPUT_KEYS)")
    logger.info("=" * 60)

    _record_audit(AuditLog(
        application_id=application_id,
        agent_name=agent_name,
        action=f"AGENT_COMPLETED ({elapsed}s)",
        status="COMPLETED",
        timestamp=datetime.now(timezone.utc).isoformat(),
    ))


def before_model_callback(callback_context, llm_request) -> None:
    """
    FIX: ADK calls this with (callback_context, llm_request).
    Original had only (callback_context), causing TypeError at runtime.
    Return None = proceed with model call unmodified.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    logger.info(f"Model call : {agent_name} → sending request to LLM")
    return None


def after_model_callback(callback_context, llm_response) -> None:
    """
    FIX: ADK calls this with (callback_context, llm_response).
    Same fix as before_model_callback.
    Return None = use the actual model response unmodified.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    logger.info(f"Model resp : {agent_name} → response received")
    return None