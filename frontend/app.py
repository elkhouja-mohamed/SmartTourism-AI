"""Application Streamlit Smart Tourism AI avec authentification."""

import sys
from pathlib import Path

import streamlit as st

# Permet les imports `from frontend...` quel que soit le répertoire courant.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend import api_client
from frontend.views.agent_chat import render_agent_chat
from frontend.views.conversation_sidebar import render_conversation_sidebar
from frontend.views.dashboard import render_dashboard
from frontend.views.login import render_login
from frontend.views.signup import render_signup
from frontend.views.trip_planning import render_trip_planning
from frontend.views.user_space import render_user_space

st.set_page_config(
    page_title="Smart Tourism AI",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)

_CSS = """
<style>
    .stApp {
        background: linear-gradient(135deg, #f4fbfa 0%, #eef4ff 100%);
    }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0b3b3c 0%, #0f5132 100%);
    }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] div[data-testid="stCaptionContainer"] {
        color: #f1f5f9 !important;
    }
    [data-testid="stSidebar"] .stButton > button {
        background: rgba(255, 255, 255, 0.10);
        border: 1px solid rgba(255, 255, 255, 0.35);
        color: #ffffff;
        border-radius: 10px;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
        background: rgba(255, 255, 255, 0.20);
        border-color: #ffffff;
    }
    div[data-testid="stForm"] {
        background: #ffffff;
        border: 1px solid #dbe7e5;
        border-radius: 18px;
        padding: 1.6rem;
        box-shadow: 0 12px 30px rgba(15, 61, 62, 0.08);
    }
    .stButton > button[kind="primary"] {
        background: #0f766e;
        border-color: #0f766e;
        border-radius: 10px;
        font-weight: 600;
    }
    .stButton > button[kind="primary"]:hover {
        background: #0d5f59;
        border-color: #0d5f59;
    }
    h1, h2, h3 {
        color: #0f3d3e;
    }
    [data-testid="stChatMessage"] {
        background: rgba(255, 255, 255, 0.88);
        border: 1px solid rgba(15, 118, 110, 0.12);
        border-radius: 18px;
        box-shadow: 0 4px 14px rgba(15, 61, 62, 0.04);
        margin-bottom: 0.65rem;
        padding: 0.9rem 1.05rem;
    }
    .st-key-chat_welcome {
        background: linear-gradient(135deg, #ffffff 0%, #effaf7 100%);
        border-color: rgba(15, 118, 110, 0.18);
        border-radius: 18px;
    }
    /* Bulles de conversation */
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        background: linear-gradient(180deg, #ffffff 0%, #f8fdfc 100%);
        border: 1px solid rgba(15, 118, 110, 0.16);
        border-left: 4px solid #0f766e;
        box-shadow: 0 8px 24px rgba(15, 61, 62, 0.06);
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        background: linear-gradient(135deg, #0f766e 0%, #0e7490 100%);
        border: 1px solid transparent;
        color: #f8fafc;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p,
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) li,
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) span {
        color: #f8fafc;
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) a {
        color: #e0f2fe;
    }
    [data-testid="stChatMessage"] .stMarkdown p {
        line-height: 1.6;
    }
    /* En-tête et badges de réponse de l'agent */
    .agent-response-header {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.4rem;
        margin-bottom: 0.55rem;
    }
    .agent-chip {
        display: inline-flex;
        align-items: center;
        gap: 0.3rem;
        padding: 0.16rem 0.6rem;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.01em;
        line-height: 1.35;
    }
    .agent-chip-brand {
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        box-shadow: 0 2px 8px rgba(15, 118, 110, 0.25);
    }
    .agent-chip-brand {
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        box-shadow: 0 2px 8px rgba(15, 118, 110, 0.25);
    }
    /* Contenu structuré des réponses de l'agent */
    .resp-content {
        display: flex;
        flex-direction: column;
        gap: 0.7rem;
        line-height: 1.65;
        color: #1f3d3c;
    }
    .resp-content > :first-child {
        margin-top: 0;
    }
    .resp-content > :last-child {
        margin-bottom: 0;
    }
    .resp-title {
        margin: 0.2rem 0 0;
        font-size: 1.05rem;
        font-weight: 700;
        color: #0f3d3e;
        line-height: 1.35;
        padding-bottom: 0.35rem;
        border-bottom: 1px solid rgba(15, 118, 110, 0.14);
    }
    .resp-subtitle {
        margin: 0.35rem 0 0;
        font-size: 0.92rem;
        font-weight: 700;
        color: #0f5132;
        line-height: 1.4;
    }
    .resp-paragraph {
        margin: 0;
        color: #2b4a49;
    }
    .resp-list {
        margin: 0;
        padding-left: 1.25rem;
        display: flex;
        flex-direction: column;
        gap: 0.35rem;
    }
    .resp-list li {
        line-height: 1.55;
    }
    .resp-list li::marker {
        color: #0f766e;
    }
    .resp-bullet-label {
        color: #0f3d3e;
    }
    .resp-divider {
        border: none;
        border-top: 1px solid rgba(15, 118, 110, 0.14);
        margin: 0.2rem 0;
    }
    .resp-days {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        gap: 0.6rem;
    }
    .resp-day-card {
        border: 1px solid #dcefeb;
        border-radius: 14px;
        background: #fbfefd;
        padding: 0.7rem 0.8rem;
        box-shadow: 0 4px 14px rgba(15, 61, 62, 0.04);
    }
    .resp-day-header {
        margin-bottom: 0.45rem;
    }
    .resp-day-badge {
        display: inline-block;
        padding: 0.12rem 0.55rem;
        border-radius: 999px;
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.02em;
    }
    .resp-day-items {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 0.35rem;
    }
    .resp-day-item {
        display: flex;
        flex-direction: column;
        gap: 0.1rem;
        font-size: 0.84rem;
        line-height: 1.45;
    }
    .resp-label {
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.05em;
        text-transform: uppercase;
        color: #52706e;
    }
    .resp-value {
        color: #1f3d3c;
    }
    .resp-place {
        display: inline-block;
        margin: 0.1rem 0.25rem 0 0;
        padding: 0.1rem 0.5rem;
        border-radius: 999px;
        background: #ecfdf5;
        border: 1px solid rgba(15, 118, 110, 0.16);
        font-size: 0.8rem;
        font-weight: 600;
        color: #0f5132;
    }
    .resp-content a {
        color: #0f766e;
        font-weight: 600;
    }
    .resp-content code {
        background: #f1f5f9;
        border-radius: 6px;
        padding: 0.05rem 0.3rem;
        font-size: 0.86em;
    }
    /* Boutons et cadres interactifs (sources, détails) */
    button[data-testid="stPopoverButton"] {
        border-radius: 999px !important;
        border: 1px solid rgba(15, 118, 110, 0.28) !important;
        background: #f0fdfa !important;
        color: #0f5132 !important;
        font-size: 0.82rem !important;
        font-weight: 600 !important;
        min-height: 2rem !important;
        padding: 0.25rem 0.85rem !important;
        box-shadow: none !important;
    }
    button[data-testid="stPopoverButton"]:hover {
        background: #ccfbf1 !important;
        border-color: #0f766e !important;
        color: #0f3d3e !important;
    }
    [data-testid="stPopoverBody"] {
        max-width: 480px;
        border-radius: 14px;
        border: 1px solid rgba(15, 118, 110, 0.16);
        box-shadow: 0 18px 40px rgba(15, 61, 62, 0.16);
        padding: 0.9rem;
    }
    .sources-panel-title {
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.07em;
        text-transform: uppercase;
        color: #0f5132;
        margin-bottom: 0.5rem;
    }
    .source-card {
        display: flex;
        gap: 0.65rem;
        padding: 0.65rem 0.75rem;
        margin-bottom: 0.5rem;
        border: 1px solid #e2efec;
        border-radius: 12px;
        background: #fbfefd;
    }
    .source-card:last-child {
        margin-bottom: 0;
    }
    .source-index {
        flex: 0 0 auto;
        width: 1.45rem;
        height: 1.45rem;
        border-radius: 50%;
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        font-size: 0.72rem;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .source-body {
        min-width: 0;
        flex: 1;
    }
    .source-title {
        font-weight: 650;
        color: #0f3d3e;
        font-size: 0.9rem;
        line-height: 1.35;
    }
    .source-title a {
        color: #0f766e;
    }
    .source-category {
        display: inline-block;
        margin-left: 0.4rem;
        padding: 0.05rem 0.45rem;
        border-radius: 999px;
        background: #ecfdf5;
        color: #0f5132;
        font-size: 0.68rem;
        font-weight: 600;
        text-transform: capitalize;
        vertical-align: middle;
    }
    .source-meta {
        color: #52706e;
        font-size: 0.78rem;
        line-height: 1.45;
        margin-top: 0.15rem;
    }
    .source-links {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: 0.4rem;
    }
    .source-links a {
        display: inline-block;
        padding: 0.12rem 0.5rem;
        border-radius: 999px;
        background: #ecfdf5;
        border: 1px solid rgba(15, 118, 110, 0.16);
        color: #0f766e;
        font-size: 0.75rem;
        font-weight: 600;
        text-decoration: none;
    }
    .source-links a:hover {
        background: #ccfbf1;
        text-decoration: none;
    }
    .details-panel {
        font-size: 0.82rem;
    }
    .detail-entities {
        display: flex;
        flex-wrap: wrap;
        gap: 0.35rem;
        margin: 0.5rem 0 0.2rem;
    }
    .detail-chip {
        padding: 0.12rem 0.5rem;
        border-radius: 999px;
        background: #f1f5f9;
        color: #334155;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .detail-subtitle {
        margin-top: 0.65rem;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #0f5132;
    }
    .details-steps {
        list-style: none;
        margin: 0.35rem 0 0;
        padding: 0;
    }
    .details-steps li {
        position: relative;
        padding-left: 1.05rem;
        margin-bottom: 0.3rem;
        color: #3f5f5d;
        line-height: 1.45;
    }
    .details-steps li::before {
        content: "";
        position: absolute;
        left: 0.15rem;
        top: 0.42rem;
        width: 0.42rem;
        height: 0.42rem;
        border-radius: 50%;
        background: #0f766e;
    }
    /* Page Planification */
    .planning-hero {
        position: relative;
        display: flex;
        align-items: flex-start;
        gap: 1.1rem;
        padding: 1.35rem 1.5rem;
        margin-bottom: 1.1rem;
        border-radius: 22px;
        background: linear-gradient(135deg, #0b3b3c 0%, #0f766e 55%, #0e7490 100%);
        color: #f0fdfa;
        box-shadow: 0 16px 40px rgba(15, 61, 62, 0.18);
        overflow: hidden;
    }
    .planning-hero::after {
        content: "";
        position: absolute;
        right: -60px;
        top: -80px;
        width: 240px;
        height: 240px;
        border-radius: 50%;
        background: rgba(255, 255, 255, 0.08);
    }
    .planning-hero-badge {
        flex: 0 0 auto;
        width: 3.2rem;
        height: 3.2rem;
        border-radius: 16px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.6rem;
        background: rgba(255, 255, 255, 0.16);
        border: 1px solid rgba(255, 255, 255, 0.25);
    }
    .planning-hero-text {
        position: relative;
        z-index: 1;
        min-width: 0;
    }
    .planning-hero-title {
        margin: 0 0 0.3rem !important;
        padding: 0 !important;
        font-size: 1.65rem !important;
        font-weight: 700 !important;
        line-height: 1.25;
        color: #ffffff !important;
    }
    .planning-hero-subtitle {
        margin: 0 0 0.75rem !important;
        max-width: 62ch;
        font-size: 0.96rem;
        line-height: 1.55;
        color: rgba(240, 253, 250, 0.9) !important;
    }
    .planning-hero-chips {
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
    }
    .planning-chip {
        display: inline-flex;
        align-items: center;
        padding: 0.18rem 0.65rem;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.14);
        border: 1px solid rgba(255, 255, 255, 0.24);
        color: #f0fdfa;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.01em;
    }
    .planning-form-step {
        display: flex;
        align-items: center;
        gap: 0.65rem;
        margin-bottom: 0.75rem;
    }
    .planning-form-step-title {
        font-size: 0.98rem;
        font-weight: 700;
        line-height: 1.3;
        color: #0f3d3e;
    }
    .planning-form-step-hint {
        font-size: 0.78rem;
        line-height: 1.35;
        color: #5b7a78;
    }
    .planning-step-number {
        flex: 0 0 auto;
        width: 1.75rem;
        height: 1.75rem;
        border-radius: 50%;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        font-size: 0.82rem;
        font-weight: 700;
        box-shadow: 0 4px 10px rgba(15, 118, 110, 0.25);
    }
    .planning-form-divider {
        height: 1px;
        margin: 1.05rem 0 0.95rem;
        background: linear-gradient(90deg, rgba(15, 118, 110, 0.22), rgba(15, 118, 110, 0));
    }
    .planning-how-title {
        margin: 1.4rem 0 0.7rem;
        font-size: 1rem;
        font-weight: 700;
        color: #0f3d3e;
    }
    .planning-steps-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        gap: 0.85rem;
    }
    .planning-step-card {
        padding: 1rem 1.05rem;
        border-radius: 16px;
        background: rgba(255, 255, 255, 0.86);
        border: 1px solid rgba(15, 118, 110, 0.14);
        box-shadow: 0 6px 18px rgba(15, 61, 62, 0.05);
    }
    .planning-step-card .planning-step-number {
        margin-bottom: 0.55rem;
    }
    .planning-step-title {
        margin-bottom: 0.25rem;
        font-size: 0.92rem;
        font-weight: 700;
        color: #0f3d3e;
    }
    .planning-step-text {
        margin: 0 !important;
        font-size: 0.82rem;
        line-height: 1.55;
        color: #4a6866;
    }
    .planning-section-divider {
        height: 1px;
        margin: 1.4rem 0 1.1rem;
        background: linear-gradient(90deg, rgba(15, 118, 110, 0.28), rgba(15, 118, 110, 0));
    }
    .planning-result-hero {
        padding: 1rem 1.2rem;
        border-radius: 18px;
        background: linear-gradient(135deg, #ffffff 0%, #effaf7 100%);
        border: 1px solid rgba(15, 118, 110, 0.16);
        box-shadow: 0 8px 24px rgba(15, 61, 62, 0.06);
    }
    .planning-result-title {
        margin: 0 0 0.45rem !important;
        padding: 0 !important;
        font-size: 1.35rem !important;
        font-weight: 700 !important;
        line-height: 1.3;
        color: #0f3d3e !important;
    }
    .planning-result-meta {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
    }
    .planning-meta-pill {
        display: inline-flex;
        align-items: center;
        padding: 0.15rem 0.6rem;
        border-radius: 999px;
        background: #ecfdf5;
        border: 1px solid rgba(15, 118, 110, 0.18);
        color: #0f5132;
        font-size: 0.75rem;
        font-weight: 600;
    }
    .planning-section-title {
        margin: 0.9rem 0 0.5rem;
        font-size: 0.9rem;
        font-weight: 700;
        color: #0f3d3e;
    }
    .planning-alternative {
        margin-bottom: 0.45rem;
        padding: 0.65rem 0.8rem;
        border-radius: 12px;
        background: #fffbeb;
        border: 1px solid #fde68a;
        color: #78350f;
        font-size: 0.86rem;
        line-height: 1.5;
    }
    /* Onglets */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.35rem;
        border-bottom: 1px solid rgba(15, 118, 110, 0.14);
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 10px 10px 0 0;
        padding: 0.55rem 0.9rem;
        font-weight: 600;
        color: #476a6a;
    }
    .stTabs [aria-selected="true"] {
        background: #f0fdfa;
        color: #0f5132 !important;
    }
    /* Itinéraire jour par jour */
    .itinerary-summary {
        margin-bottom: 0.85rem;
        padding: 0.9rem 1.1rem;
        border-radius: 16px;
        background: linear-gradient(135deg, #f0fdfa 0%, #eff6ff 100%);
        border: 1px solid rgba(15, 118, 110, 0.14);
    }
    .itinerary-summary-title {
        margin-bottom: 0.4rem;
        font-size: 1.05rem;
        font-weight: 700;
        color: #0f3d3e;
    }
    .itinerary-summary-meta {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
    }
    .itinerary-pill {
        display: inline-flex;
        padding: 0.15rem 0.6rem;
        border-radius: 999px;
        background: #ffffff;
        border: 1px solid rgba(15, 118, 110, 0.18);
        color: #0f5132;
        font-size: 0.74rem;
        font-weight: 600;
    }
    .itinerary-pill-muted {
        color: #52706e;
    }
    .itinerary-day {
        margin-bottom: 0.85rem;
        border-radius: 18px;
        background: #ffffff;
        border: 1px solid rgba(15, 118, 110, 0.14);
        border-left: 4px solid #0f766e;
        box-shadow: 0 8px 22px rgba(15, 61, 62, 0.05);
        overflow: hidden;
    }
    .itinerary-day-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
        padding: 0.75rem 1rem;
        background: linear-gradient(135deg, #f8fdfc 0%, #effaf7 100%);
        border-bottom: 1px solid rgba(15, 118, 110, 0.1);
    }
    .itinerary-day-badge {
        display: inline-flex;
        align-items: center;
        padding: 0.22rem 0.75rem;
        border-radius: 999px;
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        font-size: 0.8rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        box-shadow: 0 3px 10px rgba(15, 118, 110, 0.25);
    }
    .itinerary-day-count {
        font-size: 0.75rem;
        font-weight: 600;
        color: #52706e;
    }
    .itinerary-day-body {
        display: flex;
        flex-direction: column;
        gap: 0.7rem;
        padding: 0.9rem 1rem;
    }
    .itinerary-section-title,
    .itinerary-slot-label {
        margin-bottom: 0.35rem;
        font-size: 0.7rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #52706e;
    }
    .itinerary-places {
        display: flex;
        flex-direction: column;
        gap: 0.5rem;
    }
    .itinerary-slots {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 0.6rem;
    }
    .itinerary-slot {
        padding: 0.65rem 0.75rem;
        border-radius: 12px;
        background: #f8fdfc;
        border: 1px solid rgba(15, 118, 110, 0.1);
    }
    .itinerary-place {
        padding: 0.55rem 0.7rem;
        border-radius: 12px;
        background: #fbfefd;
        border: 1px solid #e2efec;
    }
    .itinerary-slot .itinerary-place {
        padding: 0;
        border: none;
        background: transparent;
    }
    .itinerary-place-head {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.4rem;
    }
    .itinerary-place-name {
        font-size: 0.9rem;
        font-weight: 650;
        line-height: 1.35;
        color: #0f3d3e;
    }
    .itinerary-category {
        display: inline-block;
        padding: 0.05rem 0.45rem;
        border-radius: 999px;
        background: #ecfdf5;
        color: #0f5132;
        font-size: 0.68rem;
        font-weight: 600;
        text-transform: capitalize;
    }
    .itinerary-meta {
        margin-top: 0.2rem;
        font-size: 0.78rem;
        line-height: 1.45;
        color: #52706e;
    }
    .itinerary-links {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: 0.35rem;
    }
    .itinerary-links a {
        display: inline-block;
        padding: 0.1rem 0.5rem;
        border-radius: 999px;
        background: #ecfdf5;
        border: 1px solid rgba(15, 118, 110, 0.16);
        color: #0f766e;
        font-size: 0.73rem;
        font-weight: 600;
        text-decoration: none;
    }
    .itinerary-links a:hover {
        background: #ccfbf1;
    }
    .itinerary-free {
        padding: 0.65rem 0.75rem;
        border-radius: 12px;
        background: #f8fafc;
        border: 1px dashed #cbd5e1;
        color: #64748b;
        font-size: 0.82rem;
        font-style: italic;
    }
    .itinerary-notes {
        padding: 0.45rem 0.65rem;
        border-radius: 10px;
        background: #fffbeb;
        border: 1px solid #fde68a;
        color: #92700c;
        font-size: 0.76rem;
    }
    /* Cartes de métriques (budget, tableau de bord) */
    [data-testid="stMetric"] {
        background: #ffffff;
        border: 1px solid #dbe7e5;
        border-radius: 14px;
        padding: 0.85rem 1rem;
        box-shadow: 0 6px 18px rgba(15, 61, 62, 0.05);
    }
    [data-testid="stMetricLabel"] {
        font-size: 0.78rem;
        font-weight: 600;
        color: #52706e;
    }
    [data-testid="stMetricValue"] {
        font-size: 1.35rem;
        font-weight: 700;
        color: #0f3d3e;
    }
    [data-testid="stExpander"] {
        border-radius: 14px;
        border-color: rgba(15, 118, 110, 0.14);
    }
    [data-testid="stAlert"] {
        border-radius: 12px;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.75rem;
            padding-right: 0.75rem;
        }
        [data-testid="stChatMessage"] {
            border-radius: 14px;
            padding: 0.75rem 0.85rem;
        }
        .planning-hero {
            padding: 1.05rem 1.1rem;
        }
        .planning-hero-badge {
            width: 2.6rem;
            height: 2.6rem;
            font-size: 1.3rem;
        }
        .planning-hero-title {
            font-size: 1.3rem !important;
        }
        .itinerary-day-body {
            padding: 0.75rem 0.8rem;
        }
    }
</style>
"""
st.markdown(_CSS, unsafe_allow_html=True)

for key, default in (
    ("auth_token", None),
    ("auth_user", None),
    ("auth_view", "login"),
    ("auth_notice", None),
    ("nav", "agent"),
    ("pending_nav", None),
    ("conversation_id", None),
    ("pending_prompt", None),
    ("retry_prompt", None),
    ("conversation_notice", None),
    ("conversation_error", None),
    ("last_plan", None),
    ("last_budget_estimate", None),
):
    st.session_state.setdefault(key, default)


def _clear_auth_state() -> None:
    st.session_state.pop("auth_token", None)
    st.session_state.pop("auth_user", None)
    st.session_state.pop("last_agent_result", None)
    st.session_state.pop("pending_nav", None)
    st.session_state["conversation_id"] = None
    st.session_state.pop("pending_prompt", None)
    st.session_state.pop("retry_prompt", None)
    st.session_state.pop("conversation_notice", None)
    st.session_state.pop("conversation_error", None)
    st.session_state.pop("last_plan", None)
    st.session_state.pop("last_budget_estimate", None)
    for key in (
        "planning_destination",
        "planning_days",
        "planning_currency",
        "planning_budget",
        "planning_budget_enabled",
        "planning_interests",
        "planning_constraints",
    ):
        st.session_state.pop(key, None)


def _handle_auth_success(data: dict) -> None:
    user = data.get("user") or {}
    st.session_state["auth_token"] = data.get("access_token")
    st.session_state["auth_user"] = user
    st.session_state["nav"] = "agent"
    st.session_state["conversation_id"] = None
    st.session_state.pop("suggestion_choice", None)
    st.session_state["auth_notice"] = (
        f"Connexion réussie. Bienvenue {user.get('first_name', '')} !"
    )
    st.rerun()


def _expire_session() -> None:
    _clear_auth_state()
    st.session_state["auth_view"] = "login"
    st.session_state["auth_notice"] = (
        "Votre session a expiré. Merci de vous reconnecter."
    )
    st.rerun()


def _logout() -> None:
    token = st.session_state.get("auth_token")
    if token:
        try:
            api_client.logout(token)
        except api_client.ApiError:
            pass
    _clear_auth_state()
    st.session_state["auth_view"] = "login"
    st.rerun()


# Validation de la session existante auprès du backend.
token = st.session_state.get("auth_token")
if token:
    try:
        st.session_state["auth_user"] = api_client.me(token)
    except api_client.ApiError as exc:
        if exc.status_code == 401:
            _clear_auth_state()
            st.session_state["auth_notice"] = (
                "Votre session a expiré. Merci de vous reconnecter."
            )
            token = None
        else:
            st.error(exc.message)
            st.stop()


def _render_auth_screen() -> None:
    st.markdown(
        """
        <div style="text-align: center; padding: 1.2rem 0 0.6rem;">
            <div style="font-size: 3rem;">🌍</div>
            <h1 style="margin-bottom: 0.2rem; color: #0f3d3e;">Smart Tourism AI</h1>
            <p style="color: #476a6a; font-size: 1.05rem;">
                Votre assistant de voyage intelligent, personnel et sécurisé.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    notice = st.session_state.pop("auth_notice", None)
    if notice:
        st.info(notice)

    _, center, _ = st.columns([1, 1.15, 1])
    with center:
        nav_col_1, nav_col_2 = st.columns(2)
        with nav_col_1:
            if st.button(
                "Connexion",
                type="primary" if st.session_state["auth_view"] == "login" else "secondary",
                width="stretch",
            ):
                st.session_state["auth_view"] = "login"
                st.rerun()
        with nav_col_2:
            if st.button(
                "Créer un compte",
                type="primary" if st.session_state["auth_view"] == "signup" else "secondary",
                width="stretch",
            ):
                st.session_state["auth_view"] = "signup"
                st.rerun()

        if st.session_state["auth_view"] == "signup":
            render_signup(_handle_auth_success)
        else:
            render_login(_handle_auth_success)


user = st.session_state.get("auth_user")
if not token or not user:
    _render_auth_screen()
    st.stop()

# Applique une navigation différée avant l'instanciation du widget radio :
# modifier `st.session_state["nav"]` après sa création lève une exception.
_NAV_OPTIONS = ("dashboard", "agent", "planning", "espace")
pending_nav = st.session_state.pop("pending_nav", None)
if pending_nav == "budget":
    # L'onglet Budget a été retiré : le budget est intégré à la Planification.
    pending_nav = "planning"
if pending_nav in _NAV_OPTIONS:
    st.session_state["nav"] = pending_nav
elif st.session_state.get("nav") not in _NAV_OPTIONS:
    # Compatibilité avec les sessions existantes positionnées sur « budget ».
    st.session_state["nav"] = (
        "planning" if st.session_state.get("nav") == "budget" else "agent"
    )

with st.sidebar:
    st.markdown("## 🌍 Smart Tourism AI")
    st.markdown(f"**{user.get('first_name', '')} {user.get('last_name', '')}**")
    st.caption(user.get("email", ""))
    st.divider()

    nav = st.radio(
        "Navigation",
        options=list(_NAV_OPTIONS),
        format_func=lambda value: {
            "dashboard": "Tableau de bord",
            "agent": "Assistant",
            "planning": "Planification",
            "espace": "Mon espace",
        }.get(value, value),
        key="nav",
        label_visibility="collapsed",
    )
    st.divider()
    if nav == "agent":
        render_conversation_sidebar(token, _expire_session)
        st.divider()
    if st.button("Se déconnecter", width="stretch"):
        _logout()

notice = st.session_state.pop("auth_notice", None)
if notice:
    st.success(notice)

if nav == "espace":
    render_user_space(token, user, _expire_session)
elif nav == "dashboard":
    render_dashboard(token, user, _expire_session)
elif nav == "planning":
    render_trip_planning(token, user, _expire_session)
else:
    render_agent_chat(token, _expire_session)
