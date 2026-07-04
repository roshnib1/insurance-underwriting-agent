"""
workflow.py

Graph-based underwriting pipeline using ADK's Workflow primitive.

Two branch points, one genuine human-in-the-loop pause:

    START
      → intake_extraction_agent
      → validation_agent
      → validation_router
           "INCOMPLETE" → missing_info_email_agent → final_decision_agent → email_notification_agent
           "COMPLETE"   → risk_scoring_agent → risk_router
                              "LOW"    → auto_approval_agent → final_decision_agent
                              "HIGH"   → rejection_agent     → final_decision_agent
                              "MEDIUM" → human_review_email_agent
                                       → pause_for_human_review   ⏸ (graph PAUSES here)
                                       → human_decision_router    ⏵ (runs on resume)
                                            "APPROVED" → auto_approval_agent → final_decision_agent
                                            "REJECTED" → rejection_agent     → final_decision_agent
      → email_notification_agent (always last, reached from every path above)

FIX applied to pause_for_human_review:
    Original did a bare `yield RequestInput(...)` without capturing the
    resumed value, so human_decision_router received None instead of
    the actual HumanDecisionResult.
    Fixed: `resumed = yield RequestInput(...)` — captures the value the
    runner sends back on resume. Also handles the case where `resumed`
    arrives as a raw JSON string or dict (depending on ADK version) and
    parses it into HumanDecisionResult before returning.
"""

from google.adk import Workflow, Event
from google.adk.events import RequestInput

from agents import (
    intake_extraction_agent,
    validation_agent,
    missing_info_email_agent,
    risk_scoring_agent,
    auto_approval_agent,
    human_review_email_agent,
    rejection_agent,
    final_decision_agent,
    email_notification_agent,
)
from schema import ValidationResult, RiskScoreResult, HumanReviewEmailResult, HumanDecisionResult


# ──────────────────────────────────────────────────────────────
# Branch 1 — validation router
# ──────────────────────────────────────────────────────────────
def validation_router(node_input: ValidationResult):
    if node_input.is_complete and not node_input.has_invalid_fields:
        return Event(route="COMPLETE", output=node_input)
    return Event(route="INCOMPLETE", output=node_input)


# ──────────────────────────────────────────────────────────────
# Branch 2 — risk router
# ──────────────────────────────────────────────────────────────
def risk_router(node_input: RiskScoreResult):
    if node_input.risk_level == "LOW":
        return Event(route="LOW", output=node_input)
    elif node_input.risk_level == "HIGH":
        return Event(route="HIGH", output=node_input)
    else:
        return Event(route="MEDIUM", output=node_input)


# ──────────────────────────────────────────────────────────────
# Human-in-the-loop pause node
#
# First pass  : yields RequestInput → graph suspends, session persists.
#               payload is surfaced via GET /applications/{id} in server.py.
# On resume   : the runner sends the human's decision back into this generator.
#               FIX: captured via `resumed = yield ...` so human_decision_router
#               receives an actual HumanDecisionResult, not None.
# ──────────────────────────────────────────────────────────────
def pause_for_human_review(node_input: HumanReviewEmailResult):
    resumed = yield RequestInput(
        message=(
            f"Manual underwriting review required for "
            f"application {node_input.application_id}."
        ),
        payload=node_input.model_dump(),
    )

    # Handle JSON string or dict — depends on ADK version's resumption behaviour
    if isinstance(resumed, str):
        resumed = HumanDecisionResult.model_validate_json(resumed)
    elif isinstance(resumed, dict):
        resumed = HumanDecisionResult.model_validate(resumed)

    return resumed


# ──────────────────────────────────────────────────────────────
# Human decision router
# Receives the HumanDecisionResult from pause_for_human_review
# ──────────────────────────────────────────────────────────────
def human_decision_router(node_input: HumanDecisionResult):
    if node_input.decision == "APPROVED":
        return Event(route="APPROVED", output=node_input)
    return Event(route="REJECTED", output=node_input)


# ──────────────────────────────────────────────────────────────
# Graph definition
# ──────────────────────────────────────────────────────────────
root_agent = Workflow(
    name="underwriting_workflow",
    edges=[
        # Always-first chain
        ("START", intake_extraction_agent, validation_agent, validation_router),

        # Branch 1: validation
        (validation_router, {
            "COMPLETE":   risk_scoring_agent,
            "INCOMPLETE": missing_info_email_agent,
        }),

        # Branch 2: risk level
        (risk_scoring_agent, risk_router),
        (risk_router, {
            "LOW":    auto_approval_agent,
            "HIGH":   rejection_agent,
            "MEDIUM": human_review_email_agent,
        }),

        # MEDIUM path: pause → resume → route on human decision
        (human_review_email_agent, pause_for_human_review),
        (pause_for_human_review,   human_decision_router),
        (human_decision_router, {
            "APPROVED": auto_approval_agent,
            "REJECTED": rejection_agent,
        }),

        # All paths converge at FinalDecisionAgent
        (missing_info_email_agent, final_decision_agent),
        (auto_approval_agent,      final_decision_agent),
        (rejection_agent,          final_decision_agent),

        # Always last
        (final_decision_agent, email_notification_agent),
    ],
)