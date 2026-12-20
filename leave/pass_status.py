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
    """Keep the original exit-pass fallback for older approvals with no QR record."""
    qr = latest_pass(leave)
    if qr or not leave or leave.status != 'approved' or leave.exit_verified or leave.entry_verified:
        return qr
    with transaction.atomic():
        current = HostelLeave.objects.select_for_update().get(pk=leave.pk)
        gate = getattr(current, 'gate_pass', None)
        if (current.status != 'approved' or current.entry_verified or current.exit_verified
                or (gate and gate.status != 'Active')):
            return None
        expires = timezone.make_aware(datetime.combine(current.leave_from, time(23, 59, 59)))
        if expires > timezone.now():
            return latest_pass(current) or QRPass.objects.create(
                leave=current, pass_type='EXIT', expires_at=expires,
            )
