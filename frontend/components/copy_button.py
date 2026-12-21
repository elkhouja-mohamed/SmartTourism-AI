"""Bouton de copie de texte basé sur l'API presse-papiers du navigateur."""

import streamlit as st

_COPY_BUTTON = st.components.v2.component(
    "smart_tourism_copy_button",
    html=(
        '<button id="copy-response" type="button" '
        'aria-label="Copier la réponse">Copier</button>'
    ),
    css="""
    :host {
        display: inline-block;
    }
    #copy-response {
        background: transparent;
        border: 1px solid var(--st-border-color, #cbd5e1);
        border-radius: 999px;
        color: var(--st-text-color, #0f172a);
        cursor: pointer;
        font: inherit;
        font-size: 0.78rem;
        line-height: 1.2;
        padding: 0.3rem 0.7rem;
        transition: background 120ms ease, border-color 120ms ease;
    }
    #copy-response:hover {
        background: var(--st-secondary-background-color, #f1f5f9);
        border-color: var(--st-primary-color, #0f766e);
    }
    #copy-response:focus-visible {
        outline: 2px solid var(--st-primary-color, #0f766e);
        outline-offset: 2px;
    }
    #copy-response[data-state="copied"] {
        border-color: var(--st-primary-color, #0f766e);
        color: var(--st-primary-color, #0f766e);
    }
    """,
    js="""
    export default function (component) {
      const { data, parentElement } = component
      const button = parentElement.querySelector("#copy-response")
      if (!button) return

      const resetLabel = () => {
        button.textContent = "Copier"
        delete button.dataset.state
      }

      button.onclick = async () => {
        const text = (data && data.text) || ""
        if (!text) return
        try {
          await navigator.clipboard.writeText(text)
          button.textContent = "Copié !"
          button.dataset.state = "copied"
        } catch (error) {
          button.textContent = "Copie impossible"
          button.dataset.state = "error"
        }
        window.clearTimeout(button._copyResetTimer)
        button._copyResetTimer = window.setTimeout(resetLabel, 1800)
      }
    }
    """,
)


def copy_button(text: str, *, key: str) -> None:
    """Affiche un petit bouton qui copie `text` dans le presse-papiers."""
    _COPY_BUTTON(data={"text": text}, key=key, width="content")
