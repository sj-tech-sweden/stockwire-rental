from datetime import UTC, date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, event, false, func, true, update
from sqlalchemy.orm import Mapped, mapped_column, object_session, relationship
from sqlalchemy.orm.attributes import NO_VALUE

from app.db.base import Base
from app.db.clock import utcnow
from app.domain.integrations.link_props import ProductExternalLink
from app.domain.inventory.device_status import DEVICE_STATUS_VALUES

if TYPE_CHECKING:
    from app.domain.crew.models import CrewMember, EquipmentRequiredCertification
    from app.domain.customers.models import Company
    from app.domain.integrations.models import ExternalLink
    from app.domain.jobs.models import JobRequirement



def _utc_now() -> datetime:
    return datetime.now(UTC)

class InventoryCategory(Base):
    __tablename__ = "inventory_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    parent: Mapped["InventoryCategory | None"] = relationship(
        "InventoryCategory", remote_side="InventoryCategory.id", back_populates="children"
    )
    children: Mapped[list["InventoryCategory"]] = relationship(
        "InventoryCategory", back_populates="parent", cascade="all, delete-orphan"
    )
    products: Mapped[list["Product"]] = relationship(back_populates="category_node")
    translations: Mapped[list["CategoryTranslation"]] = relationship(
        "CategoryTranslation", back_populates="category", cascade="all, delete-orphan"
    )


class CategoryTranslation(Base):
    __tablename__ = "category_translations"
    __table_args__ = (UniqueConstraint("category_id", "locale", name="uq_category_locale"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("inventory_categories.id", ondelete="CASCADE"), nullable=False, index=True)
    locale: Mapped[str] = mapped_column(String(5), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    category: Mapped["InventoryCategory"] = relationship(back_populates="translations")


class ProductTypeTranslation(Base):
    __tablename__ = "product_type_translations"
    __table_args__ = (UniqueConstraint("product_type", "locale", name="uq_product_type_locale"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    locale: Mapped[str] = mapped_column(String(5), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Product(ProductExternalLink, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "tracking_mode IN ('serialized', 'bulk')",
            name="ck_products_tracking_mode",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    category: Mapped[str] = mapped_column(String(100), default="general")
    category_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    brand: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    product_type: Mapped[str] = mapped_column(String(50), default="equipment", index=True)
    # "serialized": one Device row per unit. "bulk": counted by quantity, with the
    # units on the shelf in stock_levels (see inventory/bulk_stock.py).
    tracking_mode: Mapped[str] = mapped_column(
        String(20), default="serialized", server_default="serialized", index=True
    )
    is_rental_product: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    supplier_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    rental_price: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    barcode: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    eventory_available_qty: Mapped[int] = mapped_column(Integer, default=0)
    # Sub-rental units on hand (received from the supplier and not out on a job or
    # sent back). Kept in step with the stock_movements rows that change it.
    rental_on_hand: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Returned devices go to quarantine until a check (PAT test, cleaning, ...) is done.
    inspect_on_return: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    eventory_packlists_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(Numeric(10, 3), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    width_cm: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    depth_cm: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    maintenance_interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    power_consumption_watts: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    daily_rate: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    replace_cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    min_stock_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_order_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    crew_skills: Mapped[str | None] = mapped_column(Text, nullable=True)
    crew_certifications: Mapped[str | None] = mapped_column(Text, nullable=True)
    crew_rate_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    crew_hourly_rate: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # Structured product specifications, e.g. mixer I/O counts used by Stagewire
    # to suggest a model from a channel list: {"inputs": 16, "outputs": 6, "aux": 4, "matrix": 0}
    specs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Default owner for devices of this product. Devices without their own
    # explicit owner inherit this crew member (see effective-owner resolution).
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )

    category_node: Mapped["InventoryCategory | None"] = relationship(back_populates="products")
    devices: Mapped[list["Device"]] = relationship(back_populates="product")
    links: Mapped[list["ExternalLink"]] = relationship(
        "ExternalLink",
        primaryjoin="and_(Product.id == foreign(ExternalLink.entity_id), ExternalLink.entity_type == 'product')",
        viewonly=True,
        order_by="ExternalLink.system",
        lazy="selectin",
    )
    requirements: Mapped[list["JobRequirement"]] = relationship(
        back_populates="product", overlaps="product"
    )
    supplier_links: Mapped[list["ProductSupplier"]] = relationship(
        "ProductSupplier", back_populates="product", cascade="all, delete-orphan"
    )
    accessories_as_parent: Mapped[list["ProductAccessory"]] = relationship(
        "ProductAccessory",
        foreign_keys="ProductAccessory.parent_product_id",
        back_populates="parent_product",
        cascade="all, delete-orphan",
    )
    accessories_as_child: Mapped[list["ProductAccessory"]] = relationship(
        "ProductAccessory",
        foreign_keys="ProductAccessory.accessory_product_id",
        back_populates="accessory_product",
        cascade="all, delete-orphan",
    )
    components_as_parent: Mapped[list["ProductComponent"]] = relationship(
        "ProductComponent",
        foreign_keys="ProductComponent.parent_product_id",
        back_populates="parent_product",
        cascade="all, delete-orphan",
    )
    components_as_child: Mapped[list["ProductComponent"]] = relationship(
        "ProductComponent",
        foreign_keys="ProductComponent.component_product_id",
        back_populates="component_product",
        cascade="all, delete-orphan",
    )
    required_certifications: Mapped[list["EquipmentRequiredCertification"]] = relationship(
        "EquipmentRequiredCertification",
        back_populates="product",
        cascade="all, delete-orphan",
    )
    owner: Mapped["CrewMember | None"] = relationship(
        "CrewMember", foreign_keys=[owner_crew_id]
    )


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{value}'" for value in DEVICE_STATUS_VALUES) + ")",
            name="ck_devices_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    asset_tag: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    serial_number: Mapped[str | None] = mapped_column(String(255), nullable=True)
    barcode: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    source_serial_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    qr_code: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    rfid: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    location_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True)
    case_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    # Where in its location the 3D view draws the device: cm from the centre of the location's
    # floor. Empty (both): the middle. Cleared when the device moves to another location.
    map_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Turn of the device about its centre in the 3D view, degrees; empty is 0.
    map_rotation: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # How high the device stands above the floor of its location, cm (empty: on the floor), and the
    # device it is stacked on, if any (then the height counts from the top of that one).
    map_z: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_on_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    parent_component_device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(50), default="available", index=True)
    # The job the device is scanned out to. Set and cleared only by scanning, in the
    # same transaction as the stock_movements row (see inventory/movements.py).
    current_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    condition: Mapped[str] = mapped_column(String(50), default="good", index=True)
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # In the company's default currency.
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    # What the supplier's price was, when it was converted. Without a rate the price above is
    # empty until there is one. Read through ``original_purchase_price`` in finance/conversion.py.
    purchase_price_original: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    purchase_price_original_currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    purchase_price_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 10), nullable=True)
    purchased_from: Mapped[str | None] = mapped_column(String(255), nullable=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    # Explicit owner for this device. When null, the device inherits the parent
    # product's owner (see effective-owner resolution in the inventory schemas).
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sold_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    finance_upto: Mapped[str | None] = mapped_column(String(255), nullable=True)
    finance_company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    finance_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pre_prep: Mapped[str | None] = mapped_column(String(255), nullable=True)
    warranty_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    retire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    usage_hours: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped[Product] = relationship(back_populates="devices")
    supplier: Mapped["Company | None"] = relationship("Company", foreign_keys=[supplier_id])
    owner: Mapped["CrewMember | None"] = relationship(
        "CrewMember", foreign_keys=[owner_crew_id]
    )
    location_zone: Mapped["Zone | None"] = relationship(back_populates="devices")
    case_device: Mapped["Device | None"] = relationship(
        "Device",
        remote_side="Device.id",
        back_populates="contained_devices",
        foreign_keys=[case_device_id],
    )
    contained_devices: Mapped[list["Device"]] = relationship(
        "Device",
        back_populates="case_device",
        foreign_keys="Device.case_device_id",
    )
    parent_component_device: Mapped["Device | None"] = relationship(
        "Device",
        remote_side="Device.id",
        back_populates="component_devices",
        foreign_keys=[parent_component_device_id],
    )
    component_devices: Mapped[list["Device"]] = relationship(
        "Device",
        back_populates="parent_component_device",
        foreign_keys="Device.parent_component_device_id",
    )
    maintenance_records: Mapped[list["DeviceMaintenance"]] = relationship(
        "DeviceMaintenance", back_populates="device", cascade="all, delete-orphan"
    )
    defect_reports: Mapped[list["DefectReport"]] = relationship(
        "DefectReport", back_populates="device", cascade="all, delete-orphan"
    )


@event.listens_for(Device.location_zone_id, "set", active_history=True)
def _reset_map_position_on_move(target: Device, value, oldvalue, initiator) -> None:
    """A spot in the old location means nothing in the new one: back to the middle, whichever
    code path (a move, a transfer, a return, a scan, a stocktake) changed the location."""
    if oldvalue is not NO_VALUE and oldvalue != value:
        target.map_x = None
        target.map_y = None
        target.map_rotation = None
        target.map_z = None
        target.map_on_device_id = None
        # What was stacked on this device stays behind: it no longer stands on anything.
        session = object_session(target)
        if session is not None and target.id is not None:
            with session.no_autoflush:
                session.execute(
                    update(Device).where(Device.map_on_device_id == target.id).values(map_on_device_id=None, map_z=None).execution_options(synchronize_session="fetch")
                )


class ProductAccessory(Base):
    __tablename__ = "product_accessories"
    __table_args__ = (
        UniqueConstraint(
            "parent_product_id", "accessory_product_id", name="uq_product_accessories_parent_accessory"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    accessory_product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    is_scannable: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    parent_product: Mapped[Product] = relationship(
        "Product",
        foreign_keys=[parent_product_id],
        back_populates="accessories_as_parent",
    )
    accessory_product: Mapped[Product] = relationship(
        "Product",
        foreign_keys=[accessory_product_id],
        back_populates="accessories_as_child",
    )


class ProductComponent(Base):
    __tablename__ = "product_components"
    __table_args__ = (
        UniqueConstraint(
            "parent_product_id", "component_product_id", name="uq_product_components_parent_component"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    component_product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    is_scannable: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    parent_product: Mapped[Product] = relationship(
        "Product",
        foreign_keys=[parent_product_id],
        back_populates="components_as_parent",
    )
    component_product: Mapped[Product] = relationship(
        "Product",
        foreign_keys=[component_product_id],
        back_populates="components_as_child",
    )


class ProductSupplier(Base):
    __tablename__ = "product_suppliers"
    __table_args__ = (UniqueConstraint("product_id", "supplier_id", name="uq_product_supplier"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    vendor_product_id: Mapped[int | None] = mapped_column(
        ForeignKey("vendor_products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_cost: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped[Product] = relationship("Product", back_populates="supplier_links")
    supplier: Mapped["Company"] = relationship("Company", back_populates="supplied_products")
    vendor_product: Mapped["VendorProduct | None"] = relationship("VendorProduct")


class DeviceMaintenanceSchedule(Base):
    __tablename__ = "device_maintenance_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    maintenance_type: Mapped[str] = mapped_column(String(80), default="inspection")
    interval_mode: Mapped[str] = mapped_column(String(20), default="calendar")
    interval_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    maintenance_records: Mapped[list["DeviceMaintenance"]] = relationship(
        "DeviceMaintenance",
        back_populates="schedule",
    )


class DeviceMaintenance(Base):
    __tablename__ = "device_maintenance"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    schedule_id: Mapped[int | None] = mapped_column(ForeignKey("device_maintenance_schedules.id", ondelete="SET NULL"), nullable=True, index=True)
    maintenance_type: Mapped[str] = mapped_column(String(80), default="scheduled")
    status: Mapped[str] = mapped_column(String(40), default="scheduled", index=True)
    interval_mode: Mapped[str] = mapped_column(String(20), default="calendar")
    interval_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    due_usage_hours: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    completed_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # What the work cost (parts, labour, an outside repair), for the maintenance cost report.
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    device: Mapped[Device] = relationship(back_populates="maintenance_records")
    schedule: Mapped[DeviceMaintenanceSchedule | None] = relationship(back_populates="maintenance_records")
    defect_reports: Mapped[list["DefectReport"]] = relationship(
        "DefectReport",
        back_populates="maintenance",
    )
    comments: Mapped[list["MaintenanceComment"]] = relationship(
        "MaintenanceComment",
        back_populates="maintenance",
        cascade="all, delete-orphan",
    )


class MaintenanceComment(Base):
    __tablename__ = "maintenance_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    maintenance_id: Mapped[int] = mapped_column(ForeignKey("device_maintenance.id", ondelete="CASCADE"), index=True)
    comment: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )

    maintenance: Mapped[DeviceMaintenance] = relationship(back_populates="comments")


class DefectReport(Base):
    __tablename__ = "defect_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    maintenance_id: Mapped[int | None] = mapped_column(
        ForeignKey("device_maintenance.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    severity: Mapped[str] = mapped_column(String(20), default="medium", index=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )

    device: Mapped[Device] = relationship(back_populates="defect_reports")
    maintenance: Mapped[DeviceMaintenance | None] = relationship(back_populates="defect_reports")
    comments: Mapped[list["DefectComment"]] = relationship(
        "DefectComment",
        back_populates="defect_report",
        cascade="all, delete-orphan",
    )


class DefectComment(Base):
    __tablename__ = "defect_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    defect_report_id: Mapped[int] = mapped_column(ForeignKey("defect_reports.id", ondelete="CASCADE"), index=True)
    comment: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )

    defect_report: Mapped[DefectReport] = relationship(back_populates="comments")


class Site(Base):
    """A physical site (warehouse). Top-level zones belong to a site; sub-zones inherit it."""

    __tablename__ = "sites"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # The warehouse id in this site's LED/MQTT topics (warehouse_leds/topics.py). Empty: the
    # controllers' topics have no warehouse level.
    mqtt_warehouse_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # The floor-plan image to trace over in the 3D layout editor: {file_id, x, y, width, rotation,
    # opacity, locked} (cm in plan coordinates). A site with several addresses has the others on Zone.
    floor_plan: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProductModel(Base):
    """The 3D model a product, category or product type is drawn with in the 3D warehouse view."""

    __tablename__ = "product_models"
    __table_args__ = (
        UniqueConstraint("scope", "ref", name="uq_product_models_scope_ref"),
        CheckConstraint("scope IN ('product', 'category', 'product_type')", name="ck_product_models_scope"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(20))
    # The product's or category's id, or the product type itself.
    ref: Mapped[str] = mapped_column(String(50))
    # One of the two: a model that comes with the app (@sj-tech-sweden/3d-models) or an uploaded .glb.
    base_model: Mapped[str | None] = mapped_column(String(40), nullable=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("asset_files.id", ondelete="SET NULL"), nullable=True, index=True)
    triangles: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # "contain" keeps the model's shape inside the product's size, "stretch" fills the size.
    fit: Mapped[str] = mapped_column(String(10), default="contain", server_default="contain")
    turn: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # degrees about the vertical
    # Of the cloth or lacquer of a model that comes with the app (#rrggbb). Empty is the model's own.
    color: Mapped[str | None] = mapped_column(String(7), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, server_default=func.now()
    )


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    zone_type: Mapped[str] = mapped_column(String(50), default="rack")
    barcode: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    qr_code: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    rfid: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True)
    # Set on top-level zones only; a sub-zone belongs to the site of its top-level ancestor
    # (see inventory/sites.py).
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    pos_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pos_y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pos_z: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_depth: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    color: Mapped[str | None] = mapped_column(String(20), nullable=True)
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    # A room that is not a rectangle: {"outline": [[x, y], ...], "holes": [[[x, y], ...], ...]} in cm
    # from the top-left corner (pos_x, pos_y) of the box. pos_x/pos_y/map_width/map_depth stay the
    # bounding box of the outline, so everything that works on boxes still works.
    map_shape: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    # The floor-plan image of the map this top-level location is on, like Site.floor_plan. Locations
    # at the same address share a map; the site's own plan is for the map of its oldest location,
    # and goes to that location before locations move (see floor_plans.py).
    # An upper floor (zone_type "floor") has one of its own too.
    floor_plan: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    # Geolocation for routing: where equipment in this zone is picked up from.
    # When empty, the effective coordinates are inherited from the parent zone
    # (see ``effective_latitude``/``effective_longitude`` resolution).
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Structured address, consistent with venues / company profile.
    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)

    parent: Mapped["Zone | None"] = relationship("Zone", remote_side="Zone.id", back_populates="children")
    children: Mapped[list["Zone"]] = relationship("Zone", back_populates="parent")
    devices: Mapped[list["Device"]] = relationship(back_populates="location_zone")

    @property
    def path(self) -> str:
        """The names from the outermost zone down to this one, such as "Hall / Rack 1 / 2".

        Use this for texts people read: names like "2" are often used on many racks.
        """
        names: list[str] = []
        seen: set[int] = set()
        zone: Zone | None = self
        while zone is not None and zone.id not in seen:
            seen.add(zone.id)
            names.insert(0, zone.name)
            zone = zone.parent
        return " / ".join(names)


class InventoryAuditLog(Base):
    __tablename__ = "inventory_audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(40), default="scan", index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    message: Mapped[str] = mapped_column(String(500))
    scan_code: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)


STOCK_MOVEMENT_REASONS: tuple[str, ...] = (
    "scan_out",  # out to a job
    "scan_in",  # back from a job
    "move",  # to another zone or case in the warehouse
    "receive",  # into stock from a supplier
    "return_supplier",  # a sub-rental sent back to its supplier
    "status_change",  # status changed with no stock leaving or arriving
    "write_off",  # marked missing, retired or sold
    "adjust",  # a bulk count set by hand
    "stocktake",  # a change applied from a stocktake
    "transfer",
    "consume",
    "change_owner",  # bulk units given to another owner: one row for each of the two
    "prepack",  # bulk units off the shelf, packed for a job that they are not out on yet
    "unpack",  # bulk units out of a case and back on a shelf
)


class StockLevel(Base):
    """Units of a bulk (quantity-tracked) product on the shelf in one zone. They have one owner.

    ``owner_crew_id`` is null for units that follow the product's owner (see inventory/stock_owners.py).

    Changed only through inventory/bulk_stock.py, together with the
    stock_movements row that explains the change. Units out on a job are not
    here: they are the sum of that job's movements.
    """

    __tablename__ = "stock_levels"
    __table_args__ = (
        UniqueConstraint("product_id", "zone_id", name="uq_stock_levels_product_zone"),
        CheckConstraint("on_hand >= 0", name="ck_stock_levels_on_hand"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    on_hand: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Where the 3D map draws the pile, as for a device: cm from the centre of the location's floor.
    # Kept when the units run out, so new ones stand where the old ones did.
    map_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    map_rotation: Mapped[int | None] = mapped_column(Integer, nullable=True)


class StockMovement(Base):
    """One change to where stock is, or to what state it is in. Append-only.

    A serialized device has ``device_id`` set and ``quantity`` 1. A movement of
    stock that has no device row (sub-rental units, bulk stock) has only
    ``product_id`` and the number of units in ``quantity``.

    Order by ``(created_at, id)``: history rebuilt from the scan log (migration
    0118) was inserted after newer movements, so ids alone are not in time order.
    """

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(
            "reason IN (" + ", ".join(f"'{value}'" for value in STOCK_MOVEMENT_REASONS) + ")",
            name="ck_stock_movements_reason",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    # Bulk stock: whose units, null for the product owner's. Always null for a device.
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    reason: Mapped[str] = mapped_column(String(40), index=True)
    from_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    to_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    from_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    to_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    from_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # The scan that caused the movement, when there was one.
    scan_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventory_audit_logs.id", ondelete="SET NULL"), nullable=True, index=True
    )

    device: Mapped["Device | None"] = relationship("Device")
    scan: Mapped["InventoryAuditLog | None"] = relationship("InventoryAuditLog")


STOCKTAKE_STATUSES: tuple[str, ...] = ("open", "review", "applied", "cancelled")

# What review found for a line. Only some of them change stock when applied (see
# inventory/stocktake.py); the rest are shown for a person to act on.
STOCKTAKE_VARIANCES: tuple[str, ...] = (
    "match",  # counted where the system has it, or the same quantity
    "missing",  # expected here and not counted
    "found",  # counted, and the system had it as missing
    "wrong_location",  # counted in another zone of the count
    "unexpected",  # counted, and the system had it outside the count
    "quantity",  # a bulk count that differs from the shelf
    "not_counted",  # bulk stock on the shelf that nobody entered a count for
    "out_on_job",  # counted on the shelf, but the system has it out on a job
    "in_transit",  # counted on the shelf, but packed on a transfer between sites
    "other_site",  # counted here, but the system has it at another site (needs a transfer)
    "written_off",  # counted, but retired or sold
)


class StocktakeSession(Base):
    """A count of one zone (and its sub-zones) or of a list of products.

    ``open`` while counting, ``review`` once the variances are worked out,
    ``applied`` once accepted lines changed stock, or ``cancelled``.
    """

    __tablename__ = "stocktake_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{value}'" for value in STOCKTAKE_STATUSES) + ")",
            name="ck_stocktake_sessions_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default="open", server_default="open", index=True)
    # Scope: a zone and everything under it, a list of products, or both (those
    # products in that zone).
    scope_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True, index=True)
    scope_product_ids: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    applied_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    lines: Mapped[list["StocktakeLine"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="StocktakeLine.id"
    )


class StocktakeLine(Base):
    """One device, or one bulk product in one zone, in a count.

    ``line_key`` (``d:<device>`` or ``b:<product>:<zone>``) makes a repeated count
    (an offline queue replaying) update the line instead of adding another.

    A device line has ``zone_id`` set where it was counted (null: not counted)
    and ``expected_zone_id`` where the system had it at review. A bulk line has
    ``zone_id`` (the shelf), ``counted_quantity`` and ``expected_quantity``, the
    units the system had there when the count was entered.
    """

    __tablename__ = "stocktake_lines"
    __table_args__ = (
        UniqueConstraint("session_id", "line_key", name="uq_stocktake_lines_session_key"),
        CheckConstraint(
            "variance IS NULL OR variance IN (" + ", ".join(f"'{value}'" for value in STOCKTAKE_VARIANCES) + ")",
            name="ck_stocktake_lines_variance",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("stocktake_sessions.id", ondelete="CASCADE"), index=True)
    line_key: Mapped[str] = mapped_column(String(64))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    expected_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    # A bulk line: whose units were counted, null for the product owner's.
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    expected_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    counted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    variance: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Whether applying the count should act on this line (review can untick it).
    accepted: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # What applying did: "applied", or "skipped" when the stock changed since review.
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)

    session: Mapped[StocktakeSession] = relationship(back_populates="lines")
TRANSFER_STATUSES: tuple[str, ...] = ("draft", "packing", "in_transit", "received", "cancelled")


class TransferOrder(Base):
    """Gear moving from one site to another: planned, packed, in transit, received.

    Packing takes stock out of the source site at once (a device becomes ``in_transit``,
    bulk units leave their zone's level), so what is on its way is available at neither
    site until it is received.
    """

    __tablename__ = "transfer_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{value}'" for value in TRANSFER_STATUSES) + ")",
            name="ck_transfer_orders_status",
        ),
        CheckConstraint("from_site_id != to_site_id", name="ck_transfer_orders_distinct_sites"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str | None] = mapped_column(String(40), unique=True, index=True, nullable=True)
    from_site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="RESTRICT"), index=True)
    to_site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    from_site: Mapped["Site"] = relationship("Site", foreign_keys=[from_site_id])
    to_site: Mapped["Site"] = relationship("Site", foreign_keys=[to_site_id])
    lines: Mapped[list["TransferLine"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan", order_by="TransferLine.id"
    )
    items: Mapped[list["TransferItem"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan", order_by="TransferItem.id"
    )


class TransferLine(Base):
    """What was asked for: a quantity of one product."""

    __tablename__ = "transfer_lines"
    __table_args__ = (UniqueConstraint("transfer_id", "product_id", name="uq_transfer_line_product"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfer_orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)

    transfer: Mapped[TransferOrder] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship("Product")


class TransferItem(Base):
    """What was packed: one device, or a number of units of a bulk product from one zone."""

    __tablename__ = "transfer_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfer_orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True)
    # Bulk units: whose they are, null for the product owner's.
    owner_crew_id: Mapped[int | None] = mapped_column(
        ForeignKey("crew_members.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    received_quantity: Mapped[int] = mapped_column(Integer, default=0)
    # Units written off when the transfer was closed short (lost on the way).
    lost_quantity: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    from_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    to_zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    packed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    transfer: Mapped[TransferOrder] = relationship(back_populates="items")
    device: Mapped["Device | None"] = relationship("Device")
    product: Mapped["Product"] = relationship("Product")


class VendorProduct(Base):
    __tablename__ = "vendor_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    barcode: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    brand: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    dimensions: Mapped[str | None] = mapped_column(String(255), nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(10), nullable=True)
    stock_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    availability: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    external_reference: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    vendor_item_number: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    supplier_item_number: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    product_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    weight: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    country_of_origin: Mapped[str | None] = mapped_column(String(8), nullable=True)
    intrastat_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pieces_per_carton: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    incoming_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    incoming_deliveries: Mapped[list | None] = mapped_column(JSON, nullable=True)
    source_plugin: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    vendor: Mapped["Company | None"] = relationship("Company")
    job_requirements: Mapped[list["JobRequirement"]] = relationship(
        "JobRequirement", back_populates="vendor_product"
    )
