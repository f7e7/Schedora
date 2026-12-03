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


class Permission(StrEnum):
    COURSE_READ = "course.read"
    SCHEDULE_READ = "schedule.read"
    PERSONAL_SCHEDULE = "schedule.personal"
    FILE_READ = "file.read"
    FILE_WRITE = "file.write"
    REPORT_READ = "report.read"
    EXPORT = "export"
    JOB_READ = "job.read"
    JOB_SUBMIT = "job.submit"
    AUDIT = "audit.read"
    MEMBERS = "members.manage"
    PRIVACY = "privacy.manage"


@dataclass(frozen=True)
class Scope:
    campus_id: UUID | None = None
    faculty_id: UUID | None = None
    department_id: UUID | None = None

    @property
    def tenant_wide(self) -> bool:
        return self == TENANT_SCOPE

    def contains(self, resource: "Scope") -> bool:
        return (
            (self.campus_id is None or self.campus_id == resource.campus_id)
            and (self.faculty_id is None or self.faculty_id == resource.faculty_id)
            and (self.department_id is None or self.department_id == resource.department_id)
        )


TENANT_SCOPE = Scope()


_BASE_READ = {Permission.COURSE_READ, Permission.SCHEDULE_READ}
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.PLATFORM_ADMIN: frozenset(),
    Role.UNIVERSITY_ADMIN: frozenset(Permission) - {Permission.PERSONAL_SCHEDULE},
    Role.EDUCATION_MANAGER: frozenset(
        _BASE_READ
        | {
            Permission.FILE_READ,
            Permission.FILE_WRITE,
            Permission.REPORT_READ,
            Permission.EXPORT,
            Permission.JOB_READ,
            Permission.JOB_SUBMIT,
        }
    ),
    Role.FACULTY_MANAGER: frozenset(_BASE_READ),
    Role.DEPARTMENT_MANAGER: frozenset(_BASE_READ),
    Role.SCHEDULING_OPERATOR: frozenset(
        _BASE_READ
        | {
            Permission.FILE_READ,
            Permission.FILE_WRITE,
            Permission.REPORT_READ,
            Permission.JOB_READ,
            Permission.JOB_SUBMIT,
        }
    ),
    Role.AUDITOR: frozenset(_BASE_READ | {Permission.REPORT_READ, Permission.AUDIT}),
    Role.PROFESSOR: frozenset({Permission.PERSONAL_SCHEDULE}),
    Role.STUDENT: frozenset({Permission.PERSONAL_SCHEDULE}),
}


@dataclass(frozen=True)
class Grant:
    role: Role
    scope: Scope


@dataclass(frozen=True)
class Access:
    tenant_id: UUID
    account_id: UUID
    grants: tuple[Grant, ...]
    professor_id: UUID | None
    student_id: UUID | None

    def allows(self, permission: Permission, scope: Scope = TENANT_SCOPE) -> bool:
        return any(
            permission in ROLE_PERMISSIONS[grant.role] and grant.scope.contains(scope)
            for grant in self.grants
        )

    def has(self, permission: Permission) -> bool:
        return any(permission in ROLE_PERMISSIONS[grant.role] for grant in self.grants)

    def has_role(self, role: Role) -> bool:
        return any(grant.role == role for grant in self.grants)


def valid_scope(role: Role, scope: Scope) -> bool:
    values = (scope.campus_id, scope.faculty_id, scope.department_id)
    if sum(value is not None for value in values) > 1:
        return False
    if role == Role.PLATFORM_ADMIN:
        return False
    if role == Role.FACULTY_MANAGER:
        return scope.faculty_id is not None
    if role == Role.DEPARTMENT_MANAGER:
        return scope.department_id is not None
    if role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR}:
        return True
    return scope.tenant_wide
