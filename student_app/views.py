from functools import wraps

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from leave.models import GatePass, HostelLeave
from leave.pass_status import available_to_student, latest_pass, pass_for_display
from student.forms import StudentSelfUpdateForm
from student.models import Student
from .forms import LeaveRequestForm


def student_required(view):
    @login_required(login_url='login')
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        profile = getattr(request.user, 'profile', None)
        role = getattr(profile, 'role', None)
        if not role or not role.is_active or role.name != 'Student':
            raise PermissionDenied
        student = getattr(request.user, 'student', None)
        if student is None:
            return render(request, 'student_app/unlinked.html', {'portal_title': 'Student account'})
        return view(request, student, *args, **kwargs)
    return wrapped


def portal(request, template, title, **context):
    return render(request, f'student_app/{template}.html', {
        'portal_title': title,
        'student': request.user.student,
        'unread_count': request.user.notifications.filter(is_read=False).count(),
        **context,
    })


def current_bed(student):
    return student.allocated_beds.select_related('room__building').first()


def open_leaves(student):
    return HostelLeave.objects.filter(student=student, status__in=['pending', 'approved']).order_by('-created_at', '-pk')


# The weekly menu is indexed by local weekday, Monday first.
WEEKLY_MENU = (
    ('Monday', 'Thepla', 'Gujarati Thali', 'Undhiyu'),
    ('Tuesday', 'Dhokla', 'Kadhi and Khichdi', 'Handvo'),
    ('Wednesday', 'Fafda Jalebi', 'Bharela Ringan (Stuffed Eggplant)', 'Sev Tameta Nu Shaak'),
    ('Thursday', 'Khaman', 'Dal Dhokli', 'Muthiya'),
    ('Friday', 'Gota', 'Gujarati Shaak and Rotli', 'Khichu'),
    ('Saturday', 'Puran Poli', 'Patra', 'Dabeli'),
    ('Sunday', 'Bhakhri and Chai', 'Surti Locho', 'Khaman Dhokla'),
)


@student_required
def student_dashboard(request, student):
    recent = HostelLeave.objects.filter(student=student).order_by('-created_at', '-pk')[:5]
    leave = open_leaves(student).select_related('gate_pass').first()
    qr = latest_pass(leave)
    pass_label = 'No active pass'
    if leave and leave.status == 'pending':
        pass_label = 'Pending'
    elif available_to_student(qr):
        pass_label = f'{qr.get_pass_type_display()} ready'
    elif qr and qr.expires_at <= timezone.now():
        pass_label = 'Expired'
    elif leave:
        pass_label = 'Check status'
    return portal(request, 'student_dashboard', 'Student Dashboard', pass_label=pass_label,
                  bed=current_bed(student), recent_leaves=recent,
                  meals=WEEKLY_MENU[timezone.localdate().weekday()])


@student_required
def student_room(request, student):
    return portal(request, 'student_room', 'My Room', bed=current_bed(student))


@student_required
def food_schedule(request, student):
    return portal(request, 'food_schedule', 'Food Schedule',
                  menu=WEEKLY_MENU, today=timezone.localdate().weekday())


@student_required
def notifications(request, student):
    notices = request.user.notifications.all()
    if request.method == 'POST':
        notices.filter(is_read=False).update(is_read=True)
        return redirect('student_app:notifications')
    page = Paginator(notices.order_by('-created_at', '-pk'), 15).get_page(request.GET.get('page'))
    return portal(request, 'notifications', 'Notifications', notices=page)


@student_required
def student_profile(request, student):
    return portal(request, 'student_profile', 'My Profile')


@student_required
def student_profile_update(request, student):
    form = StudentSelfUpdateForm(instance=student)
    if request.method == 'POST':
        form = StudentSelfUpdateForm(request.POST, request.FILES, instance=student)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your profile has been updated.')
            return redirect('student_app:student_profile')
    return portal(request, 'student_profile_update', 'Edit Profile', form=form)


@student_required
def change_password(request, student):
    form = PasswordChangeForm(request.user, request.POST if request.method == 'POST' else None)
    for field in form.fields.values():
        field.widget.attrs['class'] = 'form-control'
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
            user.profile.password_changed_at = timezone.now()
            user.profile.save(update_fields=['password_changed_at'])
        update_session_auth_hash(request, user)
        messages.success(request, 'Your password has been changed.')
        return redirect('student_app:student_profile')
    return portal(request, 'student_profile_password_change', 'Change Password', form=form)


@student_required
def student_leave_request(request, student):
    form = LeaveRequestForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            # Two submissions for the same student must check the same open request.
            Student.objects.select_for_update().get(pk=student.pk)
            if not open_leaves(student).exists():
                data = form.cleaned_data
                HostelLeave.objects.create(
                    student=student, leave_from=data['leave_date'], leave_to=data['return_date'],
                    start_time=data['start_time'], end_time=data['end_time'],
                    total_days=max(1, (data['return_date'] - data['leave_date']).days),
                    destination=data['destination'], transport_mode=data['transport_mode'],
                    reason=data['reason'], remarks=data['remarks'],
                )
                messages.success(request, 'Leave request submitted.')
                return redirect('student_app:student_leave_details')
    return portal(request, 'student_leave_request', 'Request Leave',
                  form=form, current=open_leaves(student).first())


@student_required
def student_leave_details(request, student):
    leaves = HostelLeave.objects.filter(student=student).select_related('gate_pass').order_by('-created_at', '-pk')
    page = Paginator(leaves, 10).get_page(request.GET.get('page'))
    return portal(request, 'student_leave_details', 'Leave History', leave_requests=page,
                  selected=request.GET.get('leave'))


def pass_context(request, leave):
    qr = latest_pass(leave)
    if available_to_student(qr):
        return {
            'has_pass': True, 'pass_id': qr.pk, 'pass_type': qr.pass_type,
            'is_used': False, 'qr_token': str(qr.qr_token),
            'qr_url': request.build_absolute_uri(reverse('qr_code_image', kwargs={'qr_token': qr.qr_token})),
            'expires_at': qr.expires_at.strftime('%Y-%m-%d %H:%M:%S'),
        }
    return {
        'has_pass': False, 'is_used': bool(qr and qr.is_used),
        'pass_type': None, 'qr_token': None, 'qr_url': None, 'expires_at': None,
    }


def show_gate_pass(request, leave):
    qr = pass_for_display(leave)
    return portal(request, 'student_pass_view', 'Gate Pass', leave=leave,
                  active_pass=qr if available_to_student(qr) else None,
                  expired=qr and qr.expires_at <= timezone.now())


@student_required
def student_gate_pass(request, student):
    return show_gate_pass(request, open_leaves(student).select_related('gate_pass').first())


@student_required
def view_active_pass(request, student, leave_id):
    leave = get_object_or_404(HostelLeave.objects.select_related('gate_pass'), pk=leave_id, student=student)
    return show_gate_pass(request, leave)


def leave_status(request, leave):
    return {
        'leave_id': leave.pk, 'leave_status': leave.status,
        'exit_verified': leave.exit_verified, 'entry_verified': leave.entry_verified,
        **pass_context(request, leave),
    }


@student_required
def active_pass_status_json(request, student, leave_id):
    leave = get_object_or_404(HostelLeave.objects.select_related('gate_pass'), pk=leave_id, student=student)
    return JsonResponse(leave_status(request, leave))


@student_required
def student_gate_passes_status_json(request, student):
    passes = GatePass.objects.filter(leave_request__student=student).select_related('leave_request').order_by('-created_at')
    return JsonResponse({'passes': [
        {
            'gp_id': gp.pk, 'gate_pass_no': gp.gate_pass_no,
            'is_completed': gp.leave_request.status in ('entered', 'completed'),
            **leave_status(request, gp.leave_request),
        }
        for gp in passes
    ]})


