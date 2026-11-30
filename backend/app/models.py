from datetime import datetime
import math
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Task(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    duration_minutes: int = Field(gt=0, le=24 * 60)
    dependencies: list[str] = Field(default_factory=list)
    deadline: datetime
    priority: int = Field(ge=1, le=5, default=3)
    resources: list[str] = Field(default_factory=list)
    requires_electricity: bool = False
    checkpoint_minutes: int = Field(ge=5, le=240, default=30)
    completed_minutes: int = Field(ge=0, default=0)

    @field_validator("deadline")
    @classmethod
    def deadline_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("deadline must be timezone-aware")
        return value


class OutageWindow(BaseModel):
    id: str
    start: datetime
    end: datetime
    status: Literal["planned", "confirmed", "historical"] = "planned"
    scope: str = "local"
    source: str = "manual"
    reason: str | None = None

    @field_validator("start", "end")
    @classmethod
    def outage_times_are_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("outage times must be timezone-aware")
        return value


class Workflow(BaseModel):
    horizon_start: datetime
    horizon_hours: int = Field(ge=1, le=72, default=12)
    tasks: list[Task] = Field(min_length=1, max_length=100)
    outages: list[OutageWindow] = Field(default_factory=list, max_length=500)
    historical_hourly_risk: dict[int, float] = Field(default_factory=dict)

    @field_validator("horizon_start")
    @classmethod
    def horizon_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("horizon_start must be timezone-aware")
        return value

    @field_validator("historical_hourly_risk")
    @classmethod
    def valid_risk_hours(cls, value: dict[int, float]) -> dict[int, float]:
        if any(hour < 0 or hour > 23 or not math.isfinite(risk) or risk < 0 or risk > 100 for hour, risk in value.items()):
            raise ValueError("historical risk must use hours 0-23 and a 0-100 relative index")
        return value


class Placement(BaseModel):
    task_id: str
    start: datetime
    end: datetime
    status: Literal["scheduled", "unscheduled"]
    reason: str | None = None
    checkpoint_minutes: int = 0


class ScheduleResult(BaseModel):
    solver_status: str
    placements: list[Placement]
    objective_score: int
    explanation: str
    generated_at: datetime
