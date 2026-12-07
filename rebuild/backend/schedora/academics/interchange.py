from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import delete, select

from schedora.academics.management import AcademicManagement
from schedora.academics.management_models import WorkbookReport
from schedora.academics.validation import InputError
from schedora.academics.workbooks import (
    MAX_EXPORT_ROWS,
    TEMPLATES,
    Template,
    make_report,
    make_workbook,
    read_versioned_workbook,
    template_for,
)
from schedora.identity.auth import Principal


class AcademicInterchange:
    def __init__(self, management: AcademicManagement) -> None:
        self.management = management

    def templates(self, principal: Principal, tenant: UUID) -> list[dict[str, object]]:
        catalogs = self.management.catalogs(principal, tenant)
        allowed = {item["key"] for item in catalogs if not item["read_only"]}
        exportable = self.management.can_export(principal, tenant)
        return [
            {**template.describe(), "exportable": exportable}
            for template in TEMPLATES.values()
            if template.catalog in allowed
        ]

    def authorize_upload(self, principal: Principal, tenant: UUID) -> None:
        if not self.templates(principal, tenant):
            raise InputError(404, "not_found")

    def _require_template(self, principal: Principal, tenant: UUID, template: Template) -> None:
        if not any(item["key"] == template.key for item in self.templates(principal, tenant)):
            raise InputError(404, "not_found")

    def download_template(self, principal: Principal, tenant: UUID, key: str) -> bytes:
        template = template_for(key)
        self._require_template(principal, tenant, template)
        return make_workbook(template)

    def preview(
        self,
        principal: Principal,
        tenant: UUID,
        filename: str,
        content: bytes,
        expected_template: str | None = None,
    ) -> dict[str, object]:
        parsed = read_versioned_workbook(content, filename)
        if expected_template is not None and parsed.template.key != expected_template:
            raise InputError(422, "wrong_template")
        self._require_template(principal, tenant, parsed.template)
        result = self.management.preview_rows(principal, tenant, parsed.commands, parsed.issues)
        raw_issues = result.get("issues", [])
        assert isinstance(raw_issues, list)
        issues: list[dict[str, object]] = sorted(
            raw_issues, key=lambda issue: cast(int, issue["row"])
        )
        invalid_rows = {issue["row"] for issue in issues}
        result.update(
            {
                "template": parsed.template.key,
                "issues": issues,
                "rows": [
                    {"row": row, "values": values, "valid": row not in invalid_rows}
                    for row, values in parsed.values.items()
                ],
            }
        )
        if issues:
            result["report_id"] = self._record_report(
                principal, tenant, parsed.template.key, issues
            )
        else:
            result["commands"] = [command.model_dump(mode="json") for _, command in parsed.commands]
        return result

    def _record_report(
        self,
        principal: Principal,
        tenant: UUID,
        template: str,
        issues: list[dict[str, object]],
    ) -> UUID:
        now = datetime.now(UTC)
        with self.management.db.tenant_transaction(tenant) as session:
            session.execute(
                delete(WorkbookReport).where(
                    WorkbookReport.tenant_id == tenant,
                    WorkbookReport.actor_id == principal.account_id,
                    WorkbookReport.expires_at <= now,
                )
            )
            report = WorkbookReport(
                tenant_id=tenant,
                actor_id=principal.account_id,
                template=template,
                issues=issues,
                expires_at=now + timedelta(minutes=30),
            )
            session.add(report)
            session.flush()
            return report.id

    def report(self, principal: Principal, tenant: UUID, report_id: UUID) -> bytes:
        self.management.access._mode(tenant)
        with self.management.db.tenant_transaction(tenant) as session:
            report = session.scalar(
                select(WorkbookReport).where(
                    WorkbookReport.tenant_id == tenant,
                    WorkbookReport.actor_id == principal.account_id,
                    WorkbookReport.id == report_id,
                    WorkbookReport.expires_at > datetime.now(UTC),
                )
            )
            if report is None:
                raise InputError(404, "not_found")
            template = report.template
            issues = report.issues
        self._require_template(principal, tenant, template_for(template))
        return make_report(issues)

    def export(
        self,
        principal: Principal,
        tenant: UUID,
        key: str,
        filters: dict[str, object],
    ) -> bytes:
        template = template_for(key)
        for field in filters:
            if field not in template.filters:
                raise InputError(422, "invalid_export_filter", field)
        selection = dict(filters)
        if template.fixed_kind is not None:
            selection["kind"] = template.fixed_kind
        records = self.management.export_records(
            principal, tenant, template.catalog, selection, MAX_EXPORT_ROWS
        )
        return make_workbook(template, exported=records)
