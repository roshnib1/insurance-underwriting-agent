"""
schema.py

Production-ready Pydantic schemas for the insurance underwriting workflow.

Field classification:
    REQUIRED  — application blocked if missing or invalid
    OPTIONAL  — null is acceptable, workflow continues without asking

KEY FIX:
    WorkflowContext declares applicant_name / applicant_email as required
    non-null strings. Four schemas are reachable BEFORE or WHEN those fields
    are legitimately missing (PENDING_INFO path). Each of those four overrides
    both fields back to Optional[str] = None with an explicit comment.
    application_id stays required everywhere — it is always injected by the
    API/CLI layer before the graph runs.
"""

from typing import Optional
from pydantic import BaseModel, Field


# ══════════════════════════════════════════════════════════════
# Sub-models
# ══════════════════════════════════════════════════════════════

class AddressDetails(BaseModel):
    street:  Optional[str] = None
    city:    Optional[str] = None
    state:   Optional[str] = None
    pincode: Optional[str] = None   # 6-digit Indian pincode
    country: Optional[str] = None


class NomineeDetails(BaseModel):
    """OPTIONAL — workflow continues if not provided."""
    nominee_name:         Optional[str] = None
    nominee_relationship: Optional[str] = None
    nominee_dob:          Optional[str] = None   # DD-MM-YYYY
    nominee_phone:        Optional[str] = None


class EmploymentDetails(BaseModel):
    """OPTIONAL — workflow continues if not provided."""
    employer_name:    Optional[str]   = None
    employment_type:  Optional[str]   = None   # "Salaried" | "Self-Employed" | "Business"
    designation:      Optional[str]   = None
    years_of_service: Optional[float] = None
    office_address:   Optional[str]   = None


class DocumentReferences(BaseModel):
    """OPTIONAL — null means document was not uploaded yet."""
    aadhaar_doc_url:    Optional[str] = None
    pan_doc_url:        Optional[str] = None
    income_proof_url:   Optional[str] = None
    medical_report_url: Optional[str] = None
    photo_url:          Optional[str] = None


class InvalidField(BaseModel):
    """One entry per field that failed data-quality validation."""
    field_name:  str   # e.g. "aadhaar_number"
    value_found: str   # what was actually extracted
    reason:      str   # e.g. "Aadhaar must be exactly 12 digits"


# ══════════════════════════════════════════════════════════════
# Shared base
#
# application_id  — REQUIRED everywhere, always injected before graph runs.
# applicant_name  — required HERE but overridden to Optional in the four
# applicant_email   schemas reachable on the PENDING_INFO path (see below).
# ══════════════════════════════════════════════════════════════

class WorkflowContext(BaseModel):
    application_id:  str
    applicant_name:  str
    applicant_email: str


# ══════════════════════════════════════════════════════════════
# IntakeExtractionAgent
# FIX: overrides applicant_name/email to Optional — the PDF may not
# contain them, and ValidationAgent must be able to report them missing.
# ══════════════════════════════════════════════════════════════

class IntakeResult(WorkflowContext):
    applicant_name:  Optional[str] = None   # overrides WorkflowContext
    applicant_email: Optional[str] = None   # overrides WorkflowContext

    # Identity
    date_of_birth:  Optional[str] = None    # DD-MM-YYYY  [REQUIRED]
    age:            Optional[int] = None
    gender:         Optional[str] = None    # "Male" | "Female" | "Other"  [OPTIONAL]

    # Contact
    phone_number: Optional[str]          = None   # [OPTIONAL]
    address:      Optional[AddressDetails] = None  # [OPTIONAL]

    # KYC
    aadhaar_number: Optional[str] = None   # 12 digits  [REQUIRED]
    pan_number:     Optional[str] = None   # AAAAA0000A [REQUIRED]

    # Financial
    occupation:      Optional[str]   = None   # [OPTIONAL]
    annual_income:   Optional[float] = None   # [OPTIONAL]
    coverage_amount: Optional[float] = None   # [REQUIRED]

    # Health
    smoker:        Optional[bool] = None   # [OPTIONAL]
    health_history: Optional[str] = None   # [REQUIRED]

    # Nested
    nominee:           Optional[NomineeDetails]    = None   # [OPTIONAL]
    employment:        Optional[EmploymentDetails] = None   # [OPTIONAL]
    existing_policies: Optional[str]              = None   # [OPTIONAL]
    documents:         Optional[DocumentReferences] = None  # [OPTIONAL]

    # Metadata
    raw_notes:             Optional[str] = None
    extraction_confidence: Optional[float] = Field(
    default=None,
    description="0.0–1.0 confidence in extraction quality."
)


# ══════════════════════════════════════════════════════════════
# ValidationAgent
# FIX: overrides applicant_name/email to Optional.
# This agent runs before we know if those fields exist in the PDF.
# It must be able to carry null forward and report them as missing_fields.
# ══════════════════════════════════════════════════════════════

class ValidationResult(WorkflowContext):
    applicant_name:  Optional[str] = None   # overrides WorkflowContext
    applicant_email: Optional[str] = None   # overrides WorkflowContext

    is_complete:        bool
    has_invalid_fields: bool

    missing_fields: list[str] = Field(
        default_factory=list,
        description="Required fields that are null or absent."
    )
    invalid_fields: list[InvalidField] = Field(
        default_factory=list,
        description="Fields present but failing quality validation."
    )
    validation_notes: str


# ══════════════════════════════════════════════════════════════
# MissingInfoEmailAgent
# FIX: overrides applicant_name/email to Optional.
# Runs specifically when required fields (possibly name/email) are missing.
# ══════════════════════════════════════════════════════════════

class MissingInfoEmailResult(WorkflowContext):
    applicant_name:  Optional[str] = None   # overrides WorkflowContext
    applicant_email: Optional[str] = None   # overrides WorkflowContext

    email_drafted: bool
    email_sent:    bool
    subject:       str
    body:          str


# ══════════════════════════════════════════════════════════════
# RiskScoringAgent
# Only reached when is_complete=True and has_invalid_fields=False.
# applicant_name/email are guaranteed non-null by this point.
# ══════════════════════════════════════════════════════════════

class RiskScoreResult(WorkflowContext):
    risk_score:         int  = Field(description="0–100")
    risk_level:         str  = Field(description="LOW | MEDIUM | HIGH")
    risk_factors:       list[str]
    reasoning:          str
    recommended_action: str  = Field(description="AUTO_APPROVE | HUMAN_REVIEW | REJECT")


# ══════════════════════════════════════════════════════════════
# AutoApprovalAgent
# Only reached via COMPLETE path (LOW risk, or MEDIUM + human-approved).
# ══════════════════════════════════════════════════════════════

class ApprovalResult(WorkflowContext):
    approved:    bool
    premium:     float
    policy_term: str
    exclusions:  list[str] = Field(default_factory=list)
    notes:       str


# ══════════════════════════════════════════════════════════════
# HumanReviewEmailAgent
# Only reached via COMPLETE path (MEDIUM risk).
# ══════════════════════════════════════════════════════════════

class HumanReviewEmailResult(WorkflowContext):
    review_id:      str
    reviewer_email: str
    email_drafted:  bool
    email_sent:     bool
    subject:        str
    body:           str


# ══════════════════════════════════════════════════════════════
# HumanDecisionResult
# Written by server.py when underwriter submits Approve/Reject.
# Flows out of the RequestInput pause node in workflow.py.
# ══════════════════════════════════════════════════════════════

class HumanDecisionResult(WorkflowContext):
    review_id:         str
    decision:          str = Field(description="APPROVED | REJECTED")
    reviewer_name:     str
    reviewer_comments: str


# ══════════════════════════════════════════════════════════════
# RejectionAgent
# Only reached via COMPLETE path (HIGH risk or human-rejected MEDIUM).
# ══════════════════════════════════════════════════════════════

class RejectionResult(WorkflowContext):
    rejected:             bool
    rejection_reason:     str
    alternative_products: list[str] = Field(default_factory=list)


# ══════════════════════════════════════════════════════════════
# FinalDecisionAgent
# FIX: overrides applicant_name/email to Optional.
# ALWAYS runs, including on PENDING_INFO path where name/email may be null.
# ══════════════════════════════════════════════════════════════

class FinalDecisionResult(WorkflowContext):
    applicant_name:  Optional[str] = None   # overrides WorkflowContext
    applicant_email: Optional[str] = None   # overrides WorkflowContext

    decision:      str = Field(description="APPROVED | REJECTED | PENDING_INFO")
    summary:       str
    formal_letter: str
    next_step:     str   # "Policy Activated" | "Application Closed" | "Waiting for Applicant Documents"


# ══════════════════════════════════════════════════════════════
# EmailNotificationAgent
# FIX: overrides applicant_name/email to Optional — same reason as
# FinalDecisionAgent. sent_to stays required str (falls back to
# "UNKNOWN - no email on file" on PENDING_INFO path).
# ══════════════════════════════════════════════════════════════

class EmailNotificationResult(WorkflowContext):
    applicant_name:  Optional[str] = None   # overrides WorkflowContext
    applicant_email: Optional[str] = None   # overrides WorkflowContext

    sent_to:       str    # "UNKNOWN - no email on file" if email was never captured
    email_drafted: bool
    email_sent:    bool
    subject:       str
    body:          str


# ══════════════════════════════════════════════════════════════
# Callback schemas (used by callbacks.py, not agents)
# ══════════════════════════════════════════════════════════════

class CallbackResult(BaseModel):
    application_id: str
    current_agent:  str
    status:         str = Field(description="STARTED | COMPLETED | FAILED | WAITING")
    message:        str


class AuditLog(BaseModel):
    application_id: str
    agent_name:     str
    action:         str
    status:         str
    timestamp:      str