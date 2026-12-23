from __future__ import annotations

from datetime import datetime, date
from decimal import Decimal
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, model_validator

from app.domain.shared_schemas import NonNegative

if TYPE_CHECKING:
    from app.domain.crew.models import CrewMember


class CrewRoleBase(BaseModel):
    name: str
    description: str | None = None
    is_default: bool = False
    sort_order: int = 0
    default_hourly_rate: Decimal | None = None
    default_daily_rate: Decimal | None = None


class CrewRoleCreate(CrewRoleBase):
    default_hourly_rate: NonNegative | None = None
    default_daily_rate: NonNegative | None = None


class CrewRoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    is_default: bool | None = None
    sort_order: int | None = None
    default_hourly_rate: NonNegative | None = None
    default_daily_rate: NonNegative | None = None


class CrewRoleRead(CrewRoleBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CrewSkillBase(BaseModel):
    name: str
    category: str | None = None


class CrewSkillCreate(CrewSkillBase):
    pass


class CrewSkillRead(CrewSkillBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CrewCertificationBase(BaseModel):
    name: str
    category: str | None = None


class CrewCertificationCreate(CrewCertificationBase):
    pass


class CrewCertificationRead(CrewCertificationBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CrewMemberCertificationItem(BaseModel):
    certification_id: int
    expiry_date: date | None = None


class CrewMemberBase(BaseModel):
    user_id: int | None = None
    supplier_id: int | None = None
    person_id: int | None = None  # Link to Person entity
    hourly_rate: Decimal | None = None
    daily_rate: Decimal | None = None
    notes: str | None = None
    is_active: bool = True


class CrewMemberCreate(CrewMemberBase):
    hourly_rate: NonNegative | None = None
    daily_rate: NonNegative | None = None
    skill_ids: list[int] = Field(default_factory=list)
    certification_items: list[CrewMemberCertificationItem] = Field(default_factory=list)
    preferred_role_ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_user_or_person(self):
        if self.user_id is None and self.person_id is None:
            raise ValueError("At least one of user_id or person_id is required")
        return self


class CrewMemberUpdate(BaseModel):
    user_id: int | None = None
    supplier_id: int | None = None
    person_id: int | None = None
    hourly_rate: NonNegative | None = None
    daily_rate: NonNegative | None = None
    notes: str | None = None
    is_active: bool | None = None
    skill_ids: list[int] | None = None
    certification_items: list[CrewMemberCertificationItem] | None = None
    preferred_role_ids: list[int] | None = None


class CrewMemberSkillRead(BaseModel):
    id: int
    crew_member_id: int
    skill: CrewSkillRead
    created_at: datetime

    model_config = {"from_attributes": True}


class CrewMemberCertificationRead(BaseModel):
    id: int
    crew_member_id: int
    certification: CrewCertificationRead
    certificate_number: str | None = None
    issued_at: date | None = None
    expiry_date: date | None = None
    document_url: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CrewMemberAssignmentRead(BaseModel):
    id: int
    job_id: int
    job_code: str | None = None
    crew_role_name: str | None = None
    status: str

    model_config = {"from_attributes": True}


class CrewMemberRead(BaseModel):
    id: int
    name: str
    email: str | None = None
    phone: str | None = None
    user_id: int | None = None
    supplier_id: int | None = None
    person_id: int | None = None
    hourly_rate: Decimal | None = None
    daily_rate: Decimal | None = None
    notes: str | None = None
    is_active: bool
    created_at: datetime
    user_name: str | None = None
    supplier_name: str | None = None
    company_name: str | None = None  # Company name from person relationship
    skills: list[CrewSkillRead] = Field(default_factory=list)
    certifications: list[CrewMemberCertificationRead] = Field(default_factory=list)
    preferred_roles: list[CrewRoleRead] = Field(default_factory=list)
    assignments: list[CrewMemberAssignmentRead] = Field(default_factory=list)


class JobCrewRequirementBase(BaseModel):
    job_id: int
    crew_role_id: int | None = None
    custom_role_name: str | None = None
    quantity: int = 1
    skill_ids: list[int] = Field(default_factory=list)
    hourly_rate: Decimal | None = None
    daily_rate: Decimal | None = None
    rate_basis: str = "hourly"
    hours: Decimal | None = None
    days: Decimal | None = None
    notes: str | None = None


class JobCrewRequirementCreate(JobCrewRequirementBase):
    hourly_rate: NonNegative | None = None
    daily_rate: NonNegative | None = None


class JobCrewRequirementUpdate(BaseModel):
    crew_role_id: int | None = None
    custom_role_name: str | None = None
    quantity: int | None = None
    skill_ids: list[int] | None = None
    hourly_rate: NonNegative | None = None
    daily_rate: NonNegative | None = None
    rate_basis: str | None = None
    hours: Decimal | None = None
    days: Decimal | None = None
    notes: str | None = None


class JobCrewRequirementBulkItem(BaseModel):
    # Existing requirement to update in place; omit to create a new one.
    id: int | None = None
    crew_role_id: int | None = None
    custom_role_name: str | None = None
    quantity: int = 1
    skill_ids: list[int] = Field(default_factory=list)
    hourly_rate: NonNegative | None = None
    daily_rate: NonNegative | None = None
    rate_basis: str = "hourly"
    hours: Decimal | None = None
    days: Decimal | None = None
    notes: str | None = None


class JobCrewRequirementBulkUpsert(BaseModel):
    items: list[JobCrewRequirementBulkItem]

    @model_validator(mode="after")
    def validate_items(self):
        if not self.items:
            raise ValueError("At least one crew requirement is required")
        return self


class JobCrewRequirementRead(BaseModel):
    id: int
    job_id: int
    crew_role_id: int | None = None
    custom_role_name: str | None = None
    quantity: int
    quantity_assigned: int
    skills: list[CrewSkillRead] = Field(default_factory=list)
    hourly_rate: Decimal | None = None
    daily_rate: Decimal | None = None
    rate_basis: str = "hourly"
    hours: Decimal | None = None
    days: Decimal | None = None
    notes: str | None = None
    created_at: datetime
    crew_role_name: str | None = None

    model_config = {"from_attributes": True}


class JobCrewAssignmentBase(BaseModel):
    job_crew_requirement_id: int
    crew_member_id: int
    status: str = "assigned"
    hourly_rate_override: Decimal | None = None
    notes: str | None = None


class JobCrewAssignmentCreate(JobCrewAssignmentBase):
    pass


class JobCrewAssignmentUpdate(BaseModel):
    status: str | None = None
    hourly_rate_override: Decimal | None = None
    notes: str | None = None


class JobCrewAssignmentRead(BaseModel):
    id: int
    job_crew_requirement_id: int
    crew_member_id: int
    status: str
    hourly_rate_override: Decimal | None = None
    notes: str | None = None
    created_at: datetime
    crew_member_name: str | None = None
    crew_role_name: str | None = None

    model_config = {"from_attributes": True}


class CrewSuggestion(BaseModel):
    crew_member_id: int
    name: str
    match_score: float
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    hourly_rate: Decimal | None = None
    source: str | None = None
    company_name: str | None = None  # Company name from person relationship


# ── Self-Service Schemas ────────────────────────────────────────────────────


class SelfSkillToggle(BaseModel):
    skill_id: int


class SelfCertificationCreate(BaseModel):
    certification_type_id: int
    certificate_number: str | None = None
    issued_at: date | None = None
    expiry_date: date | None = None


class SelfCertificationUpdate(BaseModel):
    # Shown as a link, so nothing but a web address or a file in the app.
    document_url: str | None = Field(
        default=None, max_length=500, pattern=r"^(https?://\S+|/api/v1/storage/files/\d+/download)$"
    )
    certificate_number: str | None = None
    issued_at: date | None = None
    expiry_date: date | None = None


class SelfCertificationRead(BaseModel):
    id: int
    certification_type_id: int
    certification_type_name: str
    certification_type_category: str | None = None
    certificate_number: str | None = None
    issued_at: date | None = None
    expiry_date: date | None = None
    document_url: str | None = None
    status: str  # "valid", "expiring_soon", "expired"
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Compliance Schemas ──────────────────────────────────────────────────────


class ComplianceWarning(BaseModel):
    crew_member_id: int
    crew_member_name: str
    warning_type: str  # "missing_cert", "expired_cert", "expiring_soon_cert", "missing_skill"
    certification_name: str | None = None
    skill_name: str | None = None
    message: str
    severity: str  # "error", "warning"


class JobComplianceResult(BaseModel):
    job_id: int
    is_compliant: bool
    warnings: list[ComplianceWarning] = Field(default_factory=list)


class CrewSummary(BaseModel):
    """Compact crew reference used for ownership display (id + name + company)."""

    id: int
    name: str
    company: str | None = None

    model_config = {"from_attributes": True}


def to_crew_summary(member: "CrewMember") -> CrewSummary:
    """Build a CrewSummary from a CrewMember ORM instance.

    `name` is a property (person/user full name) and `company` is derived from
    the linked person's company, mirroring CrewMemberRead assembly.
    """

    company = None
    person = getattr(member, "person", None)
    if person is not None:
        company_obj = getattr(person, "company", None)
        if company_obj is not None:
            company = getattr(company_obj, "name", None)
    return CrewSummary(id=member.id, name=member.name, company=company)
