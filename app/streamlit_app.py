"""
streamlit_app.py
----------------
Phase 4: Streamlit chat interface for the Illinois Government
Document Intelligence RAG system.

Run: py -3.11 -m streamlit run app/streamlit_app.py
"""

import sys
from pathlib import Path
import streamlit as st

# Allow imports from project root
sys.path.insert(0, str(Path(__file__).parent.parent))
from rag.query import query

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Illinois Gov Intelligence",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Styling ────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap');

:root {
    --ink:        #1a1a2e;
    --paper:      #f5f0e8;
    --gold:       #c8922a;
    --gold-light: #e8b84b;
    --red:        #8b1a1a;
    --muted:      #6b6b7a;
    --border:     #d4c9b0;
    --card-bg:    #fffdf7;
}

html, body, [data-testid="stAppViewContainer"] {
    background-color: var(--paper) !important;
    font-family: 'DM Sans', sans-serif;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background-color: var(--ink) !important;
    border-right: 3px solid var(--gold) !important;
}
[data-testid="stSidebar"] * { color: #e8e0d0 !important; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
    color: var(--gold-light) !important;
    font-family: 'DM Serif Display', serif !important;
}
[data-testid="stSidebar"] .stButton button {
    background: transparent !important;
    border: 1px solid #4a4a6a !important;
    color: #c0b8a8 !important;
    text-align: left !important;
    width: 100% !important;
    font-size: 0.82rem !important;
    padding: 6px 10px !important;
    border-radius: 4px !important;
    transition: all 0.2s !important;
}
[data-testid="stSidebar"] .stButton button:hover {
    border-color: var(--gold) !important;
    color: var(--gold-light) !important;
    background: rgba(200, 146, 42, 0.08) !important;
}

/* Main header */
.main-header {
    font-family: 'DM Serif Display', serif;
    font-size: 2.2rem;
    color: var(--ink);
    letter-spacing: -0.5px;
    line-height: 1.1;
    margin-bottom: 0.2rem;
}
.main-subheader {
    font-size: 0.9rem;
    color: var(--muted);
    font-weight: 300;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    margin-bottom: 1.5rem;
    border-bottom: 1px solid var(--border);
    padding-bottom: 1rem;
}

/* Chat messages */
.user-bubble {
    background: var(--ink);
    color: #f0ead8;
    border-radius: 16px 16px 4px 16px;
    padding: 12px 18px;
    margin: 8px 0 8px 15%;
    font-size: 0.95rem;
    line-height: 1.6;
    box-shadow: 0 2px 8px rgba(26,26,46,0.15);
}
.assistant-bubble {
    background: var(--card-bg);
    color: var(--ink);
    border-radius: 16px 16px 16px 4px;
    padding: 16px 20px;
    margin: 8px 15% 8px 0;
    font-size: 0.95rem;
    line-height: 1.7;
    border: 1px solid var(--border);
    box-shadow: 0 2px 8px rgba(0,0,0,0.05);
}
.assistant-bubble h1, .assistant-bubble h2, .assistant-bubble h3 {
    font-family: 'DM Serif Display', serif;
    color: var(--ink);
}
.assistant-bubble strong { color: var(--red); }
.assistant-bubble code {
    background: #ede8df;
    padding: 1px 5px;
    border-radius: 3px;
    font-family: 'DM Mono', monospace;
    font-size: 0.85em;
}

/* Sources */
.sources-container {
    margin: 10px 15% 16px 0;
    background: #f0ebe0;
    border: 1px solid var(--border);
    border-left: 3px solid var(--gold);
    border-radius: 0 8px 8px 0;
    padding: 10px 14px;
}
.sources-header {
    font-size: 0.72rem;
    font-weight: 500;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--gold);
    margin-bottom: 6px;
    font-family: 'DM Mono', monospace;
}
.source-item {
    font-size: 0.8rem;
    color: var(--muted);
    padding: 3px 0;
    display: flex;
    align-items: baseline;
    gap: 6px;
}
.source-item a {
    color: var(--red);
    text-decoration: none;
    font-weight: 500;
}
.source-item a:hover { text-decoration: underline; }
.source-agency {
    font-family: 'DM Mono', monospace;
    font-size: 0.7rem;
    background: var(--ink);
    color: var(--gold-light);
    padding: 1px 5px;
    border-radius: 3px;
    white-space: nowrap;
}

/* Input area */
.stTextInput input, [data-testid="stChatInput"] textarea {
    background: white !important;
    border: 2px solid var(--border) !important;
    border-radius: 8px !important;
    font-family: 'DM Sans', sans-serif !important;
    color: var(--ink) !important;
    transition: border-color 0.2s !important;
}
.stTextInput input:focus, [data-testid="stChatInput"] textarea:focus {
    border-color: var(--gold) !important;
    box-shadow: 0 0 0 2px rgba(200,146,42,0.15) !important;
}

/* Welcome card */
.welcome-card {
    background: var(--card-bg);
    border: 1px solid var(--border);
    border-top: 3px solid var(--gold);
    border-radius: 8px;
    padding: 24px 28px;
    margin: 16px 0;
}
.welcome-card h3 {
    font-family: 'DM Serif Display', serif;
    color: var(--ink);
    margin-bottom: 12px;
}
.corpus-stat {
    display: inline-block;
    background: var(--ink);
    color: var(--gold-light);
    font-family: 'DM Mono', monospace;
    font-size: 0.78rem;
    padding: 3px 10px;
    border-radius: 4px;
    margin: 3px 4px 3px 0;
}

/* Spinner */
.stSpinner { color: var(--gold) !important; }

/* Hide streamlit branding */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
</style>
""", unsafe_allow_html=True)


# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🏛️ IL Gov Intelligence")
    st.markdown("---")

    st.markdown("**Corpus**")
    agencies = {
        "CGFA": "12 monthly briefings",
        "Chicago IG": "15 audit reports",
        "OEIG": "5 annual/HEM reports",
        "OEIG / EEC": "4 investigations",
        "LAC": "4 audit reviews",
        "Auditor General": "4 reports",
    }
    for agency, desc in agencies.items():
        st.markdown(f"<small>• **{agency}** — {desc}</small>", unsafe_allow_html=True)

    st.markdown("---")
    st.markdown("**Try asking:**")

    example_questions = [
        "What PPP fraud did OEIG investigate?",
        "What did Chicago IG find about CPD?",
        "What is Illinois revenue outlook for FY2026?",
        "What did the LAC find at Dept of Human Services?",
        "What are CGFA's concerns about corporate income tax?",
        "What did the Chicago IG say about 311 service requests?",
        "What hiring violations did OEIG find?",
        "What are Illinois pension funding concerns?",
    ]

    for q in example_questions:
        if st.button(q, key=f"ex_{q[:20]}"):
            st.session_state.pending_question = q

    st.markdown("---")
    if st.button("🗑️ Clear conversation"):
        st.session_state.messages = []
        st.rerun()

    st.markdown(
        "<small style='opacity:0.5'>44 docs · 828 chunks · Qdrant + Claude</small>",
        unsafe_allow_html=True
    )


# ── Main area ──────────────────────────────────────────────────────────────────
st.markdown('<div class="main-header">Illinois Government<br>Document Intelligence</div>', unsafe_allow_html=True)
st.markdown('<div class="main-subheader">RAG-powered analysis of IL state & Chicago city government documents</div>', unsafe_allow_html=True)

# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None

# Welcome card (only shown when no messages)
if not st.session_state.messages:
    st.markdown("""
    <div class="welcome-card">
        <h3>Ask anything about Illinois government documents</h3>
        <p style="color: #6b6b7a; font-size: 0.9rem; margin-bottom: 14px;">
            This system searches across 44 real government documents and generates
            grounded answers with source citations. It only uses what's in the corpus —
            no hallucinations, no outside knowledge.
        </p>
        <div>
            <span class="corpus-stat">CGFA Monthly Briefings</span>
            <span class="corpus-stat">Chicago OIG Audits</span>
            <span class="corpus-stat">OEIG Investigations</span>
            <span class="corpus-stat">LAC Audit Reviews</span>
            <span class="corpus-stat">IL Auditor General</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

# Render chat history
for msg in st.session_state.messages:
    if msg["role"] == "user":
        st.markdown(f'<div class="user-bubble">{msg["content"]}</div>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="assistant-bubble">{msg["content"]}</div>', unsafe_allow_html=True)
        if msg.get("sources"):
            sources_html = '<div class="sources-container"><div class="sources-header">📎 Sources</div>'
            for s in msg["sources"]:
                title = s["title"][:70] + "..." if len(s["title"]) > 70 else s["title"]
                sources_html += f'''
                <div class="source-item">
                    <span class="source-agency">{s["agency"]}</span>
                    <a href="{s["url"]}" target="_blank">{title}</a>
                </div>'''
            sources_html += '</div>'
            st.markdown(sources_html, unsafe_allow_html=True)

# Handle input — either from chat input or sidebar button
user_input = st.chat_input("Ask about Illinois government documents...")

# Check for sidebar button click
if st.session_state.pending_question:
    user_input = st.session_state.pending_question
    st.session_state.pending_question = None

if user_input:
    # Add user message
    st.session_state.messages.append({"role": "user", "content": user_input})
    st.markdown(f'<div class="user-bubble">{user_input}</div>', unsafe_allow_html=True)

    # Query RAG system
    with st.spinner("Searching documents..."):
        try:
            result = query(user_input)
            answer = result["answer"]
            sources = result["sources"]
        except Exception as e:
            answer = f"Error querying the system: {e}"
            sources = []

    # Render answer
    st.markdown(f'<div class="assistant-bubble">{answer}</div>', unsafe_allow_html=True)

    # Render sources
    if sources:
        sources_html = '<div class="sources-container"><div class="sources-header">📎 Sources</div>'
        for s in sources:
            title = s["title"][:70] + "..." if len(s["title"]) > 70 else s["title"]
            sources_html += f'''
            <div class="source-item">
                <span class="source-agency">{s["agency"]}</span>
                <a href="{s["url"]}" target="_blank">{title}</a>
            </div>'''
        sources_html += '</div>'
        st.markdown(sources_html, unsafe_allow_html=True)

    # Save to history
    st.session_state.messages.append({
        "role":    "assistant",
        "content": answer,
        "sources": sources,
    })
