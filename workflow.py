# """
# workflow.py

# Graph for the insurance underwriting pipeline.

# Two branch points, one genuine human-in-the-loop pause:

#     START
#       -> intake_extraction_agent
#       -> validation_agent
#       -> validation_router
#            "INCOMPLETE" -> missing_info_email_agent -> final_decision_agent -> email_notification_agent
#            "COMPLETE"   -> risk_scoring_agent -> risk_router
#                               "LOW"    -> auto_approval_agent -> final_decision_agent
#                               "HIGH"   -> rejection_agent     -> final_decision_agent
#                               "MEDIUM" -> human_review_email_agent
#                                        -> pause_for_human_review   (graph PAUSES here)
#                                        -> human_decision_router    (runs on resume)
#                                             "APPROVED" -> auto_approval_agent -> final_decision_agent
#                                             "REJECTED" -> rejection_agent     -> final_decision_agent
#       -> email_notification_agent (always last, reached from every path above)

# The pause uses ADK's native RequestInput mechanic: pause_for_human_review
# yields a RequestInput event, which suspends the graph and persists its
# state in the session. Nothing resumes until the API layer (server.py)
# supplies the human's decision back into the same session — see the
# POST /applications/{id}/human-decision endpoint.
# """

# from google.adk import Workflow, Event
# from google.adk.events import RequestInput

# from agents import (
#     intake_extraction_agent,
#     validation_agent,
#     missing_info_email_agent,
#     risk_scoring_agent,
#     auto_approval_agent,
#     human_review_email_agent,
#     rejection_agent,
#     final_decision_agent,
#     email_notification_agent,
# )

# from schema import ValidationResult, RiskScoreResult, HumanReviewEmailResult, HumanDecisionResult


# # ──────────────────────────────────────────────────────────────
# # Branch 1 — validation
# # ──────────────────────────────────────────────────────────────
# def validation_router(node_input: ValidationResult):
#     if node_input.is_complete and not node_input.has_invalid_fields:
#         return Event(route="COMPLETE", output=node_input)
#     return Event(route="INCOMPLETE", output=node_input)


# # ──────────────────────────────────────────────────────────────
# # Branch 2 — risk level
# # ──────────────────────────────────────────────────────────────
# def risk_router(node_input: RiskScoreResult):
#     if node_input.risk_level == "LOW":
#         return Event(route="LOW", output=node_input)
#     elif node_input.risk_level == "HIGH":
#         return Event(route="HIGH", output=node_input)
#     else:
#         return Event(route="MEDIUM", output=node_input)


# # ──────────────────────────────────────────────────────────────
# # Human-in-the-loop pause node
# #
# # On first pass: yields RequestInput, which suspends the graph and
# # persists state in the session. The `payload` is surfaced to whatever
# # UI/endpoint is watching for pending reviews (server.py's
# # GET /applications/{id} reads it to show reviewers what to look at).
# #
# # On resume: the human's reply — expected to be a HumanDecisionResult —
# # flows through as node_input to the next node (human_decision_router),
# # exactly like an ordinary node output.
# # ──────────────────────────────────────────────────────────────
# def pause_for_human_review(node_input: HumanReviewEmailResult):
#     yield RequestInput(
#         message=f"Manual underwriting review required for application {node_input.application_id}.",
#         payload=node_input.model_dump(),
#     )


# def human_decision_router(node_input: HumanDecisionResult):
#     if node_input.decision == "APPROVED":
#         return Event(route="APPROVED", output=node_input)
#     return Event(route="REJECTED", output=node_input)


# # ──────────────────────────────────────────────────────────────
# # Graph
# # ──────────────────────────────────────────────────────────────
# root_agent = Workflow(
#     name="underwriting_workflow",
#     edges=[
#         ("START", intake_extraction_agent, validation_agent, validation_router),

#         (validation_router, {
#             "COMPLETE": risk_scoring_agent,
#             "INCOMPLETE": missing_info_email_agent,
#         }),

#         (risk_scoring_agent, risk_router),

#         (risk_router, {
#             "LOW": auto_approval_agent,
#             "HIGH": rejection_agent,
#             "MEDIUM": human_review_email_agent,
#         }),

#         # MEDIUM path pauses for a human, then routes on the resumed decision
#         (human_review_email_agent, pause_for_human_review),
#         (pause_for_human_review, human_decision_router),
#         (human_decision_router, {
#             "APPROVED": auto_approval_agent,
#             "REJECTED": rejection_agent,
#         }),

#         # Every path converges here
#         (missing_info_email_agent, final_decision_agent),
#         (auto_approval_agent, final_decision_agent),
#         (rejection_agent, final_decision_agent),

#         (final_decision_agent, email_notification_agent),
#     ],
# )


"""
workflow.py

Graph for the insurance underwriting pipeline.

Two branch points, one genuine human-in-the-loop pause:

    START
      -> intake_extraction_agent
      -> validation_agent
      -> validation_router
           "INCOMPLETE" -> missing_info_email_agent -> final_decision_agent -> email_notification_agent
           "COMPLETE"   -> risk_scoring_agent -> risk_router
                              "LOW"    -> auto_approval_agent -> final_decision_agent
                              "HIGH"   -> rejection_agent     -> final_decision_agent
                              "MEDIUM" -> human_review_email_agent
                                       -> pause_for_human_review   (graph PAUSES here)
                                       -> human_decision_router    (runs on resume)
                                            "APPROVED" -> auto_approval_agent -> final_decision_agent
                                            "REJECTED" -> rejection_agent     -> final_decision_agent
      -> email_notification_agent (always last, reached from every path above)

The pause uses ADK's native RequestInput mechanic: pause_for_human_review
yields a RequestInput event, which suspends the graph and persists its
state in the session. Nothing resumes until the API layer (server.py)
supplies the human's decision back into the same session — see the
POST /applications/{id}/human-decision endpoint.

FIX: pause_for_human_review previously did a bare `yield RequestInput(...)`
without capturing what comes back on resume, so human_decision_router was
receiving None instead of the actual HumanDecisionResult. The generator now
assigns the yield expression (`resumed = yield ...`) and returns it, so the
resumed value actually flows to the next node.

NOTE FOR YOU TO VERIFY: server.py currently sends the resumed decision as a
raw JSON string inside types.Content/types.Part (decision.model_dump_json()),
not as a structured HumanDecisionResult object. Whether `resumed` here ends
up being that raw string, a dict, or an already-parsed HumanDecisionResult
depends on how your installed google.adk version handles RequestInput
resumption — I don't have reliable grounding on that internal behavior.
If human_decision_router blows up with an AttributeError (e.g. 'str' object
has no attribute 'decision'), you'll need an explicit parsing step here:

    resumed = yield RequestInput(...)
    if isinstance(resumed, str):
        resumed = HumanDecisionResult.model_validate_json(resumed)
    elif isinstance(resumed, dict):
        resumed = HumanDecisionResult.model_validate(resumed)
    return resumed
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
# Branch 1 — validation
# ──────────────────────────────────────────────────────────────
def validation_router(node_input: ValidationResult):
    if node_input.is_complete and not node_input.has_invalid_fields:
        return Event(route="COMPLETE", output=node_input)
    return Event(route="INCOMPLETE", output=node_input)


# ──────────────────────────────────────────────────────────────
# Branch 2 — risk level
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
# On first pass: yields RequestInput, which suspends the graph and
# persists state in the session. The `payload` is surfaced to whatever
# UI/endpoint is watching for pending reviews (server.py's
# GET /applications/{id} reads it to show reviewers what to look at).
#
# On resume: whatever value the runner sends back into this generator
# becomes the result of the `yield` expression. FIX: that value must be
# captured (`resumed = yield ...`) and returned, or the next node in the
# graph (human_decision_router) receives nothing.
# ──────────────────────────────────────────────────────────────
def pause_for_human_review(node_input: HumanReviewEmailResult):
    resumed = yield RequestInput(
        message=f"Manual underwriting review required for application {node_input.application_id}.",
        payload=node_input.model_dump(),
    )

    # See module docstring NOTE above — verify against your ADK version
    # whether `resumed` needs manual parsing from JSON/dict into
    # HumanDecisionResult, or arrives already-typed.
    if isinstance(resumed, str):
        resumed = HumanDecisionResult.model_validate_json(resumed)
    elif isinstance(resumed, dict):
        resumed = HumanDecisionResult.model_validate(resumed)

    return resumed


def human_decision_router(node_input: HumanDecisionResult):
    if node_input.decision == "APPROVED":
        return Event(route="APPROVED", output=node_input)
    return Event(route="REJECTED", output=node_input)


# ──────────────────────────────────────────────────────────────
# Graph
# ──────────────────────────────────────────────────────────────
root_agent = Workflow(
    name="underwriting_workflow",
    edges=[
        ("START", intake_extraction_agent, validation_agent, validation_router),

        (validation_router, {
            "COMPLETE": risk_scoring_agent,
            "INCOMPLETE": missing_info_email_agent,
        }),

        (risk_scoring_agent, risk_router),

        (risk_router, {
            "LOW": auto_approval_agent,
            "HIGH": rejection_agent,
            "MEDIUM": human_review_email_agent,
        }),

        # MEDIUM path pauses for a human, then routes on the resumed decision
        (human_review_email_agent, pause_for_human_review),
        (pause_for_human_review, human_decision_router),
        (human_decision_router, {
            "APPROVED": auto_approval_agent,
            "REJECTED": rejection_agent,
        }),

        # Every path converges here
        (missing_info_email_agent, final_decision_agent),
        (auto_approval_agent, final_decision_agent),
        (rejection_agent, final_decision_agent),

        (final_decision_agent, email_notification_agent),
    ],
)