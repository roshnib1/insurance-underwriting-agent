import streamlit as st
import asyncio

from main import run_workflow

st.set_page_config(
    page_title="Insurance Underwriting",
    page_icon="🏥",
    layout="wide"
)

st.title("🏥 Insurance Underwriting System")

uploaded_pdf = st.file_uploader(
    "Upload Insurance Application PDF",
    type=["pdf"]
)

if uploaded_pdf and st.button("Run Workflow"):

    with st.spinner("Running underwriting workflow..."):

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        results = loop.run_until_complete(
            run_workflow(pdf_bytes=uploaded_pdf.read())
        )

    st.success("Workflow Completed!")

    st.divider()

    for result in results:
        with st.expander(f"🧠 {result['agent']}"):
            st.json(result["output"])