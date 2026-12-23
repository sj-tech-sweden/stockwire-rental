"""Seed default notification templates and preferences."""

from sqlalchemy.orm import Session
from sqlalchemy import delete, text

from app.domain.notifications.models import NotificationPreference, NotificationTemplate, UserNotificationPreference

DEFAULT_TEMPLATES = [
    {
        "template_key": "job.created",
        "locale": "en",
        "recipient_type": "both",
        "subject_template": "New job created: {{ job_code }}",
        "html_template": "<h2>New Job Created</h2><p>Job <strong>{{ job_code }}</strong> has been created.</p><p>Customer: {{ customer_name | default('N/A') }}</p><p>Start: {{ start_date | default('N/A') }}</p><p>End: {{ end_date | default('N/A') }}</p>",
        "text_template": "New job created: {{ job_code }}\nCustomer: {{ customer_name | default('N/A') }}\nStart: {{ start_date | default('N/A') }}\nEnd: {{ end_date | default('N/A') }}",
    },
    {
        "template_key": "job.created",
        "locale": "sv",
        "recipient_type": "both",
        "subject_template": "Nytt jobb skapat: {{ job_code }}",
        "html_template": "<h2>Nytt jobb skapat</h2><p>Jobb <strong>{{ job_code }}</strong> har skapats.</p><p>Kund: {{ customer_name | default('Ej angiven') }}</p><p>Start: {{ start_date | default('Ej angiven') }}</p><p>Slut: {{ end_date | default('Ej angiven') }}</p>",
        "text_template": "Nytt jobb skapat: {{ job_code }}\nKund: {{ customer_name | default('Ej angiven') }}\nStart: {{ start_date | default('Ej angiven') }}\nSlut: {{ end_date | default('Ej angiven') }}",
    },
    {
        "template_key": "job.updated",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "Job updated: {{ job_code }}",
        "html_template": "<h2>Job Updated</h2><p>Job <strong>{{ job_code }}</strong> has been updated.</p><p>Status: {{ status | default('N/A') }}</p>",
        "text_template": "Job updated: {{ job_code }}\nStatus: {{ status | default('N/A') }}",
    },
    {
        "template_key": "job.updated",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Jobb uppdaterat: {{ job_code }}",
        "html_template": "<h2>Jobb uppdaterat</h2><p>Jobb <strong>{{ job_code }}</strong> har uppdaterats.</p><p>Status: {{ status | default('Ej angiven') }}</p>",
        "text_template": "Jobb uppdaterat: {{ job_code }}\nStatus: {{ status | default('Ej angiven') }}",
    },
    {
        "template_key": "job.completed",
        "locale": "en",
        "recipient_type": "both",
        "subject_template": "Job completed: {{ job_code }}",
        "html_template": "<h2>Job Completed</h2><p>Job <strong>{{ job_code }}</strong> has been completed.</p><p>Customer: {{ customer_name | default('N/A') }}</p>",
        "text_template": "Job completed: {{ job_code }}\nCustomer: {{ customer_name | default('N/A') }}",
    },
    {
        "template_key": "job.completed",
        "locale": "sv",
        "recipient_type": "both",
        "subject_template": "Jobb slutfört: {{ job_code }}",
        "html_template": "<h2>Jobb slutfört</h2><p>Jobb <strong>{{ job_code }}</strong> har slutförts.</p><p>Kund: {{ customer_name | default('Ej angiven') }}</p>",
        "text_template": "Jobb slutfört: {{ job_code }}\nKund: {{ customer_name | default('Ej angiven') }}",
    },
    {
        "template_key": "maintenance.scheduled",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "Maintenance scheduled: {{ device_name }}",
        "html_template": "<h2>Maintenance Scheduled</h2><p>Maintenance for <strong>{{ device_name }}</strong>.</p><p>Type: {{ maintenance_type | default('Scheduled') }}</p><p>Due: {{ due_date | default('N/A') }}</p>",
        "text_template": "Maintenance scheduled: {{ device_name }}\nType: {{ maintenance_type | default('Scheduled') }}\nDue: {{ due_date | default('N/A') }}",
    },
    {
        "template_key": "maintenance.scheduled",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Underhåll schemalagt: {{ device_name }}",
        "html_template": "<h2>Underhåll schemalagt</h2><p>Underhåll för <strong>{{ device_name }}</strong>.</p><p>Typ: {{ maintenance_type | default('Schemalagt') }}</p><p>Förfaller: {{ due_date | default('Ej angiven') }}</p>",
        "text_template": "Underhåll schemalagt: {{ device_name }}\nTyp: {{ maintenance_type | default('Schemalagt') }}\nFörfaller: {{ due_date | default('Ej angiven') }}",
    },
    {
        "template_key": "defect.reported",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "Defect reported: {{ device_name }}",
        "html_template": "<h2>Defect Reported</h2><p>Defect for <strong>{{ device_name }}</strong>.</p><p>Title: {{ title }}</p><p>Severity: {{ severity | default('Medium') }}</p>",
        "text_template": "Defect reported: {{ device_name }}\nTitle: {{ title }}\nSeverity: {{ severity | default('Medium') }}",
    },
    {
        "template_key": "defect.reported",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Defekt rapporterad: {{ device_name }}",
        "html_template": "<h2>Defekt rapporterad</h2><p>Defekt för <strong>{{ device_name }}</strong>.</p><p>Titel: {{ title }}</p><p>Allvarlighetsgrad: {{ severity | default('Medium') }}</p>",
        "text_template": "Defekt rapporterad: {{ device_name }}\nTitel: {{ title }}\nAllvarlighetsgrad: {{ severity | default('Medium') }}",
    },
    {
        "template_key": "crew.assigned",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "You are on job {{ job_code }}",
        "html_template": "<h2>You are on job {{ job_code }}</h2>{% if crew_role %}<p>Role: {{ crew_role }}</p>{% endif %}<p>Customer: {{ customer_name | default('N/A') }}</p><p>Start: {{ start_date | default('N/A') }}</p><p>End: {{ end_date | default('N/A') }}</p>",
        "text_template": "You are on job {{ job_code }}{% if crew_role %}\nRole: {{ crew_role }}{% endif %}\nCustomer: {{ customer_name | default('N/A') }}\nStart: {{ start_date | default('N/A') }}\nEnd: {{ end_date | default('N/A') }}",
    },
    {
        "template_key": "crew.assigned",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Du är inbokad på jobb {{ job_code }}",
        "html_template": "<h2>Du är inbokad på jobb {{ job_code }}</h2>{% if crew_role %}<p>Roll: {{ crew_role }}</p>{% endif %}<p>Kund: {{ customer_name | default('Ej angiven') }}</p><p>Start: {{ start_date | default('Ej angiven') }}</p><p>Slut: {{ end_date | default('Ej angiven') }}</p>",
        "text_template": "Du är inbokad på jobb {{ job_code }}{% if crew_role %}\nRoll: {{ crew_role }}{% endif %}\nKund: {{ customer_name | default('Ej angiven') }}\nStart: {{ start_date | default('Ej angiven') }}\nSlut: {{ end_date | default('Ej angiven') }}",
    },
    {
        "template_key": "vendor_catalog_sync_failed",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "Vendor catalog auto-sync failed: {{ source_name }}",
        "html_template": "<h2>Vendor Catalog Auto-sync Failed</h2><p>The scheduled auto-sync for vendor source <strong>{{ source_name }}</strong> failed.</p><p>Error: {{ error }}</p>",
        "text_template": "Vendor catalog auto-sync failed for {{ source_name }}.\nError: {{ error }}",
    },
    {
        "template_key": "vendor_catalog_sync_failed",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Automatisk synkning av inköpskatalog misslyckades: {{ source_name }}",
        "html_template": "<h2>Automatisk synkning av inköpskatalog misslyckades</h2><p>Den schemalagda synkningen för inköpskälla <strong>{{ source_name }}</strong> misslyckades.</p><p>Fel: {{ error }}</p>",
        "text_template": "Automatisk synkning av inköpskatalog misslyckades för {{ source_name }}.\nFel: {{ error }}",
    },
    {
        "template_key": "returns.follow_up_overdue",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "Gear still not back from job {{ job_code }}",
        "html_template": "<h2>Gear still not back</h2><p>Job <strong>{{ job_code }}</strong> has {{ item_count }} item(s) open for more than {{ days }} days.</p>{% if missing_items %}<p>Missing: {{ missing_items }}</p>{% endif %}{% if later_items %}<p>Expected back later: {{ later_items }}</p>{% endif %}<p>See Returns follow-up.</p>",
        "text_template": "Job {{ job_code }} has {{ item_count }} item(s) open for more than {{ days }} days.{% if missing_items %}\nMissing: {{ missing_items }}{% endif %}{% if later_items %}\nExpected back later: {{ later_items }}{% endif %}",
    },
    {
        "template_key": "returns.follow_up_overdue",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Utrustning har fortfarande inte kommit tillbaka från jobb {{ job_code }}",
        "html_template": "<h2>Utrustning har inte kommit tillbaka</h2><p>Jobb <strong>{{ job_code }}</strong> har {{ item_count }} artikel/artiklar som varit öppna i mer än {{ days }} dagar.</p>{% if missing_items %}<p>Saknas: {{ missing_items }}</p>{% endif %}{% if later_items %}<p>Väntas tillbaka senare: {{ later_items }}</p>{% endif %}<p>Se Returuppföljning.</p>",
        "text_template": "Jobb {{ job_code }} har {{ item_count }} artikel/artiklar som varit öppna i mer än {{ days }} dagar.{% if missing_items %}\nSaknas: {{ missing_items }}{% endif %}{% if later_items %}\nVäntas tillbaka senare: {{ later_items }}{% endif %}",
    },
    {
        "template_key": "backup.failed",
        "locale": "en",
        "recipient_type": "staff",
        "subject_template": "The automatic backup failed",
        "html_template": "<h2>The automatic backup failed</h2><p>Last successful backup: {{ last_success | default('none yet') }}</p><p>Error: {{ error }}</p><p>The app tries again every hour. See Settings, Backup.</p>",
        "text_template": "The automatic backup failed.\nLast successful backup: {{ last_success | default('none yet') }}\nError: {{ error }}\nThe app tries again every hour. See Settings, Backup.",
    },
    {
        "template_key": "backup.failed",
        "locale": "sv",
        "recipient_type": "staff",
        "subject_template": "Den automatiska säkerhetskopieringen misslyckades",
        "html_template": "<h2>Den automatiska säkerhetskopieringen misslyckades</h2><p>Senaste lyckade säkerhetskopia: {{ last_success | default('ingen ännu') }}</p><p>Fel: {{ error }}</p><p>Appen försöker igen varje timme. Se Inställningar, Säkerhetskopiering.</p>",
        "text_template": "Den automatiska säkerhetskopieringen misslyckades.\nSenaste lyckade säkerhetskopia: {{ last_success | default('ingen ännu') }}\nFel: {{ error }}\nAppen försöker igen varje timme. Se Inställningar, Säkerhetskopiering.",
    },
]

DEFAULT_PREFERENCES = [
    {"event_type": "job.created", "label": "Job created", "description": "When a new job is created"},
    {"event_type": "job.updated", "label": "Job updated", "description": "When a job is modified"},
    {"event_type": "job.completed", "label": "Job completed", "description": "When a job is marked as completed"},
    {"event_type": "maintenance.scheduled", "label": "Maintenance scheduled", "description": "When maintenance is scheduled"},
    {"event_type": "defect.reported", "label": "Defect reported", "description": "When a defect is reported"},
    {"event_type": "crew.assigned", "label": "Crew assigned", "description": "When crew is assigned to a job"},
    {"event_type": "returns.follow_up_overdue", "label": "Return follow-up overdue", "description": "When missing or expected-later gear has not come back after the set number of days"},
    {"event_type": "backup.failed", "label": "Backup failed", "description": "When an automatic backup fails. Sent to admins"},
    {"event_type": "vendor_catalog_sync_failed", "label": "Vendor catalog sync failed", "description": "When a scheduled vendor-catalog auto-sync fails"},
]

# Listed in Settings by earlier versions, although the app never sends an invoice.
REMOVED_EVENT_TYPES = ("invoice.sent",)


def seed_notification_defaults(db: Session) -> dict[str, int]:
    """Seed default notification templates and preferences. Returns counts."""
    templates_added = 0
    templates_updated = 0
    preferences_added = 0

    # Ensure the old single-column unique constraint is dropped
    try:
        db.execute(text("ALTER TABLE notification_templates DROP CONSTRAINT IF EXISTS ix_notification_templates_template_key"))
        db.flush()
    except Exception:
        pass  # Constraint may not exist or already dropped

    for tpl_data in DEFAULT_TEMPLATES:
        existing = db.query(NotificationTemplate).filter_by(
            template_key=tpl_data["template_key"],
            locale=tpl_data["locale"],
        ).first()
        if existing:
            if not existing.subject_template and tpl_data.get("subject_template"):
                existing.subject_template = tpl_data["subject_template"]
                existing.html_template = tpl_data.get("html_template")
                existing.text_template = tpl_data.get("text_template")
                if hasattr(existing, "recipient_type"):
                    existing.recipient_type = tpl_data.get("recipient_type", "both")
                templates_updated += 1
        else:
            db.add(NotificationTemplate(**tpl_data))
            templates_added += 1

    for pref_data in DEFAULT_PREFERENCES:
        existing = db.query(NotificationPreference).filter_by(
            event_type=pref_data["event_type"],
        ).first()
        if not existing:
            db.add(NotificationPreference(**pref_data))
            preferences_added += 1

    for model in (NotificationPreference, UserNotificationPreference):
        db.execute(delete(model).where(model.event_type.in_(REMOVED_EVENT_TYPES)))

    db.commit()
    return {
        "templates_added": templates_added,
        "templates_updated": templates_updated,
        "preferences_added": preferences_added,
    }
