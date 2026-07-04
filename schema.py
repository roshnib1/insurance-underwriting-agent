# from typing import Optional, List
# from pydantic import BaseModel, Field, ConfigDict
# from uuid import uuid4


# # =========================
# # BASE CONFIG
# # =========================
# class StrictBaseModel(BaseModel):
#     model_config = ConfigDict(
#         extra="forbid",
#         validate_assignment=True
#     )


# # =========================
# # SUB MODELS
# # =========================

# class AddressDetails(StrictBaseModel):
#     street: str = ""
#     city: str = ""
#     state: str = ""
#     pincode: str = ""
#     country: str = ""


# class NomineeDetails(StrictBaseModel):
#     nominee_name: str = ""
#     nominee_relationship: str = ""
#     nominee_dob: str = ""
#     nominee_phone: str = ""


# class EmploymentDetails(StrictBaseModel):
#     employer_name: str = ""
#     employment_type: str = ""
#     designation: str = ""
#     years_of_service: float = 0.0
#     office_address: str = ""


# class DocumentReferences(StrictBaseModel):
#     aadhaar_doc_url: str = ""
#     pan_doc_url: str = ""
#     income_proof_url: str = ""
#     medical_report_url: str = ""
#     photo_url: str = ""


# class InvalidField(StrictBaseModel):
#     field_name: str = ""
#     value_found: str = ""
#     reason: str = ""


# # =========================
# # BASE CONTEXT
# # =========================
# class WorkflowContext(StrictBaseModel):
#     application_id: str = ""


# # =========================
# # INTAKE RESULT (MAIN FIX HERE)
# # =========================
# class IntakeResult(StrictBaseModel):
#     application_id: str = ""

#     applicant_name: str = ""
#     applicant_email: str = ""

#     date_of_birth: str = ""
#     age: int = 0
#     gender: str = ""

#     phone_number: str = ""
#     address: Optional[AddressDetails] = None

#     aadhaar_number: str = ""
#     pan_number: str = ""

#     occupation: str = ""
#     annual_income: float = 0.0
#     coverage_amount: float = 0.0

#     smoker: bool = False
#     health_history: str = ""

#     nominee: Optional[NomineeDetails] = None
#     employment: Optional[EmploymentDetails] = None

#     existing_policies: str = ""   # IMPORTANT FIX

#     documents: Optional[DocumentReferences] = None

#     raw_notes: str = ""
#     extraction_confidence: float = 0.0


# # =========================
# # VALIDATION RESULT
# # =========================
# class ValidationResult(StrictBaseModel):
#     application_id: str = ""

#     is_complete: bool = False
#     has_invalid_fields: bool = False

#     missing_fields: List[str] = Field(default_factory=list)
#     invalid_fields: List[InvalidField] = Field(default_factory=list)

#     validation_notes: str = ""


# # =========================
# # EMAIL / RISK / APPROVAL
# # =========================

# class MissingInfoEmailResult(StrictBaseModel):
#     application_id: str = ""
#     email_drafted: bool = False
#     email_sent: bool = False
#     subject: str = ""
#     body: str = ""


# class RiskScoreResult(StrictBaseModel):
#     application_id: str = ""
#     risk_score: int = 0
#     risk_level: str = ""
#     risk_factors: List[str] = Field(default_factory=list)
#     reasoning: str = ""
#     recommended_action: str = ""


# class ApprovalResult(StrictBaseModel):
#     application_id: str = ""
#     approved: bool = False
#     premium: float = 0.0
#     policy_term: str = ""
#     exclusions: List[str] = Field(default_factory=list)
#     notes: str = ""


# class HumanReviewEmailResult(StrictBaseModel):
#     application_id: str = ""
#     review_id: str = ""
#     reviewer_email: str = ""
#     email_drafted: bool = False
#     email_sent: bool = False
#     subject: str = ""
#     body: str = ""


# class HumanDecisionResult(StrictBaseModel):
#     application_id: str = ""
#     review_id: str = ""
#     decision: str = ""
#     reviewer_name: str = ""
#     reviewer_comments: str = ""


# class RejectionResult(StrictBaseModel):
#     application_id: str = ""
#     rejected: bool = False
#     rejection_reason: str = ""
#     alternative_products: List[str] = Field(default_factory=list)


# class FinalDecisionResult(StrictBaseModel):
#     application_id: str = ""
#     decision: str = ""
#     summary: str = ""
#     formal_letter: str = ""
#     next_step: str = ""


# class EmailNotificationResult(StrictBaseModel):
#     application_id: str = ""
#     sent_to: str = ""
#     email_drafted: bool = False
#     email_sent: bool = False
#     subject: str = ""
#     body: str = ""


# class CallbackResult(StrictBaseModel):
#     application_id: str = ""
#     current_agent: str = ""
#     status: str = ""
#     message: str = ""


# class AuditLog(StrictBaseModel):
#     application_id: str = ""
#     agent_name: str = ""
#     action: str = ""
#     status: str = ""
#     timestamp: str = ""

"""
schema.py

Production-ready Pydantic schemas for the insurance underwriting workflow.

Field classification:
    REQUIRED  — application blocked if missing or invalid
    OPTIONAL  — null is acceptable, workflow continues without asking

Validation logic lives in ValidationAgent (agents.py), not here.
Schemas only define structure and types.
"""

from typing import Optional
from pydantic import BaseModel, Field


# ══════════════════════════════════════════════════════════════
# Sub-models (nested inside IntakeResult)
# ══════════════════════════════════════════════════════════════

class AddressDetails(BaseModel):
    """Applicant's residential address."""
    street:   Optional[str] = None
    city:     Optional[str] = None
    state:    Optional[str] = None
    pincode:  Optional[str] = None   # 6-digit Indian pincode
    country:  Optional[str] = None


class NomineeDetails(BaseModel):
    """
    Person who receives the insurance payout.
    OPTIONAL — if not provided, workflow continues.
    """
    nominee_name:         Optional[str] = None
    nominee_relationship: Optional[str] = None   # e.g. "Spouse", "Child", "Parent"
    nominee_dob:          Optional[str] = None   # DD-MM-YYYY
    nominee_phone:        Optional[str] = None


class EmploymentDetails(BaseModel):
    """
    Applicant's employment information.
    OPTIONAL — if not provided, workflow continues.
    """
    employer_name:    Optional[str]   = None
    employment_type:  Optional[str]   = None   # "Salaried" | "Self-Employed" | "Business"
    designation:      Optional[str]   = None
    years_of_service: Optional[float] = None
    office_address:   Optional[str]   = None


class DocumentReferences(BaseModel):
    """
    References to uploaded document files.
    OPTIONAL — null means document was not uploaded yet.
    """
    aadhaar_doc_url:    Optional[str] = None   # uploaded Aadhaar card image/PDF
    pan_doc_url:        Optional[str] = None   # uploaded PAN card image/PDF
    income_proof_url:   Optional[str] = None   # salary slip or ITR
    medical_report_url: Optional[str] = None   # medical examination report
    photo_url:          Optional[str] = None   # passport-size photograph


class InvalidField(BaseModel):
    """One entry per field that failed validation quality checks."""
    field_name:    str   # e.g. "aadhaar_number"
    value_found:   str   # what was actually extracted (so applicant knows what to fix)
    reason:        str   # e.g. "Aadhaar must be exactly 12 digits"


# ══════════════════════════════════════════════════════════════
# Shared base — inherited by every agent output schema
#
# NOTE: application_id is REQUIRED here and has no default. It must be
# generated by the API layer (uuid4()) and injected into the raw text
# handed to IntakeExtractionAgent *before* the graph runs — nothing in
# the PDF text can supply it. See server.py / main.py.
#
# applicant_name / applicant_email are ALSO required here, but that
# strictness only holds true once we're safely on the "validation
# passed" side of the graph. Several schemas below are reachable on
# the INCOMPLETE / PENDING_INFO path, where the PDF may never have
# stated a name or email at all. Each of those schemas overrides these
# two fields back to Optional — see the per-class notes.
# ══════════════════════════════════════════════════════════════

class WorkflowContext(BaseModel):
    """Core identity carried across the entire workflow."""
    application_id:  str
    applicant_name:  str
    applicant_email: str


# ══════════════════════════════════════════════════════════════
# IntakeExtractionAgent
# ══════════════════════════════════════════════════════════════

class IntakeResult(WorkflowContext):
    """
    All fields extracted from the uploaded PDF.

    applicant_name and applicant_email are overridden as Optional here.
    WorkflowContext declares them as required non-null strings, but
    ValidationAgent's instructions explicitly check them for "missing"
    — that's only possible if intake is allowed to return None for a
    name/email the PDF simply doesn't mention.

    REQUIRED (blocks workflow if missing):
        applicant_name, applicant_email, date_of_birth,
        aadhaar_number, pan_number, coverage_amount, health_history

    OPTIONAL (null is accepted, workflow continues):
        Everything else — phone_number, address, income, nominee,
        employment, documents, smoker, existing_policies
    """

    applicant_name:  Optional[str] = None   # overrides WorkflowContext — see note above
    applicant_email: Optional[str] = None   # overrides WorkflowContext — see note above

    # ── Identity ──────────────────────────────────────────────
    date_of_birth:   Optional[str]  = None   # DD-MM-YYYY  [REQUIRED]
    age:             Optional[int]  = None   # derived from DOB or stated directly
    gender:          Optional[str]  = None   # "Male" | "Female" | "Other"  [OPTIONAL]

    # ── Contact ───────────────────────────────────────────────
    phone_number:    Optional[str]  = None   # 10-digit Indian mobile  [OPTIONAL]
    address:         Optional[AddressDetails] = None  # [OPTIONAL]

    # ── KYC Documents ─────────────────────────────────────────
    aadhaar_number:  Optional[str]  = None   # exactly 12 digits  [REQUIRED]
    pan_number:      Optional[str]  = None   # format: AAAAA0000A  [REQUIRED]

    # ── Financial ─────────────────────────────────────────────
    occupation:       Optional[str]   = None  # [OPTIONAL]
    annual_income:    Optional[float] = None  # USD or INR  [OPTIONAL]
    coverage_amount:  Optional[float] = None  # coverage requested  [REQUIRED]

    # ── Health ────────────────────────────────────────────────
    smoker:           Optional[bool]  = None  # [OPTIONAL]
    health_history:   Optional[str]   = None  # [REQUIRED]

    # ── Nested details ────────────────────────────────────────
    nominee:          Optional[NomineeDetails]    = None  # [OPTIONAL]
    employment:       Optional[EmploymentDetails] = None  # [OPTIONAL]
    existing_policies: Optional[str]             = None  # [OPTIONAL]
    documents:        Optional[DocumentReferences] = None  # [OPTIONAL]

    # ── Extraction metadata ───────────────────────────────────
    raw_notes:             Optional[str] = None
    extraction_confidence: float = Field(
        description="0.0–1.0 confidence in extraction quality."
    )


# ══════════════════════════════════════════════════════════════
# ValidationAgent
# ══════════════════════════════════════════════════════════════

class ValidationResult(WorkflowContext):
    """
    Checks both completeness (missing required fields) and
    data quality (invalid format/value on present fields).

    Workflow branches on is_complete AND has_invalid_fields:
        missing_fields = []  AND  invalid_fields = []  → proceed to risk scoring
        missing_fields != [] OR   invalid_fields != [] → send correction email

    FIX: applicant_name / applicant_email overridden as Optional.
    This agent runs immediately after intake, before we know whether
    those fields were even present in the PDF. Since applicant_name
    and applicant_email are themselves REQUIRED fields being checked
    in Part 1 (completeness), this schema must tolerate them being
    null — otherwise the agent can't validly report "these are
    missing" while also being forced to copy a null value into a
    non-null str field. The strict, guaranteed-non-null version only
    applies from RiskScoreResult onward, once is_complete is True.
    """
    applicant_name:  Optional[str] = None   # overrides WorkflowContext — see note above
    applicant_email: Optional[str] = None   # overrides WorkflowContext — see note above

    is_complete:       bool
    has_invalid_fields: bool

    # Fields that are required but completely absent
    missing_fields:   list[str] = Field(
        default_factory=list,
        description="Names of required fields that are null or absent."
    )

    # Fields that are present but fail format/value checks
    invalid_fields:   list[InvalidField] = Field(
        default_factory=list,
        description="Fields present but failing quality validation."
    )

    validation_notes: str   # summary of overall validation outcome


# ══════════════════════════════════════════════════════════════
# MissingInfoEmailAgent
# Runs when missing_fields OR invalid_fields is non-empty
# ══════════════════════════════════════════════════════════════

class MissingInfoEmailResult(WorkflowContext):
    """
    FIX: applicant_name / applicant_email overridden as Optional.
    This agent runs precisely on the branch where required fields
    (including possibly name/email) were missing, so it must be able
    to carry a null value forward without raising a validation error.
    The email body itself asks the applicant to supply whatever is
    missing, name/email included.
    """
    applicant_name:  Optional[str] = None   # overrides WorkflowContext — see note above
    applicant_email: Optional[str] = None   # overrides WorkflowContext — see note above

    email_drafted: bool
    email_sent:    bool
    subject:       str
    body:          str


# ══════════════════════════════════════════════════════════════
# RiskScoringAgent
# ══════════════════════════════════════════════════════════════

class RiskScoreResult(WorkflowContext):
    """
    Only reached when is_complete is True and has_invalid_fields is
    False, so applicant_name/applicant_email are guaranteed non-null
    by this point. Inherits the strict WorkflowContext fields as-is.
    """
    risk_score:          int  = Field(description="0–100")
    risk_level:          str  = Field(description="LOW | MEDIUM | HIGH")
    risk_factors:        list[str]
    reasoning:           str
    recommended_action:  str  = Field(description="AUTO_APPROVE | HUMAN_REVIEW | REJECT")


# ══════════════════════════════════════════════════════════════
# AutoApprovalAgent
# ══════════════════════════════════════════════════════════════

class ApprovalResult(WorkflowContext):
    """Only reached via the COMPLETE path (LOW risk, or MEDIUM + human-approved)."""
    approved:    bool
    premium:     float
    policy_term: str
    exclusions:  list[str] = Field(default_factory=list)
    notes:       str


# ══════════════════════════════════════════════════════════════
# HumanReviewEmailAgent
# ══════════════════════════════════════════════════════════════

class HumanReviewEmailResult(WorkflowContext):
    """Only reached via the COMPLETE path (MEDIUM risk)."""
    review_id:      str
    reviewer_email: str
    email_drafted:  bool
    email_sent:     bool
    subject:        str
    body:           str


# ══════════════════════════════════════════════════════════════
# HumanDecisionResult
# Written by the API when the underwriter submits Approve/Reject.
# This is what flows out of the RequestInput pause node in workflow.py.
# ══════════════════════════════════════════════════════════════

class HumanDecisionResult(WorkflowContext):
    """
    Constructed by server.py from the pending payload, which itself
    came from HumanReviewEmailResult (COMPLETE path) — server.py also
    falls back to "UNKNOWN" if applicant_name/applicant_email are
    somehow absent from the payload, so the strict non-null typing
    here is safe.
    """
    review_id:         str
    decision:          str = Field(description="APPROVED | REJECTED")
    reviewer_name:     str
    reviewer_comments: str


# ══════════════════════════════════════════════════════════════
# RejectionAgent
# ══════════════════════════════════════════════════════════════

class RejectionResult(WorkflowContext):
    """Only reached via the COMPLETE path (HIGH risk, or MEDIUM + human-rejected)."""
    rejected:             bool
    rejection_reason:     str
    alternative_products: list[str] = Field(default_factory=list)


# ══════════════════════════════════════════════════════════════
# FinalDecisionAgent
# ══════════════════════════════════════════════════════════════

class FinalDecisionResult(WorkflowContext):
    """
    FIX: applicant_name / applicant_email overridden as Optional.
    This agent ALWAYS runs, including on the PENDING_INFO path
    (validation failed) where applicant_name/applicant_email may
    never have been extracted from the PDF at all.
    """
    applicant_name:  Optional[str] = None   # overrides WorkflowContext — see note above
    applicant_email: Optional[str] = None   # overrides WorkflowContext — see note above

    decision:      str = Field(description="APPROVED | REJECTED | PENDING_INFO | PENDING_REVIEW")
    summary:       str
    formal_letter: str
    next_step:     str  # "Policy Activated" | "Application Closed" |
                        # "Waiting for Applicant Documents" | "Waiting for Underwriter Approval"


# ══════════════════════════════════════════════════════════════
# EmailNotificationAgent
# ══════════════════════════════════════════════════════════════

class EmailNotificationResult(WorkflowContext):
    """
    FIX: applicant_name / applicant_email overridden as Optional, for
    the same reason as FinalDecisionResult — this agent always runs
    last, including on the PENDING_INFO path.

    sent_to was added because the agent's instructions explicitly say
    "Set sent_to to the applicant's email address from intake data" —
    without this field, Pydantic silently drops that value. sent_to
    stays a required str: on the PENDING_INFO path this is the
    address the correction request is emailed to, and the agent
    should fall back to a placeholder like "UNKNOWN" in its own
    output if intake never captured one — but the schema itself
    doesn't need to allow None here since it's a delivery target,
    not a copy of applicant_email.
    """
    applicant_name:  Optional[str] = None   # overrides WorkflowContext — see note above
    applicant_email: Optional[str] = None   # overrides WorkflowContext — see note above

    sent_to:       str
    email_drafted: bool
    email_sent:    bool
    subject:       str
    body:          str


# ══════════════════════════════════════════════════════════════
# Callback schemas (used by callbacks.py, not agents)
# ══════════════════════════════════════════════════════════════

class CallbackResult(BaseModel):
    """Returned by every after_agent callback in callbacks.py."""
    application_id: str
    current_agent:  str
    status:         str = Field(description="STARTED | COMPLETED | FAILED | WAITING")
    message:        str


class AuditLog(BaseModel):
    """One immutable entry written per agent step."""
    application_id: str
    agent_name:     str
    action:         str
    status:         str
    timestamp:      str