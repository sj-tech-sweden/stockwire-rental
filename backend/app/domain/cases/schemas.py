from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class DateBuffersRead(BaseModel):
    pre_days: int = 1
    post_days: int = 1


class CaseRuleRead(BaseModel):
    id: str = ""
    matchType: Literal["product", "category", "product_type", "tag"] = "product"
    value: str = ""
    caseProductId: int
    reason: str = ""
    enabled: bool = True


class CaseSettingsRead(BaseModel):
    dateBuffers: DateBuffersRead = Field(default_factory=DateBuffersRead)
    rules: list[CaseRuleRead] = Field(default_factory=list)


class CaseRuleUpdate(CaseRuleRead):
    pass


class CaseSettingsUpdate(BaseModel):
    dateBuffers: DateBuffersRead = Field(default_factory=DateBuffersRead)
    rules: list[CaseRuleUpdate] = Field(default_factory=list)


class CaseCoverage(BaseModel):
    requirement_id: int
    product_id: int | None
    product_name: str
    needed: int
    case_units: int
    covered: int
    excess: int


class CaseSuggestion(BaseModel):
    tier: Literal["rule", "grouping"]
    case_product_id: int
    case_product_name: str
    case_device_id: int | None = None
    case_asset_tag: str | None = None
    reason: str
    reason_code: str
    coverage: list[CaseCoverage] = Field(default_factory=list)
    excess_units: int = 0
    match_ids: list[int] = Field(default_factory=list)


class CaseSuggestionsResponse(BaseModel):
    job_id: int
    effective_start: date | None = None
    effective_end: date | None = None
    pre_days: int = 1
    post_days: int = 1
    suggestions: list[CaseSuggestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class OverlappingJobRead(BaseModel):
    job_id: int
    job_code: str
    needed: int
    shortfall: int
    reclaimable_units: int


class ReclaimableExcess(BaseModel):
    product_id: int
    product_name: str
    excess_units: int
    carried_units: int
    overlapping_jobs: list[OverlappingJobRead] = Field(default_factory=list)


class CaseSettingsHistoryPayload(BaseModel):
    dateBuffers: dict[str, int]
    rules: list[dict[str, Any]]

    @field_validator("dateBuffers")
    @classmethod
    def _valid_buffers(cls, value: dict[str, int]) -> dict[str, int]:
        for key in ("pre_days", "post_days"):
            number = int(value.get(key, 0))
            if not 0 <= number <= 30:
                raise ValueError(f"{key} must be between 0 and 30")
        return value
