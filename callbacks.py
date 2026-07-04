"""
callbacks.py

before/after agent + model callbacks for the underwriting workflow.

FIX SUMMARY (vs. original):
1. `callback_context.output` doesn't reliably exist on ADK's CallbackContext
   and was silently swallowed by a bare try/except. Replaced with a lookup
   into callback_context.state[output_key], using an explicit agent_name ->
   output_key map (matching output_key= on each LlmAgent in agents.py).
2. schema.py defines AuditLog/CallbackResult specifically for this file, but
   nothing was ever constructing them. after_agent_callback now builds a
   real AuditLog entry per step and appends it to an in-memory store,
   queryable by application_id via get_audit_log(application_id).
3. All context attribute access is defensive (getattr with defaults) so a
   callback failure can't take down the agent run itself — a callback
   raising should never be why your workflow crashes.

NOTE: I don't have solid grounding on the exact attribute names your
installed google.adk version puts on CallbackContext (state vs. something
else, agent_name vs. name, etc.) — this is a fairly new/niche package and
I can't verify its internals from here. If `callback_context.state` isn't
right, check your ADK version's CallbackContext docs/source and adjust the
getattr calls below accordingly; the AuditLog persistence logic itself
doesn't depend on that detail.
"""

import time
import logging
from datetime import datetime, timezone
from threading import Lock

from schema import AuditLog, CallbackResult

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────
# Maps each agent's name -> the output_key it was registered with
# in agents.py. Used to pull structured output out of callback state.
# Keep this in sync if you add/rename agents.
# ──────────────────────────────────────────────────────────────
AGENT_OUTPUT_KEYS = {
    "IntakeExtractionAgent":   "intake",
    "ValidationAgent":         "validation",
    "MissingInfoEmailAgent":   "missing_info_email",
    "RiskScoringAgent":        "risk",
    "AutoApprovalAgent":       "approval",
    "HumanReviewEmailAgent":   "human_review_email",
    "RejectionAgent":          "rejection",
    "FinalDecisionAgent":      "final_decision",
    "EmailNotificationAgent":  "email_notification",
}


# ──────────────────────────────────────────────────────────────
# In-memory audit log store.
# Swap this for a real DB write in production — this dict only
# survives for the lifetime of the process, same caveat as
# _APPLICATIONS in server.py.
# ──────────────────────────────────────────────────────────────
_AUDIT_LOGS: dict[str, list[dict]] = {}
_AUDIT_LOCK = Lock()


def get_audit_log(application_id: str) -> list[dict]:
    """Returns all audit entries recorded for a given application, in order."""
    with _AUDIT_LOCK:
        return list(_AUDIT_LOGS.get(application_id, []))


def _record_audit(entry: AuditLog) -> None:
    with _AUDIT_LOCK:
        _AUDIT_LOGS.setdefault(entry.application_id, []).append(entry.model_dump())


def _extract_application_id(callback_context) -> str:
    """
    Best-effort application_id lookup. Every agent output schema inherits
    application_id from WorkflowContext, so once at least one agent has run
    we can find it in state under any populated output_key. Falls back to
    "unknown" rather than raising, so a lookup failure never crashes the
    callback itself.
    """
    state = getattr(callback_context, "state", None) or {}
    for output_key in AGENT_OUTPUT_KEYS.values():
        value = state.get(output_key)
        if value is None:
            continue
        app_id = value.get("application_id") if isinstance(value, dict) else getattr(value, "application_id", None)
        if app_id:
            return app_id
    return "unknown"


def _extract_agent_output(callback_context, agent_name: str):
    """
    Pulls the structured output this agent just produced out of state,
    using its registered output_key. Returns None if not found rather
    than raising — logging shouldn't be able to break the workflow.
    """
    output_key = AGENT_OUTPUT_KEYS.get(agent_name)
    if not output_key:
        return None

    state = getattr(callback_context, "state", None) or {}
    return state.get(output_key)


def before_agent_callback(callback_context):
    """
    Runs before an agent executes.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")

    try:
        callback_context.state["start_time"] = time.time()
    except Exception:
        logger.warning(f"Could not record start_time for {agent_name}")

    application_id = _extract_application_id(callback_context)

    logger.info("=" * 60)
    logger.info(f"Starting Agent : {agent_name} | Application : {application_id}")

    _record_audit(AuditLog(
        application_id=application_id,
        agent_name=agent_name,
        action="AGENT_STARTED",
        status="STARTED",
        timestamp=datetime.now(timezone.utc).isoformat(),
    ))


def after_agent_callback(callback_context):
    """
    Runs after an agent finishes.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    state = getattr(callback_context, "state", None) or {}

    start_time = state.get("start_time")
    elapsed = round(time.time() - start_time, 2) if start_time else 0

    application_id = _extract_application_id(callback_context)
    output = _extract_agent_output(callback_context, agent_name)

    logger.info(f"Completed Agent : {agent_name}")
    logger.info(f"Execution Time  : {elapsed} sec")

    if output is not None:
        logger.info(f"Output : {output}")
    else:
        logger.info("Output : (not found in state — check AGENT_OUTPUT_KEYS / output_key wiring)")

    logger.info("=" * 60)

    _record_audit(AuditLog(
        application_id=application_id,
        agent_name=agent_name,
        action=f"AGENT_COMPLETED ({elapsed}s)",
        status="COMPLETED",
        timestamp=datetime.now(timezone.utc).isoformat(),
    ))


def before_model_callback(callback_context, llm_request):
    """
    Runs before the LLM is called.

    FIX: ADK calls this with a required `llm_request` keyword argument
    (the compiled LlmRequest about to be sent) in addition to
    callback_context. The original signature only accepted
    callback_context, which raised:
        TypeError: before_model_callback() got an unexpected keyword
        argument 'llm_request'

    Returning None (the default) tells ADK to proceed with the request
    unmodified. Returning an LlmResponse instead would skip the actual
    model call and use that response directly — not needed here, this
    callback is purely observational/logging.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    logger.info(f"Calling Model for {agent_name}")
    return None


def after_model_callback(callback_context, llm_response):
    """
    Runs after the LLM returns.

    FIX: same issue as before_model_callback — ADK passes the resulting
    `llm_response` (LlmResponse) as a required keyword argument.
    Returning None lets ADK use the actual model response unmodified.
    """
    agent_name = getattr(callback_context, "agent_name", "UNKNOWN_AGENT")
    logger.info(f"Model Response received for {agent_name}")
    return None