from datetime import datetime, time

from django.db import transaction
from django.utils import timezone

from .models import HostelLeave, QRPass


def available_to_student(qr):
    if not qr or qr.is_used or qr.expires_at <= timezone.now():
        return False
    leave = qr.leave
    gate = getattr(leave, 'gate_pass', None)
    return (
        leave.status == 'approved' and not leave.entry_verified
        and (gate is None or gate.status == 'Active')
        and qr.pass_type == ('ENTRY' if leave.exit_verified else 'EXIT')
    )


def latest_pass(leave):
    if leave and leave.status == 'approved' and not leave.entry_verified:
        return leave.qr_passes.order_by('-generated_at', '-pk').first()


def pass_for_display(leave):
    """Fill a missing legacy stage, without reissuing any used or expired code."""
    qr = latest_pass(leave)
    if not leave or leave.status != 'approved' or leave.entry_verified:
        return None
    if qr and (not leave.exit_verified or qr.pass_type == 'ENTRY'):
        return qr
    with transaction.atomic():
        current = HostelLeave.objects.select_for_update().get(pk=leave.pk)
        gate = getattr(current, 'gate_pass', None)
        if (current.status != 'approved' or current.entry_verified
                or (gate and gate.status != 'Active')):
            return None
        kind = 'ENTRY' if current.exit_verified else 'EXIT'
        latest = latest_pass(current)
        if latest and (kind == 'EXIT' or current.qr_passes.filter(pass_type='ENTRY').exists()):
            return latest
        day = (current.leave_to or current.leave_from) if current.exit_verified else current.leave_from
        expires = timezone.make_aware(datetime.combine(day, time(23, 59, 59)))
        if expires > timezone.now():
            return QRPass.objects.create(leave=current, pass_type=kind, expires_at=expires)
