import os

import requests
import streamlit as st

st.set_page_config(
    page_title="Smart Tourism AI",
    page_icon="🌍",
    layout="wide",
)

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.title("Smart Tourism AI")
st.write("Bienvenue dans votre assistant intelligent de tourisme.")

with st.form("agent_form"):
    query = st.text_input(
        "Votre demande",
        placeholder="Ex : Planifie 3 jours à Marrakech, que visiter et où manger ?",
    )
    submitted = st.form_submit_button("Demander à l'agent")

if submitted:
    if not query.strip():
        st.warning("Veuillez saisir une demande.")
    else:
        try:
            response = requests.post(
                f"{API_URL}/api/agent/ask",
                json={"query": query},
                timeout=120,
            )
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            st.error(f"Impossible de contacter l'API : {exc}")
        else:
            st.subheader("Réponse de l'agent")
            st.write(data.get("response", ""))

            col1, col2, col3 = st.columns(3)
            col1.metric("Intention", data.get("intent", "-"))
            col2.metric("Confiance", f"{data.get('confidence', 0):.2f}")
            col3.metric("Source", data.get("analysis_source", "-"))

            places = data.get("places") or []
            if places:
                st.subheader("Lieux trouvés")
                for place in places:
                    st.markdown(
                        f"- **{place.get('name')}** ({place.get('category')})"
                        + (f" — {place['address']}" if place.get("address") else "")
                    )

            with st.expander("Étapes de l'agent"):
                for step in data.get("steps", []):
                    st.write(f"• {step}")
