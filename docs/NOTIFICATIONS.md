# Notifications

> Last reviewed: 2026-08-06

## Overview

The Notifications system provides push notifications and email dispatch for job updates, maintenance alerts, and other events.

**Frontend:** Push notification subscriptions  
**Backend:** `/api/v1/notifications/*`

---

## Features

- **Web Push Notifications** - Browser-based push notifications
- **Email Dispatch** - Send emails via SMTP or Resend
- **Templates** - Reusable notification templates
- **Logs** - Track notification history
- **VAPID Authentication** - Secure push notification delivery

---

## Which events send a message

| Event | Sent when | Who gets it |
|-------|-----------|-------------|
| `job.created` | A job is made in the app or by a partner's subrental request | The admins and managers |
| `job.updated` | The status, dates, place or owner of a job changed | The admins and managers, and the crew on the job |
| `job.completed` | A job is completed | The admins and managers, and the crew on the job |
| `crew.assigned` | Someone is assigned to a job | That person, if their crew profile is linked to a user account |
| `defect.reported` | A defect is reported, also from scanning, check-in or the assistant | The admins and managers |
| `maintenance.scheduled` | Maintenance is scheduled; one message when many devices are scheduled together | The admins and managers |
| `returns.follow_up_overdue` | Gear is missing or late for the set number of days | The admins |
| `vendor_catalog_sync_failed` | The scheduled sync of a vendor catalog fails | The admins |

- A job with an owner (`jobs.owner_id`) tells the owner instead of the admins and managers. Choose
  the owner on the job page. An owner whose account is inactive counts as none.
  When a job gets another owner, both owners are told, but not the crew.
- Customers are never contacted by these events.
- Nobody is told about their own changes.
- A changed job sends one message, when nobody has changed it for two minutes, and none if
  the earlier values are back by then. A restart of the backend
  within those two minutes drops the message.
- Jobs that an integration imports or changes send nothing.
- Email is left out when no mail server is set up.
- Admins switch events on and off under Settings > Notifications. Each user can override that under Profile.

---

## Concepts

### Push Subscriptions

Browser push notification registrations:

- Stored per user
- Includes endpoint and keys
- Used for Web Push API delivery

### Notification Templates

Reusable message templates:

- Define subject and body
- Support variable substitution
- Categorized by event type

### Notification Logs

History of sent notifications:

- Track delivery status
- Record timestamps
- Link to entities

---

## Push Notifications

### Setup

1. Browser requests permission
2. User grants permission
3. Browser generates subscription
4. Subscription sent to Stockwire
5. Stockwire stores subscription

### Delivery

1. Event occurs (job assigned, etc.)
2. Backend creates notification
3. Sends push via Web Push API
4. Browser displays notification
5. User clicks to open app

### VAPID Keys

VAPID (Voluntary Application Server Identification):

- Public key: included in frontend
- Private key: stored on backend
- Used to sign push requests
- Created by the backend and kept in its database, unless both `WEB_PUSH_VAPID_*` keys are set.
  After a change of keys, each device has to enable notifications again.

### Requirements

- The app must be opened over HTTPS.
- On iPhone and iPad, the app must first be added to the Home Screen.
- The server must be able to reach the push services of the browser makers on the internet.

A device enables notifications under Profile. Signing out turns them off on that device. An admin can try it with the test button under
Settings > Notifications. A device that no longer accepts messages is removed at the next send.

---

## Email Notifications

### SMTP Configuration

```bash
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=user@example.com
SMTP_PASSWORD=password
SMTP_FROM_EMAIL=noreply@stockwire.app
SMTP_FROM_NAME=Stockwire Rental
SMTP_USE_TLS=true
```

### Resend Alternative

```bash
RESEND_API_KEY=re_xxxxx
```

### Email Templates

Templates support HTML and text:

- Subject line
- HTML body
- Text body
- Variable substitution

---

## UI Overview

### Push Subscription

1. Browser prompts for permission
2. User allows notifications
3. Subscription created automatically
4. Managed in Profile → Notifications

### Template Management

1. Navigate to Settings → Notifications → Templates
2. View existing templates
3. Click "Add Template" to create
4. Configure subject, body, variables
5. Save template

### Notification Logs

1. Navigate to Settings → Notifications → Logs
2. View sent notifications
3. Filter by type, status, date
4. Click to view details

---

## API Endpoints

### Push Subscriptions

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/notifications/vapid-public-key` | Get VAPID public key |
| `GET` | `/notifications/subscriptions` | List subscriptions |
| `POST` | `/notifications/subscriptions` | Create subscription |
| `DELETE` | `/notifications/subscriptions/{id}` | Delete subscription |

### Templates

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/notifications/templates` | List templates |
| `POST` | `/notifications/templates` | Create template |
| `PUT` | `/notifications/templates/{id}` | Update template |

### Logs & Dispatch

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/notifications/logs` | List logs |
| `POST` | `/notifications/dispatch` | Send notification |

---

## Data Model

### Push Subscription

```json
{
  "id": "uuid",
  "user_id": "uuid",
  "endpoint": "https://fcm.googleapis.com/...",
  "keys": {
    "p256dh": "...",
    "auth": "..."
  },
  "created_at": "2026-08-06T10:00:00Z"
}
```

### Notification Template

```json
{
  "id": "uuid",
  "name": "Job Assigned",
  "subject": "You've been assigned to job {{job_code}}",
  "body": "Hello {{user_name}},\n\nYou've been assigned to job {{job_code}}: {{job_title}}.\n\nStart: {{start_date}}\nEnd: {{end_date}}\n\nView job: {{job_url}}",
  "type": "job_assignment",
  "channel": "push",
  "created_at": "2026-08-06T10:00:00Z"
}
```

### Notification Log

```json
{
  "id": "uuid",
  "template_id": "uuid",
  "user_id": "uuid",
  "channel": "push",
  "status": "delivered",
  "entity_type": "job",
  "entity_id": "uuid",
  "sent_at": "2026-08-06T10:00:00Z",
  "error": null
}
```

---

## Template Variables

| Variable | Events |
|----------|--------|
| `{{job_code}}`, `{{customer_name}}`, `{{description}}`, `{{status}}`, `{{start_date}}`, `{{end_date}}` | Jobs and crew |
| `{{crew_role}}` | Crew |
| `{{device_name}}` | Defects and maintenance |
| `{{title}}`, `{{severity}}`, `{{description}}` | Defects |
| `{{maintenance_type}}`, `{{due_date}}`, `{{description}}` | Maintenance |

A variable without a value is left out, so `{{ customer_name | default('N/A') }}` works.

---

## Workflow Example

### Job Assignment Notification

1. **Admin assigns crew to job**
   - Crew member selected
   - Assignment created

2. **System triggers notification**
   - Event: `crew.assigned`
   - Template: `crew.assigned`
   - Recipient: Assigned crew member

3. **Notification sent**
   - Push notification sent via Web Push
   - Email sent via SMTP

4. **User receives notification**
   - Browser displays push notification
   - Email arrives in inbox

5. **User clicks notification**
   - Opens job detail page
   - Views assignment details

---

## Configuration

### Environment Variables

```bash
# Web Push (optional: the backend makes its own keys)
WEB_PUSH_VAPID_PUBLIC_KEY=BNx...
WEB_PUSH_VAPID_PRIVATE_KEY=xxx...
WEB_PUSH_VAPID_SUBJECT=mailto:noreply@stockwire.app

# Email
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=user@example.com
SMTP_PASSWORD=password

# Or Resend
RESEND_API_KEY=re_xxxxx
```

### Browser Requirements

- Service Worker support
- Push API support
- Notification permission granted

---

## Limitations

- No SMS notifications
- No in-app notification center
- No notification batching/digest
- No notification scheduling
- No notification priority levels
