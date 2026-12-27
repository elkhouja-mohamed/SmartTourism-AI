"""Application Streamlit Smart Tourism AI avec authentification."""

import base64
import sys
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

# Permet les imports `from frontend...` quel que soit le répertoire courant.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from frontend import api_client
from frontend.components.feedback import render_api_error
from frontend.components.icons import asset_path, lucide_icon, lucide_widget_css
from frontend.views.agent_chat import render_agent_chat
from frontend.views.conversation_sidebar import render_conversation_sidebar
from frontend.views.dashboard import render_dashboard
from frontend.views.login import render_login
from frontend.views.signup import render_signup
from frontend.views.trip_planning import render_trip_planning
from frontend.views.user_space import render_user_space

st.set_page_config(
    page_title="Smart Tourism AI",
    page_icon=asset_path("favicon.svg"),
    layout="wide",
    initial_sidebar_state="expanded",
)

_CSS = """
<style>
    .stApp {
        background: linear-gradient(135deg, #f4fbfa 0%, #eef4ff 100%);
    }
    [data-testid="stAppViewContainer"] {
        min-height: 100vh;
        background: linear-gradient(135deg, #f4fbfa 0%, #eef4ff 100%);
        background-attachment: fixed;
    }
    /* Masquer les éléments sans masquer le bouton natif de la barre latérale. */
    [data-testid="stDecoration"],
    [data-testid="stStatusWidget"] {
        display: none !important;
    }
    [data-testid="stHeader"] {
        display: block !important;
        height: 0 !important;
        min-height: 0 !important;
        overflow: visible !important;
        background: transparent !important;
    }
    [data-testid="stToolbar"] {
        visibility: hidden !important;
    }
    [data-testid="stToolbar"] [data-testid="stExpandSidebarButton"] {
        visibility: visible !important;
    }
    [data-testid="stExpandSidebarButton"] {
        position: fixed !important;
        top: 0.75rem !important;
        left: 0.75rem !important;
        z-index: 100001 !important;
    }
    .block-container {
        padding-top: 1.75rem !important;
    }
    /* Icônes Lucide intégrées au contenu */
    .lucide {
        display: inline-block;
        flex: 0 0 auto;
        vertical-align: -0.18em;
    }
    .page-heading {
        display: flex;
        align-items: center;
        gap: 0.55rem;
        margin: 0 0 0.25rem !important;
        padding: 0 !important;
        line-height: 1.25;
    }
    .page-heading .lucide {
        color: #0f766e;
    }
    .section-heading {
        display: flex;
        align-items: center;
        gap: 0.5rem;
    }
    .section-heading .lucide {
        color: #0f766e;
    }
    /* Barre latérale */
    [data-testid="stSidebar"] {
        max-width: min(280px, 90vw) !important;
        background:
            radial-gradient(circle at 12% 0%, rgba(20, 184, 166, 0.22), transparent 42%),
            radial-gradient(circle at 100% 100%, rgba(14, 165, 233, 0.14), transparent 42%),
            linear-gradient(180deg, #082f33 0%, #0b3b3c 48%, #0c4a43 100%);
        border-right: 1px solid rgba(255, 255, 255, 0.08);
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
    [data-testid="stSidebar"] hr {
        margin: 0.95rem 0 !important;
        border: none !important;
        border-top: 1px solid rgba(255, 255, 255, 0.12) !important;
    }
    /* Marque et utilisateur */
    [data-testid="stSidebar"] .sidebar-brand {
        display: flex;
        align-items: center;
        gap: 0.8rem;
        padding: 0.82rem;
        margin-bottom: 0.7rem;
        border-radius: 16px;
        background: linear-gradient(
            135deg,
            rgba(255, 255, 255, 0.11),
            rgba(255, 255, 255, 0.04)
        );
        border: 1px solid rgba(255, 255, 255, 0.13);
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.18);
    }
    [data-testid="stSidebar"] .sidebar-brand-mark {
        flex: 0 0 auto;
        width: 2.65rem;
        height: 2.65rem;
        border-radius: 14px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(135deg, #14b8a6 0%, #0ea5e9 100%);
        box-shadow:
            0 8px 20px rgba(14, 165, 233, 0.32),
            inset 0 1px 0 rgba(255, 255, 255, 0.32);
    }
    [data-testid="stSidebar"] .sidebar-brand-mark svg {
        width: 1.45rem;
        height: 1.45rem;
        color: #ffffff;
    }
    [data-testid="stSidebar"] .sidebar-brand-title {
        color: #ffffff !important;
        font-size: 1.02rem;
        font-weight: 750;
        line-height: 1.2;
        letter-spacing: -0.01em;
    }
    [data-testid="stSidebar"] .sidebar-brand-subtitle {
        margin-top: 0.15rem;
        color: rgba(204, 251, 241, 0.78) !important;
        font-size: 0.65rem;
        font-weight: 700;
        letter-spacing: 0.13em;
        text-transform: uppercase;
    }
    [data-testid="stSidebar"] .sidebar-user {
        display: flex;
        align-items: center;
        gap: 0.7rem;
        padding: 0.68rem 0.75rem;
        border-radius: 14px;
        background: rgba(255, 255, 255, 0.06);
        border: 1px solid rgba(255, 255, 255, 0.10);
    }
    [data-testid="stSidebar"] .sidebar-avatar {
        flex: 0 0 auto;
        width: 2.35rem;
        height: 2.35rem;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(
            135deg,
            rgba(94, 234, 212, 0.28),
            rgba(56, 189, 248, 0.22)
        );
        border: 1px solid rgba(94, 234, 212, 0.42);
        color: #ccfbf1 !important;
        font-size: 0.78rem;
        font-weight: 750;
        letter-spacing: 0.03em;
    }
    [data-testid="stSidebar"] .sidebar-user-info {
        min-width: 0;
        flex: 1;
    }
    [data-testid="stSidebar"] .sidebar-user-name {
        color: #f8fafc !important;
        font-size: 0.86rem;
        font-weight: 700;
        line-height: 1.25;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    [data-testid="stSidebar"] .sidebar-user-email {
        margin-top: 0.08rem;
        color: rgba(203, 213, 225, 0.75) !important;
        font-size: 0.71rem;
        line-height: 1.3;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    /* Navigation */
    [data-testid="stSidebar"] .sidebar-section-label {
        margin: 0.95rem 0 0.55rem;
        padding: 0 0.4rem;
        color: rgba(153, 246, 228, 0.78) !important;
        font-size: 0.65rem;
        font-weight: 700;
        letter-spacing: 0.16em;
        text-transform: uppercase;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] {
        margin-bottom: 0.1rem;
    }
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] {
        display: flex;
        flex-direction: column;
        align-items: stretch !important;
        gap: 0.4rem !important;
        width: 100%;
        padding: 0.35rem;
        border-radius: 16px;
        background: rgba(3, 15, 28, 0.18);
        border: 1px solid rgba(255, 255, 255, 0.07);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"] {
        position: relative;
        display: flex;
        align-items: center;
        width: 100%;
        box-sizing: border-box;
        padding: 0.76rem 0.9rem 0.76rem 2.95rem !important;
        margin: 0 !important;
        border-radius: 12px !important;
        background: rgba(255, 255, 255, 0.045);
        border: 1px solid rgba(255, 255, 255, 0.07);
        cursor: pointer;
        overflow: hidden;
        transition:
            background 0.2s ease,
            border-color 0.2s ease,
            transform 0.2s ease,
            box-shadow 0.2s ease;
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"] > div {
        width: 100%;
    }
    /* Masque la puce radio native pour afficher nos icônes */
    [data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:nth-child(1) {
        display: none !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"] p {
        margin: 0 !important;
        color: #dbe7ea !important;
        font-size: 0.89rem !important;
        font-weight: 600 !important;
        line-height: 1.3;
        white-space: nowrap;
        transition: color 0.2s ease, letter-spacing 0.2s ease;
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"]::before {
        content: "";
        position: absolute;
        left: 1rem;
        top: 50%;
        width: 1.18rem;
        height: 1.18rem;
        transform: translateY(-50%);
        background-color: #a9c0c4;
        -webkit-mask-image: var(--nav-icon);
        mask-image: var(--nav-icon);
        -webkit-mask-repeat: no-repeat;
        mask-repeat: no-repeat;
        -webkit-mask-position: center;
        mask-position: center;
        -webkit-mask-size: contain;
        mask-size: contain;
        transition:
            background-color 0.2s ease,
            transform 0.2s ease;
        pointer-events: none;
    }
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(1) [data-testid="stRadioOption"] {
        --nav-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect width='7' height='9' x='3' y='3' rx='1.5'/%3E%3Crect width='7' height='5' x='14' y='3' rx='1.5'/%3E%3Crect width='7' height='9' x='14' y='12' rx='1.5'/%3E%3Crect width='7' height='5' x='3' y='16' rx='1.5'/%3E%3C/svg%3E");
    }
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(2) [data-testid="stRadioOption"] {
        --nav-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 8V4H8'/%3E%3Crect width='16' height='12' x='4' y='8' rx='2'/%3E%3Cpath d='M2 14h2M20 14h2M15 13v2M9 13v2'/%3E%3C/svg%3E");
    }
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(3) [data-testid="stRadioOption"] {
        --nav-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='6' cy='19' r='3'/%3E%3Cpath d='M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15'/%3E%3Ccircle cx='18' cy='5' r='3'/%3E%3C/svg%3E");
    }
    [data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child(4) [data-testid="stRadioOption"] {
        --nav-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='12' cy='12' r='10'/%3E%3Ccircle cx='12' cy='10' r='3'/%3E%3Cpath d='M7 20.7a6.5 6.5 0 0 1 10 0'/%3E%3C/svg%3E");
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"]:hover {
        background: rgba(255, 255, 255, 0.115);
        border-color: rgba(94, 234, 212, 0.30);
        transform: translateX(2px);
        box-shadow: 0 6px 16px rgba(0, 0, 0, 0.16);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"]:hover::before {
        background-color: #ffffff;
        transform: translateY(-50%) scale(1.08);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"]:hover p {
        color: #ffffff !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-focus-visible] {
        outline: 2px solid rgba(94, 234, 212, 0.75);
        outline-offset: 2px;
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {
        background: linear-gradient(
            135deg,
            rgba(20, 184, 166, 0.36) 0%,
            rgba(14, 165, 233, 0.24) 100%
        );
        border-color: rgba(94, 234, 212, 0.62);
        box-shadow:
            0 8px 20px rgba(0, 0, 0, 0.22),
            0 0 18px rgba(45, 212, 191, 0.10),
            inset 0 1px 0 rgba(255, 255, 255, 0.14);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::before {
        background-color: #5eead4;
        transform: translateY(-50%) scale(1.05);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::after {
        content: "";
        position: absolute;
        left: 0;
        top: 20%;
        bottom: 20%;
        width: 3px;
        border-radius: 0 4px 4px 0;
        background: linear-gradient(180deg, #5eead4 0%, #38bdf8 100%);
        box-shadow: 0 0 10px rgba(94, 234, 212, 0.75);
    }
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p {
        color: #ffffff !important;
        font-weight: 700 !important;
        letter-spacing: 0.005em;
    }
    /* Boutons de la barre latérale */
    [data-testid="stSidebar"] .stButton > button {
        min-height: 2.5rem;
        border-radius: 11px !important;
        background: rgba(255, 255, 255, 0.06);
        border: 1px solid rgba(255, 255, 255, 0.12);
        color: #f1f5f9;
        font-weight: 600;
        transition:
            background 0.18s ease,
            border-color 0.18s ease,
            color 0.18s ease,
            transform 0.18s ease,
            box-shadow 0.18s ease;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
        background: rgba(255, 255, 255, 0.13);
        border-color: rgba(94, 234, 212, 0.35);
        color: #ffffff;
        transform: translateY(-1px);
    }
    [data-testid="stSidebar"] .st-key-sidebar_logout .stButton > button {
        background: rgba(248, 113, 113, 0.10) !important;
        border-color: rgba(248, 113, 113, 0.26) !important;
        color: #fecaca !important;
    }
    [data-testid="stSidebar"] .st-key-sidebar_logout .stButton > button:hover {
        background: rgba(248, 113, 113, 0.20) !important;
        border-color: rgba(248, 113, 113, 0.50) !important;
        color: #ffffff !important;
    }
    @media (max-width: 900px) {
        [data-testid="stSidebar"] .sidebar-brand,
        [data-testid="stSidebar"] .sidebar-user {
            padding: 0.65rem;
        }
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
        background: rgba(255, 255, 255, 0.92);
        border: 1px solid rgba(15, 118, 110, 0.12);
        border-radius: 20px;
        box-shadow: 0 6px 18px rgba(15, 61, 62, 0.045);
        margin-bottom: 0.85rem;
        padding: 1rem 1.15rem;
        transition: box-shadow 160ms ease, border-color 160ms ease;
    }
    [data-testid="stChatMessage"]:hover {
        border-color: rgba(15, 118, 110, 0.2);
        box-shadow: 0 10px 26px rgba(15, 61, 62, 0.07);
    }
    .st-key-chat_welcome {
        position: relative;
        overflow: hidden;
        margin-top: 0.75rem;
        padding: 1.5rem 1.65rem;
        background:
            radial-gradient(circle at 85% 15%, rgba(94, 234, 212, 0.20), transparent 30%),
            linear-gradient(125deg, #ffffff 0%, #f4fbf9 58%, #eff7ff 100%);
        border: 1px solid rgba(15, 118, 110, 0.16);
        border-radius: 24px;
        box-shadow: 0 14px 36px rgba(15, 61, 62, 0.07);
    }
    .assistant-welcome-layout {
        display: grid;
        grid-template-columns: minmax(0, 1fr) 200px;
        align-items: center;
        gap: 1.5rem;
        min-height: 190px;
    }
    .assistant-welcome-copy { min-width: 0; }
    .assistant-welcome-kicker {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        margin-bottom: 0.65rem;
        color: #0f766e;
        font-size: 0.72rem;
        font-weight: 750;
        letter-spacing: 0.09em;
        text-transform: uppercase;
    }
    .assistant-welcome-kicker .lucide { color: #0e9a8d; }
    .assistant-welcome-copy h2 {
        max-width: 680px;
        margin: 0;
        color: #123f3e;
        font-size: clamp(1.8rem, 3vw, 2.55rem);
        font-weight: 760;
        letter-spacing: -0.04em;
        line-height: 1.12;
    }
    .assistant-welcome-copy p {
        max-width: 650px;
        margin: 0.75rem 0 0;
        color: #526e6b;
        font-size: 0.96rem;
        line-height: 1.7;
    }
    .assistant-welcome-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
        margin-top: 1rem;
    }
    .assistant-welcome-tags span {
        display: inline-flex;
        align-items: center;
        padding: 0.28rem 0.65rem;
        border: 1px solid rgba(15, 118, 110, 0.15);
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.7);
        color: #23685f;
        font-size: 0.72rem;
        font-weight: 650;
    }
    .assistant-welcome-art {
        position: relative;
        display: grid;
        place-items: center;
        width: 184px;
        height: 184px;
        justify-self: center;
        border: 1px solid rgba(15, 118, 110, 0.12);
        border-radius: 50%;
        background: radial-gradient(circle, rgba(255, 255, 255, 0.96) 0 38%, rgba(225, 245, 240, 0.72) 39% 62%, rgba(255,255,255,0.16) 63%);
        box-shadow: inset 0 0 0 12px rgba(255, 255, 255, 0.24), 0 16px 35px rgba(15, 118, 110, 0.09);
    }
    .assistant-welcome-orbit {
        display: grid;
        place-items: center;
        width: 90px;
        height: 90px;
        border: 1px solid rgba(15, 118, 110, 0.15);
        border-radius: 28px;
        background: linear-gradient(145deg, #ffffff, #eaf8f4);
        color: #0f766e;
        box-shadow: 0 12px 26px rgba(15, 118, 110, 0.14);
        transform: rotate(-8deg);
    }
    .assistant-welcome-orbit .lucide { transform: rotate(8deg); }
    .assistant-welcome-spark {
        position: absolute;
        display: grid;
        place-items: center;
        width: 34px;
        height: 34px;
        border: 1px solid rgba(15, 118, 110, 0.12);
        border-radius: 12px;
        background: #ffffff;
        color: #0f766e;
        box-shadow: 0 6px 14px rgba(15, 61, 62, 0.1);
    }
    .assistant-welcome-spark-one { top: 15px; right: 18px; }
    .assistant-welcome-spark-two { bottom: 18px; left: 14px; color: #0e7490; }
    .st-key-chat_suggestions {
        margin: 0.8rem 0 0.25rem;
        padding: 0.1rem 0.1rem 0;
    }
    .assistant-suggestions-heading {
        display: flex;
        align-items: center;
        gap: 0.4rem;
        margin: 0 0 0.55rem;
        color: #53716e;
        font-size: 0.77rem;
        font-weight: 700;
        letter-spacing: 0.025em;
    }
    .assistant-suggestions-heading .lucide { color: #0f8b80; }
    .st-key-chat_suggestions button {
        min-height: 2.35rem;
        border: 1px solid #d8e7e3 !important;
        border-radius: 999px !important;
        background: rgba(255, 255, 255, 0.86) !important;
        color: #315854 !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        box-shadow: 0 2px 8px rgba(15, 61, 62, 0.035) !important;
        transition: transform 150ms ease, border-color 150ms ease, background 150ms ease;
    }
    .st-key-chat_suggestions button:hover {
        transform: translateY(-1px);
        border-color: rgba(15, 118, 110, 0.4) !important;
        background: #f0faf7 !important;
        color: #0f5e56 !important;
    }
    .st-key-chat_suggestions button[aria-pressed="true"] {
        border-color: #0f766e !important;
        background: #e8f7f3 !important;
        color: #0f5e56 !important;
    }
    /* Bulles de conversation */
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        background: linear-gradient(180deg, #ffffff 0%, #f8fdfc 100%);
        border: 1px solid rgba(15, 118, 110, 0.14);
        border-left: 3px solid #0f766e;
        box-shadow: 0 10px 30px rgba(15, 61, 62, 0.065);
    }
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        width: fit-content;
        max-width: min(82%, 720px);
        margin-left: auto;
        padding: 0.8rem 1.1rem;
        background: linear-gradient(135deg, #0f766e 0%, #0e7490 100%);
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 20px 20px 6px 20px;
        box-shadow: 0 10px 24px rgba(15, 118, 110, 0.18);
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
    /* Cadre du fil de conversation de l’assistant */
    .st-key-chat_thread {
        width: min(100%, 1040px);
        margin: 0.85rem auto 1rem;
        padding: 1rem;
        border: 1px solid rgba(15, 118, 110, 0.11);
        border-radius: 22px;
        background:
            radial-gradient(circle at 100% 0%, rgba(20, 184, 166, 0.055), transparent 30%),
            linear-gradient(160deg, rgba(248, 252, 251, 0.92), rgba(255, 255, 255, 0.96));
        box-shadow: 0 12px 34px rgba(15, 61, 62, 0.055);
    }
    .st-key-chat_thread [data-testid="stChatMessage"] {
        max-width: 100%;
        margin-bottom: 0.8rem;
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:last-child {
        margin-bottom: 0;
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        border-radius: 18px 18px 18px 7px;
        background: linear-gradient(155deg, #ffffff 0%, #f8fcfb 100%);
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) .resp-content {
        max-width: 76ch;
        gap: 0.62rem;
        font-size: 0.94rem;
        line-height: 1.68;
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) .resp-title {
        margin-top: 0.18rem;
        padding: 0.55rem 0.78rem;
        border: 1px solid rgba(15, 118, 110, 0.12);
        border-left: 3px solid #0f766e;
        border-radius: 10px;
        background: linear-gradient(110deg, #f0faf7, #f8fcfb);
        font-size: clamp(1rem, 1.6vw, 1.13rem);
        line-height: 1.4;
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) .resp-subtitle {
        margin-top: 0.12rem;
        color: #155e57;
        font-size: 0.9rem;
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) .resp-divider {
        height: 1px;
        margin: 0.08rem 0;
        border: 0;
        background: linear-gradient(90deg, rgba(15, 118, 110, 0.18), rgba(15, 118, 110, 0.03));
    }
    .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        max-width: min(78%, 680px);
        border-radius: 18px 18px 5px 18px;
    }
    /* Retirer le panneau Streamlit autour du chat-input, sans toucher au champ. */
    [data-testid="stBottom"],
    [data-testid="stBottomBlockContainer"] {
        background: linear-gradient(135deg, #f4fbfa 0%, #eef4ff 100%) !important;
        background-attachment: fixed !important;
        border: 0 !important;
        box-shadow: none !important;
        backdrop-filter: none !important;
    }
    [data-testid="stBottom"]::before,
    [data-testid="stBottomBlockContainer"]::before {
        background: linear-gradient(135deg, #f4fbfa 0%, #eef4ff 100%) !important;
        background-attachment: fixed !important;
        border: 0 !important;
        box-shadow: none !important;
        pointer-events: none !important;
    }
    [data-testid="stBottomBlockContainer"] {
        padding: 0.35rem 1.5rem 0.65rem !important;
    }
    .stApp [data-testid="stChatInput"] {
        position: relative;
        margin: 0.25rem 0 0.15rem;
        padding: 0.18rem 0.25rem 0.18rem 0.75rem !important;
        border: 1px solid #cfe2de !important;
        border-radius: 16px;
        background: #ffffff !important;
        box-shadow: none !important;
        transition: border-color 150ms ease, box-shadow 150ms ease;
    }
    .stApp [data-testid="stChatInput"]:focus-within {
        border-color: #0f766e !important;
        box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.1) !important;
    }
    .stApp [data-testid="stChatInput"] > div {
        margin: 0 !important;
        padding: 0 !important;
        background: transparent !important;
        border: 0 !important;
        border-radius: 0 !important;
        box-shadow: none !important;
    }
    .stApp [data-testid="stChatInput"] textarea {
        min-height: 2.9rem;
        padding: 0.62rem 0.25rem;
        border: 0 !important;
        border-radius: 0;
        background: #ffffff !important;
        box-shadow: none !important;
        color: #173f3c;
        font-size: 0.92rem;
        line-height: 1.5;
    }
    .stApp [data-testid="stChatInput"] textarea:focus {
        border: 0 !important;
        box-shadow: none !important;
        outline: none !important;
    }
    .stApp [data-testid="stChatInput"] button {
        width: 2.35rem;
        height: 2.35rem;
        min-width: 2.35rem;
        border: 0 !important;
        border-radius: 12px !important;
        background: linear-gradient(135deg, #0f766e, #0e7490) !important;
        color: #ffffff !important;
        box-shadow: 0 4px 10px rgba(15, 118, 110, 0.2) !important;
        transition: transform 150ms ease, filter 150ms ease, box-shadow 150ms ease;
    }
    .stApp [data-testid="stChatInput"] button:hover:not(:disabled) {
        transform: translateY(-1px);
        filter: brightness(1.04);
        box-shadow: 0 6px 14px rgba(15, 118, 110, 0.25) !important;
    }
    .stApp [data-testid="stChatInput"] button:disabled {
        opacity: 0.55;
        box-shadow: none !important;
    }
    /* En-tête et badges de réponse de l'agent */
    .agent-response-header {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.55rem;
        margin: 0 0 0.8rem;
        padding: 0 0 0.65rem;
        border-bottom: 1px solid rgba(15, 118, 110, 0.11);
    }
    .agent-chip {
        display: inline-flex;
        align-items: center;
        gap: 0.3rem;
        padding: 0.24rem 0.68rem;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.01em;
        line-height: 1.35;
    }
    .agent-chip-brand {
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        box-shadow: 0 2px 8px rgba(15, 118, 110, 0.25);
    }
    .agent-response-label {
        color: #647b79;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.015em;
    }
    .assistant-plan-handoff {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        padding: 0.2rem 0;
    }
    .assistant-plan-handoff-icon {
        display: inline-flex;
        flex: 0 0 2.35rem;
        width: 2.35rem;
        height: 2.35rem;
        align-items: center;
        justify-content: center;
        border-radius: 0.8rem;
        background: #e8f5f2;
        color: #0f766e;
    }
    .assistant-plan-handoff > div {
        display: flex;
        flex-direction: column;
        gap: 0.18rem;
    }
    .assistant-plan-handoff strong {
        color: #123f3d;
        font-size: 0.9rem;
    }
    .assistant-plan-handoff span:not(.assistant-plan-handoff-icon) {
        color: #617775;
        font-size: 0.82rem;
        line-height: 1.45;
    }
    /* Contenu structuré des réponses de l'agent */
    .resp-content {
        display: flex;
        flex-direction: column;
        gap: 0.9rem;
        max-width: 82ch;
        line-height: 1.75;
        color: #1f3d3c;
        overflow-wrap: anywhere;
    }
    .resp-content > * {
        min-width: 0;
    }
    .resp-content > :first-child {
        margin-top: 0;
    }
    .resp-content > :last-child {
        margin-bottom: 0;
    }
    .resp-title {
        margin: 0.55rem 0 0;
        font-size: clamp(1.08rem, 1.8vw, 1.24rem);
        font-weight: 700;
        color: #0f3d3e;
        line-height: 1.38;
        padding: 0.08rem 0 0.48rem 0.78rem;
        border-bottom: 1px solid rgba(15, 118, 110, 0.13);
        border-left: 3px solid #0f766e;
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
        max-width: 75ch;
    }
    .resp-list {
        margin: 0;
        padding-left: 1.35rem;
        display: flex;
        flex-direction: column;
        gap: 0.48rem;
    }
    .resp-list li {
        line-height: 1.55;
    }
    .resp-list li::marker {
        color: #0f766e;
    }
    .resp-list li {
        padding-left: 0.12rem;
    }
    .resp-price {
        display: inline-block;
        margin: 0 0.08rem;
        padding: 0.04rem 0.38rem;
        border-radius: 7px;
        background: #ecfdf5;
        color: #0f5132;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
    }
    .resp-notice {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 0.25rem 0.5rem;
        padding: 0.75rem 0.9rem;
        border: 1px solid #ccebe3;
        border-left: 3px solid #0f766e;
        border-radius: 12px;
        background: #f2fbf8;
        color: #275a53;
        font-size: 0.9rem;
        line-height: 1.6;
    }
    .resp-notice > strong { color: #0f5132; }
    .resp-notice-warning {
        border-color: #f5dfb5;
        border-left-color: #d97706;
        background: #fffbf2;
        color: #725214;
    }
    .resp-notice-warning > strong { color: #a45108; }
    .resp-notice-estimate {
        border-color: #d7e5f5;
        border-left-color: #3782ad;
        background: #f5f9fd;
        color: #36566f;
    }
    .resp-notice-estimate > strong { color: #245a80; }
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
        border-radius: 15px;
        background: linear-gradient(150deg, #ffffff 0%, #f5fbf9 100%);
        padding: 0.85rem 0.95rem;
        box-shadow: 0 5px 16px rgba(15, 61, 62, 0.055);
        min-width: 0;
        transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
    }
    .resp-day-card:hover {
        border-color: rgba(15, 118, 110, 0.28);
        box-shadow: 0 8px 20px rgba(15, 61, 62, 0.085);
        transform: translateY(-1px);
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
        gap: 0.55rem;
    }
    .resp-day-item {
        display: flex;
        flex-direction: column;
        gap: 0.16rem;
        font-size: 0.86rem;
        line-height: 1.52;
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
        transition: border-color 160ms ease, transform 160ms ease, box-shadow 160ms ease;
    }
    .source-card:hover {
        border-color: rgba(15, 118, 110, 0.28);
        box-shadow: 0 5px 14px rgba(15, 61, 62, 0.06);
        transform: translateY(-1px);
    }
    .source-card:last-child {
        margin-bottom: 0;
    }
    /* Résultats de lieux dans les réponses de conversation */
    .chat-place-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.9rem;
        margin: 0.9rem 0 0.35rem;
        width: 100%;
    }
    .chat-place-card {
        display: flex;
        flex-direction: column;
        min-width: 0;
        overflow: hidden;
        border: 1px solid #dcebe8;
        border-radius: 16px;
        background: #ffffff;
        box-shadow: 0 5px 18px rgba(15, 61, 62, 0.055);
        transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
    }
    .chat-place-card:hover {
        transform: translateY(-2px);
        border-color: rgba(15, 118, 110, 0.28);
        box-shadow: 0 12px 26px rgba(15, 61, 62, 0.1);
    }
    .chat-place-media {
        height: 148px;
        overflow: hidden;
        background: linear-gradient(135deg, #e8f4f1, #dcefeb);
    }
    .chat-place-image {
        display: block;
        width: 100%;
        height: 100%;
        object-fit: cover;
    }
    .chat-place-image-empty {
        display: flex;
        align-items: center;
        justify-content: center;
        color: #6b9c94;
    }
    .chat-place-content {
        display: flex;
        flex: 1;
        flex-direction: column;
        gap: 0.65rem;
        padding: 0.9rem;
        min-width: 0;
    }
    .chat-place-heading {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 0.4rem;
    }
    .chat-place-heading h4 {
        margin: 0;
        color: #123f3e;
        font-size: 1rem;
        font-weight: 700;
        line-height: 1.35;
        overflow-wrap: anywhere;
    }
    .chat-place-category {
        flex: 0 0 auto;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        background: #eef8f5;
        color: #17695f;
        font-size: 0.68rem;
        font-weight: 650;
        text-transform: capitalize;
    }
    .chat-place-address {
        display: flex;
        align-items: flex-start;
        gap: 0.35rem;
        color: #5a7471;
        font-size: 0.78rem;
        line-height: 1.45;
        overflow-wrap: anywhere;
    }
    .chat-place-address .lucide { flex: 0 0 auto; margin-top: 0.1rem; color: #0f766e; }
    .chat-place-price {
        display: grid;
        grid-template-columns: 1fr auto;
        align-items: center;
        gap: 0.2rem 0.5rem;
        padding: 0.65rem 0.7rem;
        border: 1px solid #e2efec;
        border-radius: 11px;
        background: #f8fcfb;
    }
    .chat-place-price-caption {
        color: #607a77;
        font-size: 0.7rem;
        font-weight: 600;
    }
    .chat-place-price > strong {
        grid-row: span 2;
        color: #124f48;
        font-size: 1rem;
        font-variant-numeric: tabular-nums;
        text-align: right;
    }
    .chat-place-status {
        width: fit-content;
        padding: 0.08rem 0.4rem;
        border-radius: 999px;
        font-size: 0.64rem;
        font-weight: 650;
    }
    .chat-place-status-confirmed { background: #e7f7ed; color: #237346; }
    .chat-place-status-estimated { background: #fff6df; color: #8a6010; }
    .chat-place-status-unavailable { background: #f1f4f3; color: #63716e; }
    .chat-place-details { display: grid; gap: 0.4rem; }
    .chat-place-detail {
        display: flex;
        justify-content: space-between;
        gap: 0.6rem;
        color: #69807d;
        font-size: 0.72rem;
        line-height: 1.4;
    }
    .chat-place-detail strong {
        color: #314f4b;
        font-weight: 600;
        text-align: right;
        overflow-wrap: anywhere;
    }
    .chat-place-actions {
        display: flex;
        flex-wrap: wrap;
        gap: 0.4rem;
        margin-top: auto;
        padding-top: 0.15rem;
    }
    .chat-place-action {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 0.32rem;
        min-height: 2rem;
        padding: 0.35rem 0.58rem;
        border: 1px solid #dcebe8;
        border-radius: 9px;
        color: #17695f !important;
        background: #ffffff;
        font-size: 0.7rem;
        font-weight: 650;
        line-height: 1.25;
        text-decoration: none !important;
    }
    .chat-place-action:hover { background: #f0faf7; border-color: #9acfc3; }
    .chat-place-action-primary {
        border-color: #0f766e;
        background: #0f766e;
        color: #ffffff !important;
    }
    .chat-place-action-primary:hover { background: #0d625b; border-color: #0d625b; }
    @media (max-width: 1050px) {
        .chat-place-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 640px) {
        .chat-place-grid { grid-template-columns: minmax(0, 1fr); gap: 0.7rem; }
        .chat-place-media { height: 170px; }
        .chat-place-content { padding: 0.8rem; }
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
        color: #f0fdfa;
        background: rgba(255, 255, 255, 0.16);
        border: 1px solid rgba(255, 255, 255, 0.25);
    }
    .planning-hero-badge .lucide {
        width: 1.55rem;
        height: 1.55rem;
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
        margin-bottom: 0.95rem;
    }
    .st-key-planning_form_card {
        padding: 1.35rem 1.45rem 1.2rem;
        border: 1px solid rgba(15, 118, 110, 0.16);
        border-radius: 20px;
        background: linear-gradient(160deg, #ffffff 0%, #fbfefd 72%, #f1faf7 100%);
        box-shadow: 0 12px 34px rgba(15, 61, 62, 0.065);
    }
    .planning-form-subhead {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 0.25rem 0.65rem;
        margin: 0.3rem 0 0.6rem;
        color: #0f3d3e;
        font-size: 0.86rem;
        font-weight: 700;
    }
    .planning-form-subhead span {
        color: #6b8582;
        font-size: 0.75rem;
        font-weight: 500;
    }
    .planning-form-note {
        margin: -0.25rem 0 0.25rem;
        color: #68817f;
        font-size: 0.76rem;
        line-height: 1.45;
    }
    .st-key-planning_form_card [data-testid="stTextInput"] input,
    .st-key-planning_form_card [data-testid="stNumberInput"] input,
    .st-key-planning_form_card [data-testid="stSelectbox"] [data-baseweb="select"] {
        border-radius: 11px;
    }
    .st-key-planning_form_card [data-testid="stFormSubmitButton"] button {
        min-height: 2.8rem;
        margin-top: 0.55rem;
        border-radius: 12px;
        font-weight: 700;
        letter-spacing: 0.01em;
        box-shadow: 0 7px 18px rgba(15, 118, 110, 0.18);
        transition: transform 150ms ease, box-shadow 150ms ease;
    }
    .st-key-planning_form_card [data-testid="stFormSubmitButton"] button:hover {
        transform: translateY(-1px);
        box-shadow: 0 10px 22px rgba(15, 118, 110, 0.24);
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
    .planning-response-banner {
        display: flex;
        align-items: flex-start;
        gap: 0.8rem;
        margin: 0 0 1rem;
        padding: 1rem 1.1rem;
        border: 1px solid rgba(15, 118, 110, 0.14);
        border-radius: 16px;
        background: linear-gradient(135deg, #f0fdfa 0%, #ffffff 75%);
    }
    .planning-response-icon {
        display: inline-flex;
        flex: 0 0 auto;
        align-items: center;
        justify-content: center;
        width: 2.25rem;
        height: 2.25rem;
        border-radius: 12px;
        background: #0f766e;
        color: #ffffff;
        box-shadow: 0 5px 13px rgba(15, 118, 110, 0.18);
    }
    .planning-response-banner h3 {
        margin: 0 0 0.15rem;
        color: #0f3d3e;
        font-size: 1rem;
        font-weight: 750;
        line-height: 1.35;
    }
    .planning-response-banner p {
        margin: 0;
        color: #5b7774;
        font-size: 0.82rem;
        line-height: 1.5;
    }
    .st-key-planning_response_budget_card {
        margin-top: 1rem;
        padding: 1rem 1.1rem 0.8rem;
        border: 1px solid rgba(15, 118, 110, 0.15);
        border-radius: 18px;
        background: linear-gradient(155deg, #ffffff 0%, #f7fcfa 100%);
        box-shadow: 0 8px 24px rgba(15, 61, 62, 0.055);
    }
    .planning-response-budget-heading {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        margin: 0 0 0.75rem;
        color: #0f3d3e;
        font-size: 1rem;
        font-weight: 750;
    }
    .planning-response-budget-heading .lucide {
        color: #0f766e;
    }
    .planning-conversation-heading {
        display: flex;
        align-items: flex-start;
        gap: 0.65rem;
        margin: 1.5rem 0 0.8rem;
        padding-top: 1.15rem;
        border-top: 1px solid rgba(15, 118, 110, 0.12);
        color: #0f766e;
    }
    .planning-conversation-heading > .lucide {
        flex: 0 0 auto;
        margin-top: 0.2rem;
    }
    .planning-conversation-heading h3 {
        margin: 0;
        color: #0f3d3e;
        font-size: 1rem;
        font-weight: 750;
        line-height: 1.4;
    }
    .planning-conversation-heading p {
        margin: 0.12rem 0 0;
        color: #617876;
        font-size: 0.82rem;
        line-height: 1.5;
    }
    .st-key-planning_conversation_panel {
        padding: 1rem 1.1rem 0.1rem;
        border: 1px solid rgba(15, 118, 110, 0.13);
        border-radius: 20px;
        background:
            radial-gradient(circle at 100% 0%, rgba(20, 184, 166, 0.06), transparent 34%),
            linear-gradient(160deg, #f8fcfb 0%, #ffffff 54%, #f8faff 100%);
        box-shadow: 0 10px 28px rgba(15, 61, 62, 0.055);
    }
    .st-key-planning_conversation_panel [data-testid="stChatMessage"] {
        max-width: 100%;
        margin-bottom: 0.7rem;
    }
    .planning-empty-chat {
        display: flex;
        align-items: flex-start;
        gap: 0.8rem;
        margin: 0.2rem 0 0.85rem;
        padding: 1rem 1.05rem;
        border: 1px dashed rgba(15, 118, 110, 0.23);
        border-radius: 15px;
        background: rgba(255, 255, 255, 0.72);
    }
    .planning-empty-chat-icon {
        display: grid;
        flex: 0 0 auto;
        place-items: center;
        width: 2.5rem;
        height: 2.5rem;
        border-radius: 13px;
        background: #e9f7f3;
        color: #0f766e;
    }
    .planning-empty-chat strong {
        color: #174c46;
        font-size: 0.88rem;
        font-weight: 700;
    }
    .planning-empty-chat p {
        margin: 0.15rem 0 0;
        color: #5d7773;
        font-size: 0.78rem;
        line-height: 1.55;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] {
        margin-top: 0.65rem;
        padding: 0.16rem 0.24rem 0.16rem 0.7rem !important;
        border: 1px solid #cfe2de !important;
        border-radius: 16px;
        background: #ffffff !important;
        box-shadow: none !important;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"]:focus-within {
        border-color: #0f766e !important;
        box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.1) !important;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] > div {
        margin: 0 !important;
        padding: 0 !important;
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
        box-shadow: none !important;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] textarea {
        min-height: 2.9rem;
        border: 0 !important;
        border-radius: 0;
        background: #ffffff !important;
        box-shadow: none !important;
        font-size: 0.92rem;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] textarea:focus {
        border-color: #0f766e !important;
        box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.1) !important;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] button {
        border-radius: 12px;
        background: #0f766e;
        color: #ffffff;
        transition: background 140ms ease, transform 140ms ease;
    }
    .st-key-planning_conversation_panel [data-testid="stChatInput"] button:hover {
        background: #0d5f59;
        transform: translateY(-1px);
    }
    .transport-intro {
        display: flex;
        align-items: flex-start;
        gap: 0.75rem;
        margin: 0.2rem 0 1rem;
        padding: 1rem 1.1rem;
        border: 1px solid #d8eae6;
        border-radius: 17px;
        background: linear-gradient(135deg, #f0fdfa, #ffffff 72%);
    }
    .transport-intro-icon,
    .transport-provider-icon {
        display: inline-flex;
        flex: 0 0 auto;
        align-items: center;
        justify-content: center;
        border-radius: 13px;
        background: #0f766e;
        color: #ffffff;
    }
    .transport-intro-icon {
        width: 2.55rem;
        height: 2.55rem;
    }
    .transport-intro h3 {
        margin: 0;
        color: #0f3d3e;
        font-size: 1.02rem;
        font-weight: 750;
    }
    .transport-intro p {
        margin: 0.2rem 0 0;
        color: #5c7774;
        font-size: 0.82rem;
        line-height: 1.55;
    }
    .transport-provider-card {
        min-height: 13.5rem;
        margin-bottom: 0.65rem;
        padding: 1rem;
        border: 1px solid #dfebe9;
        border-top: 3px solid #0f766e;
        border-radius: 17px;
        background: linear-gradient(180deg, #ffffff 0%, #f9fcfb 100%);
        box-shadow: 0 7px 20px rgba(15, 61, 62, 0.045);
    }
    .transport-provider-train { border-top-color: #0e7490; }
    .transport-provider-ctm { border-top-color: #0f766e; }
    .transport-provider-bus { border-top-color: #b45309; }
    .transport-provider-train .transport-provider-icon { background: #0e7490; }
    .transport-provider-bus .transport-provider-icon { background: #b45309; }
    .transport-provider-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
    }
    .transport-provider-icon {
        width: 2.5rem;
        height: 2.5rem;
    }
    .transport-provider-kind {
        padding: 0.22rem 0.55rem;
        border: 1px solid #dcebe8;
        border-radius: 999px;
        background: #f5faf9;
        color: #4d6966;
        font-size: 0.69rem;
        font-weight: 700;
    }
    .transport-provider-card h3 {
        margin: 0.75rem 0 0.2rem;
        font-size: 1rem;
        font-weight: 750;
    }
    .transport-provider-card p {
        min-height: 2.6rem;
        margin: 0;
        color: #617572;
        font-size: 0.77rem;
        line-height: 1.5;
    }
    .st-key-planning_response_budget_card [data-testid="stMetric"] {
        min-height: 6rem;
        padding: 0.75rem 0.85rem;
        border: 1px solid #e2efec;
        border-radius: 13px;
        background: #ffffff;
        box-shadow: 0 3px 10px rgba(15, 61, 62, 0.035);
    }
    .st-key-planning_response_budget_card [data-testid="stMetricLabel"] {
        color: #58716f;
        font-size: 0.75rem;
    }
    .st-key-planning_response_budget_card [data-testid="stMetricValue"] {
        color: #0f3d3e;
        font-size: clamp(1.05rem, 2vw, 1.35rem);
        font-weight: 750;
    }
    .st-key-planning_response_budget_card [data-testid="stProgress"] > div > div {
        border-radius: 999px;
    }
    .planning-alternative {
        display: flex;
        align-items: flex-start;
        gap: 0.5rem;
        margin-bottom: 0.45rem;
        padding: 0.65rem 0.8rem;
        border-radius: 12px;
        background: #fffbeb;
        border: 1px solid #fde68a;
        color: #78350f;
        font-size: 0.86rem;
        line-height: 1.5;
    }
    .planning-alternative .lucide {
        margin-top: 0.15rem;
        width: 1rem;
        height: 1rem;
        color: #b45309;
    }
    .st-key-planning_map_panel {
        padding: 1rem 1rem 0.8rem;
        border: 1px solid rgba(15, 118, 110, 0.15);
        border-radius: 20px;
        background: linear-gradient(145deg, rgba(255,255,255,0.98), rgba(248,252,251,0.96));
        box-shadow: 0 10px 28px rgba(15, 61, 62, 0.07);
    }
    .planning-map-heading {
        display: flex;
        align-items: center;
        gap: 0.8rem;
        margin: 0.1rem 0 0.65rem;
    }
    .planning-map-heading-icon {
        display: inline-flex;
        flex: 0 0 auto;
        align-items: center;
        justify-content: center;
        width: 2.8rem;
        height: 2.8rem;
        border: 1px solid #d7ece7;
        border-radius: 15px;
        background: linear-gradient(135deg, #e7f6f2, #eaf4ff);
        color: #0f766e;
    }
    .planning-map-heading h3 {
        margin: 0;
        color: #0f3d3e;
        font-size: 1.08rem;
        font-weight: 760;
        letter-spacing: -0.015em;
    }
    .planning-map-heading p {
        margin: 0.18rem 0 0;
        color: #647875;
        font-size: 0.82rem;
        line-height: 1.45;
    }
    .st-key-planning_map_panel [data-testid="stMetric"] {
        min-height: 4.6rem;
        padding: 0.65rem 0.8rem;
        border: 1px solid #e4eeec;
        border-radius: 14px;
        background: rgba(255,255,255,0.92);
        box-shadow: 0 3px 10px rgba(15, 61, 62, 0.035);
    }
    .st-key-planning_map_panel [data-testid="stMetricLabel"] {
        color: #607572;
        font-size: 0.73rem;
        font-weight: 600;
    }
    .st-key-planning_map_panel [data-testid="stMetricValue"] {
        color: #0f3d3e;
        font-size: 1.2rem;
        font-weight: 760;
    }
    .planning-map-category-list {
        display: flex;
        flex-wrap: wrap;
        gap: 0.42rem;
        margin: 0.1rem 0 0.8rem;
    }
    .planning-map-category-chip {
        display: inline-flex;
        align-items: center;
        gap: 0.38rem;
        padding: 0.32rem 0.58rem;
        border: 1px solid #e5eeec;
        border-radius: 999px;
        background: #ffffff;
        color: #496461;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .planning-map-category-chip i {
        width: 0.55rem;
        height: 0.55rem;
        border-radius: 50%;
        background: var(--map-category-color);
    }
    .planning-map-category-chip b {
        color: #173f3d;
        font-variant-numeric: tabular-nums;
    }
    .st-key-planning_map_panel iframe {
        border: 1px solid #dfe9e7;
        border-radius: 16px;
        box-shadow: 0 5px 16px rgba(15, 61, 62, 0.07);
    }
    /* Onglets */
    .stTabs [data-baseweb="tab-list"] {
        display: flex;
        align-items: center;
        gap: 0.28rem;
        width: fit-content;
        max-width: 100%;
        margin: 0.35rem 0 0.9rem;
        padding: 0.32rem;
        border: 1px solid rgba(15, 118, 110, 0.13);
        border-radius: 15px;
        background: rgba(255, 255, 255, 0.78);
        box-shadow: 0 5px 16px rgba(15, 61, 62, 0.045);
        overflow-x: auto;
        scrollbar-width: thin;
    }
    .stTabs [data-baseweb="tab"] {
        flex: 0 0 auto;
        min-height: 2.45rem;
        padding: 0.55rem 0.85rem;
        border: 0 !important;
        border-radius: 11px;
        color: #55716e;
        font-size: 0.82rem;
        font-weight: 650;
        transition: color 150ms ease, background 150ms ease, box-shadow 150ms ease;
    }
    .stTabs [data-baseweb="tab"]:hover {
        background: #f0f8f6;
        color: #0f5f57;
    }
    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        background: linear-gradient(135deg, #e4f5f0, #edf6fb);
        color: #0d5f57 !important;
        box-shadow: inset 0 0 0 1px rgba(15, 118, 110, 0.12),
                    0 2px 7px rgba(15, 61, 62, 0.06);
    }
    .stTabs [data-baseweb="tab"]:focus-visible {
        outline: 2px solid rgba(15, 118, 110, 0.55);
        outline-offset: 2px;
    }
    .stTabs [data-baseweb="tab-highlight"] {
        display: none !important;
    }
    .stTabs [data-baseweb="tab-border"] {
        display: none !important;
    }
    .stTabs [data-baseweb="tab-panel"] {
        padding-top: 0.2rem;
    }
    /* Prévisions météo */
    .weather-hero {
        display: flex;
        align-items: center;
        gap: 0.9rem;
        margin: 0.25rem 0 0.85rem;
        padding: 1rem 1.15rem;
        border: 1px solid rgba(14, 116, 144, 0.15);
        border-radius: 17px;
        background: linear-gradient(120deg, #f0f9ff 0%, #f0fdfa 100%);
        box-shadow: 0 6px 18px rgba(15, 61, 62, 0.045);
    }
    .weather-hero-icon {
        display: grid;
        flex: 0 0 auto;
        place-items: center;
        width: 3rem;
        height: 3rem;
        border: 1px solid rgba(14, 116, 144, 0.12);
        border-radius: 15px;
        background: #ffffff;
        color: #0e7490;
    }
    .weather-hero-kicker {
        margin-bottom: 0.12rem;
        color: #0f766e;
        font-size: 0.66rem;
        font-weight: 750;
        letter-spacing: 0.1em;
        text-transform: uppercase;
    }
    .weather-hero h2 {
        margin: 0;
        color: #123f3e;
        font-size: 1.2rem;
        font-weight: 750;
        line-height: 1.25;
    }
    .weather-hero p {
        margin: 0.15rem 0 0;
        color: #5d7775;
        font-size: 0.8rem;
        line-height: 1.45;
    }
    .weather-source-badge {
        flex: 0 0 auto;
        margin-left: auto;
        padding: 0.28rem 0.6rem;
        border: 1px solid rgba(15, 118, 110, 0.13);
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.78);
        color: #37645f;
        font-size: 0.68rem;
        font-weight: 650;
    }
    .weather-location {
        display: flex;
        align-items: center;
        gap: 0.4rem;
        margin: 0.2rem 0 0.75rem;
        color: #607976;
        font-size: 0.78rem;
    }
    .weather-location .lucide { color: #0f766e; }
    .weather-location strong { color: #315a55; font-weight: 650; }
    .weather-day-card {
        height: 100%;
        min-height: 205px;
        padding: 1rem;
        border: 1px solid #dcebe8;
        border-radius: 17px;
        background: linear-gradient(155deg, #ffffff 0%, #f8fcfb 100%);
        box-shadow: 0 6px 18px rgba(15, 61, 62, 0.055);
        transition: transform 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
    }
    .weather-day-card:hover {
        transform: translateY(-2px);
        border-color: rgba(15, 118, 110, 0.28);
        box-shadow: 0 12px 24px rgba(15, 61, 62, 0.09);
    }
    .weather-day-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.6rem;
    }
    .weather-day-weekday {
        color: #244e49;
        font-size: 0.92rem;
        font-weight: 750;
        text-transform: capitalize;
    }
    .weather-day-date {
        margin-top: 0.12rem;
        color: #718783;
        font-size: 0.72rem;
        font-variant-numeric: tabular-nums;
    }
    .weather-icon {
        display: grid;
        flex: 0 0 auto;
        place-items: center;
        width: 2.85rem;
        height: 2.85rem;
        border-radius: 15px;
    }
    .weather-icon-sunny { color: #ca8a04; background: #fff8df; }
    .weather-icon-partly { color: #0e7490; background: #eaf7fb; }
    .weather-icon-cloudy,
    .weather-icon-fog { color: #64748b; background: #f1f5f9; }
    .weather-icon-rain { color: #2563a6; background: #edf5ff; }
    .weather-icon-snow { color: #5179a5; background: #eef6ff; }
    .weather-icon-storm { color: #7054a3; background: #f4effb; }
    .weather-condition {
        min-height: 2.5rem;
        margin: 0.85rem 0 0.65rem;
        color: #48645f;
        font-size: 0.82rem;
        font-weight: 600;
        line-height: 1.45;
    }
    .weather-temperature {
        display: flex;
        align-items: baseline;
        gap: 0.28rem;
        color: #7a8f8b;
        font-size: 0.68rem;
    }
    .weather-temperature strong {
        color: #123f3e;
        font-size: 1.55rem;
        font-weight: 750;
        letter-spacing: -0.04em;
        font-variant-numeric: tabular-nums;
    }
    .weather-temperature .weather-temp-min {
        margin-left: 0.25rem;
        color: #69817d;
        font-size: 1.05rem;
        font-weight: 650;
    }
    .weather-temp-separator { margin-left: 0.18rem; color: #a5b5b1; }
    .weather-precipitation {
        display: flex;
        align-items: center;
        gap: 0.4rem;
        margin-top: 0.75rem;
        padding-top: 0.65rem;
        border-top: 1px solid #e8f0ee;
        color: #52716f;
        font-size: 0.73rem;
        font-variant-numeric: tabular-nums;
    }
    .weather-precipitation .lucide { color: #3782ad; }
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
    .itinerary-slot-label {
        display: flex;
        align-items: center;
        gap: 0.3rem;
    }
    .itinerary-slot-label .lucide {
        width: 0.85rem;
        height: 0.85rem;
        color: #0f766e;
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
    .itinerary-travel {
        padding: 0.55rem 0.7rem;
        border-radius: 10px;
        background: #f0f9ff;
        border: 1px solid #bae6fd;
        color: #0c4a6e;
    }
    .itinerary-travel .itinerary-section-title {
        margin-bottom: 0.3rem;
        color: #0369a1;
    }
    .itinerary-travel-leg {
        font-size: 0.78rem;
        line-height: 1.5;
    }
    .itinerary-travel-leg + .itinerary-travel-leg {
        margin-top: 0.2rem;
        padding-top: 0.2rem;
        border-top: 1px dashed rgba(3, 105, 161, 0.16);
    }
    .itinerary-travel-leg a {
        color: #0f766e;
        font-weight: 600;
        text-decoration: none;
    }
    .itinerary-travel-leg a:hover {
        text-decoration: underline;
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
    [data-testid="stAlertContainer"] {
        padding: 0.55rem 0.8rem !important;
    }
    [data-testid^="stAlertContent"] {
        font-size: 0.8rem !important;
        line-height: 1.45 !important;
    }
    [data-testid^="stAlertContent"] p,
    [data-testid^="stAlertContent"] li,
    [data-testid^="stAlertContent"] span,
    [data-testid^="stAlertContent"] div,
    [data-testid="stAlertTitle"] {
        font-size: 0.8rem !important;
        line-height: 1.45 !important;
    }
    [data-testid="stAlert"] [data-testid="stAlertDynamicIcon"],
    [data-testid="stAlert"] [data-testid="stAlertDynamicIcon"] svg {
        width: 1rem !important;
        height: 1rem !important;
    }
    .connection-error {
        display: flex;
        align-items: center;
        margin: 0.35rem 0 0 !important;
        color: #b42318 !important;
        font-size: 0.8rem !important;
        font-weight: 500 !important;
        line-height: 1.45;
    }
    [data-testid="stSidebar"] .connection-error,
    .st-key-auth_panel .connection-error {
        justify-content: center;
        color: #fecaca !important;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.75rem;
            padding-right: 0.75rem;
        }
        [data-testid="stChatMessage"] {
            border-radius: 16px;
            padding: 0.8rem 0.9rem;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            max-width: 92%;
            border-radius: 18px 18px 5px 18px;
        }
        .st-key-chat_thread {
            margin: 0.55rem auto 0.75rem;
            padding: 0.55rem;
            border-radius: 17px;
        }
        .st-key-chat_welcome {
            margin-top: 0.45rem;
            padding: 1.15rem 1rem;
            border-radius: 19px;
        }
        .assistant-welcome-layout {
            grid-template-columns: minmax(0, 1fr) 92px;
            gap: 0.5rem;
            min-height: 0;
        }
        .assistant-welcome-copy h2 {
            font-size: clamp(1.55rem, 7vw, 2rem);
        }
        .assistant-welcome-copy p {
            margin-top: 0.55rem;
            font-size: 0.88rem;
        }
        .assistant-welcome-art {
            width: 88px;
            height: 88px;
        }
        .assistant-welcome-orbit {
            width: 54px;
            height: 54px;
            border-radius: 18px;
        }
        .assistant-welcome-orbit .lucide { width: 32px; height: 32px; }
        .assistant-welcome-spark { width: 25px; height: 25px; border-radius: 9px; }
        .assistant-welcome-spark-one { top: 1px; right: 0; }
        .assistant-welcome-spark-two { bottom: 0; left: -1px; }
        .assistant-welcome-tags { gap: 0.35rem; margin-top: 0.75rem; }
        .assistant-welcome-tags span { font-size: 0.67rem; padding: 0.24rem 0.5rem; }
        .st-key-chat_suggestions { margin-top: 0.65rem; }
        .weather-hero {
            align-items: flex-start;
            padding: 0.85rem;
            border-radius: 15px;
        }
        .weather-hero-icon { width: 2.6rem; height: 2.6rem; border-radius: 13px; }
        .weather-hero h2 { font-size: 1.05rem; }
        .weather-hero p { font-size: 0.74rem; }
        .weather-source-badge { display: none; }
        .weather-day-card { min-height: 185px; padding: 0.85rem; }
        .st-key-chat_thread [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            max-width: 92%;
        }
        .st-key-planning_conversation_panel {
            padding: 0.75rem 0.65rem 0.08rem;
            border-radius: 16px;
        }
        .st-key-planning_conversation_panel [data-testid="stChatMessage"] {
            max-width: 100%;
        }
        .transport-intro {
            padding: 0.85rem;
            border-radius: 15px;
        }
        .transport-provider-card {
            min-height: auto;
            padding: 0.85rem;
        }
        .transport-provider-card p {
            min-height: 0;
        }
        .planning-conversation-heading {
            margin-top: 1.15rem;
        }
        .planning-hero {
            padding: 1.05rem 1.1rem;
        }
        .st-key-planning_form_card {
            padding: 1rem 0.9rem 0.9rem;
            border-radius: 17px;
        }
        .planning-hero-badge {
            width: 2.6rem;
            height: 2.6rem;
        }
        .planning-hero-badge .lucide {
            width: 1.3rem;
            height: 1.3rem;
        }
        .planning-hero-title {
            font-size: 1.3rem !important;
        }
        .itinerary-day-body {
            padding: 0.75rem 0.8rem;
        }
    }
    @media (max-width: 520px) {
        .assistant-welcome-layout { grid-template-columns: minmax(0, 1fr); }
        .assistant-welcome-art { display: none; }
    }

    /* --- Fiche de séjour : hero, navigation par jour et timeline --- */
    .resp-trip {
        display: flex;
        flex-direction: column;
        gap: 0.9rem;
    }
    .itinerary-summary,
    .itinerary-hero {
        position: relative;
        display: flex;
        flex-wrap: wrap;
        align-items: flex-end;
        gap: 1rem 1.5rem;
        overflow: hidden;
        margin: 0;
        padding: 1.35rem 1.4rem 1.3rem;
        border-radius: 22px;
        background:
            radial-gradient(circle at 100% 0%, rgba(94, 234, 212, 0.24), transparent 46%),
            linear-gradient(135deg, #0b3b3c 0%, #0f5b57 52%, #0e7490 100%);
        border: 1px solid rgba(255, 255, 255, 0.1);
        color: #ffffff;
        box-shadow: 0 18px 40px rgba(15, 61, 62, 0.22);
    }
    .itinerary-summary::after,
    .itinerary-hero::after {
        content: "";
        position: absolute;
        top: -110px;
        right: -70px;
        width: 260px;
        height: 260px;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(94, 234, 212, 0.28) 0%, rgba(94, 234, 212, 0) 68%);
        pointer-events: none;
    }
    .itinerary-hero-main {
        position: relative;
        z-index: 1;
        flex: 1 1 320px;
        min-width: 0;
    }
    .itinerary-summary-kicker,
    .itinerary-hero-kicker {
        position: relative;
        z-index: 1;
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        font-size: 0.66rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: #99f6e4;
    }
    .itinerary-summary-kicker .lucide,
    .itinerary-hero-kicker .lucide {
        width: 0.85rem;
        height: 0.85rem;
    }
    .itinerary-summary-title,
    .itinerary-hero-title {
        position: relative;
        z-index: 1;
        margin: 0.35rem 0 0.75rem;
        font-size: clamp(1.35rem, 2.1vw, 1.65rem);
        font-weight: 750;
        line-height: 1.2;
        letter-spacing: -0.015em;
        color: #ffffff;
    }
    .itinerary-summary-meta,
    .itinerary-hero-meta {
        position: relative;
        z-index: 1;
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
    }
    .itinerary-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.32rem;
        padding: 0.3rem 0.7rem;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.12);
        border: 1px solid rgba(255, 255, 255, 0.2);
        color: #f0fdfa;
        font-size: 0.73rem;
        font-weight: 600;
        line-height: 1.3;
        backdrop-filter: blur(4px);
    }
    .itinerary-pill .lucide {
        width: 0.82rem;
        height: 0.82rem;
    }
    .itinerary-pill-accent {
        background: #5eead4;
        border-color: #5eead4;
        color: #0b3b3c;
    }
    .itinerary-pill-muted {
        color: #ccfbf1;
    }
    .itinerary-day-nav {
        position: relative;
        z-index: 1;
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        margin-left: auto;
        max-width: 100%;
    }
    .itinerary-day-link {
        display: flex;
        align-items: center;
        gap: 0.55rem;
        min-width: 7.4rem;
        padding: 0.55rem 0.75rem;
        border-radius: 14px;
        background: rgba(255, 255, 255, 0.1);
        border: 1px solid rgba(255, 255, 255, 0.18);
        color: #ffffff !important;
        text-decoration: none !important;
        backdrop-filter: blur(6px);
        transition: background 160ms ease, border-color 160ms ease, transform 160ms ease;
    }
    .itinerary-day-link:hover {
        background: rgba(255, 255, 255, 0.18);
        border-color: rgba(94, 234, 212, 0.55);
        transform: translateY(-1px);
        text-decoration: none;
    }
    .itinerary-day-link:focus-visible {
        outline: 2px solid #5eead4;
        outline-offset: 2px;
    }
    .itinerary-day-link-dot {
        flex: 0 0 auto;
        width: 0.5rem;
        height: 0.5rem;
        border-radius: 50%;
        background: #5eead4;
        box-shadow: 0 0 0 4px rgba(94, 234, 212, 0.16);
    }
    .itinerary-day-link-body {
        display: flex;
        flex-direction: column;
        min-width: 0;
    }
    .itinerary-day-link-label {
        font-size: 0.8rem;
        font-weight: 700;
        line-height: 1.2;
        color: #ffffff;
    }
    .itinerary-day-link-meta {
        margin-top: 0.08rem;
        font-size: 0.66rem;
        font-weight: 600;
        line-height: 1.25;
        color: rgba(204, 251, 241, 0.8);
    }
    .resp-intro .resp-paragraph {
        margin: 0;
        color: #3f5f5d;
        font-size: 0.92rem;
        line-height: 1.65;
    }
    .resp-budget-note {
        display: flex;
        align-items: flex-start;
        gap: 0.75rem;
        padding: 0.85rem 0.95rem;
        border-radius: 16px;
        background: linear-gradient(135deg, #fffdf7 0%, #fffbeb 100%);
        border: 1px solid #fde9b8;
        border-left: 3px solid #f59e0b;
        box-shadow: 0 4px 14px rgba(180, 83, 9, 0.05);
    }
    .resp-budget-icon {
        flex: 0 0 auto;
        display: flex;
        align-items: center;
        justify-content: center;
        width: 2rem;
        height: 2rem;
        border-radius: 10px;
        background: #fef3c7;
        color: #b45309;
    }
    .resp-budget-body {
        min-width: 0;
        font-size: 0.82rem;
        line-height: 1.55;
        color: #6b4e0b;
    }
    .resp-budget-title {
        margin-bottom: 0.12rem;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.07em;
        text-transform: uppercase;
        color: #b45309;
    }
    .resp-budget-text {
        margin: 0;
        color: #6b4e0b;
        line-height: 1.6;
    }
    .resp-budget-body strong {
        color: #7c4a03;
    }
    .itinerary-days {
        display: flex;
        flex-direction: column;
        gap: 1rem;
    }
    .itinerary-day {
        margin-bottom: 0;
        border-radius: 20px;
        background: #ffffff;
        border: 1px solid #dcebe8;
        box-shadow: 0 10px 28px rgba(15, 61, 62, 0.05);
        overflow: hidden;
        scroll-margin-top: 1rem;
    }
    .itinerary-day-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.75rem;
        padding: 0.9rem 1.1rem;
        background: linear-gradient(90deg, #eefbf8 0%, #ffffff 74%);
        border-bottom: 1px solid #e3f1ee;
    }
    .itinerary-day-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.42rem;
        padding: 0.34rem 0.9rem;
        border-radius: 999px;
        background: linear-gradient(135deg, #0f766e, #0e7490);
        color: #ffffff;
        font-size: 0.82rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        box-shadow: 0 4px 12px rgba(15, 118, 110, 0.24);
    }
    .itinerary-day-badge::before {
        content: "";
        width: 0.42rem;
        height: 0.42rem;
        border-radius: 50%;
        background: #5eead4;
        box-shadow: 0 0 0 3px rgba(94, 234, 212, 0.22);
    }
    .itinerary-day-count {
        padding: 0.18rem 0.6rem;
        border-radius: 999px;
        background: #ffffff;
        border: 1px solid #dcefeb;
        font-size: 0.72rem;
        font-weight: 600;
        color: #52706e;
    }
    .itinerary-day-body {
        display: flex;
        flex-direction: column;
        gap: 0.75rem;
        padding: 0.95rem 1.1rem 1.05rem;
    }
    .itinerary-section-title {
        display: flex;
        align-items: center;
        gap: 0.35rem;
        margin-bottom: 0.45rem;
        font-size: 0.67rem;
        font-weight: 750;
        letter-spacing: 0.07em;
        text-transform: uppercase;
        color: #52706e;
    }
    .itinerary-section-title .lucide {
        width: 0.82rem;
        height: 0.82rem;
    }
    .itinerary-slot-label {
        display: flex;
        align-items: center;
        gap: 0.4rem;
        margin-bottom: 0.45rem;
        font-size: 0.66rem;
        font-weight: 750;
        letter-spacing: 0.07em;
        text-transform: uppercase;
        color: var(--slot-accent, #0f766e);
    }
    .itinerary-places {
        display: flex;
        flex-direction: column;
        gap: 0.6rem;
    }
    .itinerary-slots {
        display: flex;
        flex-direction: column;
        gap: 0.8rem;
    }
    .itinerary-slot {
        --slot-accent: #0f766e;
        --slot-bg: #f0fdfa;
        display: grid;
        grid-template-columns: 2.2rem minmax(0, 1fr);
        gap: 0.75rem;
        padding: 0;
        border: none;
        border-radius: 0;
        background: transparent;
    }
    .itinerary-slot--stay {
        --slot-accent: #0f766e;
        --slot-bg: #f0fdfa;
    }
    .itinerary-slot--activity {
        --slot-accent: #b45309;
        --slot-bg: #fffbeb;
    }
    .itinerary-slot--food {
        --slot-accent: #c2410c;
        --slot-bg: #fff7ed;
    }
    .itinerary-slot-rail {
        position: relative;
        display: flex;
        justify-content: center;
        padding-top: 0.05rem;
    }
    .itinerary-slot:not(:last-child) .itinerary-slot-rail::after {
        content: "";
        position: absolute;
        top: 2.35rem;
        bottom: -0.95rem;
        left: 50%;
        width: 2px;
        transform: translateX(-50%);
        background: linear-gradient(180deg, rgba(15, 118, 110, 0.24), rgba(15, 118, 110, 0.05));
    }
    .itinerary-slot-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 2.2rem;
        height: 2.2rem;
        border-radius: 50%;
        background: var(--slot-accent, #0f766e);
        color: #ffffff;
        box-shadow: 0 6px 16px rgba(15, 61, 62, 0.18);
    }
    .itinerary-slot-icon .lucide {
        width: 0.95rem;
        height: 0.95rem;
        color: #ffffff;
    }
    .itinerary-slot-content {
        min-width: 0;
        padding: 0.8rem 0.95rem 0.9rem;
        border-radius: 16px;
        background: linear-gradient(180deg, var(--slot-bg) 0%, #ffffff 64%);
        border: 1px solid #e1eeeb;
        border-left: 3px solid var(--slot-accent, #0f766e);
        box-shadow: 0 4px 14px rgba(15, 61, 62, 0.035);
    }
    .itinerary-place {
        padding: 0.75rem 0.85rem;
        border-radius: 14px;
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
        gap: 0.45rem;
    }
    .itinerary-place-name {
        font-size: 1.04rem;
        font-weight: 750;
        line-height: 1.3;
        letter-spacing: -0.01em;
        color: #0f3d3e;
    }
    .itinerary-category {
        display: inline-block;
        padding: 0.12rem 0.55rem;
        border-radius: 999px;
        background: #ffffff;
        border: 1px solid rgba(15, 118, 110, 0.16);
        color: #0f5132;
        font-size: 0.68rem;
        font-weight: 650;
        text-transform: capitalize;
    }
    .itinerary-slot--activity .itinerary-category {
        background: #fffbeb;
        border-color: #fde68a;
        color: #92400e;
    }
    .itinerary-slot--food .itinerary-category {
        background: #fff7ed;
        border-color: #fed7aa;
        color: #9a3412;
    }
    .itinerary-place-desc {
        margin: 0.35rem 0 0;
        font-size: 0.85rem;
        line-height: 1.6;
        color: #3f5f5d;
    }
    .itinerary-price-row {
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.35rem;
        margin-top: 0.55rem;
        max-width: 100%;
    }
    .itinerary-price-amount,
    .itinerary-price-status {
        display: inline-flex;
        align-items: center;
        gap: 0.32rem;
        padding: 0.22rem 0.58rem;
        border: 1px solid transparent;
        border-radius: 999px;
        font-size: 0.73rem;
        line-height: 1.3;
    }
    .itinerary-price-amount {
        background: #f1f5f9;
        color: #243b53;
        font-variant-numeric: tabular-nums;
    }
    .itinerary-price-amount .lucide {
        flex: 0 0 auto;
        color: #52677f;
    }
    .itinerary-price-status {
        font-weight: 700;
    }
    .itinerary-price-confirmed .itinerary-price-status {
        background: #ecfdf5;
        border-color: #bbf7d0;
        color: #166534;
    }
    .itinerary-price-estimated .itinerary-price-status {
        background: #fffbeb;
        border-color: #fde68a;
        color: #92400e;
    }
    .itinerary-price-unavailable .itinerary-price-status {
        background: #f1f5f9;
        border-color: #dbe3ec;
        color: #52677f;
    }
    .itinerary-meta {
        display: flex;
        flex-wrap: wrap;
        gap: 0.35rem 0.5rem;
        margin-top: 0.6rem;
        font-size: 0.76rem;
        line-height: 1.4;
        color: #476565;
    }
    .itinerary-meta-item {
        display: inline-flex;
        align-items: center;
        gap: 0.34rem;
        padding: 0.2rem 0.5rem;
        border-radius: 8px;
        background: rgba(15, 118, 110, 0.055);
    }
    .itinerary-meta-item .lucide {
        flex: 0 0 auto;
        width: 0.82rem;
        height: 0.82rem;
        color: var(--slot-accent, #0f766e);
    }
    .itinerary-links {
        display: flex;
        flex-wrap: wrap;
        gap: 0.45rem;
        margin-top: 0.75rem;
    }
    .itinerary-links a {
        display: inline-flex;
        align-items: center;
        gap: 0.32rem;
        padding: 0.36rem 0.75rem;
        border-radius: 999px;
        background: #ffffff;
        border: 1px solid rgba(15, 118, 110, 0.22);
        color: #0f766e;
        font-size: 0.73rem;
        font-weight: 650;
        line-height: 1.25;
        text-decoration: none;
        box-shadow: 0 1px 2px rgba(15, 61, 62, 0.04);
        transition: background 140ms ease, border-color 140ms ease, transform 140ms ease;
    }
    .itinerary-links a .lucide {
        width: 0.8rem;
        height: 0.8rem;
    }
    .itinerary-links a:hover {
        background: #f0fdfa;
        border-color: #0f766e;
        color: #0f3d3e;
        text-decoration: none;
        transform: translateY(-1px);
    }
    .itinerary-links a:focus-visible {
        outline: 2px solid #0f766e;
        outline-offset: 2px;
    }
    .itinerary-links a.itinerary-action-primary {
        background: linear-gradient(135deg, #0f766e, #0e7490);
        border-color: transparent;
        color: #ffffff;
        box-shadow: 0 4px 12px rgba(15, 118, 110, 0.22);
    }
    .itinerary-links a.itinerary-action-primary:hover {
        background: linear-gradient(135deg, #0d5f59, #0c6580);
        color: #ffffff;
    }
    .itinerary-free {
        padding: 0.7rem 0.8rem;
        border-radius: 14px;
        background: #f8fafc;
        border: 1px dashed #cbd5e1;
        color: #64748b;
        font-size: 0.82rem;
        font-style: italic;
    }
    .itinerary-travel {
        padding: 0.75rem 0.85rem;
        border-radius: 14px;
        background: #f0f9ff;
        border: 1px solid #bae6fd;
        color: #0c4a6e;
    }
    .itinerary-travel .itinerary-section-title {
        margin-bottom: 0.35rem;
        color: #0369a1;
    }
    .itinerary-travel-leg {
        font-size: 0.79rem;
        line-height: 1.55;
    }
    .itinerary-travel-route {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.4rem 0.65rem;
        color: #164e63;
    }
    .itinerary-travel-kind {
        padding: 0.08rem 0.45rem;
        border-radius: 999px;
        background: #e0f2fe;
        color: #075985;
        font-size: 0.66rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.035em;
    }
    .itinerary-travel-kind-estimated {
        background: #fffbeb;
        color: #92400e;
    }
    .itinerary-travel-stats {
        display: flex;
        flex-wrap: wrap;
        gap: 0.35rem;
        margin-top: 0.35rem;
    }
    .itinerary-travel-stat {
        display: inline-flex;
        align-items: center;
        gap: 0.28rem;
        padding: 0.18rem 0.48rem;
        border: 1px solid rgba(3, 105, 161, 0.11);
        border-radius: 8px;
        background: rgba(255, 255, 255, 0.75);
        color: #164e63;
        font-size: 0.72rem;
        font-variant-numeric: tabular-nums;
    }
    .itinerary-travel-stat .lucide {
        width: 0.75rem;
        height: 0.75rem;
        color: #0284c7;
    }
    .itinerary-travel-source {
        margin-top: 0.28rem;
        font-size: 0.7rem;
    }
    .itinerary-travel-leg + .itinerary-travel-leg {
        margin-top: 0.25rem;
        padding-top: 0.25rem;
        border-top: 1px dashed rgba(3, 105, 161, 0.16);
    }
    .itinerary-travel-cost-row {
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto;
        align-items: center;
        gap: 0.15rem 0.55rem;
        margin-top: 0.3rem;
        padding-top: 0.35rem;
        border-top: 1px dashed rgba(3, 105, 161, 0.16);
    }
    .itinerary-travel-cost-name {
        min-width: 0;
        color: #164e63;
        font-size: 0.74rem;
        overflow-wrap: anywhere;
    }
    .itinerary-travel-cost-row .itinerary-price-row {
        justify-self: end;
        margin: 0;
    }
    .itinerary-travel-cost-row .itinerary-price-amount,
    .itinerary-travel-cost-row .itinerary-price-status {
        padding: 0.16rem 0.44rem;
        font-size: 0.68rem;
    }
    .itinerary-travel-retrieved {
        grid-column: 1 / -1;
        color: #64808a;
        font-size: 0.66rem;
    }
    .itinerary-travel-leg a {
        color: #0f766e;
        font-weight: 600;
        text-decoration: none;
    }
    .itinerary-travel-leg a:hover {
        text-decoration: underline;
    }
    .itinerary-notes {
        padding: 0.6rem 0.75rem;
        border-radius: 12px;
        background: #fffbeb;
        border: 1px solid #fde68a;
        border-left: 3px solid #f59e0b;
        color: #92700c;
        font-size: 0.76rem;
        line-height: 1.5;
    }
    /* Organisation des jours : cartes distinctes, hiérarchie et respiration */
    .itinerary-days {
        gap: 1.15rem;
        margin-top: 1rem;
    }
    .itinerary-day {
        border-color: #d8e8e5;
        box-shadow: 0 12px 30px rgba(15, 61, 62, 0.065);
        transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
    }
    .itinerary-day:hover {
        border-color: rgba(15, 118, 110, 0.32);
        box-shadow: 0 16px 36px rgba(15, 61, 62, 0.09);
        transform: translateY(-1px);
    }
    .itinerary-day-head {
        min-height: 3.6rem;
        padding: 0.85rem 1.15rem;
        background: linear-gradient(105deg, #eaf8f5 0%, #f7fbff 68%, #ffffff 100%);
    }
    .itinerary-day-body {
        gap: 0.9rem;
        padding: 1rem 1.15rem 1.15rem;
    }
    .itinerary-section {
        min-width: 0;
        padding: 0.8rem 0.9rem 0.9rem;
        border: 1px solid #e5efed;
        border-radius: 16px;
        background: linear-gradient(180deg, #fbfefd 0%, #ffffff 100%);
    }
    .itinerary-section-title {
        margin-bottom: 0.65rem;
        color: #3f6662;
    }
    .itinerary-places {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
        align-items: stretch;
        gap: 0.65rem;
    }
    .itinerary-places .itinerary-place {
        height: 100%;
        padding: 0.8rem 0.85rem;
        background: #ffffff;
        border-color: #e1ece9;
        box-shadow: 0 3px 10px rgba(15, 61, 62, 0.035);
    }
    .itinerary-slot-content {
        box-shadow: 0 5px 16px rgba(15, 61, 62, 0.045);
    }
    .itinerary-travel {
        padding: 0.85rem 0.95rem;
        border-color: #c8e5ef;
        box-shadow: inset 3px 0 0 #38a3c4;
    }
    @media (max-width: 768px) {
        .itinerary-summary,
        .itinerary-hero {
            align-items: stretch;
            gap: 0.85rem;
            padding: 1.05rem 1.05rem 1.1rem;
            border-radius: 18px;
        }
        .itinerary-summary-title,
        .itinerary-hero-title {
            font-size: 1.25rem;
        }
        .itinerary-day-nav {
            width: 100%;
            margin-left: 0;
            flex-wrap: nowrap;
            overflow-x: auto;
            padding-bottom: 0.15rem;
            scrollbar-width: none;
        }
        .itinerary-day-nav::-webkit-scrollbar {
            display: none;
        }
        .itinerary-day-link {
            flex: 0 0 auto;
            min-width: 6.8rem;
            padding: 0.45rem 0.65rem;
        }
        .itinerary-day-body {
            padding: 0.8rem 0.75rem 0.9rem;
        }
        .itinerary-day-head {
            padding: 0.75rem 0.8rem;
        }
        .itinerary-section {
            padding: 0.7rem 0.65rem 0.75rem;
        }
        .itinerary-places {
            grid-template-columns: minmax(0, 1fr);
        }
        .itinerary-slot {
            grid-template-columns: 1.9rem minmax(0, 1fr);
            gap: 0.55rem;
        }
        .itinerary-slot-icon {
            width: 1.9rem;
            height: 1.9rem;
        }
        .itinerary-slot:not(:last-child) .itinerary-slot-rail::after {
            top: 2.05rem;
        }
        .itinerary-slot-content {
            padding: 0.7rem 0.75rem 0.8rem;
        }
        .itinerary-place-name {
            font-size: 0.98rem;
        }
    }
</style>
"""
st.markdown(_CSS, unsafe_allow_html=True)

_WIDGET_ICON_TARGETS: list[tuple[str, str]] = [
    (".st-key-sidebar_logout button", "log-out"),
    (".st-key-auth_login_tab button", "log-in"),
    (".st-key-auth_signup_tab button", "user-plus"),
    (".st-key-login_submit button", "log-in"),
    (".st-key-signup_submit button", "user-plus"),
    (".st-key-new_conversation_button button", "square-pen"),
    ('[class*="st-key-delete_conversation_"] button', "trash-2"),
    (".st-key-dashboard_open_plan_conversation button", "message-square-text"),
    (".st-key-dashboard_plan_trip button", "route"),
    (".st-key-dashboard_ask_agent button", "message-circle"),
    (".st-key-dashboard_view_budget button", "wallet"),
    (".st-key-dashboard_user_space button", "user-round"),
    (".st-key-dashboard_first_plan button", "route"),
    ('[class*="st-key-dashboard_open_conversation_"] button', "message-square-text"),
    (".st-key-planning_continue_chat button", "message-square-text"),
    (".st-key-planning_submit button", "route"),
    (".st-key-budget_open_planning button", "map"),
    (".st-key-budget_estimate_submit button", "wallet"),
    (".st-key-retry_message_button button", "rotate-ccw"),
    ('[class*="st-key-sources_"] button[data-testid="stPopoverButton"]', "book-open"),
    ('[class*="st-key-details_"] button[data-testid="stPopoverButton"]', "route"),
    (".st-key-profile_edit_expander summary", "square-pen"),
    (".st-key-password_change_expander summary", "lock"),
    (".st-key-profile_update_submit button", "square-pen"),
    (".st-key-password_change_submit button", "lock"),
    ('[class*="st-key-history_item_trip_planning_"] summary', "map"),
    ('[class*="st-key-history_item_tourism_search_"] summary', "map-pin"),
    ('[class*="st-key-history_item_restaurants_"] summary', "utensils"),
    ('[class*="st-key-history_item_accommodations_"] summary', "bed-double"),
    ('[class*="st-key-history_item_activities_"] summary', "ticket"),
    ('[class*="st-key-history_item_budget_"] summary', "wallet"),
    ('[class*="st-key-history_item_general_"] summary', "message-circle"),
    ('[class*="st-key-chat_map_expander_"] summary', "map"),
    ('[class*="st-key-chat_itinerary_expander_"] summary', "route"),
    ('[class*="st-key-chat_budget_expander_"] summary', "wallet"),
    ('[class*="st-key-chat_itinerary_sources_"] summary', "link"),
    ('[class*="st-key-budget_detail_"] summary', "receipt-text"),
    ('[class*="st-key-dashboard_budget_detail"] summary', "receipt-text"),
    ('[class*="st-key-planning_budget_detail"] summary', "receipt-text"),
    ('[class*="st-key-chat_budget_detail_"] summary', "receipt-text"),
]
st.markdown(lucide_widget_css(_WIDGET_ICON_TARGETS), unsafe_allow_html=True)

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
            render_api_error(exc)
            st.stop()


@lru_cache(maxsize=1)
def _auth_background_uri() -> str:
    """Retourne l'image de fond de la page de connexion en data URI."""
    for directory in ("Images", "images"):
        path = PROJECT_ROOT / directory / "backround_login.jpg"
        if path.is_file():
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            return f"url('data:image/jpeg;base64,{encoded}')"
    return "none"


_AUTH_CSS = """
<style>
    .stApp {
        background-image:
            linear-gradient(
                105deg,
                rgba(3, 10, 24, 0.86) 0%,
                rgba(4, 18, 38, 0.62) 48%,
                rgba(3, 10, 24, 0.78) 100%
            ),
            __AUTH_BG__;
        background-size: cover;
        background-position: center;
        background-repeat: no-repeat;
        background-attachment: fixed;
        min-height: 100vh;
    }
    [data-testid="stAppViewContainer"] {
        background: transparent;
    }
    [data-testid="stHeader"] {
        background: transparent;
    }
    [data-testid="stToolbar"],
    [data-testid="stDecoration"],
    footer {
        display: none;
    }
    .block-container {
        max-width: 1280px;
        padding-top: 2.2rem !important;
        padding-bottom: 2.2rem !important;
    }
    .st-key-auth_layout {
        max-width: 1160px;
        margin: 0 auto;
    }
    /* Panneau de présentation (gauche) */
    .auth-hero {
        color: #ffffff;
        padding: 0.5rem 0;
        max-width: 580px;
    }
    .auth-brand {
        display: inline-flex;
        align-items: center;
        gap: 0.5rem;
        padding: 0.42rem 0.9rem;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.10);
        border: 1px solid rgba(255, 255, 255, 0.22);
        backdrop-filter: blur(12px);
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: #ccfbf1;
    }
    .auth-brand .lucide {
        width: 1rem;
        height: 1rem;
        color: #5eead4;
    }
    .auth-hero h1 {
        margin: 1.15rem 0 0.85rem !important;
        padding: 0 !important;
        color: #ffffff !important;
        font-size: clamp(2.35rem, 4vw, 3.65rem) !important;
        font-weight: 800 !important;
        line-height: 1.05 !important;
        letter-spacing: -0.035em;
        text-shadow: 0 10px 34px rgba(0, 0, 0, 0.38);
    }
    .auth-hero h1 span {
        background: linear-gradient(90deg, #5eead4 0%, #7dd3fc 55%, #fde68a 100%);
        -webkit-background-clip: text;
        background-clip: text;
        color: transparent;
    }
    .auth-hero-subtitle {
        margin: 0 0 1.5rem;
        max-width: 48ch;
        color: rgba(226, 232, 240, 0.88);
        font-size: 1.02rem;
        line-height: 1.7;
    }
    .auth-features {
        display: grid;
        gap: 0.65rem;
    }
    .auth-feature {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        padding: 0.72rem 0.9rem;
        border-radius: 14px;
        background: rgba(255, 255, 255, 0.08);
        border: 1px solid rgba(255, 255, 255, 0.14);
        backdrop-filter: blur(10px);
    }
    .auth-feature-icon {
        flex: 0 0 auto;
        width: 2.15rem;
        height: 2.15rem;
        border-radius: 11px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: linear-gradient(135deg, rgba(20, 184, 166, 0.38), rgba(14, 165, 233, 0.32));
        border: 1px solid rgba(255, 255, 255, 0.16);
        color: #ccfbf1;
    }
    .auth-feature-icon .lucide {
        width: 1.15rem;
        height: 1.15rem;
    }
    .auth-feature strong {
        display: block;
        margin-bottom: 0.05rem;
        color: #f8fafc;
        font-size: 0.86rem;
        font-weight: 700;
    }
    .auth-feature span {
        color: rgba(203, 213, 225, 0.86);
        font-size: 0.78rem;
        line-height: 1.4;
    }
    /* Carte vitrée du formulaire (droite) */
    .st-key-auth_panel {
        background: rgba(7, 19, 38, 0.68);
        border: 1px solid rgba(255, 255, 255, 0.17);
        border-radius: 26px;
        padding: 1.55rem 1.55rem 1.3rem;
        box-shadow:
            0 30px 80px rgba(0, 0, 0, 0.45),
            inset 0 1px 0 rgba(255, 255, 255, 0.08);
        backdrop-filter: blur(22px);
        -webkit-backdrop-filter: blur(22px);
    }
    .st-key-auth_panel h2,
    .st-key-auth_panel h3 {
        color: #f8fafc !important;
    }
    .st-key-auth_panel [data-testid="stCaptionContainer"] p {
        color: rgba(203, 213, 225, 0.82) !important;
    }
    .st-key-auth_panel div[data-testid="stForm"] {
        background: transparent !important;
        border: none !important;
        padding: 0 !important;
        box-shadow: none !important;
    }
    .st-key-auth_panel .stButton > button {
        min-height: 2.75rem;
        border-radius: 12px !important;
        font-weight: 700;
        transition: all 0.18s ease;
    }
    .st-key-auth_panel .stButton > button[kind="secondary"] {
        background: rgba(255, 255, 255, 0.08) !important;
        border: 1px solid rgba(255, 255, 255, 0.17) !important;
        color: #e2e8f0 !important;
    }
    .st-key-auth_panel .stButton > button[kind="secondary"]:hover {
        background: rgba(255, 255, 255, 0.15) !important;
        border-color: rgba(255, 255, 255, 0.3) !important;
    }
    .st-key-auth_panel .stButton > button[kind="primary"],
    .st-key-auth_panel .stFormSubmitButton > button {
        background: linear-gradient(135deg, #14b8a6 0%, #0ea5e9 100%) !important;
        border: none !important;
        color: #ffffff !important;
        font-weight: 700;
        box-shadow: 0 12px 26px rgba(14, 165, 233, 0.30);
    }
    .st-key-auth_panel .stButton > button[kind="primary"] {
        min-height: 2.75rem;
        border-radius: 12px !important;
    }
    .st-key-auth_panel .stFormSubmitButton > button {
        min-height: 3rem;
        border-radius: 12px !important;
    }
    .st-key-auth_panel .stButton > button[kind="primary"]:hover,
    .st-key-auth_panel .stFormSubmitButton > button:hover {
        transform: translateY(-1px);
        filter: brightness(1.06);
        box-shadow: 0 16px 32px rgba(14, 165, 233, 0.38);
    }
    .auth-form-heading {
        margin-bottom: 1.1rem;
    }
    .auth-form-heading h2 {
        margin: 0 0 0.3rem !important;
        padding: 0 !important;
        color: #f8fafc !important;
        font-size: 1.45rem !important;
        font-weight: 750 !important;
        line-height: 1.25 !important;
        letter-spacing: -0.02em;
    }
    .auth-form-heading p {
        margin: 0;
        color: rgba(203, 213, 225, 0.85);
        font-size: 0.86rem;
        line-height: 1.5;
    }
    .st-key-auth_panel .stTextInput label p {
        color: #e2e8f0 !important;
        font-size: 0.82rem !important;
        font-weight: 600 !important;
    }
    .st-key-auth_panel [data-baseweb="input"] {
        background: rgba(255, 255, 255, 0.08) !important;
        border: 1px solid rgba(255, 255, 255, 0.18) !important;
        border-radius: 12px !important;
        transition: border-color 0.18s ease, box-shadow 0.18s ease;
    }
    .st-key-auth_panel [data-baseweb="input"]:focus-within {
        border-color: #2dd4bf !important;
        box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.18) !important;
    }
    .st-key-auth_panel [data-baseweb="base-input"] {
        background: transparent !important;
    }
    .st-key-auth_panel [data-baseweb="input"] input {
        background: transparent !important;
        color: #f8fafc !important;
        caret-color: #5eead4;
    }
    .st-key-auth_panel [data-baseweb="input"] input::placeholder {
        color: rgba(203, 213, 225, 0.5) !important;
    }
    .st-key-auth_panel [data-baseweb="input"] svg {
        fill: #cbd5e1;
    }
    .st-key-auth_panel [data-testid="stAlert"] {
        background: rgba(255, 255, 255, 0.09) !important;
        border: 1px solid rgba(255, 255, 255, 0.18) !important;
        border-radius: 12px !important;
    }
    .st-key-auth_panel [data-testid="stAlert"] p,
    .st-key-auth_panel [data-testid="stAlert"] div,
    .st-key-auth_panel [data-testid="stAlert"] span {
        color: #f1f5f9 !important;
    }
    .st-key-auth_panel [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) {
        background: rgba(239, 68, 68, 0.14) !important;
        border-color: rgba(248, 113, 113, 0.42) !important;
    }
    .st-key-auth_panel [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) p,
    .st-key-auth_panel [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) div,
    .st-key-auth_panel [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) span,
    .st-key-auth_panel [data-testid="stAlert"]:has([data-testid="stAlertContentError"]) svg {
        color: #fca5a5 !important;
        fill: #fca5a5 !important;
    }
    .auth-form-note {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 0.35rem;
        margin: 0.85rem 0 0 !important;
        text-align: center;
        color: rgba(203, 213, 225, 0.68) !important;
        font-size: 0.74rem;
        line-height: 1.5;
    }
    .auth-form-note .lucide {
        width: 0.85rem;
        height: 0.85rem;
        color: #5eead4;
    }
    @media (max-width: 900px) {
        .auth-hero {
            max-width: 100%;
            text-align: center;
        }
        .auth-hero-subtitle {
            margin-left: auto;
            margin-right: auto;
        }
        .auth-feature {
            text-align: left;
        }
        .st-key-auth_panel {
            padding: 1.25rem 1.15rem 1.1rem;
            border-radius: 20px;
        }
        .auth-form-heading h2 {
            font-size: 1.3rem !important;
        }
    }
</style>
"""


def _render_auth_screen() -> None:
    st.markdown(
        _AUTH_CSS.replace("__AUTH_BG__", _auth_background_uri()),
        unsafe_allow_html=True,
    )

    with st.container(key="auth_layout"):
        hero_col, auth_col = st.columns(
            [1.15, 0.85],
            gap="large",
            vertical_alignment="center",
        )
        with hero_col:
            st.markdown(
                f"""
                <div class="auth-hero">
                  <div class="auth-brand">{lucide_icon("globe")} Smart Tourism AI</div>
                  <h1>Vos voyages commencent <span>par une belle idée.</span></h1>
                  <p class="auth-hero-subtitle">
                    Planifiez un itinéraire sur mesure, explorez les lieux
                    incontournables et gardez le contrôle de votre budget —
                    le tout au même endroit.
                  </p>
                  <div class="auth-features">
                    <div class="auth-feature">
                      <div class="auth-feature-icon">{lucide_icon("compass")}</div>
                      <div>
                        <strong>Itinéraires intelligents</strong>
                        <span>Des programmes jour par jour adaptés à vos envies.</span>
                      </div>
                    </div>
                    <div class="auth-feature">
                      <div class="auth-feature-icon">{lucide_icon("map")}</div>
                      <div>
                        <strong>Cartes interactives</strong>
                        <span>Visualisez vos étapes, vos trajets et vos points d'intérêt.</span>
                      </div>
                    </div>
                    <div class="auth-feature">
                      <div class="auth-feature-icon">{lucide_icon("wallet")}</div>
                      <div>
                        <strong>Budget maîtrisé</strong>
                        <span>Estimez vos dépenses et ajustez votre séjour en toute sérénité.</span>
                      </div>
                    </div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with auth_col, st.container(key="auth_panel"):
            notice = st.session_state.pop("auth_notice", None)
            if notice:
                st.info(notice)

            nav_col_1, nav_col_2 = st.columns(2)
            with nav_col_1:
                if st.button(
                    "Connexion",
                    type="primary"
                    if st.session_state["auth_view"] == "login"
                    else "secondary",
                    width="stretch",
                    key="auth_login_tab",
                ):
                    st.session_state["auth_view"] = "login"
                    st.rerun()
            with nav_col_2:
                if st.button(
                    "Créer un compte",
                    type="primary"
                    if st.session_state["auth_view"] == "signup"
                    else "secondary",
                    width="stretch",
                    key="auth_signup_tab",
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
    full_name = (
        f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
        or "Voyageur"
    )
    user_email = str(user.get("email") or "")
    initials = "".join(
        part[0].upper() for part in full_name.split() if part
    )[:2] or "ST"
    st.markdown(
        f"""
        <div class="sidebar-brand">
          <div class="sidebar-brand-mark">
            {lucide_icon("globe")}
          </div>
          <div>
            <div class="sidebar-brand-title">Smart Tourism AI</div>
            <div class="sidebar-brand-subtitle">Assistant de voyage</div>
          </div>
        </div>
        <div class="sidebar-user">
          <div class="sidebar-avatar">{escape(initials)}</div>
          <div class="sidebar-user-info">
            <div class="sidebar-user-name" title="{escape(full_name)}">{escape(full_name)}</div>
            <div class="sidebar-user-email" title="{escape(user_email)}">{escape(user_email)}</div>
          </div>
        </div>
        <div class="sidebar-section-label">Navigation</div>
        """,
        unsafe_allow_html=True,
    )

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
    with st.container(key="sidebar_logout"):
        if st.button(
            "Se déconnecter",
            width="stretch",
        ):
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
