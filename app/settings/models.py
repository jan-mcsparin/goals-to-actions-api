from typing import Literal

from pydantic import Field

from app.schemas import ApiModel

Intensity = Literal["easingOff", "normal", "goingHard"]

# The database spells two-word values in snake_case, JSON in camelCase.
INTENSITY_IN_DATABASE: dict[Intensity, str] = {
    "easingOff": "easing_off",
    "normal": "normal",
    "goingHard": "going_hard",
}
INTENSITY_IN_JSON: dict[str, Intensity] = {
    stored: sent for sent, stored in INTENSITY_IN_DATABASE.items()
}


PlanNextWeek = Literal["whenWeekStarts", "sundayEvening", "saturdayMorning", "fridayEvening"]

PLAN_NEXT_WEEK_IN_DATABASE: dict[PlanNextWeek, str] = {
    "whenWeekStarts": "when_week_starts",
    "sundayEvening": "sunday_evening",
    "saturdayMorning": "saturday_morning",
    "fridayEvening": "friday_evening",
}
PLAN_NEXT_WEEK_IN_JSON: dict[str, PlanNextWeek] = {
    stored: sent for sent, stored in PLAN_NEXT_WEEK_IN_DATABASE.items()
}


class Settings(ApiModel):
    """The person's settings. Nothing resets them or suggests changing them."""

    intensity: Intensity = Field(
        description="Sets the cap the week read marks each day against (ADR-013)."
    )
    plan_next_week: PlanNextWeek = Field(
        description="If the person hasn't planned next week, when it opens on its own: when "
        "the week starts (Monday), Sunday at 6 p.m., Saturday at 7 a.m. or Friday at 6 p.m., "
        "by the phone's clock."
    )

    @classmethod
    def from_stored(cls, intensity: str, plan_next_week: str) -> Settings:
        return cls(
            intensity=INTENSITY_IN_JSON[intensity],
            plan_next_week=PLAN_NEXT_WEEK_IN_JSON[plan_next_week],
        )


class IntensityChoice(ApiModel):
    intensity: Intensity


class PlanNextWeekChoice(ApiModel):
    plan_next_week: PlanNextWeek
