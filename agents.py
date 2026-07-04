"""
agents.py

All 9 LlmAgent definitions for the underwriting workflow.

FIXES applied (vs original):
1. MODEL string was "google/gemma-4-27b-it" (typo) → now uses LiteLlm wrapper.
   Bare provider-routed strings (google/..., groq/..., gemini/...) require
   LiteLlm(model=...) in ADK, otherwise LLMRegistry.resolve() fails with
   "Model not found" regardless of spelling or litellm being installed.
2. Callbacks were defined in callbacks.py but never attached to any agent.
   All four callbacks are now wired via the shared _CALLBACKS dict.
3. MissingInfoEmailAgent and EmailNotificationAgent had no instructions for
   the null-email edge case (applicant_email missing from PDF). Both agents
   now have explicit instructions covering that path.
"""

from google.adk.agents import LlmAgent
from google.adk.models import Gemini               # ADK native — no LiteLlm warning
from google.adk.models.lite_llm import LiteLlm    # kept for Groq fallback

from schema import (
    IntakeResult,
    ValidationResult,
    MissingInfoEmailResult,
    RiskScoreResult,
    ApprovalResult,
    HumanReviewEmailResult,
    RejectionResult,
    FinalDecisionResult,
    EmailNotificationResult,
)
from callbacks import (
    before_agent_callback,
    after_agent_callback,
    before_model_callback,
    after_model_callback,
)

# ── PICK ONE MODEL ────────────────────────────────────────────────────────────
#
# OPTION A: Native Gemini (recommended by ADK)
#   Requires GOOGLE_API_KEY with billing enabled at aistudio.google.com
#   Your free tier quota is currently exhausted (limit: 0) — enable billing to use this.
#MODEL = Gemini(model="gemini-2.0-flash")
#
# OPTION B: Groq (free, generous quota, no billing needed)
#   Get a free key at console.groq.com, add GROQ_API_KEY to .env
MODEL = LiteLlm(model="groq/llama-3.3-70b-versatile")
#
# ─────────────────────────────────────────────────────────────────────────────

# Shared callback dict — applied to every agent
_CALLBACKS = dict(
    before_agent_callback=before_agent_callback,
    after_agent_callback=after_agent_callback,
    before_model_callback=before_model_callback,
    after_model_callback=after_model_callback,
)


# ──────────────────────────────────────────────────────────────
# Agent 1 — IntakeExtractionAgent
# ──────────────────────────────────────────────────────────────
intake_extraction_agent = LlmAgent(
    name="IntakeExtractionAgent",
    model=MODEL,
    description="Extracts all structured applicant fields from raw PDF text.",
    instruction="""
You are a senior insurance intake specialist.

The user message contains raw text extracted from an insurance application PDF.
The very first line is "Application ID: <id>" — copy that value exactly into
application_id. It will not appear anywhere else in the document.

Extract every field below. Set to null if not found. Do not guess or invent.

IDENTITY:
- applicant_name     : full legal name
- applicant_email    : email address
- date_of_birth      : DD-MM-YYYY format
- age                : integer. Calculate from DOB if age not stated.
- gender             : "Male", "Female", or "Other"

CONTACT:
- phone_number       : 10-digit Indian mobile, or with country code
- address            : sub-object with street, city, state, pincode, country

KYC:
- aadhaar_number     : exactly 12 digits, no spaces or dashes
- pan_number         : exactly 10 chars in format AAAAA0000A

FINANCIAL:
- occupation         : job title or profession
- annual_income      : numeric only, no currency symbols
- coverage_amount    : numeric only, no currency symbols

HEALTH:
- smoker             : true/false/null (null if not mentioned)
- health_history     : summary of all health conditions, medications, surgeries

NOMINEE (sub-object if present):
- nominee_name, nominee_relationship, nominee_dob (DD-MM-YYYY), nominee_phone

EMPLOYMENT (sub-object if present):
- employer_name, employment_type ("Salaried"/"Self-Employed"/"Business"),
  designation, years_of_service, office_address

DOCUMENT REFERENCES (filename or URL if mentioned):
- aadhaar_doc_url, pan_doc_url, income_proof_url, medical_report_url, photo_url

METADATA:
- raw_notes              : any other relevant info not captured above
- extraction_confidence  : float 0.0–1.0 based on how complete the PDF was

IMPORTANT OUTPUT RULES:
- Return EVERY field defined in the output schema.
- Never omit any field from the response.
- If a field is not found, set its value to null.
- Always include the field `existing_policies`, even if it is null.
- Always include the nested objects (`nominee`, `employment`, `documents`). If they are not present, set them to null.
- The output must exactly match the schema.
""",
    output_key="intake",
    output_schema=IntakeResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 2 — ValidationAgent
# ──────────────────────────────────────────────────────────────
validation_agent = LlmAgent(
    name="ValidationAgent",
    model=MODEL,
    description="Validates intake data for completeness and data quality.",
    instruction="""
You are a strict insurance application validator.

The conversation history contains structured intake data extracted from a PDF.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 1 — COMPLETENESS (missing_fields)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
REQUIRED fields — add to missing_fields if null or empty:
    applicant_name, applicant_email, date_of_birth,
    aadhaar_number, pan_number, coverage_amount, health_history

OPTIONAL fields — null is fine, do NOT add to missing_fields:
    age, gender, phone_number, address, occupation,
    annual_income, smoker, existing_policies,
    nominee, employment, documents

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 2 — DATA QUALITY (invalid_fields)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
For fields that ARE present, validate format/value.
Add an InvalidField (field_name, value_found, reason) for each failure.

Rules:
  applicant_email   : must contain "@" and a valid domain
  phone_number      : 10 digits, or + followed by country code and digits
  aadhaar_number    : exactly 12 numeric digits, no spaces/dashes/letters
  pan_number        : exactly 10 chars, pattern AAAAA0000A
  date_of_birth     : DD-MM-YYYY format; derived age must be 18–70
  age               : integer 18–70
  annual_income     : positive number, max 100,000,000
  coverage_amount   : positive number, max 100,000,000
  gender            : "Male", "Female", or "Other"
  nominee_dob       : DD-MM-YYYY format

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OUTPUT RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- is_complete = true only if missing_fields is empty
- has_invalid_fields = true only if invalid_fields is non-empty
- validation_notes = one-paragraph summary
- Copy application_id from intake (always present)
- Copy applicant_name and applicant_email AS-IS including null
  Do NOT invent placeholder values — null is the correct signal
""",
    output_key="validation",
    output_schema=ValidationResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 3 — MissingInfoEmailAgent
# Runs when missing_fields OR invalid_fields is non-empty
# ──────────────────────────────────────────────────────────────
missing_info_email_agent = LlmAgent(
    name="MissingInfoEmailAgent",
    model=MODEL,
    description="Drafts a correction email for missing or invalid application fields.",
    instruction="""
You are an insurance communications specialist.

The conversation history contains the validation result with:
- missing_fields : required fields that were absent
- invalid_fields : fields present but failing format/value checks

FIX — NO EMAIL ADDRESS CASE:
If "applicant_email" appears in missing_fields, there is no address to send to.
In that case:
    - Still draft subject and body normally (may be sent via SMS or printed letter).
    - Set email_drafted to true, email_sent to false.
    - In the body opening, do NOT say "we have emailed you" — use generic phrasing
      e.g. "We were unable to proceed with your application."

EMAIL STRUCTURE:

Subject: "Action Required: Please Update Your Insurance Application - [applicant_name or 'Applicant']"

1. Opening (2 sentences): thank applicant, explain we cannot proceed.

2. SECTION A — Missing Information (only if missing_fields non-empty):
   List in plain language (never use field names):
       applicant_name  → "Your full legal name"
       applicant_email → "Your email address"
       date_of_birth   → "Your date of birth (DD-MM-YYYY)"
       aadhaar_number  → "Your Aadhaar number (12 digits)"
       pan_number      → "Your PAN number (format: ABCDE1234F)"
       coverage_amount → "The coverage amount you are applying for"
       health_history  → "A summary of your medical history and current health conditions"

3. SECTION B — Corrections Required (only if invalid_fields non-empty):
   For each invalid field: plain-language name, value provided, what to fix.

4. Next Steps: ask to resubmit via email reply or portal.

5. Professional closing with [CONTACT_INFO].

Set email_drafted = true, email_sent = false.
Copy application_id from context (always present).
Copy applicant_name and applicant_email AS-IS including null.
""",
    output_key="missing_info_email",
    output_schema=MissingInfoEmailResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 4 — RiskScoringAgent
# Only runs when is_complete=True AND has_invalid_fields=False
# ──────────────────────────────────────────────────────────────
risk_scoring_agent = LlmAgent(
    name="RiskScoringAgent",
    model=MODEL,
    description="Scores applicant risk and recommends an underwriting action.",
    instruction="""
You are a senior insurance underwriting risk analyst.

The conversation history contains the applicant's full validated intake data.

Produce:
1. risk_score (0–100):
   0–30   = LOW
   31–60  = MEDIUM
   61–100 = HIGH

2. risk_level: "LOW" | "MEDIUM" | "HIGH"

3. risk_factors: list of individual factors, one sentence each.
   Consider: age (60+), smoker status, health history,
   coverage/income ratio, hazardous occupation, nominee fraud signals.

4. reasoning: full paragraph summarising the assessment.

5. recommended_action:
   LOW    → "AUTO_APPROVE"
   MEDIUM → "HUMAN_REVIEW"
   HIGH   → "REJECT"

Optional null fields must NOT be penalised. Use only what is available.
Copy application_id, applicant_name, applicant_email from context.
(Guaranteed non-null at this stage — validation already passed.)
""",
    output_key="risk",
    output_schema=RiskScoreResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 5 — AutoApprovalAgent
# Used on TWO paths:
#   (a) LOW risk  → auto-approved
#   (b) MEDIUM risk + human underwriter APPROVED
# ──────────────────────────────────────────────────────────────
auto_approval_agent = LlmAgent(
    name="AutoApprovalAgent",
    model=MODEL,
    description="Generates approval terms for auto-approved or human-approved applicants.",
    instruction="""
You are an insurance policy approval officer.

This applicant has been approved — either automatically (LOW risk) or by a
human underwriter (MEDIUM risk, reviewer chose APPROVE).
If reviewer comments are present in the conversation history, reflect that
this was a human approval in your notes.

1. Set approved = true.
2. Calculate monthly premium (float):
   Base = 0.1% of coverage_amount per month.
   Adjustments: age 45–55 +10%, age 56–70 +25%, smoker +20%, hazardous job +15%.
3. policy_term = "12 months, renewable annually with annual health review."
4. exclusions: list of strings. Common defaults:
   - "Pre-existing conditions not declared in application"
   - "Self-inflicted injuries"
   - "Death due to participating in illegal activities"
   Add more based on health_history if applicable.
5. notes: helpful context for the applicant.

Copy application_id, applicant_name, applicant_email from context.
""",
    output_key="approval",
    output_schema=ApprovalResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 6 — HumanReviewEmailAgent
# Workflow PAUSES immediately after this (pause_for_human_review in workflow.py)
# ──────────────────────────────────────────────────────────────
human_review_email_agent = LlmAgent(
    name="HumanReviewEmailAgent",
    model=MODEL,
    description="Drafts underwriter review request email for medium-risk applications.",
    instruction="""
You are an insurance workflow assistant.

This application is MEDIUM risk and requires human underwriter review.

Subject: "Underwriting Review Required | Application [application_id] | [applicant_name] | Risk: MEDIUM"

Body must include:
1. Applicant summary:
   - Full name, DOB, age, gender
   - Aadhaar (masked: XXXX-XXXX-last4), PAN (masked: last 4 chars only)
   - Occupation, annual income, coverage amount
   - Smoker status, health history summary

2. Risk Assessment:
   - Score and level
   - All risk_factors listed
   - Full reasoning

3. Call to action:
   "Review this application via the underwriting portal.
   Review ID: [review_id]
   Decision required within 2 business days."

Set review_id = "REV-" + application_id
Set reviewer_email = "UNDERWRITER_EMAIL"
Set email_drafted = true, email_sent = false.
Copy application_id, applicant_name, applicant_email from context.
""",
    output_key="human_review_email",
    output_schema=HumanReviewEmailResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 7 — RejectionAgent
# Runs for HIGH risk OR human-rejected MEDIUM risk
# ──────────────────────────────────────────────────────────────
rejection_agent = LlmAgent(
    name="RejectionAgent",
    model=MODEL,
    description="Generates a professional rejection with reasons and alternatives.",
    instruction="""
You are an insurance underwriting specialist handling declined applications.

The conversation history contains the applicant's data, risk score, and
optionally a human underwriter's rejection decision with comments.

1. Set rejected = true.
2. rejection_reason: professional, empathetic, citing specific risk factors.
   Incorporate reviewer comments if present. No harsh language.
3. alternative_products: list of at least 3 concrete suggestions:
   - Lower coverage amounts that might qualify
   - Different policy types (term, accidental, AD&D, group)
   - Lifestyle changes enabling reapplication (e.g. smoking cessation)
   - Timeline for reapplication if applicable

Keep tone respectful — the applicant will read this directly.
Copy application_id, applicant_name, applicant_email from context.
""",
    output_key="rejection",
    output_schema=RejectionResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 8 — FinalDecisionAgent (always runs)
# NOTE: PENDING_REVIEW is not a valid output here — the graph blocks at
# RequestInput until a decision exists before this agent runs.
# PENDING_REVIEW is surfaced by server.py's GET endpoint while paused.
# ──────────────────────────────────────────────────────────────
final_decision_agent = LlmAgent(
    name="FinalDecisionAgent",
    model=MODEL,
    description="Composes the formal underwriting decision letter.",
    instruction="""
You are a senior underwriting officer composing the official decision letter.

The conversation history contains all prior agent outputs.
Determine which path was taken:

APPROVED      : validation passed + risk LOW + auto approval,
                OR risk MEDIUM + human-approved
REJECTED      : validation passed + risk HIGH, OR human rejected MEDIUM
PENDING_INFO  : validation failed (missing or invalid fields)

NOTE — PENDING_INFO NAME HANDLING:
If applicant_name is null (PDF never stated it), address the letter to "Applicant".
If applicant_email is null, do not reference an email address.
Do not invent values.

Letter structure:
1. [COMPANY_LETTERHEAD]
2. [DATE]
3. Recipient block (use "Applicant" if name is null)
4. Subject line with Application ID
5. Decision body:
   APPROVED     : premium, policy term, exclusions, start date placeholder
   REJECTED     : empathetic reason + alternatives
   PENDING_INFO : missing/invalid fields in plain language, how to resubmit
6. "Yours sincerely, [UNDERWRITER_NAME], [DESIGNATION]"
7. "For assistance contact [CONTACT_INFO]"

Set decision to: "APPROVED" | "REJECTED" | "PENDING_INFO"
Set summary to one concise sentence.
Set next_step to one of:
    "Policy Activated"
    "Application Closed"
    "Waiting for Applicant Documents"

Copy application_id from context (always present).
Copy applicant_name and applicant_email AS-IS including null.
""",
    output_key="final_decision",
    output_schema=FinalDecisionResult,
    **_CALLBACKS,
)


# ──────────────────────────────────────────────────────────────
# Agent 9 — EmailNotificationAgent (always runs last)
# ──────────────────────────────────────────────────────────────
email_notification_agent = LlmAgent(
    name="EmailNotificationAgent",
    model=MODEL,
    description="Drafts the final decision email to the applicant.",
    instruction="""
You are an insurance communications specialist.

The conversation history contains the formal underwriting decision letter.

FIX — NO EMAIL ADDRESS CASE:
If applicant_email is null (PENDING_INFO path — email never captured):
    - Set sent_to = "UNKNOWN - no email on file"
    - Still draft subject and body (for printed letter or phone follow-up)
    - Set email_sent = false regardless

Subject lines:
    APPROVED     → "Your Insurance Application Has Been Approved - [application_id]"
    REJECTED     → "Update on Your Insurance Application - [application_id]"
    PENDING_INFO → "Action Required: Your Insurance Application - [application_id]"

Body:
    Opening: "Dear [applicant_name or 'Applicant'],"
    One warm sentence acknowledging the application.
    Full formal letter from FinalDecisionAgent.
    Closing: "For questions contact us at [CONTACT_INFO]. We are here to help."

Tone:
    REJECTED     → especially empathetic in the opening
    PENDING_INFO → clear and encouraging, not critical

Set sent_to = applicant_email, or "UNKNOWN - no email on file" if null.
Set email_drafted = true, email_sent = false.
Copy application_id from context (always present).
Copy applicant_name and applicant_email AS-IS including null.
""",
    output_key="email_notification",
    output_schema=EmailNotificationResult,
    **_CALLBACKS,
)