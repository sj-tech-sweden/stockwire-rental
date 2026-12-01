from datetime import date, datetime

from pydantic import BaseModel, Field


class InviteCreate(BaseModel):
    api_url: str | None = Field(default=None, max_length=500)


class InviteRead(BaseModel):
    code: str
    expires_at: datetime


class ConnectRequest(BaseModel):
    code: str = Field(min_length=10, max_length=4000)
    api_url: str = Field(min_length=1, max_length=500)
    instance_name: str | None = Field(default=None, max_length=255)


class PairRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    instance_name: str = Field(min_length=1, max_length=255)
    api_url: str = Field(min_length=1, max_length=500)
    api_key: str = Field(min_length=20, max_length=200)


class PairResponse(BaseModel):
    instance_name: str
    api_key: str


class ConnectResponse(BaseModel):
    instance_id: str
    name: str
    api_url: str


class AvailabilityRequest(BaseModel):
    start_date: date
    end_date: date
    skus: list[str] = Field(min_length=1, max_length=200)


class AvailabilityItem(BaseModel):
    sku: str
    available_quantity: int
    total_quantity: int


class PartnerAvailabilityRead(BaseModel):
    product_id: int
    remote_product_sku: str
    available_quantity: int
    total_quantity: int


class CatalogSyncStart(BaseModel):
    started: bool
    message: str


class CatalogSyncStatus(BaseModel):
    running: bool
    started_at: str | None = None
    finished_at: str | None = None
    imported: int = 0
    updated: int = 0
    skipped: int = 0
    total: int = 0
    message: str | None = None


class LinkHealthRead(BaseModel):
    instance_id: str
    status: str
    message: str | None = None
    checked_at: str | None = None
    last_ok_at: str | None = None


class CatalogProduct(BaseModel):
    sku: str
    name: str
    category: str = ""
    brand: str | None = None
    manufacturer: str | None = None
    barcode: str | None = None
    daily_rate: float | None = None
    total_quantity: int | None = None


class MappingAuto(BaseModel):
    local_product_id: int
    remote_product_sku: str
    reason: str


class MappingCandidate(BaseModel):
    remote_product_sku: str
    name: str
    category: str = ""
    score: float


class MappingSuggestion(BaseModel):
    local_product_id: int
    candidates: list[MappingCandidate]


class MappingSuggestionsRead(BaseModel):
    instance_id: str
    instance_name: str
    auto: list[MappingAuto]
    suggestions: list[MappingSuggestion]
    remote_products: list[CatalogProduct]
