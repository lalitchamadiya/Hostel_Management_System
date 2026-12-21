"""Shared state transitions for leave pages, gate scans and dashboard actions."""
from datetime import datetime, time, timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from authentication.models import AuditLog, Notification
from student.models import Attendance, Student
from .access import require
from .models import GatePass, HostelLeave, QRPass
from .pass_status import latest_pass, pass_for_display


class LeaveError(Exception):
    """A safe, actionable message for a request that can no longer be processed."""


def end_of_day(day):
    return timezone.make_aware(datetime.combine(day, time(23, 59, 59)))


def log_event(request, leave, details, message=None):
    user_id = leave.student.user_id
    AuditLog.objects.create(
        actor=request.user, target_user_id=user_id, action='gate_pass',
        details=f'Leave #{leave.pk}: {details}', ip_address=request.META.get('REMOTE_ADDR'),
    )
    if message and user_id:
        Notification.objects.create(user_id=user_id, message=message)


def locked_leave(pk):
    # All writers lock the leave before inspecting its pass or recording a crossing.
    try:
        return HostelLeave.objects.select_for_update().get(pk=pk)
    except HostelLeave.DoesNotExist:
        raise LeaveError('This request no longer exists.')


@transaction.atomic
def process_leave_action(request, leave, action):
    leave = locked_leave(leave.pk)
    if action == 'entered':
        require(request.user, 'approve', leave.student)
        if not leave.exit_verified:
            raise LeaveError('Confirm departure before recording a return.')
        record_return(request, leave, manual=True)
        return 'Return recorded.'
    if action not in ('approve', 'reject'):
        raise LeaveError('Choose a valid leave action.')
    require(request.user, action, leave.student)
    if leave.status != 'pending' or leave.exit_verified or leave.entry_verified:
        raise LeaveError('This request has already been processed. Refresh the list.')
    if action == 'reject':
        leave.status = 'rejected'
        leave.save(update_fields=['status'])
        log_event(request, leave, 'Rejected', f'Your leave request for {leave.leave_from} was rejected.')
        return 'Leave request rejected.'

    end = leave.leave_to or leave.leave_from
    if leave.leave_from < timezone.localdate() or end < leave.leave_from:
        raise LeaveError('Review the departure and return dates before approval.')
    if end == leave.leave_from and leave.start_time and leave.end_time and leave.end_time <= leave.start_time:
        raise LeaveError('Return must be after departure.')
    if hasattr(leave, 'gate_pass') or leave.qr_passes.exists():
        raise LeaveError('This request already has a pass. Check the leave record.')

    leave.status = 'approved'
    leave.approved_by = request.user
    leave.approval_date = timezone.now()
    leave.total_days = max(1, (end - leave.leave_from).days)
    leave.save(update_fields=['status', 'approved_by', 'approval_date', 'total_days'])
    gp = GatePass.objects.create(leave_request=leave, gate_pass_no=f'GP-{uuid4().hex[:8].upper()}')
    QRPass.objects.create(leave=leave, pass_type='EXIT', expires_at=end_of_day(leave.leave_from))

    # Keep manually marked attendance intact. Only this leave's new marks are reversible.
    days = (end - leave.leave_from).days + 1
    for start in range(0, days, 365):
        Attendance.objects.bulk_create([
            Attendance(student_id=leave.student_id, date=leave.leave_from + timedelta(days=i),
                       status='On Leave', marked_by=request.user, source_leave=leave)
            for i in range(start, min(start + 365, days))
        ], ignore_conflicts=True)
    log_event(request, leave, f'Approved and issued {gp.gate_pass_no}',
              f'Your leave for {leave.leave_from} was approved. Gate pass {gp.gate_pass_no} is ready.')
    return f'Leave approved. Gate pass {gp.gate_pass_no} issued.'


@transaction.atomic
def cancel_pass(request, leave_id):
    leave = locked_leave(leave_id)
    require(request.user, 'delete', leave.student)
    gate = getattr(leave, 'gate_pass', None)
    if leave.status != 'approved' or leave.exit_verified or leave.entry_verified:
        raise LeaveError('Only approved passes awaiting departure can be cancelled.')
    if gate:
        gate.status = 'Cancelled'
        gate.save(update_fields=['status'])
    leave.status = 'rejected'
    leave.save(update_fields=['status'])
    leave.qr_passes.filter(is_used=False).update(is_used=True)
    leave.attendance_marks.filter(status='On Leave').delete()
    log_event(request, leave, 'Cancelled before departure',
              f'Your gate pass for {leave.leave_from} was cancelled.')


def scan_error(qr):
    if not qr:
        return 'No matching pass. Check the number or scan the current QR code.'
    if qr.is_used:
        return 'Pass Already Used'
    leave = qr.leave
    gate = getattr(leave, 'gate_pass', None)
    if leave.status != 'approved' or leave.entry_verified or (gate and gate.status != 'Active'):
        return 'This leave has no active gate pass.'
    if qr.expires_at <= timezone.now():
        return 'Pass Expired'
    if qr.pass_type != ('ENTRY' if leave.exit_verified else 'EXIT') or qr != latest_pass(leave):
        return 'This code is no longer current. Scan the latest pass.'
    if qr.pass_type == 'EXIT' and leave.leave_from != timezone.localdate():
        return 'Exit is only available on the approved departure date.'
    return None


def record_return(request, leave, *, manual=False):
    # Called with the leave locked, after a valid ENTRY scan or a staff confirmation.
    if leave.status != 'approved' or not leave.exit_verified or leave.entry_verified:
        raise LeaveError('Only a student currently outside can be marked as returned.')
    leave.entry_time = timezone.now()
    leave.entry_verified = True
    leave.status = 'completed'
    leave.save(update_fields=['status', 'entry_time', 'entry_verified'])
    leave.qr_passes.filter(is_used=False).update(is_used=True, used_at=leave.entry_time)
    leave.attendance_marks.filter(status='On Leave', date__gt=timezone.localdate()).delete()
    Student.objects.filter(pk=leave.student_id, status='On Leave').update(status='Active')
    GatePass.objects.filter(leave_request=leave).delete()
    log_event(request, leave, 'Return confirmed manually' if manual else 'Entry verified by QR',
              'Your return to the hostel was recorded.')


@transaction.atomic
def verify_crossing(request, leave_id, token=None):
    """A dashboard action (no token) can only confirm an exit, never a return."""
    leave = locked_leave(leave_id)
    require(request.user, 'verify', leave.student)
    if token is None:
        if leave.exit_verified:
            raise LeaveError('Departure has already been verified.')
        qr = pass_for_display(leave)
    else:
        qr = leave.qr_passes.filter(qr_token=token).first()
    error = scan_error(qr)
    if error:
        raise LeaveError(error)
    if qr.pass_type == 'ENTRY':
        record_return(request, leave)
        return 'Return confirmed. Leave completed.'

    leave.exit_time = timezone.now()
    leave.exit_verified = True
    leave.save(update_fields=['exit_verified', 'exit_time'])
    qr.is_used = True
    qr.used_at = leave.exit_time
    qr.save(update_fields=['is_used', 'used_at'])
    QRPass.objects.create(leave=leave, pass_type='ENTRY', expires_at=end_of_day(leave.leave_to or leave.leave_from))
    Student.objects.filter(pk=leave.student_id, status='Active').update(status='On Leave')
    log_event(request, leave, 'Exit verified', 'Your departure was confirmed. Your return QR code is ready.')
    return 'Departure confirmed. The return QR code is ready.'
