import os
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")

st.set_page_config(
    page_title="Regulatory RAG Assistant",
    page_icon="⚖️",
    layout="wide"
)


def api_get(endpoint, params=None):
    response = requests.get(
        f"{API_URL}{endpoint}",
        params=params,
        timeout=30
    )
    response.raise_for_status()
    return response.json()


def api_post(endpoint, payload):
    response = requests.post(
        f"{API_URL}{endpoint}",
        json=payload,
        timeout=300
    )
    response.raise_for_status()
    return response.json()


def extract_records(payload):
    """Extract a list of records from an API response."""
    if isinstance(payload, list):
        return payload

    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, list):
                return value

    return []


st.title("⚖️ Regulatory RAG Assistant")
st.caption("RBI and SEBI regulatory research and internal policy impact screening")

# API health
with st.sidebar:
    st.header("System Status")

    try:
        health = api_get("/health")
        st.success(f"API: {health.get('status', 'Connected')}")
        st.success(f"Database: {health.get('database', 'Connected')}")
    except requests.RequestException as error:
        st.error("API unavailable")
        st.caption(str(error))
        st.info("Start the FastAPI server on port 8000.")
        st.stop()

    st.divider()
    st.caption("Backend: FastAPI")
    st.caption("Database: SQLite")
    st.caption("LLM: Ollama")


tab_ask, tab_documents, tab_impacts, tab_lifecycle = st.tabs([
    "Ask a Question",
    "Regulatory Documents",
    "Policy Impact Screening",
    "Lifecycle Events"
])


# --------------------------------------------------
# TAB 1: Ask a regulatory question
# --------------------------------------------------
with tab_ask:
    st.subheader("Regulatory Research")

    question = st.text_area(
        "Enter your regulatory question",
        placeholder="Example: What are the board's responsibilities under RBI regulations?",
        height=120
    )

    if st.button("Generate Answer", type="primary"):
        if len(question.strip()) < 3:
            st.warning("Please enter a longer question.")
        else:
            with st.spinner("Searching regulations and generating an answer..."):
                try:
                    result = api_post("/ask", {"question": question.strip()})

                    st.markdown("### Answer")
                    st.markdown(result.get("answer", "No answer returned."))

                    sources = result.get("sources", [])

                    st.markdown("### Sources")

                    if sources:
                        for source in sources:
                            with st.expander(
                                f"{source.get('reference', 'Source')} — "
                                f"{source.get('title', 'Untitled')}"
                            ):
                                st.write("Authority:", source.get("authority"))
                                st.write("Publication date:", source.get("publication_date"))
                                st.write("Document IDs:", source.get("document_ids"))
                                st.write("Chunk IDs:", source.get("chunk_ids"))

                                source_url = source.get("source_url")
                                if source_url:
                                    st.markdown(f"[Open official source]({source_url})")
                    else:
                        st.info("No source records were returned.")

                except requests.RequestException as error:
                    st.error(f"Could not generate an answer: {error}")


# --------------------------------------------------
# TAB 2: Regulatory documents
# --------------------------------------------------
with tab_documents:
    st.subheader("Regulatory Document Repository")

    authority = st.selectbox(
        "Filter by authority",
        ["All", "RBI", "SEBI", "INTERNAL"]
    )

    if st.button("Load Documents"):
        try:
            params = {"limit": 200, "offset": 0}

            if authority != "All":
                params["authority"] = authority

            payload = api_get("/documents", params)
            records = extract_records(payload)

            st.write(f"Records returned: {len(records)}")

            if records:
                st.dataframe(records, use_container_width=True)
            else:
                st.info("No documents found.")

        except requests.RequestException as error:
            st.error(f"Could not load documents: {error}")


# --------------------------------------------------
# TAB 3: Policy impact screening
# --------------------------------------------------
with tab_impacts:
    st.subheader("Internal Policy Impact Screening")

    st.caption(
        "These are semantic screening candidates, not confirmed legal impacts. "
        "Human review is required."
    )

    priority = st.selectbox(
        "Screening priority",
        ["All", "High", "Medium", "Low"]
    )

    review_status = st.selectbox(
        "Review status",
        ["All", "Pending Review", "Reviewed", "Accepted", "Rejected"]
    )

    if st.button("Load Policy Impact Candidates"):
        try:
            params = {"limit": 200, "offset": 0}

            if priority != "All":
                params["priority"] = priority

            if review_status != "All":
                params["review_status"] = review_status

            payload = api_get("/policy-impacts", params)
            records = extract_records(payload)

            st.write(f"Candidates returned: {len(records)}")

            if records:
                st.dataframe(records, use_container_width=True)
            else:
                st.info("No matching candidates found.")

        except requests.RequestException as error:
            st.error(f"Could not load policy impact candidates: {error}")


# --------------------------------------------------
# TAB 4: Lifecycle events
# --------------------------------------------------
with tab_lifecycle:
    st.subheader("Regulatory Lifecycle Tracking")

    lifecycle_status = st.selectbox(
        "Review status",
        ["All", "Pending", "Reviewed", "Accepted", "Rejected"]
    )

    if st.button("Load Lifecycle Events"):
        try:
            params = {"limit": 200, "offset": 0}

            if lifecycle_status != "All":
                params["review_status"] = lifecycle_status

            payload = api_get("/lifecycle-events", params)
            records = extract_records(payload)

            st.write(f"Events returned: {len(records)}")

            if records:
                st.dataframe(records, use_container_width=True)
            else:
                st.info("No lifecycle events found.")

        except requests.RequestException as error:
            st.error(f"Could not load lifecycle events: {error}")
