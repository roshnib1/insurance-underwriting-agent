import requests
import streamlit as st

API_URL = "http://localhost:8000"

st.set_page_config(
    page_title="Insurance Underwriting",
    page_icon="📄",
    layout="wide",
)

st.title("🏥 Insurance Underwriting System")

uploaded_file = st.file_uploader(
    "Upload Insurance Application PDF",
    type=["pdf"],
)

if uploaded_file is not None:
    st.success(f"Uploaded: {uploaded_file.name}")

    if st.button("Process Application"):
        with st.spinner("Processing..."):

            files = {
                "file": (
                    uploaded_file.name,
                    uploaded_file.getvalue(),
                    "application/pdf",
                )
            }

            response = requests.post(
                f"{API_URL}/applications",
                files=files,
            )

        if response.status_code == 200:

            data = response.json()

            st.success("Application Processed Successfully")

            st.subheader("Application ID")
            st.code(data["application_id"])

            st.subheader("Status")
            st.info(data["status"])

            if data.get("pending_review"):
                st.warning("Manual Underwriter Review Required")

                st.json(data["pending_review"])

            st.subheader("Workflow Steps")

            for step in data["steps"]:
                with st.expander(step["agent"]):
                    st.write(step["output"])

            if data.get("final_letter"):
                st.subheader("Final Decision")
                st.write(data["final_letter"])

        else:
            st.error(response.text)