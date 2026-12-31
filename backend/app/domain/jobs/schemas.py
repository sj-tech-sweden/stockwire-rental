from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.domain.inventory.schemas import OwnerUnits


class JobBase(BaseModel):
    job_code: str
    site_id: int | None = None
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
    owner_id: int | None = None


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
    site_id: int | None = None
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
    owner_id: int | None = None


class JobExternalLinkRead(BaseModel):
    source: str
    reference: str

    model_config = {"from_attributes": True}


class ExternalLinkRead(BaseModel):
    system: str
    instance_id: str = ""
    external_id: str
    last_synced_at: datetime | None = None

    model_config = {"from_attributes": True}


class LinkedRecordRead(BaseModel):
    system: str
    instance_id: str = ""
    external_id: str
    last_synced_at: datetime | None = None
    origin: str = "sync"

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
    # Every external id of this job in one list (see integrations/links.py).
    links: list[ExternalLinkRead] = Field(default_factory=list)
    # The complete list for the job page: links plus the ids still kept in their own
    # columns and other apps' ids. Read-only.
    linked_records: list[LinkedRecordRead] = Field(default_factory=list)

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


# --- Return check-in ------------------------------------------------------------


class CheckInDeviceLine(BaseModel):
    device_id: int
    product_id: int | None = None
    product_name: str = ""
    label: str
    # "out" (still on the job), "returned" or "missing".
    state: str
    status: str | None = None
    damaged: bool = False
    expected_later: bool = False
    is_case: bool = False
    # Returned, but not to the warehouse: it went straight on to this job.
    moved_to_job_code: str | None = None


class UnitsOnJob(BaseModel):
    job_code: str
    quantity: int


class CheckInGroup(BaseModel):
    # The case the devices were packed in; None for loose devices.
    case_device_id: int | None = None
    label: str | None = None
    lines: list[CheckInDeviceLine] = Field(default_factory=list)


class CheckInProductLine(BaseModel):
    product_id: int
    product_name: str
    sku: str | None = None
    # "bulk", "consumable" or "subrental".
    kind: str
    out_quantity: int = 0
    returned_quantity: int = 0
    consumed_quantity: int = 0
    missing_quantity: int = 0
    partner_returned_quantity: int = 0
    outstanding_quantity: int = 0
    # Whose units are still out, when units of the product have an owner of their own.
    owners: list[OwnerUnits] = Field(default_factory=list)
    expected_later: bool = False
    # Units that went straight on to other jobs. They are in returned_quantity too.
    moved_on: list[UnitsOnJob] = Field(default_factory=list)


class ReturnExceptionRead(BaseModel):
    id: int
    job_id: int
    job_code: str | None = None
    device_id: int | None = None
    device_label: str | None = None
    product_id: int | None = None
    product_name: str | None = None
    owner_crew_id: int | None = None
    owner_name: str | None = None
    quantity: int = 1
    kind: str
    notes: str | None = None
    defect_report_id: int | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution: str | None = None
    days_open: int = 0
    # Charge-back to the customer (missing or damaged items only).
    chargeable: bool = False
    suggested_charge: Decimal | None = None
    charge_transaction_id: int | None = None
    charge_amount: Decimal | None = None
    charge_currency: str | None = None
    charge_status: str | None = None


class JobCheckInRead(BaseModel):
    job_id: int
    job_code: str
    job_status: str | None = None
    expected_units: int = 0
    returned_units: int = 0
    # Units that will not come back: missing, used up or handed to the partner.
    accounted_units: int = 0
    outstanding_units: int = 0
    groups: list[CheckInGroup] = Field(default_factory=list)
    product_lines: list[CheckInProductLine] = Field(default_factory=list)
    exceptions: list[ReturnExceptionRead] = Field(default_factory=list)


class ReturnExceptionCreate(BaseModel):
    kind: Literal["missing", "damaged", "consumed", "partner_return"]
    device_id: int | None = None
    product_id: int | None = None
    quantity: int | None = Field(default=None, ge=1)
    # Whose units; 0 is the product's own owner. Needed when several owners' are out and it isn't all of them.
    owner_crew_id: int | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=2000)
    # Damaged: the defect report to open, and where the device goes if it is still out.
    defect_title: str | None = Field(default=None, max_length=255)
    defect_description: str | None = None
    defect_severity: Literal["low", "medium", "high", "critical"] | None = None
    zone_id: int | None = None
    # Damaged: only report it. The device stays out on the job until it is scanned in.
    still_out: bool = False


class JobCloseRequest(BaseModel):
    status: Literal["completed", "cancelled"] = "completed"
    # What happens to gear still out. Required when anything is out and not yet expected later.
    outstanding: Literal["mark_missing", "return_later"] | None = None


class QuarantineReleaseRequest(BaseModel):
    # The check that was done; logged as a completed maintenance record.
    check_type: Literal["inspection", "cleaning", "pat_test", "calibration"] = "inspection"
    notes: str | None = Field(default=None, max_length=2000)


class ReturnFoundRequest(BaseModel):
    quantity: int = Field(ge=1)
    # Bulk: the zone the units go back to; defaults to where they last went out from.
    zone_id: int | None = None


class ChargeBackRequest(BaseModel):
    # Leave out to charge the product's replace cost × quantity.
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))


class ReturnSettings(BaseModel):
    # Days a missing or expected-later item may stay open before staff are reminded; 0 turns it off.
    follow_up_days: int = Field(ge=0, le=365)
