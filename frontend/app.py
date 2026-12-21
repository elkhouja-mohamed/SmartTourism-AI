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
from frontend.views.login import render_login
from frontend.views.signup import render_signup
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
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.75rem;
            padding-right: 0.75rem;
        }
        [data-testid="stChatMessage"] {
            border-radius: 14px;
            padding: 0.75rem 0.85rem;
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
    ("conversation_id", None),
    ("pending_prompt", None),
    ("retry_prompt", None),
    ("conversation_notice", None),
    ("conversation_error", None),
):
    st.session_state.setdefault(key, default)


def _clear_auth_state() -> None:
    st.session_state.pop("auth_token", None)
    st.session_state.pop("auth_user", None)
    st.session_state.pop("last_agent_result", None)
    st.session_state["conversation_id"] = None
    st.session_state.pop("pending_prompt", None)
    st.session_state.pop("retry_prompt", None)
    st.session_state.pop("conversation_notice", None)
    st.session_state.pop("conversation_error", None)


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

with st.sidebar:
    st.markdown("## 🌍 Smart Tourism AI")
    st.markdown(f"**{user.get('first_name', '')} {user.get('last_name', '')}**")
    st.caption(user.get("email", ""))
    st.divider()

    nav = st.radio(
        "Navigation",
        options=["agent", "espace"],
        format_func=lambda value: (
            "Assistant" if value == "agent" else "Mon espace"
        ),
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
else:
    render_agent_chat(token, _expire_session)
