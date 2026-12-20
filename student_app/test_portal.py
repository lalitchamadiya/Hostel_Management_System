from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from authentication.models import Notification
from leave.models import GatePass, HostelLeave, QRPass
from room.models import Bed, HostelBuilding, Room
from student.models import Student


class StudentPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('23001', password='Example-login-457!')
        cls.student = Student.objects.create(
            user=cls.user, name='Priya Shah', roll='23001', email='priya@example.org', course='MCA',
        )
        cls.other = Student.objects.create(name='Other Resident', roll='23002', email='other@example.org')
        cls.other.refresh_from_db()

    def setUp(self):
        self.client.force_login(self.user)

    def url(self, name, *args):
        return reverse('student_app:' + name, args=args)

    def test_login_all_menu_pages_and_logout(self):
        self.client.logout()
        response = self.client.post(reverse('login'), {'username': self.user.username, 'password': 'Example-login-457!'})
        self.assertRedirects(response, self.url('student_dashboard'))
        pages = ['student_dashboard', 'student_gate_pass', 'student_profile', 'student_room',
                 'change_password', 'student_leave_request', 'student_leave_details', 'food_schedule', 'notifications']
        dashboard = self.client.get(self.url('student_dashboard'))
        self.assertContains(dashboard, 'Welcome back, Priya!')
        self.assertNotContains(dashboard, 'John Doe')
        self.assertNotContains(dashboard, reverse('system_settings_view'))
        for name in pages + ['student_profile_update']:
            with self.subTest(page=name):
                if name in pages:
                    self.assertContains(dashboard, f'href="{self.url(name)}"')
                page = self.client.get(self.url(name))
                self.assertContains(page, 'id="sidebarToggleBtn"', count=1)
                self.assertContains(page, 'id="autoLogoutForm"', count=1)
                self.assertContains(page, 'class="nav-link active" aria-current="page"', count=1)
                self.assertNotContains(page, 'href="#"')
        self.client.post(reverse('logout'))
        self.assertNotIn('_auth_user_id', self.client.session)
        for name in pages:
            self.assertEqual(self.client.get(self.url(name)).status_code, 302)

    def test_notifications_and_room_are_personal(self):
        self.assertContains(self.client.get(self.url('student_room')), 'No room assigned')
        room = Room.objects.create(building=HostelBuilding.objects.create(name='West'), room_number='202')
        Bed.objects.create(student=self.student, room=room, bed_number='3')
        self.assertContains(self.client.get(self.url('student_room')), '202')
        own = Notification.objects.create(user=self.user, message='Your pass is ready')
        other = Notification.objects.create(user=self.other.user, message='Unrelated alert')
        response = self.client.get(self.url('notifications'))
        self.assertContains(response, own.message)
        self.assertNotContains(response, other.message)
        self.client.post(self.url('notifications'))
        own.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(own.is_read)
        self.assertFalse(other.is_read)

    def test_dates_duplicate_requests_and_history(self):
        today = timezone.localdate()
        data = {'leave_date': today, 'return_date': today, 'start_time': '10:00', 'end_time': '09:00',
                'reason': 'Family visit', 'destination': 'Rajkot', 'transport_mode': 'Train',
                'student': self.other.pk}
        url = self.url('student_leave_request')
        for overrides in ({}, {'leave_date': 'bad'}, {'leave_date': today - timedelta(days=1)},
                          {'return_date': today - timedelta(days=1)}, {'return_date': ''}):
            bad = self.client.post(url, {**data, **overrides})
            self.assertTrue(bad.context['form'].errors)
        self.assertFalse(HostelLeave.objects.exists())
        data['end_time'] = '17:00'
        self.assertRedirects(self.client.post(url, data), self.url('student_leave_details'))
        self.assertContains(self.client.post(url, data), 'open request')
        leave = HostelLeave.objects.get()
        self.assertEqual(leave.student, self.student)
        self.assertContains(self.client.get(self.url('student_dashboard')), f'#leave-{leave.pk}')
        self.assertContains(self.client.get(self.url('student_leave_details'), {'leave': leave.pk}), ' open>')
        self.assertContains(self.client.get(self.url('student_gate_pass')), 'Waiting for approval')

    def test_gate_pass_only_for_owner_and_current_scan_stage(self):
        leave = HostelLeave.objects.create(student=self.student, leave_from=timezone.localdate(),
                                           reason='Family visit', status='approved')
        gate = GatePass.objects.create(leave_request=leave, gate_pass_no='GP-TEST')
        expires = timezone.now() + timedelta(hours=1)
        qr = QRPass.objects.create(leave=leave, pass_type='EXIT', expires_at=expires)
        image_url = reverse('qr_code_image', args=[qr.qr_token])
        status = self.url('active_pass_status', leave.pk)
        self.assertContains(self.client.get(self.url('student_gate_pass')), image_url)
        self.assertEqual(self.client.get(image_url).status_code, 200)
        self.client.force_login(self.other.user)
        for url in (self.url('view_active_pass', leave.pk), status, image_url):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get(self.url('student_leave_details')), leave.reason)
        self.assertEqual(self.client.get(self.url('student_gate_passes_status')).json()['passes'], [])
        self.client.force_login(self.user)
        qr.is_used = True
        qr.save()
        self.assertFalse(self.client.get(status).json()['has_pass'])
        leave.exit_verified = True
        leave.save()
        entry = QRPass.objects.create(leave=leave, pass_type='ENTRY', expires_at=expires)
        self.assertEqual(self.client.get(status).json()['pass_type'], 'ENTRY')
        entry.expires_at = timezone.now() - timedelta(seconds=5)
        entry.save()
        self.assertContains(self.client.get(self.url('student_gate_pass')), 'Pass expired')
        self.assertFalse(self.client.get(status).json()['has_pass'])
        entry.expires_at = expires
        entry.save()
        gate.status = 'Cancelled'
        gate.save()
        self.assertFalse(self.client.get(status).json()['has_pass'])
        self.assertNotContains(self.client.get(self.url('student_gate_pass')), str(entry.qr_token))

    def test_profile_cannot_change_enrollment_and_password_keeps_session(self):
        self.client.post(self.url('student_profile_update'), {'roll': 'fake', 'course': 'BCA', 'city': 'Surat'})
        self.student.refresh_from_db()
        self.assertEqual((self.student.city, self.student.roll, self.student.course), ('Surat', '23001', 'MCA'))
        password_url = self.url('change_password')
        self.assertContains(self.client.post(password_url, {}), 'This field is required')
        response = self.client.post(password_url, {
            'old_password': 'Example-login-457!', 'new_password1': 'New!Room-cup491',
            'new_password2': 'New!Room-cup491',
        })
        self.assertRedirects(response, self.url('student_profile'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('New!Room-cup491'))
        self.assertEqual(self.client.get(self.url('student_dashboard')).status_code, 200)

    def test_fallback_account_needs_individual_password(self):
        self.assertFalse(self.other.user.has_usable_password())

    def test_missing_student_and_inactive_role(self):
        from authentication.models import UserProfile

        user = User.objects.create_user('unlinked')
        UserProfile.objects.create(user=user, role=self.user.profile.role)
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url('student_dashboard')), 'Student record needed')
        self.client.force_login(self.user)
        role = self.user.profile.role
        role.is_active = False
        role.save()
        self.assertEqual(self.client.get(self.url('student_room')).status_code, 403)

    def test_single_inactivity_timer_uses_configured_interval(self):
        from authentication.models import SystemSettings
        from django.core.cache import cache

        self.addCleanup(cache.delete, 'global_system_settings_cache')
        settings = SystemSettings.get_settings()
        settings.session_timeout = 780
        settings.save()
        response = self.client.get(self.url('student_dashboard'))
        self.assertContains(response, "const SESSION_TIMEOUT = Number('780')")
        self.assertContains(response, 'id="sessionTimeoutModal"', count=1)
        self.assertNotContains(response, 'id="autoLogoutModal"')

    def test_legacy_approved_leave_gets_only_one_exit_pass(self):
        leave = HostelLeave.objects.create(student=self.student, leave_from=timezone.localdate(),
                                           reason='Family visit', status='approved')
        for _ in range(2):
            response = self.client.get(self.url('student_gate_pass'))
            self.assertContains(response, 'id="qr-code-img"')
        self.assertEqual(leave.qr_passes.count(), 1)
        self.assertContains(self.client.get(self.url('student_dashboard')), 'Exit ready')
        leave.qr_passes.update(is_used=True)
        self.assertNotContains(self.client.get(self.url('student_gate_pass')), 'id="qr-code-img"')
        self.assertEqual(leave.qr_passes.count(), 1)

    def test_gate_pass_pdf_is_personal(self):
        from leave.views import pisa

        if pisa is None:
            self.skipTest('PDF backend unavailable')
        leave = HostelLeave.objects.create(student=self.student, leave_from=timezone.localdate(),
                                           reason='Family visit', status='approved')
        gate = GatePass.objects.create(leave_request=leave, gate_pass_no='GP-PDF')
        url = reverse('download_gate_pass', args=[gate.pk])
        pdf = self.client.get(url)
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(url).status_code, 403)
