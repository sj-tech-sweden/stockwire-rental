"""Lightweight translations for report generation.

The frontend passes the user's preferred language when generating a report. Fixed
strings that come from the backend (column labels, static headings, dates, etc.)
are translated here. User-editable custom template text is rendered as-is.
"""

from __future__ import annotations

from datetime import date, datetime

_REPORT_STRINGS = {
    "en": {
        "generated": "Generated",
        "case_manifest": "CASE MANIFEST",
        "case_contents": "CASE CONTENTS",
        "kit_component_breakdown": "KIT COMPONENT BREAKDOWN",
        "zone_based_pick_list": "ZONE-BASED PICK LIST",
        "return_check_in": "RETURN CHECK-IN & MISSING ITEMS",
        "vehicle_load": "VEHICLE LOAD & WEIGHT SUMMARY",
        "asset_utilization": "ASSET UTILIZATION & IDLE STOCK",
        "overdue_unreturned": "OVERDUE & UNRETURNED ITEMS",
        "damage_maintenance": "DAMAGE & MAINTENANCE LOG",
        "handover_sign_off": "ON-SITE HANDOVER & SIGN-OFF",
        "venue_compliance": "VENUE COMPLIANCE & SAFETY PACKET",
        "job_summary_card": "JOB SUMMARY CARD",
        "contents": "Contents",
        "components": "Components",
        "accessories": "Accessories",
        "products": "Products",
        "devices": "Devices",
        "requirements": "Requirements",
        "maintenance_records": "Maintenance Records",
        "defect_reports": "Defect Reports",
        "case_id": "Case ID",
        "serial_number": "Serial Number",
        "status": "Status",
        "condition": "Condition",
        "product": "Product",
        "sku": "SKU",
        "category": "Category",
        "qty": "Qty",
        "quantity": "Qty",
        "total": "Total",
        "required": "Required",
        "kit_name": "Kit Name",
        "brand": "Brand",
        "location": "Location",
        "weight_kg": "Weight (kg)",
        "total_weight_kg": "Total Weight (kg)",
        "job_code": "Job Code",
        "customer": "Customer",
        "venue": "Venue",
        "start_date": "Start Date",
        "end_date": "End Date",
        "notes": "Notes",
        "description": "Description",
        "name": "Name",
        "asset_tag": "Asset Tag",
        "maintenance_type": "Type",
        "scheduled_date": "Scheduled",
        "completed_date": "Completed",
        "severity": "Severity",
        "title": "Title",
        "date": "Date",
        "yes": "Yes",
        "no": "No",
        "page": "Page",
        "of": "of",
        "no_data": "No data",
        "quote": "Quote",
        "equipment_&_items": "Equipment & Items",
        "labour": "Labour",
        "item": "Item",
        "unit_price": "Unit Price",
        "role": "Role",
        "hours": "Hours",
        "days": "Days",
        "rate": "Rate",
        "subtotal": "Subtotal",
        "vat_rate": "VAT Rate",
        "vat": "VAT",
        "type": "Type",
        "rental": "Rental",
        "purchase": "Purchase",
        "period": "Period",
        "rate_per_day": "Rate/day",
        "equipment_payback": "EQUIPMENT PAYBACK",
        "shrinkage_report": "SHRINKAGE REPORT",
        "maintenance_cost_defect_rate": "MAINTENANCE COST & DEFECT RATE",
        "utilization_per_product": "Utilization per Product",
        "idle_stock": "Idle Stock",
        "idle_bulk_stock": "Idle Bulk Stock",
        "payback_per_product": "Payback per Product",
        "payback_per_device": "Payback per Device",
        "shrinkage_per_month": "Shrinkage per Month",
        "shrinkage_per_source": "Shrinkage per Source",
        "shrinkage_per_product": "Shrinkage per Product",
        "from": "From",
        "to": "To",
        "utilization": "Utilization",
        "units": "Units",
        "days_out": "Days Out",
        "days_owned": "Days Owned",
        "trips": "Trips",
        "idle_since": "Idle Since",
        "value": "Value",
        "last_out": "Last Out",
        "idle_days": "Idle Days",
        "purchase_price": "Purchase Price",
        "revenue": "Revenue",
        "revenue_in_period": "Revenue in Period",
        "payback": "Payback",
        "purchase_date": "Purchase Date",
        "remaining": "Remaining",
        "lost": "Lost",
        "lost_value": "Lost Value",
        "found": "Found",
        "found_value": "Found Value",
        "net_value": "Net Value",
        "month": "Month",
        "source": "Source",
        "stocktake": "Stocktake",
        "check_in": "Return check-in",
        "other": "Other",
        "cost": "Cost",
        "defects": "Defects",
        "maintenance": "Maintenance",
        "cost_per_device": "Cost per Device",
        "rentals": "Rentals",
        "defect_rate": "Defect Rate",
    },
    "sv": {
        "generated": "Genererad",
        "case_manifest": "FLIGHTCASE-INNEHÅLL",
        "case_contents": "FLIGHTCASE-INNEHÅLL",
        "kit_component_breakdown": "KIT-KOMPONENTER",
        "zone_based_pick_list": "ZONBASERAD PLOCKLISTA",
        "return_check_in": "RETURGRANSKNING & SAKNADE DELAR",
        "vehicle_load": "FORDONSLAST & VIKT",
        "asset_utilization": "TILLGÅNGSANVÄNDNING & OBEGAGNAT",
        "overdue_unreturned": "FÖRSENADE & EJ ÅTERLÄMNADE",
        "damage_maintenance": "SKADE- & UNDERHÅLLSLOGG",
        "handover_sign_off": "PLATSÖVERLÄMNING & KVITTO",
        "venue_compliance": "LOKAL- & SÄKERHETSPAKET",
        "job_summary_card": "JOBSAMMANDRAG",
        "contents": "Innehåll",
        "components": "Komponenter",
        "accessories": "Tillbehör",
        "products": "Produkter",
        "devices": "Enheter",
        "requirements": "Krav",
        "maintenance_records": "Underhållsposter",
        "defect_reports": "Skaderapporter",
        "case_id": "Case ID",
        "serial_number": "Serienummer",
        "status": "Status",
        "condition": "Skick",
        "product": "Produkt",
        "sku": "SKU",
        "category": "Kategori",
        "qty": "Antal",
        "quantity": "Antal",
        "total": "Totalt",
        "required": "Obligatorisk",
        "kit_name": "Kit-namn",
        "brand": "Märke",
        "location": "Plats",
        "weight_kg": "Vikt (kg)",
        "total_weight_kg": "Total vikt (kg)",
        "job_code": "Jobbkod",
        "customer": "Kund",
        "venue": "Lokal",
        "start_date": "Startdatum",
        "end_date": "Slutdatum",
        "notes": "Anteckningar",
        "description": "Beskrivning",
        "name": "Namn",
        "asset_tag": "Tillgångstagg",
        "maintenance_type": "Typ",
        "scheduled_date": "Planerat",
        "completed_date": "Utfört",
        "severity": "Allvarlighetsgrad",
        "title": "Titel",
        "date": "Datum",
        "yes": "Ja",
        "no": "Nej",
        "page": "Sida",
        "of": "av",
        "no_data": "Ingen data",
        "quote": "Offert",
        "equipment_&_items": "Utrustning & Artiklar",
        "labour": "Arbetskraft",
        "item": "Artikel",
        "unit_price": "Enhetspris",
        "role": "Roll",
        "hours": "Timmar",
        "days": "Dagar",
        "rate": "Pris",
        "subtotal": "Delsumma",
        "vat_rate": "Moms %",
        "vat": "Moms",
        "type": "Typ",
        "rental": "Hyra",
        "purchase": "Köp",
        "period": "Period",
        "rate_per_day": "Pris/dag",
        "equipment_payback": "ÅTERBETALNING AV UTRUSTNING",
        "shrinkage_report": "SVINNRAPPORT",
        "maintenance_cost_defect_rate": "UNDERHÅLLSKOSTNAD & FELFREKVENS",
        "utilization_per_product": "Användning per produkt",
        "idle_stock": "Oanvänt lager",
        "idle_bulk_stock": "Oanvänt bulklager",
        "payback_per_product": "Återbetalning per produkt",
        "payback_per_device": "Återbetalning per enhet",
        "shrinkage_per_month": "Svinn per månad",
        "shrinkage_per_source": "Svinn per källa",
        "shrinkage_per_product": "Svinn per produkt",
        "from": "Från",
        "to": "Till",
        "utilization": "Användning",
        "units": "Antal",
        "days_out": "Dagar ute",
        "days_owned": "Dagar ägd",
        "trips": "Uthyrningar",
        "idle_since": "Oanvänd sedan",
        "value": "Värde",
        "last_out": "Senast ute",
        "idle_days": "Dagar oanvänd",
        "purchase_price": "Inköpspris",
        "revenue": "Intäkt",
        "revenue_in_period": "Intäkt i perioden",
        "payback": "Återbetalning",
        "purchase_date": "Inköpsdatum",
        "remaining": "Kvar",
        "lost": "Förlorat",
        "lost_value": "Förlorat värde",
        "found": "Återfunnet",
        "found_value": "Återfunnet värde",
        "net_value": "Nettovärde",
        "month": "Månad",
        "source": "Källa",
        "stocktake": "Inventering",
        "check_in": "Returincheckning",
        "other": "Övrigt",
        "cost": "Kostnad",
        "defects": "Fel",
        "maintenance": "Underhåll",
        "cost_per_device": "Kostnad per enhet",
        "rentals": "Uthyrningar",
        "defect_rate": "Felfrekvens",
    },
}


def _normalize_language(language: str | None) -> str:
    value = str(language or "en").lower().split("-")[0]
    return value if value in _REPORT_STRINGS else "en"


# Map common English phrases used in seeded/custom templates to translation keys.
_ENGLISH_PHRASE_TO_KEY = {
    "CASE MANIFEST": "case_manifest",
    "CASE CONTENTS": "case_contents",
    "KIT COMPONENT BREAKDOWN": "kit_component_breakdown",
    "ZONE-BASED PICK LIST": "zone_based_pick_list",
    "RETURN CHECK-IN & MISSING ITEMS": "return_check_in",
    "VEHICLE LOAD & WEIGHT SUMMARY": "vehicle_load",
    "ASSET UTILIZATION & IDLE STOCK": "asset_utilization",
    "OVERDUE & UNRETURNED ITEMS": "overdue_unreturned",
    "DAMAGE & MAINTENANCE LOG": "damage_maintenance",
    "ON-SITE HANDOVER & SIGN-OFF": "handover_sign_off",
    "VENUE COMPLIANCE & SAFETY PACKET": "venue_compliance",
    "JOB SUMMARY CARD": "job_summary_card",
    "Contents": "contents",
    "Components": "components",
    "Accessories": "accessories",
    "Products": "products",
    "Devices": "devices",
    "Requirements": "requirements",
    "Maintenance Records": "maintenance_records",
    "Defect Reports": "defect_reports",
    "Case ID": "case_id",
    "Serial Number": "serial_number",
    "Status": "status",
    "Condition": "condition",
    "Product": "product",
    "SKU": "sku",
    "Category": "category",
    "Qty": "qty",
    "Quantity": "quantity",
    "Required": "required",
    "Kit Name": "kit_name",
    "Brand": "brand",
    "Location": "location",
    "Weight (kg)": "weight_kg",
    "Total Weight (kg)": "total_weight_kg",
    "Job Code": "job_code",
    "Customer": "customer",
    "Venue": "venue",
    "Start Date": "start_date",
    "End Date": "end_date",
    "Notes": "notes",
    "Description": "description",
    "Name": "name",
    "Asset Tag": "asset_tag",
    "Type": "maintenance_type",
    "Scheduled": "scheduled_date",
    "Completed": "completed_date",
    "Severity": "severity",
    "Title": "title",
    "Yes": "yes",
    "No": "no",
    "Page": "page",
    "of": "of",
    "Generated": "generated",
    "Equipment & Items": "equipment_&_items",
    "Labour": "labour",
    "Quote": "quote",
    "Item": "item",
    "Unit Price": "unit_price",
    "Role": "role",
    "Hours": "hours",
    "Days": "days",
    "Rate": "rate",
    "Subtotal": "subtotal",
    "Total": "total",
    "VAT Rate": "vat_rate",
    "VAT": "vat",
    "Date": "date",
    "Rental": "rental",
    "Purchase": "purchase",
    "Period": "period",
    "Rate/day": "rate_per_day",
    "EQUIPMENT PAYBACK": "equipment_payback",
    "SHRINKAGE REPORT": "shrinkage_report",
    "MAINTENANCE COST & DEFECT RATE": "maintenance_cost_defect_rate",
    "Utilization per Product": "utilization_per_product",
    "Idle Stock": "idle_stock",
    "Idle Bulk Stock": "idle_bulk_stock",
    "Payback per Product": "payback_per_product",
    "Payback per Device": "payback_per_device",
    "Shrinkage per Month": "shrinkage_per_month",
    "Shrinkage per Source": "shrinkage_per_source",
    "Shrinkage per Product": "shrinkage_per_product",
    "Stocktake": "stocktake",
    "Return check-in": "check_in",
    "Other": "other",
}


def get_translator(language: str | None = None):
    """Return a translator callable for the given language."""
    lang = _normalize_language(language)
    strings = _REPORT_STRINGS.get(lang, _REPORT_STRINGS["en"])
    fallback = _REPORT_STRINGS["en"]

    def translate(key: str, default: str | None = None) -> str:
        # Direct key lookup first.
        if key in strings:
            return strings[key]
        if key in fallback:
            return fallback[key]
        # Fall back to mapping known English phrases to keys.
        mapped = _ENGLISH_PHRASE_TO_KEY.get(key)
        if mapped:
            return strings.get(mapped, fallback.get(mapped, key))
        if default is not None:
            return default
        return key

    return translate


def format_report_date(value: date | datetime | str | None, language: str | None = "en") -> str | None:
    """Format a date/datetime for reports using the given language."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if not isinstance(value, (date, datetime)):
        return str(value)

    fmt = "%Y-%m-%d" if not isinstance(value, datetime) or value.hour == 0 and value.minute == 0 else "%Y-%m-%d %H:%M"
    return value.strftime(fmt)


def translate_flowables(flowables: list[dict], language: str | None = None) -> list[dict]:
    """Translate fixed labels/headings in a list of flowable definitions.

    Custom user text that does not match known English phrases is left untouched.
    """
    if not flowables:
        return flowables
    _ = get_translator(language)

    def translate_text(text: str) -> str:
        if not text:
            return text
        stripped = text.strip()
        if stripped.startswith("Generated:"):
            rest = stripped[len("Generated:"):].strip()
            return f"{_('generated')}: {rest}"
        # Translate a leading static phrase even when it is followed by a Jinja2
        # placeholder (e.g. "Quote {{ quote.quote_no }}" or "Date: {{ ... }}").
        if "{{" in stripped:
            prefix = stripped.split("{{", 1)[0]
            if prefix:
                core = prefix.rstrip(": ").strip()
                if core:
                    translated = _(core, default=core)
                    return translated + prefix[len(core):] + stripped[len(prefix):]
        return _(stripped, default=text)

    def translate_label(label: str) -> str:
        if not label:
            return label
        key = label.strip().lower().replace(" ", "_").replace("(", "").replace(")", "")
        return _(key, default=label)

    result = []
    for fdef in flowables:
        fdef = dict(fdef)
        ftype = fdef.get("type", "")
        if ftype in ("heading", "paragraph"):
            fdef["text"] = translate_text(fdef.get("text", ""))
        elif ftype == "table":
            fdef["columns"] = [
                {**col, "label": translate_label(col.get("label", ""))}
                for col in fdef.get("columns", [])
            ]
        elif ftype == "key_value":
            fdef["fields"] = [
                {**field, "label": translate_label(field.get("label", ""))}
                for field in fdef.get("fields", [])
            ]
        elif ftype == "columns":
            fdef["columns"] = [translate_flowables(col, language) for col in fdef.get("columns", [])]
        result.append(fdef)
    return result
