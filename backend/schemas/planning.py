"""Schémas Pydantic de la planification touristique et du budget."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.agent import AgentResponse
from backend.schemas.conversation import ConversationSummaryResponse
from tools.budget import DEFAULT_CURRENCY, SUPPORTED_CURRENCIES
from tools.models import Place
from tools.routing import normalize_routing_urls


class TripPlanRequest(BaseModel):
    """Paramètres du formulaire de planification d'un séjour."""

    destination: str = Field(min_length=2, max_length=255)
    days: int = Field(default=3, ge=1, le=30)
    adults: int = Field(default=1, ge=1, le=9)
    check_in_date: date | None = None
    check_out_date: date | None = None
    budget: float | None = Field(default=None, ge=0, le=10_000_000)
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)
    interests: list[str] = Field(default_factory=list, max_length=10)
    constraints: list[str] = Field(default_factory=list, max_length=10)
    conversation_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, max_length=255)

    @field_validator("destination")
    @classmethod
    def clean_destination(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("La destination doit contenir au moins 2 caractères.")
        return cleaned

    @model_validator(mode="after")
    def validate_stay_dates(self) -> "TripPlanRequest":
        if (self.check_in_date is None) != (self.check_out_date is None):
            raise ValueError("Les dates d'arrivée et de départ doivent être renseignées ensemble.")
        if self.check_in_date and self.check_out_date and self.check_out_date <= self.check_in_date:
            raise ValueError("La date de départ doit être postérieure à la date d'arrivée.")
        if self.check_in_date and (self.check_out_date - self.check_in_date).days != self.days:
            raise ValueError("La durée doit correspondre à l'intervalle entre les dates.")
        return self

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("La devise doit être un code ISO à 3 lettres (MAD, EUR...).")
        if cleaned not in SUPPORTED_CURRENCIES:
            raise ValueError(
                "Devise non prise en charge. Devises supportées : "
                + ", ".join(SUPPORTED_CURRENCIES)
            )
        return cleaned

    @field_validator("interests", "constraints")
    @classmethod
    def clean_list(cls, values: list[str]) -> list[str]:
        cleaned = [str(value).strip() for value in values if str(value).strip()]
        return list(dict.fromkeys(cleaned))[:10]

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class BudgetEstimateRequest(BaseModel):
    """Paramètres d'une estimation budgétaire rapide."""

    destination: str = Field(min_length=2, max_length=255)
    days: int = Field(default=3, ge=1, le=30)
    adults: int = Field(default=1, ge=1, le=9)
    check_in_date: date | None = None
    check_out_date: date | None = None
    budget: float | None = Field(default=None, ge=0, le=10_000_000)
    currency: str = Field(default=DEFAULT_CURRENCY, min_length=3, max_length=3)
    conversation_id: int | None = Field(default=None, ge=1)

    @field_validator("destination")
    @classmethod
    def clean_destination(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("La destination doit contenir au moins 2 caractères.")
        return cleaned

    @model_validator(mode="after")
    def validate_stay_dates(self) -> "BudgetEstimateRequest":
        if (self.check_in_date is None) != (self.check_out_date is None):
            raise ValueError("Les dates d'arrivée et de départ doivent être renseignées ensemble.")
        if self.check_in_date and self.check_out_date and self.check_out_date <= self.check_in_date:
            raise ValueError("La date de départ doit être postérieure à la date d'arrivée.")
        if self.check_in_date and (self.check_out_date - self.check_in_date).days != self.days:
            raise ValueError("La durée doit correspondre à l'intervalle entre les dates.")
        return self

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("La devise doit être un code ISO à 3 lettres (MAD, EUR...).")
        if cleaned not in SUPPORTED_CURRENCIES:
            raise ValueError(
                "Devise non prise en charge. Devises supportées : "
                + ", ".join(SUPPORTED_CURRENCIES)
            )
        return cleaned


class TripPlanResponse(BaseModel):
    """Résultat complet d'une planification de séjour."""

    conversation: ConversationSummaryResponse
    agent: AgentResponse
    program: dict[str, Any] | None = None
    budget_report: dict[str, Any] | None = None
    budget_validation: dict[str, Any] | None = None
    budget_alternatives: dict[str, Any] | None = None
    places: list[Place] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)

    @field_validator(
        "program",
        "budget_report",
        "budget_validation",
        "budget_alternatives",
    )
    @classmethod
    def normalize_routing_links(cls, value: Any) -> Any:
        """Remplace les anciennes URL API OSRM par des liens cartographiques."""
        return normalize_routing_urls(value)

    @model_validator(mode="after")
    def sync_from_agent(self) -> "TripPlanResponse":
        """Garantit la cohérence des champs de premier niveau."""
        if self.program is None:
            self.program = self.agent.program
        if self.budget_report is None:
            self.budget_report = self.agent.budget_report
        if self.budget_validation is None:
            self.budget_validation = self.agent.budget_validation
        if self.budget_alternatives is None:
            self.budget_alternatives = self.agent.budget_alternatives
        if not self.places:
            self.places = list(self.agent.places)
        if not self.steps:
            self.steps = list(self.agent.steps)
        return self


class BudgetEstimateResponse(BaseModel):
    """Résultat d'une estimation budgétaire."""

    conversation: ConversationSummaryResponse
    agent: AgentResponse
    budget_report: dict[str, Any] | None = None
    budget_validation: dict[str, Any] | None = None
    budget_alternatives: dict[str, Any] | None = None
    places: list[Place] = Field(default_factory=list)

    @model_validator(mode="after")
    def sync_from_agent(self) -> "BudgetEstimateResponse":
        """Garantit la cohérence des champs de premier niveau."""
        if self.budget_report is None:
            self.budget_report = self.agent.budget_report
        if self.budget_validation is None:
            self.budget_validation = self.agent.budget_validation
        if self.budget_alternatives is None:
            self.budget_alternatives = self.agent.budget_alternatives
        if not self.places:
            self.places = list(self.agent.places)
        return self


class LatestPlanResponse(BaseModel):
    """Dernier programme enregistré pour l'utilisateur connecté."""

    found: bool = False
    conversation_id: int | None = None
    program: dict[str, Any] | None = None
    budget_report: dict[str, Any] | None = None
    budget_validation: dict[str, Any] | None = None
    budget_alternatives: dict[str, Any] | None = None
    places: list[Place] = Field(default_factory=list)
    entities: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None

    @field_validator(
        "program",
        "budget_report",
        "budget_validation",
        "budget_alternatives",
    )
    @classmethod
    def normalize_routing_links(cls, value: Any) -> Any:
        """Remplace les anciennes URL API OSRM par des liens cartographiques."""
        return normalize_routing_urls(value)
