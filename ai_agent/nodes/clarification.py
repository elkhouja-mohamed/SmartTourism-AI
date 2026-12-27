"""Nœud de clarification : demande les informations manquantes sans deviner.

L'agent s'arrête avant tout appel réseau/outil lorsqu'une information
indispensable manque (destination, programme existant, jour ou élément à
modifier). La réponse pose une question précise et l'échange est ajouté à
l'historique persistant.
"""

from __future__ import annotations

from typing import Any

from ai_agent.nodes.helpers import record_exchange
from ai_agent.state import AgentState, Intent

_CLARIFICATIONS = {
    "fr": {
        "missing_destination": (
            "Pour poursuivre, précisez la destination de votre demande "
            "(par exemple : « Hôtels à Marrakech » ou « Que visiter à Paris ? »)."
        ),
        "no_program": (
            "Je n'ai pas encore de programme enregistré dans cette conversation. "
            "Demandez d'abord la planification d'un séjour, puis indiquez la "
            "modification souhaitée (par exemple : « Remplace le restaurant du "
            "deuxième jour »)."
        ),
        "missing_modification_target": (
            "Que souhaitez-vous modifier dans votre programme : le restaurant, "
            "l'hébergement, l'activité ou un lieu ?"
        ),
        "missing_modification_day": (
            "Pour quel jour souhaitez-vous cette modification ? "
            "Précisez par exemple « le restaurant du jour 2 »."
        ),
        "modification_day_out_of_range": (
            "Le jour demandé dépasse la durée du programme enregistré ({days} jour(s)). "
            "Indiquez un jour entre 1 et {days}."
        ),
        "invalid_modification_day": (
            "Le jour demandé est invalide pour le programme enregistré. "
            "Indiquez un jour existant du programme."
        ),
        "budget": (
            "Pour estimer le budget, précisez la destination et la durée du séjour, "
            "ainsi que le montant et la devise souhaités si besoin."
        ),
        "general": (
            "Il me manque une précision pour répondre précisément. "
            "Indiquez la destination, la durée et le budget souhaités."
        ),
    },
    "en": {
        "missing_destination": "Which destination should I use for your request?",
        "no_program": (
            "There is no itinerary saved in this conversation yet. Ask me to plan "
            "a trip first, then tell me what you would like to change."
        ),
        "missing_modification_target": (
            "What would you like to change: a restaurant, accommodation, activity, or place?"
        ),
        "missing_modification_day": "Which day should I update?",
        "modification_day_out_of_range": (
            "That day is outside your saved {days}-day itinerary. "
            "Choose a day from 1 to {days}."
        ),
        "invalid_modification_day": "That day is not valid for your saved itinerary. Choose an existing day.",
        "budget": (
            "To estimate the budget, please provide the destination and trip duration, "
            "and optionally your budget and currency."
        ),
        "general": "I need one more detail to answer accurately. Please specify the destination, duration, and budget.",
    },
    "ar": {
        "missing_destination": "من فضلك حدّد الوجهة المطلوبة لأتمكن من مساعدتك.",
        "no_program": "لا يوجد برنامج رحلة محفوظ في هذه المحادثة بعد. اطلب أولاً تخطيط رحلة، ثم حدّد التغيير الذي تريده.",
        "missing_modification_target": "ما الذي تريد تغييره: مطعم أم إقامة أم نشاط أم مكان؟",
        "missing_modification_day": "ما اليوم الذي تريد تعديله؟",
        "modification_day_out_of_range": "اليوم المطلوب خارج برنامجك المحفوظ ومدته {days} أيام. اختر يوماً بين 1 و{days}.",
        "invalid_modification_day": "اليوم المطلوب غير صالح في برنامجك المحفوظ. اختر يوماً موجوداً في البرنامج.",
        "budget": "لتقدير الميزانية، حدّد الوجهة ومدة الرحلة، ويمكنك أيضاً ذكر المبلغ والعملة.",
        "general": "أحتاج إلى معلومة إضافية لأجيب بدقة. حدّد الوجهة والمدة والميزانية المطلوبة.",
    },
    "darija": {
        "missing_destination": "عافاك حدّد ليا الوجهة باش نقدر نعاونك.",
        "no_program": "مازال ما كاين حتى برنامج ديال الرحلة فهاد المحادثة. طلب مني نوجد ليك البرنامج الأول، ومن بعد قول ليا شنو بغيتي تبدل.",
        "missing_modification_target": "شنو بغيتي تبدل: المطعم، السكن، النشاط ولا شي بلاصة؟",
        "missing_modification_day": "فاش من نهار بغيتي ندير هاد التغيير؟",
        "modification_day_out_of_range": "النهار اللي طلبتي خارج البرنامج المسجل اللي فيه {days} أيام. اختار نهار من 1 حتى لـ {days}.",
        "invalid_modification_day": "النهار اللي طلبتي ما صالحش فالبرنامج المسجل. اختار شي نهار كاين فالبرنامج.",
        "budget": "باش نقدر الميزانية، عافاك حدّد الوجهة وشحال من نهار، وإلا بغيتي زيد الميزانية والعملة.",
        "general": "خاصني معلومة أخرى باش نجاوبك مزيان. حدّد الوجهة والمدة والميزانية.",
    },
}


def _clarification_response(state: AgentState) -> str:
    reason = state.get("clarification_reason")
    entities = state.get("entities") or {}
    program = state.get("program")
    language = str(state.get("language") or "fr")
    messages = _CLARIFICATIONS.get(language, _CLARIFICATIONS["fr"])

    if reason == "missing_destination":
        return messages["missing_destination"]
    if reason == "no_program":
        return messages["no_program"]
    if reason == "missing_modification_target":
        return messages["missing_modification_target"]
    if reason == "missing_modification_day":
        return messages["missing_modification_day"]
    if reason == "modification_day_out_of_range":
        days = None
        if isinstance(program, dict):
            days = program.get("days") or len(program.get("items") or [])
        if not days and isinstance(entities, dict):
            days = entities.get("duration_days")
        if days:
            return messages["modification_day_out_of_range"].format(days=int(days))
        return messages["invalid_modification_day"]

    intent = state.get("intent", Intent.GENERAL)
    if isinstance(intent, Intent) and intent == Intent.BUDGET:
        return messages["budget"]
    return messages["general"]


def clarification_node(state: AgentState) -> dict[str, Any]:
    """Formule une question ciblée et conserve l'échange dans l'historique."""
    response = _clarification_response(state)
    history = record_exchange(
        state.get("history"),
        state.get("query") or "",
        response,
    )
    missing = state.get("missing_fields") or []
    details = f" ({', '.join(str(item) for item in missing)})" if missing else ""
    return {
        "response": response,
        "places": [],
        "tool_calls": [],
        "tool_results": [],
        "history": history,
        "steps": [
            "Clarification nécessaire" + details,
        ],
    }
