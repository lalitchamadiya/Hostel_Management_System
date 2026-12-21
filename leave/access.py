"""Leave access uses the same hostel and location boundaries as the staff dashboard."""
from django.core.exceptions import PermissionDenied

from authentication.decorators import check_perm
from student.models import Student


def is_student(user):
    role = getattr(getattr(user, 'profile', None), 'role', None)
    return bool(role and role.name == 'Student' and not user.is_superuser)


def can(user, action, student=None):
    if is_student(user):
        return False
    if action == 'verify':
        # Role-based gate verification uses Approve. A duty may grant Verify separately.
        if check_perm(user, 'leave', 'verify', student):
            return True
        role = getattr(getattr(user, 'profile', None), 'role', None)
        return bool(role and role.is_active and role.permissions.filter(
            module__code='leave', can_approve=True,
        ).exists())
    return check_perm(user, 'leave', action, student)


def require(user, action, student=None):
    if not can(user, action, student):
        raise PermissionDenied


def scoped_students(ctx):
    students = Student.objects.all()
    if ctx.is_own_only:
        return students.filter(user=ctx.user)
    if ctx.scoped_hostel_id:
        students = students.filter(hostel_id=ctx.scoped_hostel_id)
    filters = {}
    for field, values in (
        ('building_id', ctx.scoped_building_ids), ('block', ctx.scoped_block_names),
        ('floor', ctx.scoped_floor_numbers), ('id', ctx.scoped_room_ids),
    ):
        if values:
            filters[f'allocated_beds__room__{field}__in'] = values
    return students.filter(**filters).distinct() if filters else students


def visible_students(request):
    from hms.dashboard_services import DynamicDashboardService

    if not hasattr(request, '_leave_students'):
        user = request.user
        role = getattr(getattr(user, 'profile', None), 'role', None)
        if user.is_superuser or (role and role.is_superadmin):
            students = Student.objects.all()
        elif is_student(user):
            students = Student.objects.filter(user=user)
        else:
            ctx = DynamicDashboardService.build_user_dashboard_context(user)
            students = scoped_students(ctx)
        request._leave_students = students
    return request._leave_students
