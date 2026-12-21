from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from authentication.models import Hostel, Module, Notification, Role, RolePermission, UserProfile
from student.models import Attendance, Student
from .models import GatePass, HostelLeave, QRPass


class LeaveWorkflowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.admin = User.objects.create_superuser('leave_admin', 'admin@example.com', 'TestRole!193')
        self.student = Student.objects.create(
            user=User.objects.create_user('student-roll'), name='Sample Student', roll='ABC-42',
            email='student@example.com', status='Active',
        )
        self.client.force_login(self.admin)
        self.data = {
            'enrollment_number': self.student.roll, 'leave_date': self.today,
            'return_date': self.today + timedelta(days=2), 'start_time': '10:00',
            'end_time': '14:00', 'destination': 'Rajkot', 'transport_mode': 'Bus', 'reason': 'Family visit',
        }

    def create_request(self):
        self.assertRedirects(self.client.post(reverse('add_leave'), self.data), reverse('pending_leave'))
        return HostelLeave.objects.get(student=self.student)

    def decide(self, leave, action='approve'):
        return self.client.post(reverse('pending_leave'), {'leave_id': leave.pk, 'action': action})

    def approved(self):
        leave = self.create_request()
        self.assertRedirects(self.decide(leave), reverse('pending_leave'))
        leave.refresh_from_db()
        return leave

    def scan(self, token):
        return self.client.post(reverse('scan_gate_pass', args=[token]))

    def test_pass_animation_only_after_successful_approval_or_crossing(self):
        leave = self.create_request()
        queue = reverse('pending_leave')
        response = self.client.post(queue, {'leave_id': leave.pk, 'action': 'approve'}, follow=True)
        self.assertContains(response, 'data-stage="ISSUED"', count=1)
        self.assertNotContains(self.client.get(queue), 'class="pass-success"')
        duplicate = self.client.post(queue, {'leave_id': leave.pk, 'action': 'approve'}, follow=True)
        self.assertNotContains(duplicate, 'class="pass-success"')

        for stage in ('EXIT', 'ENTRY'):
            token = leave.qr_passes.get(pass_type=stage).qr_token
            review = self.client.get(reverse('scan_gate_pass', args=[token]))
            self.assertNotContains(review, 'class="pass-success"')
            result = self.scan(token)
            self.assertContains(result, f'data-stage="{stage}"', count=1)
            self.assertNotContains(self.scan(token), 'class="pass-success"')

    def test_rejection_does_not_play_approval_animation(self):
        leave = self.create_request()
        response = self.client.post(reverse('pending_leave'), {
            'leave_id': leave.pk, 'action': 'reject',
        }, follow=True)
        self.assertNotContains(response, 'class="pass-success"')

    def test_menu_and_staff_form_validate_and_keep_the_complete_request(self):
        for route in ('pending_leave', 'leave_record', 'gate_pass_management', 'add_leave',
                      'leave_reports', 'security_dashboard'):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'class="lv"')
        url = reverse('add_leave')
        self.assertContains(self.client.post(reverse('check_enrollment'), self.data), 'Sample Student')
        for invalid in ({'return_date': 'bad'}, {'return_date': self.today, 'end_time': '09:59'},
                        {'leave_date': self.today - timedelta(days=1)}, {'reason': ' '}):
            response = self.client.post(url, {**self.data, **invalid})
            self.assertTrue(response.context['form'].errors)
        self.assertFalse(HostelLeave.objects.exists())
        leave = self.create_request()
        self.assertContains(self.client.post(url, self.data), 'already has an open request')
        edit = reverse('edit_leave', args=[leave.pk])
        self.assertContains(self.client.get(edit), 'value="Rajkot"')
        self.client.post(edit, {'reason': 'Incomplete'})
        leave.refresh_from_db()
        self.assertEqual(leave.destination, 'Rajkot')
        self.assertEqual(leave.start_time, time(10))
        self.assertRedirects(self.client.post(edit, {**self.data, 'reason': 'Exams'}), reverse('pending_leave'))
        leave.refresh_from_db()
        self.assertEqual(leave.reason, 'Exams')

    def test_pending_queue_only_and_repeat_decisions(self):
        leave = self.approved()
        for action in ('approve', 'reject', 'entered'):
            self.assertRedirects(self.decide(leave, action), reverse('pending_leave'))
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'approved')
        self.assertFalse(leave.entry_verified)
        self.assertEqual(leave.qr_passes.count(), 1)
        self.assertEqual(GatePass.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.student.user).count(), 1)
        self.assertNotContains(self.client.get(reverse('pending_leave')), self.student.name)
        self.assertContains(self.client.get(reverse('leave_record'), {'status': 'approved'}), self.student.name)
        self.assertContains(self.client.get(reverse('gate_pass_management'), {'q': self.student.roll}), self.student.name)
        self.assertEqual(self.client.get(reverse('gate_pass_management'), {'date': 'bad'}).status_code, 200)
        self.assertEqual(self.client.get(reverse('delete_leave', args=[leave.pk])).status_code, 405)
        self.client.post(reverse('delete_leave', args=[leave.pk]))
        self.client.post(reverse('edit_leave', args=[leave.pk]), {**self.data, 'reason': 'Changed'})
        leave.refresh_from_db()
        self.assertEqual(leave.reason, self.data['reason'])

    def test_rejected_request_has_no_pass(self):
        leave = self.create_request()
        self.assertRedirects(self.decide(leave, 'reject'), reverse('pending_leave'))
        self.decide(leave, 'approve')
        self.scan(str(leave.pk))
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'rejected')
        self.assertFalse(leave.qr_passes.exists())
        self.assertFalse(GatePass.objects.exists())

    def test_cancellation_keeps_manual_attendance_and_blocks_qr(self):
        mark = Attendance.objects.create(student=self.student, date=self.today, status='Present')
        leave = self.approved()
        qr = leave.qr_passes.get()
        self.assertEqual(leave.attendance_marks.count(), 2)
        cancel = reverse('cancel_gate_pass', args=[leave.gate_pass.pk])
        self.assertEqual(self.client.get(cancel).status_code, 405)
        self.assertRedirects(self.client.post(cancel), reverse('gate_pass_management'))
        self.assertFalse(leave.attendance_marks.exists())
        mark.refresh_from_db()
        self.assertEqual(mark.status, 'Present')
        self.assertTrue(self.scan(qr.qr_token).context['error_msg'])
        leave.refresh_from_db()
        self.assertFalse(leave.exit_verified)
        self.assertEqual(leave.status, 'rejected')

    def test_gate_lookup_exit_repeat_scan_and_early_return(self):
        leave = self.approved()
        gate = leave.gate_pass
        qr = leave.qr_passes.get()
        lookup = self.client.get(reverse('scan_gate_pass', args=[gate.gate_pass_no]))
        self.assertContains(lookup, reverse('scan_gate_pass', args=[qr.qr_token]))
        self.assertTrue(self.scan(gate.gate_pass_no).context['error_msg'])
        self.assertTrue(self.scan(qr.qr_token).context['success_msg'])
        self.assertTrue(self.scan(qr.qr_token).context['error_msg'])
        self.client.post(reverse('cancel_gate_pass', args=[gate.pk]))
        gate.refresh_from_db()
        self.assertEqual(gate.status, 'Active')
        self.assertEqual(leave.qr_passes.count(), 2)
        self.assertContains(self.client.get(reverse('leave_reports')), self.student.name)
        entry = leave.qr_passes.get(pass_type='ENTRY')
        self.assertTrue(self.scan(entry.qr_token).context['success_msg'])
        self.assertTrue(self.scan(entry.qr_token).context['error_msg'])
        leave.refresh_from_db()
        self.student.refresh_from_db()
        self.assertEqual(self.student.status, 'Active')
        self.assertEqual(leave.status, 'completed')
        self.assertEqual(leave.attendance_marks.count(), 1)
        self.assertFalse(GatePass.objects.exists())
        report = self.client.get(reverse('leave_reports'), {'tab': 'returned'})
        self.assertContains(report, self.student.name)
        self.assertNotContains(self.client.get(reverse('leave_reports')), self.student.name)

    def test_future_and_out_of_order_codes_cannot_verify(self):
        self.data['leave_date'] = self.today + timedelta(days=1)
        leave = self.approved()
        self.assertTrue(self.scan(leave.qr_passes.get().qr_token).context['error_msg'])
        entry = QRPass.objects.create(
            leave=leave, pass_type='ENTRY', expires_at=timezone.now() + timedelta(days=1),
        )
        self.assertTrue(self.scan(entry.qr_token).context['error_msg'])
        leave.refresh_from_db()
        self.assertFalse(leave.exit_verified)
        self.assertFalse(leave.entry_verified)

    def test_overdue_return_requires_manual_confirmation(self):
        leave = self.approved()
        self.scan(leave.qr_passes.get().qr_token)
        leave.qr_passes.filter(pass_type='ENTRY').update(expires_at=timezone.now() - timedelta(hours=1))
        self.assertTrue(self.scan(leave.qr_passes.get(pass_type='ENTRY').qr_token).context['error_msg'])
        self.decide(leave, 'entered')
        leave.refresh_from_db()
        self.assertTrue(leave.entry_verified)
        self.assertFalse(leave.qr_passes.filter(is_used=False).exists())

    def test_legacy_dashboard_exit_missing_entry_gets_one_return_code(self):
        from .pass_status import pass_for_display
        leave = self.approved()
        leave.exit_verified = True
        leave.save(update_fields=['exit_verified'])
        entry = pass_for_display(leave)
        self.assertEqual(entry.pass_type, 'ENTRY')
        entry.is_used = True
        entry.save(update_fields=['is_used'])
        self.assertEqual(pass_for_display(leave), entry)
        self.assertEqual(leave.qr_passes.filter(pass_type='ENTRY').count(), 1)

    def test_staff_and_student_access_boundaries(self):
        leave = self.approved()
        token = leave.qr_passes.get().qr_token
        staff = User.objects.create_user('viewer')
        role = Role.objects.create(name='Leave viewer')
        profile = UserProfile.objects.create(user=staff, role=role)
        module, _ = Module.objects.get_or_create(code='leave', defaults={'name': 'Leave'})
        RolePermission.objects.create(module=module, role=role, can_view=True)
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse('leave_record')), self.student.name)
        self.assertEqual(self.scan(token).status_code, 403)
        self.assertEqual(self.decide(leave, 'entered').status_code, 403)
        profile.hostel = Hostel.objects.create(name='Other', code='OTHER')
        profile.save()
        self.assertNotContains(self.client.get(reverse('leave_record')), self.student.name)
        self.assertEqual(self.client.get(reverse('download_gate_pass', args=[leave.gate_pass.pk])).status_code, 403)
        student_role, _ = Role.objects.get_or_create(name='Student')
        UserProfile.objects.update_or_create(user=self.student.user, defaults={'role': student_role})
        self.client.force_login(self.student.user)
        for route in ('leave_reports', 'gate_pass_management', 'security_dashboard'):
            self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        self.assertEqual(self.scan(token).status_code, 403)
        self.assertEqual(self.client.get(reverse('qr_code_image', args=[token])).status_code, 200)
