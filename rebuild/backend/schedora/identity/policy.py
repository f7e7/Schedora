from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    PLATFORM_ADMIN = "platform_admin"
    UNIVERSITY_ADMIN = "university_admin"
    EDUCATION_MANAGER = "education_manager"
    FACULTY_MANAGER = "faculty_manager"
    DEPARTMENT_MANAGER = "department_manager"
    SCHEDULING_OPERATOR = "scheduling_operator"
    PROFESSOR = "professor"
    STUDENT = "student"
    AUDITOR = "auditor"
    PRESIDENT = "president"
    PUBLISHER = "publisher"


class Permission(StrEnum):
    MEMBERS = "members.manage"
    CATALOG = "catalog.read"
    PERSONAL = "personal.read"
    AUDIT = "audit.read"
    EXPORT = "export"
    JOB_READ = "jobs.read"
    FILE_READ = "files.read"
    FILE_WRITE = "files.write"
    POLICY_READ = "policies.read"
    POLICY_DRAFT = "policies.draft"
    POLICY_APPROVE = "policies.approve"
    SCHEDULE_READ = "schedule.evidence.read"
    SCHEDULE_WRITE = "schedule.evidence.write"
    PRESIDENT_REVIEW = "governance.president.review"
    DEPARTMENT_SELECT = "governance.department.select"
    PUBLISH = "governance.publish"
    REPORT_READ = "reports.read"
    REPORT_EXPORT = "reports.export"


READ = frozenset({Permission.CATALOG})
OPERATIONS = READ | {Permission.JOB_READ, Permission.FILE_READ, Permission.FILE_WRITE}
POLICY_READ = {Permission.POLICY_READ}
POLICY_DRAFT = POLICY_READ | {Permission.POLICY_DRAFT}
PERMISSIONS = {
    Role.PLATFORM_ADMIN: frozenset(),
    Role.UNIVERSITY_ADMIN: OPERATIONS
    | POLICY_DRAFT
    | {
        Permission.MEMBERS,
        Permission.AUDIT,
        Permission.EXPORT,
        Permission.POLICY_APPROVE,
        Permission.SCHEDULE_READ,
        Permission.SCHEDULE_WRITE,
    },
    Role.EDUCATION_MANAGER: OPERATIONS | POLICY_DRAFT,
    Role.FACULTY_MANAGER: READ | POLICY_DRAFT,
    Role.DEPARTMENT_MANAGER: READ | POLICY_DRAFT | {Permission.DEPARTMENT_SELECT},
    Role.SCHEDULING_OPERATOR: OPERATIONS
    | POLICY_READ
    | {Permission.SCHEDULE_READ, Permission.SCHEDULE_WRITE},
    Role.PROFESSOR: frozenset({Permission.PERSONAL}),
    Role.STUDENT: frozenset({Permission.PERSONAL}),
    Role.PRESIDENT: frozenset({Permission.PRESIDENT_REVIEW}),
    Role.PUBLISHER: frozenset({Permission.PUBLISH}),
    Role.AUDITOR: READ | POLICY_READ | {Permission.AUDIT, Permission.SCHEDULE_READ},
}
for role in (
    Role.UNIVERSITY_ADMIN,
    Role.EDUCATION_MANAGER,
    Role.FACULTY_MANAGER,
    Role.DEPARTMENT_MANAGER,
    Role.SCHEDULING_OPERATOR,
    Role.AUDITOR,
):
    PERMISSIONS[role] |= {Permission.REPORT_READ}
for role in (Role.UNIVERSITY_ADMIN, Role.EDUCATION_MANAGER):
    PERMISSIONS[role] |= {Permission.REPORT_EXPORT}


@dataclass(frozen=True)
class Scope:
    campus_id: UUID | None = None
    faculty_id: UUID | None = None
    department_id: UUID | None = None

    def covers(self, target: "Scope") -> bool:
        return all(
            granted is None or granted == actual
            for granted, actual in zip(
                (self.campus_id, self.faculty_id, self.department_id),
                (target.campus_id, target.faculty_id, target.department_id),
                strict=True,
            )
        )

    def accepts(self, role: Role) -> bool:
        count = sum(
            value is not None for value in (self.campus_id, self.faculty_id, self.department_id)
        )
        if role is Role.PLATFORM_ADMIN:
            return False
        if role is Role.FACULTY_MANAGER:
            return count == 1 and self.faculty_id is not None
        if role is Role.DEPARTMENT_MANAGER:
            return count == 1 and self.department_id is not None
        if role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR}:
            return count <= 1
        return count == 0
