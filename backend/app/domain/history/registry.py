from __future__ import annotations

"""Small registry describing which entities can participate in edit history.

Adding a new entity is a matter of adding one row here plus calling
``track_update`` from that entity's update endpoint.
"""

ENTITY_LABELS: dict[str, str] = {
    "job": "Job",
    "job_requirement": "Job line",
    "job_crew_requirement": "Crew line",
    "company": "Company",
    "person": "Person",
    "venue": "Venue",
    "product": "Product",
    "project": "Project",
    "device": "Device",
    "maintenance": "Maintenance",
    "maintenance_schedule": "Maintenance schedule",
    "defect_report": "Defect report",
    "purchase_order": "Purchase order",
    "purchase_order_line": "Purchase order line",
    "crew_member": "Crew member",
    "crew_role": "Crew role",
    "quote_settings": "Quote settings",
    "company_profile": "Company profile",
    "case_settings": "Case suggestion settings",
}

FIELD_LABELS: dict[str, dict[str, str]] = {
    "job": {
        "job_code": "job code",
        "status": "status",
        "description": "description",
        "company_id": "company",
        "company_name": "company name",
        "contact_person_id": "contact person",
        "owner_id": "owner",
        "venue_id": "venue",
        "venue_name": "venue name",
        "project_id": "project",
        "location_in_venue": "location",
        "start_date": "start date",
        "end_date": "end date",
        "sales_price": "sales price",
        "invoice_paid": "invoice paid",
        "invoice_paid_at": "invoice paid date",
        "email_notifications_enabled": "email notifications",
        "notes": "notes",
    },
    "job_crew_requirement": {
        "quantity": "quantity",
        "hours": "hours",
        "days": "days",
        "hourly_rate": "hourly rate",
        "daily_rate": "daily rate",
        "rate_basis": "rate basis",
        "notes": "notes",
        "crew_role_id": "role",
        "custom_role_name": "role name",
    },
    "job_requirement": {
        "quantity_required": "quantity",
        "quantity_picked": "picked quantity",
        "unit_price": "unit price",
        "product_id": "product",
        "vendor_product_id": "supplier product",
        "notes": "notes",
        "label": "label",
    },
    "company": {
        "name": "name",
        "email": "email",
        "phone": "phone",
        "country": "country",
        "notes": "notes",
        "preferred_language": "language",
        "is_supplier": "supplier",
        "is_customer": "customer",
    },
    "person": {
        "first_name": "first name",
        "last_name": "last name",
        "email": "email",
        "phone": "phone",
        "country": "country",
        "notes": "notes",
        "preferred_language": "language",
        "company_id": "company",
    },
    "venue": {
        "name": "name",
        "address": "address",
        "city": "city",
        "country": "country",
        "notes": "notes",
    },
    "product": {
        "name": "name",
        "sku": "SKU",
        "barcode": "barcode",
        "rental_price": "rental price",
        "daily_rate": "daily rate",
        "notes": "notes",
        "product_type": "product type",
        "category_id": "category",
        "brand": "brand",
        "manufacturer": "manufacturer",
        "replace_cost": "replacement cost",
        "weight_kg": "weight",
        "height_cm": "height",
        "width_cm": "width",
        "depth_cm": "depth",
        "maintenance_interval_days": "maintenance interval",
        "power_consumption_watts": "power",
        "is_public": "public",
        "supplier_name": "supplier",
    },
    "case_settings": {
        "dateBuffers": "date buffers",
        "rules": "case rules",
    },
    "company_profile": {
        "company_name": "company name",
        "default_language": "default language",
        "currency": "currency",
        "vat_number": "VAT number",
        "address_line1": "address",
        "city": "city",
        "country": "country",
        "contact_email": "contact email",
        "contact_phone": "contact phone",
        "website": "website",
    },
    "maintenance_schedule": {
        "maintenance_type": "maintenance type",
        "interval_mode": "interval mode",
        "interval_value": "interval",
        "scheduled_date": "scheduled date",
        "notes": "notes",
    },
    "device": {
        "status": "status",
        "condition": "condition",
        "location_zone_id": "location",
        "notes": "notes",
        "product_id": "product",
        "asset_tag": "asset tag",
        "serial_number": "serial number",
        "barcode": "barcode",
        "qr_code": "QR code",
        "rfid": "RFID",
        "usage_hours": "usage hours",
        "purchase_date": "purchase date",
        "purchase_price": "purchase price",
    },
    "maintenance": {
        "status": "status",
        "notes": "notes",
        "scheduled_date": "scheduled date",
        "completed_date": "completed date",
        "cost": "cost",
    },
    "defect_report": {
        "title": "title",
        "status": "status",
        "severity": "severity",
        "description": "description",
        "notes": "notes",
    },
    "purchase_order_line": {
        "qty": "quantity",
        "unit_cost": "unit cost",
        "currency": "currency",
        "name": "name",
        "description": "description",
        "sku": "SKU",
    },
    "purchase_order": {
        "status": "status",
        "notes": "notes",
        "supplier_name": "supplier",
        "order_date": "order date",
        "expected_date": "expected date",
    },
    "crew_role": {
        "name": "name",
        "description": "description",
        "is_default": "default",
        "sort_order": "sort order",
        "default_hourly_rate": "default hourly rate",
        "default_daily_rate": "default daily rate",
    },
    "crew_member": {
        "first_name": "first name",
        "last_name": "last name",
        "email": "email",
        "phone": "phone",
        "notes": "notes",
    },
    "project": {
        "name": "name",
        "status": "status",
        "company_id": "company",
        "venue_id": "venue",
        "notes": "notes",
    },
}

# Values that must never be copied into a history row.
SENSITIVE_FIELDS: set[str] = {
    "password",
    "password_hash",
    "api_key",
    "api_key_hash",
    "api_key_lookup",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "client_secret",
    "webhook_secret",
}

# Field changes that trigger external/irreversible effects. The field value
# itself is undoable; the external effect is listed and never replayed on undo.
SIDE_EFFECTS: dict[str, dict[str, list[str]]] = {
    "job": {
        "status": ["external project sync"],
        "invoice_paid": ["external finance sync"],
        "email_notifications_enabled": ["customer email notifications"],
    },
    "company": {"email": ["customer email notifications"]},
    "person": {"email": ["customer email notifications"]},
    "product": {"barcode": ["supplier catalog sync"]},
}

# Entities whose mutations are not reversible by value (e.g. scans / uploads).
IRREVERSIBLE_ENTITIES: set[str] = set()


def label_for(entity_type: str, field: str) -> str:
    return FIELD_LABELS.get(entity_type, {}).get(field, field.replace("_", " "))


def entity_label(entity_type: str) -> str:
    return ENTITY_LABELS.get(entity_type, entity_type.replace("_", " ").title())


def is_sensitive(field: str) -> bool:
    lowered = field.lower()
    return any(marker in lowered for marker in SENSITIVE_FIELDS)


def side_effects_for(entity_type: str, fields: list[str]) -> list[str]:
    mapping = SIDE_EFFECTS.get(entity_type, {})
    effects: list[str] = []
    for field in fields:
        for effect in mapping.get(field, []):
            if effect not in effects:
                effects.append(effect)
    return effects
