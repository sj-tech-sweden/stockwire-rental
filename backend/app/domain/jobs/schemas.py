from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class JobBase(BaseModel):
    job_code: str
    project_id: int | None = None
    location_in_venue: str | None = None
    company_name: str | None = None
    venue_id: int | None = None
    venue_name: str | None = None
    description: str | None = None
    status: str = "draft"
    start_date: date | None = None
    end_date: date | None = None
    sales_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    invoice_paid: bool = False
    invoice_paid_at: date | None = None
    email_notifications_enabled: bool = True
    notes: str | None = None
    company_id: int | None = None
    contact_person_id: int | None = None


# Sources this app writes itself (Twenty sync, partner subrentals); an API client may
# not claim them. Kept in step with jobs.models.SYSTEM_EXTERNAL_SOURCES.
_SYSTEM_EXTERNAL_SOURCES = frozenset({"twenty", "stockwire_subrental"})


class JobExternalLinkFields(BaseModel):
    """Another app's id for the job (Stagewire sends "stagewire" and its own job id).

    Stored as a JobExternalLink, one per source: it does not touch the job's Twenty or
    subrental link. Give both fields or neither.
    """

    external_source: str | None = Field(default=None, max_length=80)
    external_reference: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _check_external_link(self):
        source = (self.external_source or "").strip() or None
        reference = (self.external_reference or "").strip() or None
        if (source is None) != (reference is None):
            raise ValueError("external_source and external_reference must be given together")
        if source is not None and source.lower() in _SYSTEM_EXTERNAL_SOURCES:
            raise ValueError(f"external_source '{source}' is reserved for a built-in integration")
        # Assigning marks a field as set, so only touch the ones that changed
        # (a partial JobUpdate must keep leaving them out).
        if self.external_source != source:
            self.external_source = source
        if self.external_reference != reference:
            self.external_reference = reference
        return self


class JobCreate(JobExternalLinkFields, JobBase):
    pass


class JobUpdate(JobExternalLinkFields):
    job_code: str | None = None
    project_id: int | None = None
    location_in_venue: str | None = None
    company_name: str | None = None
    venue_id: int | None = None
    venue_name: str | None = None
    description: str | None = None
    status: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    sales_price: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    invoice_paid: bool | None = None
    invoice_paid_at: date | None = None
    email_notifications_enabled: bool | None = None
    notes: str | None = None
    company_id: int | None = None
    contact_person_id: int | None = None


class JobExternalLinkRead(BaseModel):
    source: str
    reference: str

    model_config = {"from_attributes": True}


class JobRead(JobBase):
    id: int
    created_at: datetime
    productionplanner_project_id: str | None = None
    # The job's Twenty opportunity or partner subrental (set by this app only).
    external_source: str | None = None
    external_reference: str | None = None
    # Other apps' ids for this job (see JobExternalLinkFields).
    external_links: list[JobExternalLinkRead] = Field(default_factory=list)
    twenty_rental_job_id: str | None = None
    eventory_job_ids: str | None = None

    model_config = {"from_attributes": True}


class JobRequirementBase(BaseModel):
    job_id: int
    product_id: int | None = None
    vendor_product_id: int | None = None
    unit_price: Decimal | None = None
    quantity_required: int = 1
    quantity_picked: int = 0
    is_scannable: bool = True
    notes: str | None = None
    label: str | None = None

    @model_validator(mode="after")
    def _require_source(self):
        if self.product_id is None and self.vendor_product_id is None:
            raise ValueError("Either product_id or vendor_product_id must be set")
        return self


class JobRequirementCreate(JobRequirementBase):
    pass


class JobRequirementUpdate(BaseModel):
    job_id: int | None = None
    product_id: int | None = None
    vendor_product_id: int | None = None
    unit_price: Decimal | None = None
    quantity_required: int | None = None
    quantity_picked: int | None = None
    notes: str | None = None
    label: str | None = None


class JobRequirementRead(JobRequirementBase):
    id: int
    source: str = "manual"
    snapshot_owner_crew_id: int | None = None

    model_config = {"from_attributes": True}


class JobRequirementCreateBody(BaseModel):
    """Body for ``POST /jobs/{job_id}/requirements``.

    Mirrors Stagewire's ``StockwireAdditionItem``: a product reference (by
    ``product_id`` or ``sku``), ``quantity`` → ``quantity_required``, ``label``
    and ``notes``.
    """

    product_id: int | None = None
    sku: str | None = None
    vendor_product_id: int | None = None
    unit_price: Decimal | None = None
    quantity_required: int = 1
    quantity_picked: int = 0
    is_scannable: bool = True
    label: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _require_source(self):
        if self.product_id is None and self.vendor_product_id is None and not self.sku:
            raise ValueError("Either product_id, sku, or vendor_product_id must be set")
        return self


class PartnerSubrentalCreateRequest(BaseModel):
    request_key: UUID
    instance_id: str = Field(min_length=1, max_length=100)
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class PartnerSubrentalInboundItem(BaseModel):
    product_sku: str = Field(min_length=1, max_length=64)
    quantity: int = Field(gt=0)


class PartnerSubrentalInboundRequest(BaseModel):
    request_key: UUID
    source_job_code: str = Field(min_length=1, max_length=50)
    source_url: str | None = Field(default=None, max_length=500)
    start_date: date
    end_date: date
    items: list[PartnerSubrentalInboundItem] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dates_and_items(self):
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        skus = [item.product_sku.casefold() for item in self.items]
        if len(skus) != len(set(skus)):
            raise ValueError("Each product SKU may appear only once")
        return self


class PartnerSubrentalUpdateItem(BaseModel):
    product_sku: str = Field(min_length=1, max_length=64)
    quantity: int = Field(ge=0)


class PartnerSubrentalUpdateRequest(BaseModel):
    items: list[PartnerSubrentalUpdateItem] = Field(min_length=1)


class PartnerSubrentalSyncRequest(BaseModel):
    instance_id: str = Field(min_length=1, max_length=100)


class PartnerSubrentalSyncResponse(BaseModel):
    reduced: int
    cancelled: int


class CreatePartnerSubrentalsRequest(BaseModel):
    instance_id: str = Field(min_length=1, max_length=100)


class PartnerSubrentalItemRead(BaseModel):
    product_id: int
    remote_product_sku: str
    quantity: int


class PartnerSubrentalRequestRead(BaseModel):
    request_key: str
    direction: str
    instance_id: str
    status: str
    remote_job_id: str | None = None
    error_message: str | None = None
    items: list[PartnerSubrentalItemRead]


class PartnerSubrentalResponse(BaseModel):
    request_key: str
    job_id: int
    job_code: str
    status: str
    remote_job_id: str | None = None


class JobRequirementBulkItem(BaseModel):
    product_id: int | None = None
    vendor_product_id: int | None = None
    unit_price: Decimal | None = None
    quantity_required: int = 1
    quantity_picked: int = 0
    is_scannable: bool = True
    notes: str | None = None
    label: str | None = None

    @model_validator(mode="after")
    def _require_source(self):
        if self.product_id is None and self.vendor_product_id is None:
            raise ValueError("Either product_id or vendor_product_id must be set")
        return self


class JobRequirementBulkUpsert(BaseModel):
    items: list[JobRequirementBulkItem]
