# """
# main.py

# CLI test runner for the underwriting workflow.

# FIX: application_id injection
#     IntakeExtractionAgent's instructions expect the first line of the text
#     to be "Application ID: <id>". server.py was already doing this.
#     main.py was not — so application_id (required, non-optional in every
#     schema) had nothing to extract, and every agent output would fail
#     Pydantic validation. Fixed: uuid4-based id injected before the graph runs.

# FIX: load_dotenv()
#     Was missing from main.py (server.py had it). Without it, no environment
#     variables (GEMINI_API_KEY etc.) were loaded into the process, causing:
#         ValueError: Missing Gemini API key. Set GEMINI_API_KEY or GOOGLE_API_KEY.
# """

# import asyncio
# import os
# import uuid

# from dotenv import load_dotenv
# from google.adk.runners import InMemoryRunner
# from google.genai import types

# from workflow import root_agent
# from utils.pdf_extractor import extract_text_from_pdf

# load_dotenv()   # FIX: must be called before any ADK/Gemini code runs

# APP_NAME = "underwriting_app"

# async def main():
#     runner = InMemoryRunner(
#         agent=root_agent,
#         app_name=APP_NAME,
#     )

#     user_id = "demo-user"

#     session = await runner.session_service.create_session(
#         app_name=APP_NAME,
#         user_id=user_id,
#     )

#     print("\n=== Insurance Underwriting Workflow ===")
#     print("Paste a PDF file path OR raw application text:\n")

#     user_input = input("Input: ").strip().strip('"')

#     pdf_text = ""

#     # Case 1: PDF file path
#     if os.path.exists(user_input) and user_input.lower().endswith(".pdf"):
#         with open(user_input, "rb") as f:
#             file_bytes = f.read()
#         pdf_text = extract_text_from_pdf(file_bytes)
#         print("\n📄 PDF extracted successfully.")

#     # Case 2: Raw text pasted directly
#     else:
#         pdf_text = user_input

#     if not pdf_text.strip():
#         print("❌ No input detected. Exiting.")
#         return

#     # FIX: inject Application ID as the very first line
#     application_id = str(uuid.uuid4())
#     full_text = f"Application ID: {application_id}\n\n{pdf_text}"

#     print(f"\n🆔 Application ID: {application_id}")
#     print("\n===== INPUT SENT TO WORKFLOW =====")
#     print(full_text[:1000])
#     print("==================================\n")

#     message = types.Content(
#         role="user",
#         parts=[types.Part(text=full_text)],
#     )

#     async for event in runner.run_async(
#         user_id=user_id,
#         session_id=session.id,
#         new_message=message,
#     ):
#         if event.content:
#             print(f"\n[{event.author}]")
#             for part in event.content.parts:
#                 if part.text:
#                     print(part.text)


# if __name__ == "__main__":
#     asyncio.run(main())



"""
main.py - Underwriting Workflow Runner (CLI + Streamlit compatible)
"""

import asyncio
import os
import uuid

from dotenv import load_dotenv
from google.adk.runners import InMemoryRunner
from google.genai import types

from workflow import root_agent
from utils.pdf_extractor import extract_text_from_pdf

load_dotenv()

APP_NAME = "underwriting_app"


# ─────────────────────────────
# Runner factory (IMPORTANT)
# ─────────────────────────────
def create_runner():
    return InMemoryRunner(
        agent=root_agent,
        app_name=APP_NAME,
    )


# ─────────────────────────────
# Workflow function (USED BY STREAMLIT)
# ─────────────────────────────
async def run_workflow(pdf_bytes=None, raw_text=None):
    runner = create_runner()

    user_id = "demo-user"

    session = await runner.session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id,
    )

    # Extract input
    if pdf_bytes:
        pdf_text = extract_text_from_pdf(pdf_bytes)
    else:
        pdf_text = raw_text or ""

    # Inject application ID
    application_id = str(uuid.uuid4())
    full_text = f"Application ID: {application_id}\n\n{pdf_text}"

    message = types.Content(
        role="user",
        parts=[types.Part(text=full_text)],
    )

    results = []

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=message,
    ):
        if event.content and event.content.parts:
            text = "\n".join(
                p.text for p in event.content.parts if p.text
            ).strip()

            if text:
                results.append({
                    "agent": event.author,
                    "output": text
                })

    return results


# ─────────────────────────────
# CLI MODE (optional)
# ─────────────────────────────
async def main():
    print("\n=== Insurance Underwriting Workflow ===")
    print("Paste PDF path OR raw text:\n")

    user_input = input("Input: ").strip().strip('"')

    pdf_text = ""

    if os.path.exists(user_input) and user_input.endswith(".pdf"):
        with open(user_input, "rb") as f:
            pdf_bytes = f.read()
        print("\n📄 PDF loaded successfully")
    else:
        pdf_bytes = None
        pdf_text = user_input

    results = await run_workflow(
        pdf_bytes=pdf_bytes,
        raw_text=pdf_text
    )

    print("\n===== RESULTS =====\n")

    for r in results:
        print(f"\n[{r['agent']}]")
        print(r["output"])


if __name__ == "__main__":
    asyncio.run(main())