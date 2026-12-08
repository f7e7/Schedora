from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class CorrectionEvidence(Base):
    __tablename__ = "correction_evidence"
    __table_args__ = (
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
        tenant_link(
            "semester_snapshots", "semester_id", "original_id", target=("semester_id", "id")
        ),
        tenant_link(
            "semester_snapshots", "semester_id", "verification_id", target=("semester_id", "id")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    original_id: Mapped[UUID]
    verification_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class CourseMergeProposal(Base):
    __tablename__ = "course_merge_proposals"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("sections", "semester_id", "source_id", target=("semester_id", "id")),
        tenant_link("sections", "semester_id", "target_id", target=("semester_id", "id")),
        tenant_link("departments", "department_id"),
        CheckConstraint("source_id <> target_id", name="distinct_sections"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    source_id: Mapped[UUID]
    target_id: Mapped[UUID]
    department_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class CourseMergeDecision(Base):
    __tablename__ = "course_merge_decisions"
    __table_args__ = (
        tenant_link("course_merge_proposals", "proposal_id"),
        tenant_key("proposal_id", "sequence"),
        CheckConstraint(
            "action IN ('department_approved', 'additional_approved', 'rejected', 'applied')",
            name="action",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    proposal_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    sequence: Mapped[int]
    action: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppliedSectionMerge(Base):
    __tablename__ = "applied_section_merges"
    __table_args__ = (
        tenant_key("semester_id", "source_id"),
        tenant_key("proposal_id"),
        tenant_link("sections", "semester_id", "source_id", target=("semester_id", "id")),
        tenant_link("sections", "semester_id", "target_id", target=("semester_id", "id")),
        tenant_link("course_merge_proposals", "proposal_id"),
        CheckConstraint("source_id <> target_id", name="distinct_sections"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    source_id: Mapped[UUID]
    target_id: Mapped[UUID]
    proposal_id: Mapped[UUID]
