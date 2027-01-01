from app.assistant.mcp_oauth_models import McpAuthCode, McpOAuthClient, McpRefreshToken
from app.domain.audit.models import ActivityLog
from app.domain.auth.models import PushSubscription, User
from app.domain.calendar_feeds.models import CalendarFeed
from app.domain.custom_fields.models import CustomFieldDefinition, CustomFieldValue
from app.domain.customers.models import Company, Person
from app.domain.crew.models import (
    CrewCertification,
    CrewMember,
    CrewMemberCertification,
    CrewMemberSkill,
    CrewRole,
    CrewSkill,
    EquipmentRequiredCertification,
    JobCrewAssignment,
    JobCrewRequirement,
    JobRequiredSkill,
    JobRoleRequiredCertification,
)
from app.domain.reports.models import Letterhead, ReportTemplate, GeneratedReportLog
from app.domain.finance.models import FinancialTransaction
from app.domain.history.models import EntityEditHistory, EntityEditState
from app.domain.offline.models import SavedChange
from app.domain.integrations.models import TwentyConfig, TwentySyncLog
from app.domain.route_planner.models import DeliveryRoute, RouteStop, RouteVehicle, Vehicle
from app.domain.warehouse.models import DashboardPreset, Display, PackingScan, PackingSession, UserWarehousePreference
from app.domain.warehouse_leds.models import LEDBinMapping, LEDController, LEDControllerZone
from app.domain.inventory.models import (
    DefectComment,
    DefectReport,
    Device,
    DeviceMaintenance,
    DeviceMaintenanceSchedule,
    InventoryAuditLog,
    StockMovement,
    StocktakeLine,
    StocktakeSession,
    InventoryCategory,
    MaintenanceComment,
    Product,
    ProductModel,
    ProductAccessory,
    ProductComponent,
    ProductSupplier,
    Site,
    TransferItem,
    TransferLine,
    TransferOrder,
    Zone,
)
from app.domain.jobs.models import (
    Job,
    JobCaseItem,
    JobRequirement,
    JobVehicleLoad,
    PackedItem,
    PartnerSubrentalItem,
    PartnerSubrentalRequest,
)
from app.domain.partners.models import PartnerInvite
from app.domain.notifications.models import NotificationLog, NotificationPreference, NotificationTemplate, UserNotificationPreference
from app.domain.projects.models import Project
from app.domain.purchasing.models import (
    PurchaseDraft,
    PurchaseDraftLine,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.domain.settings.models import AppSetting
from app.domain.storage.models import AssetFile
from app.domain.venues.models import Venue

__all__ = [
    "User",
    "PushSubscription",
    "ActivityLog",
    "InventoryCategory",
    "Product",
    "ProductAccessory",
    "ProductComponent",
    "ProductSupplier",
    "Device",
    "DeviceMaintenance",
    "DeviceMaintenanceSchedule",
    "MaintenanceComment",
    "DefectReport",
    "DefectComment",
    "InventoryAuditLog",
    "StockMovement",
    "StocktakeLine",
    "StocktakeSession",
    "Site",
    "TransferItem",
    "TransferLine",
    "TransferOrder",
    "Zone",
    "Company",
    "Person",
    "Venue",
    "Project",
    "CustomFieldDefinition",
    "CustomFieldValue",
    "Job",
    "JobRequirement",
    "PartnerSubrentalRequest",
    "PartnerSubrentalItem",
    "PartnerInvite",
    "NotificationTemplate",
    "NotificationPreference",
    "UserNotificationPreference",
    "NotificationLog",
    "FinancialTransaction",
    "EntityEditHistory",
    "EntityEditState",
    "AppSetting",
    "AssetFile",
    "TwentyConfig",
    "TwentySyncLog",
    "Vehicle",
    "DeliveryRoute",
    "RouteStop",
    "RouteVehicle",
    "LEDController",
    "LEDControllerZone",
    "LEDBinMapping",
    "CrewRole",
    "CrewSkill",
    "CrewCertification",
    "CrewMember",
    "CrewMemberSkill",
    "CrewMemberCertification",
    "JobCrewRequirement",
    "JobRequiredSkill",
    "JobCrewAssignment",
    "EquipmentRequiredCertification",
    "JobRoleRequiredCertification",
    "Letterhead",
    "ReportTemplate",
    "GeneratedReportLog",
    "CalendarFeed",
    "PurchaseDraft",
    "PurchaseDraftLine",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "McpAuthCode",
    "McpOAuthClient",
    "McpRefreshToken",
]
