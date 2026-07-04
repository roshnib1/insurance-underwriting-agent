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


async def main():

    runner = InMemoryRunner(
        agent=root_agent,
        app_name=APP_NAME,
    )

    user_id = "demo-user"

    session = await runner.session_service.create_session(
        app_name=APP_NAME,
        user_id=user_id,
    )

    print("\n=== Insurance Underwriting Workflow ===")
    print("Paste PDF path OR raw text:\n")

    user_input = input("Input: ").strip().strip('"')

    pdf_text = ""

    # -------------------------
    # CASE 1: PDF FILE PATH
    # -------------------------
    if os.path.exists(user_input) and user_input.lower().endswith(".pdf"):
        with open(user_input, "rb") as f:
            file_bytes = f.read()

        pdf_text = extract_text_from_pdf(file_bytes)
        print("\n📄 PDF extracted successfully!")

    # -------------------------
    # CASE 2: RAW TEXT
    # -------------------------
    else:
        pdf_text = user_input

    if not pdf_text.strip():
        print("❌ No input detected.")
        return

    # -------------------------
    # FIX: inject Application ID
    #
    # IntakeExtractionAgent's instructions say the first line of the text
    # will be "Application ID: <id>" and it copies that value verbatim into
    # application_id. server.py already does this before running the graph;
    # main.py (the CLI test runner) was never doing it, so application_id —
    # which is REQUIRED with no default in every schema — had nothing to
    # extract from and every agent output would fail Pydantic validation.
    # -------------------------
    application_id = str(uuid.uuid4())
    full_text = f"Application ID: {application_id}\n\n{pdf_text}"

    print(f"🆔 Generated Application ID: {application_id}\n")

    # Debug (IMPORTANT)
    print("\n===== INPUT SENT TO AGENT =====")
    print(full_text[:1000])
    print("================================\n")

    message = types.Content(
        role="user",
        parts=[types.Part(text=full_text)],
    )

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session.id,
        new_message=message,
    ):
        if event.content:
            print(f"\n[{event.author}]")
            for part in event.content.parts:
                if part.text:
                    print(part.text)


if __name__ == "__main__":
    asyncio.run(main())