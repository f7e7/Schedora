from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import EditableRow, tenant_fk, tenant_key


class CampusLocation(EditableRow):
    __tablename__ = "campus_locations"
    __table_args__ = (tenant_fk("campuses", "campus_id"), tenant_key("campus_id", "code"))

    campus_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    building: Mapped[str] = mapped_column(String(120))
    floor: Mapped[str | None] = mapped_column(String(32))


class Space(EditableRow):
    __tablename__ = "spaces"
    __table_args__ = (
        tenant_fk("campus_locations", "location_id"),
        tenant_key("location_id", "code"),
        CheckConstraint("kind IN ('classroom','laboratory','workshop')", name="kind"),
        CheckConstraint("capacity > 0", name="capacity"),
    )

    location_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(16))
    capacity: Mapped[int]


class Equipment(EditableRow):
    __tablename__ = "equipment_types"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))


class SpaceEquipment(EditableRow):
    __tablename__ = "space_equipment"
    __table_args__ = (
        tenant_fk("spaces", "space_id"),
        tenant_fk("equipment_types", "equipment_id"),
        tenant_key("space_id", "equipment_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    space_id: Mapped[UUID]
    equipment_id: Mapped[UUID]
    quantity: Mapped[int]


class AccessibilityFeature(EditableRow):
    __tablename__ = "accessibility_features"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))


class SpaceAccessibility(EditableRow):
    __tablename__ = "space_accessibility"
    __table_args__ = (
        tenant_fk("spaces", "space_id"),
        tenant_fk("accessibility_features", "feature_id"),
        tenant_key("space_id", "feature_id"),
    )

    space_id: Mapped[UUID]
    feature_id: Mapped[UUID]


class SharedResource(EditableRow):
    __tablename__ = "shared_resources"
    __table_args__ = (
        tenant_fk("campus_locations", "location_id"),
        tenant_fk("equipment_types", "equipment_id"),
        tenant_key("code"),
        CheckConstraint("capacity > 0", name="capacity"),
    )

    location_id: Mapped[UUID]
    equipment_id: Mapped[UUID | None]
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    capacity: Mapped[int]


class ResourceDepartment(EditableRow):
    __tablename__ = "resource_departments"
    __table_args__ = (
        tenant_fk("shared_resources", "resource_id"),
        tenant_fk("departments", "department_id"),
        tenant_key("resource_id", "department_id"),
    )

    resource_id: Mapped[UUID]
    department_id: Mapped[UUID]


class TimeWindow:
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SpaceAvailability(TimeWindow, EditableRow):
    __tablename__ = "space_availability"
    __table_args__ = (
        tenant_fk("spaces", "space_id"),
        tenant_fk("semesters", "semester_id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        Index("ix_space_availability_window", "tenant_id", "semester_id", "space_id", "starts_at"),
    )

    semester_id: Mapped[UUID]
    space_id: Mapped[UUID]
    available: Mapped[bool]


class ResourceAvailability(TimeWindow, EditableRow):
    __tablename__ = "resource_availability"
    __table_args__ = (
        tenant_fk("shared_resources", "resource_id"),
        tenant_fk("semesters", "semester_id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        CheckConstraint("available_quantity >= 0", name="quantity"),
        Index(
            "ix_resource_availability_term", "tenant_id", "semester_id", "resource_id", "starts_at"
        ),
    )

    semester_id: Mapped[UUID]
    resource_id: Mapped[UUID]
    available_quantity: Mapped[int]


class ComponentResource(EditableRow):
    __tablename__ = "component_resources"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk("shared_resources", "resource_id"),
        tenant_key("semester_id", "component_id", "resource_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    semester_id: Mapped[UUID]
    component_id: Mapped[UUID]
    resource_id: Mapped[UUID]
    quantity: Mapped[int]


class ComponentEquipment(EditableRow):
    __tablename__ = "component_equipment"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk("equipment_types", "equipment_id"),
        tenant_key("semester_id", "component_id", "equipment_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    semester_id: Mapped[UUID]
    component_id: Mapped[UUID]
    equipment_id: Mapped[UUID]
    quantity: Mapped[int]


class ComponentAccessibility(EditableRow):
    __tablename__ = "component_accessibility"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk("accessibility_features", "feature_id"),
        tenant_key("semester_id", "component_id", "feature_id"),
    )

    semester_id: Mapped[UUID]
    component_id: Mapped[UUID]
    feature_id: Mapped[UUID]
