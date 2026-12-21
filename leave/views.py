import json
from datetime import date
from io import BytesIO
from uuid import UUID

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .access import can, is_student, require, visible_students
from .forms import LeaveRequestForm
from .models import GatePass, HostelLeave, QRPass
from .pass_status import available_to_student
from .services import LeaveError, cancel_pass, process_leave_action, scan_error, verify_crossing

try:
    from xhtml2pdf import pisa
except ImportError:
    pisa = None


def leaves_for(request):
    return HostelLeave.objects.filter(student__in=visible_students(request))


def page_context(request, records):
    page = Paginator(records.select_related('student', 'gate_pass', 'approved_by'), 15).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    return {'page': page, 'query': query.urlencode(), 'today': timezone.localdate()}


def filtered(request, records):
    query = request.GET.get('q', '').strip()
    if query:
        records = records.filter(
            Q(student__name__icontains=query) | Q(student__roll__icontains=query) |
            Q(gate_pass__gate_pass_no__icontains=query) | Q(destination__icontains=query)
        )
    departure = request.GET.get('date')
    if departure:
        try:
            records = records.filter(leave_from=date.fromisoformat(departure))
        except ValueError:
            messages.error(request, 'Enter a valid departure date.')
            return records.none()
    return records


def list_page(request, section):
    user = request.user
    require(user, 'view')
    records = leaves_for(request)
    if request.method == 'POST':
        raw_id = request.POST.get('leave_id', '')
        if not raw_id.isdecimal() or len(raw_id) > 18:
            raise Http404
        leave = get_object_or_404(records, pk=raw_id)
        action = request.POST.get('action')
        try:
            if action == 'cancel':
                cancel_pass(request, leave.pk)
                message = 'Gate pass cancelled.'
            else:
                message = process_leave_action(request, leave, action)
        except LeaveError as exc:
            messages.error(request, str(exc))
        else:
            # Carry a successful decision through the redirect exactly once.
            tag = {'approve': 'pass-issued', 'entered': 'pass-returned'}.get(action, '')
            messages.success(request, message, extra_tags=tag)
        return redirect(request.get_full_path())

    status = request.GET.get('status')
    if section == 'pending_leave':
        records = records.filter(status='pending').order_by('leave_from', 'created_at', 'pk')
    elif section == 'gate_pass_management':
        records = records.filter(Q(status='approved') | Q(gate_pass__status='Cancelled'))
        missed_exit = Q(exit_verified=False, leave_from__lt=timezone.localdate())
        if status == 'Active':
            records = records.filter(status='approved').exclude(missed_exit | Q(gate_pass__status='Cancelled'))
        elif status == 'Expired':
            records = records.filter(missed_exit, status='approved')
        elif status == 'Cancelled':
            records = records.filter(gate_pass__status='Cancelled')
        records = records.order_by('-approval_date', '-pk')
    else:
        if status == 'completed':
            records = records.filter(status__in=['completed', 'entered'])
        elif status == 'cancelled':
            records = records.filter(gate_pass__status='Cancelled')
        elif status == 'rejected':
            records = records.filter(status='rejected').exclude(gate_pass__status='Cancelled')
        elif status in ('pending', 'approved'):
            records = records.filter(status=status)
        records = records.order_by('-created_at', '-pk')

    context = page_context(request, filtered(request, records))
    context.update({'section': section, **{
        f'can_{action}': can(user, action)
        for action in ['add', 'edit', 'approve', 'reject', 'delete', 'verify']
    }})
    context['title'] = {
        'pending_leave': 'Pending Requests', 'gate_pass_management': 'Gate Passes', 'leave_record': 'Leave Records',
    }[section]
    return render(request, f'leave/{section}.html', context)


@login_required(login_url='login')
def leave_base(request):
    if is_student(request.user):
        return redirect('student_app:student_leave_details')
    require(request.user, 'view')
    return redirect('pending_leave')


@login_required(login_url='login')
def pending_leave(request):
    return list_page(request, 'pending_leave')


@login_required(login_url='login')
def leave_record(request):
    return list_page(request, 'leave_record')


@login_required(login_url='login')
def gate_pass_management(request):
    return list_page(request, 'gate_pass_management')


@login_required(login_url='login')
def add_leave(request):
    require(request.user, 'add')
    roll = request.POST.get('enrollment_number', '').strip()
    student = None
    form = None
    error = ''
    if request.method == 'POST':
        matches = list(visible_students(request).filter(roll=roll)[:2]) if roll else []
        if len(matches) != 1:
            error = ('More than one student has this roll number. Check Student Registry.'
                     if matches else 'No student found. Check the roll number.')
        else:
            student = matches[0]
            require(request.user, 'add', student)
            lookup = request.resolver_match.url_name == 'check_enrollment'
            form = LeaveRequestForm(None if lookup else request.POST)
            if not lookup and form.is_valid() and form.submit(student):
                messages.success(request, 'Leave request submitted for review.')
                return redirect('pending_leave' if can(request.user, 'view') else 'add_leave')

    return render(request, 'leave/add_leave.html', {
        'title': 'Add Leave',
        'student': student, 'form': form, 'roll': roll, 'error': error,
    })


@login_required(login_url='login')
def edit_leave(request, leave_id):
    require(request.user, 'edit')
    leave = get_object_or_404(leaves_for(request).select_related('student'), pk=leave_id)
    require(request.user, 'edit', leave.student)
    if leave.status != 'pending':
        messages.error(request, 'Only pending requests can be edited.')
        return redirect('leave_record')
    form = LeaveRequestForm.for_leave(leave, request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        if HostelLeave.objects.filter(pk=leave.pk, status='pending').update(**form.values()):
            messages.success(request, 'Leave request updated.')
        else:
            messages.error(request, 'This request has already been processed.')
        return redirect('pending_leave')
    return render(request, 'leave/edit_leave.html', {
        'title': 'Edit Leave', 'student': leave.student, 'form': form, 'leave': leave,
    })


@login_required(login_url='login')
@require_POST
@transaction.atomic
def delete_leave(request, leave_id):
    require(request.user, 'delete')
    leave = get_object_or_404(leaves_for(request).select_for_update(), pk=leave_id)
    require(request.user, 'delete', leave.student)
    if leave.status != 'pending':
        messages.error(request, 'Only pending requests can be removed.')
    else:
        leave.delete()
        messages.success(request, 'Request removed.')
    return redirect('pending_leave')


@login_required(login_url='login')
@require_POST
def cancel_gate_pass(request, gp_id):
    require(request.user, 'delete')
    gate = get_object_or_404(GatePass, pk=gp_id, leave_request__in=leaves_for(request))
    try:
        cancel_pass(request, gate.leave_request_id)
    except LeaveError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, 'Gate pass cancelled.')
    return redirect('gate_pass_management')


def activity(request, gate=False):
    today = timezone.localdate()
    records = leaves_for(request)
    approved = records.filter(status='approved', entry_verified=False)
    outside = approved.filter(exit_verified=True)
    returned = records.filter(entry_time__date=today, entry_verified=True)
    groups = {}
    if gate:
        groups['exits'] = ('Exits today', approved.filter(exit_verified=False, leave_from=today))
    groups.update({
        'outside': ('Outside now', outside),
        'due': ('Due today', outside.filter(leave_to=today)),
        'late': ('Overdue', outside.filter(leave_to__lt=today)),
        'returned': ('Returned today', returned),
    })
    tab = request.GET.get('tab', '')
    if tab not in groups:
        tab = next(iter(groups))
    label, rows = groups[tab]
    order = '-entry_time' if tab == 'returned' else ('start_time' if tab == 'exits' else 'leave_to')
    context = page_context(request, rows.order_by(order, 'end_time', 'pk'))
    context.update({
        'groups': [(key, title, qs.count()) for key, (title, qs) in groups.items()],
        'tab': tab, 'heading': label, 'gate': gate, 'can_verify': can(request.user, 'verify'),
    })
    context['title'] = 'Security Gate' if gate else 'Leave Reports'
    if gate:
        context['pending_exits'] = groups['exits'][1]
    template = 'leave/security_dashboard.html' if gate else 'leave/leave_reports.html'
    return render(request, template, context)


@login_required(login_url='login')
def leave_reports(request):
    require(request.user, 'view')
    return activity(request)


@login_required(login_url='login')
@never_cache
def security_dashboard(request):
    if not can(request.user, 'verify'):
        require(request.user, 'view')
    if 'token' in request.GET:
        require(request.user, 'verify')
        token = request.GET['token'].strip()
        if token and len(token) <= 50 and token.replace('-', '').isalnum():
            return redirect('scan_gate_pass', qr_token=token)
        messages.error(request, 'Enter the pass number or scan the current QR code.')
    return activity(request, gate=True)


@login_required(login_url='login')
def download_gate_pass_pdf(request, gp_id):
    if pisa is None:
        return HttpResponse('PDF generation dependency is not installed.', status=500)

    gp = get_object_or_404(
        GatePass.objects.select_related('leave_request__student', 'leave_request__approved_by'), id=gp_id,
    )

    student = gp.leave_request.student
    if is_student(request.user):
        if student.user_id != request.user.pk or not request.user.profile.role.is_active:
            raise PermissionDenied
    else:
        require(request.user, 'view', student)
        if not visible_students(request).filter(pk=student.pk).exists():
            raise PermissionDenied
    html = render_to_string('leave/gate_pass_pdf.html', {
        'gp': gp, 'today': timezone.localdate(), 'student': student, 'now': timezone.now(),
        'bed': student.allocated_beds.select_related('room__building').first(),
    }, request=request)
    response = HttpResponse(content_type='application/pdf')
    response['Cache-Control'] = 'private, no-store'
    response['Content-Disposition'] = f'attachment; filename="GatePass_{gp.gate_pass_no}.pdf"'

    pisa_status = pisa.CreatePDF(html, dest=response)
    if pisa_status.err:
        return HttpResponse('Error generating PDF', status=500)
    return response


@login_required(login_url='login')
def qr_code_image(request, qr_token):
    passes = QRPass.objects.select_related('leave__gate_pass')
    if is_student(request.user):
        passes = passes.filter(leave__student__user=request.user)
    else:
        require(request.user, 'view')
        passes = passes.filter(leave__in=leaves_for(request))
    qr = get_object_or_404(passes, qr_token=qr_token)
    if is_student(request.user) and (not request.user.profile.role.is_active or not available_to_student(qr)):
        raise PermissionDenied
    data = {
        'leave_id': qr.leave_id, 'student_id': qr.leave.student_id,
        'type': qr.pass_type, 'token': str(qr.qr_token),
    }
    buffer = BytesIO()
    qrcode.make(json.dumps(data)).save(buffer, format='PNG')
    response = HttpResponse(buffer.getvalue(), content_type='image/png')
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required(login_url='login')
@never_cache
def scan_gate_pass(request, qr_token):
    require(request.user, 'verify')
    passes = QRPass.objects.filter(leave__in=leaves_for(request)).select_related('leave__student', 'leave__gate_pass')
    try:
        token = UUID(qr_token.strip())
    except ValueError:
        token = None
    if token:
        qr = passes.filter(qr_token=token).first()
    else:
        # A manual lookup only identifies a pass. Confirmation posts its single-use token.
        qr = passes.filter(leave__gate_pass__gate_pass_no__iexact=qr_token.strip()).order_by('-generated_at', '-pk').first()
    student = qr.leave.student if qr else None
    if student:
        require(request.user, 'verify', student)
    error = scan_error(qr)
    success = None
    if request.method == 'POST' and not error:
        if token is None:
            error = 'Review the current pass before confirming.'
        else:
            try:
                success = verify_crossing(request, qr.leave_id, token)
            except LeaveError as exc:
                error = str(exc)
    return render(request, 'leave/scan_confirmation.html', {
        'title': 'Verify Gate Pass', 'qr': qr, 'leave': qr.leave if qr else None, 'student': student,
        'bed': student.allocated_beds.select_related('room__building').first() if student else None,
        'error_msg': error, 'success_msg': success,
    })
