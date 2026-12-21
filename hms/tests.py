from datetime import date
from unittest.mock import patch

from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from authentication.models import AuditLog, Hostel, Role, UserProfile

class SuperAdminDashboardAuditLogTests(TestCase):
    def setUp(self):
        # Create superuser
        self.user = User.objects.create_superuser(username='superadmin', email='admin@hms.com', password='password')
        self.client = Client()
        self.client.force_login(self.user)
        
        # Setup session for active hostel
        self.hostel = Hostel.objects.create(name='Main Hostel', is_active=True)
        session = self.client.session
        session['active_hostel_id'] = self.hostel.id
        session.save()

        # Create user profile and role
        self.role = Role.objects.create(name='SuperAdmin', is_superadmin=True, is_active=True)
        self.profile = UserProfile.objects.create(user=self.user, role=self.role)

        # Create audit logs
        self.log_create = AuditLog.objects.create(
            actor=self.user,
            action='create',
            details='Test user creation logs text',
            ip_address='192.168.1.1'
        )
        self.log_edit = AuditLog.objects.create(
            actor=self.user,
            action='edit',
            details='Test user edit details contents',
            ip_address='10.0.0.1'
        )
        self.log_delete = AuditLog.objects.create(
            actor=self.user,
            action='delete',
            details='Test user deletion logging',
            ip_address='8.8.8.8'
        )

    def test_dashboard_renders_audit_logs(self):
        """Verify the superadmin dashboard opens and displays the logs."""
        response = self.client.get(reverse('superadmin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Security & Administrative Audit Logs')
        self.assertContains(response, 'Test user creation logs text')
        self.assertContains(response, 'Test user edit details contents')
        self.assertContains(response, 'Test user deletion logging')
        self.assertContains(response, '192.168.1.1')
        self.assertContains(response, '10.0.0.1')
        self.assertContains(response, '8.8.8.8')

    def test_dashboard_search_audit_logs(self):
        """Verify log_q filters the audit logs list."""
        # Search for 'creation'
        response = self.client.get(reverse('superadmin_dashboard'), {'log_q': 'creation'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Test user creation logs text')
        self.assertNotContains(response, 'Test user edit details contents')
        self.assertNotContains(response, 'Test user deletion logging')

        # Search for IP '10.0.0.1'
        response = self.client.get(reverse('superadmin_dashboard'), {'log_q': '10.0.0.1'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Test user creation logs text')
        self.assertContains(response, 'Test user edit details contents')
        self.assertNotContains(response, 'Test user deletion logging')

    def test_dashboard_filter_action_audit_logs(self):
        """Verify log_action filters the audit logs list."""
        response = self.client.get(reverse('superadmin_dashboard'), {'log_action': 'delete'})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Test user creation logs text')
        self.assertNotContains(response, 'Test user edit details contents')
        self.assertContains(response, 'Test user deletion logging')

    def test_dashboard_date_range_filtering_audit_logs(self):
        """Verify log_start_date and log_end_date filters the audit logs list."""
        import datetime
        from django.utils import timezone
        
        # Delete default setup logs to avoid date collision in this specific test
        AuditLog.objects.all().delete()
        
        # Create logs on specific dates
        date_old = timezone.now() - datetime.timedelta(days=5)
        date_recent = timezone.now() - datetime.timedelta(days=2)
        date_future = timezone.now() + datetime.timedelta(days=5)
        
        log1 = AuditLog.objects.create(
            actor=self.user,
            action='create',
            details='Old audit log info',
            timestamp=date_old
        )
        log2 = AuditLog.objects.create(
            actor=self.user,
            action='edit',
            details='Recent audit log info',
            timestamp=date_recent
        )
        log3 = AuditLog.objects.create(
            actor=self.user,
            action='delete',
            details='Future audit log info',
            timestamp=date_future
        )
        
        # Filter with start date = date_recent (2 days ago)
        start_str = date_recent.strftime('%Y-%m-%d')
        response = self.client.get(reverse('superadmin_dashboard'), {'log_start_date': start_str})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Recent audit log info')
        self.assertContains(response, 'Future audit log info')
        self.assertNotContains(response, 'Old audit log info')
        
        # Filter with end date = date_recent
        end_str = date_recent.strftime('%Y-%m-%d')
        response = self.client.get(reverse('superadmin_dashboard'), {'log_end_date': end_str})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Future audit log info')
        self.assertContains(response, 'Recent audit log info')
        self.assertContains(response, 'Old audit log info')

    def test_dashboard_export_csv_audit_logs(self):
        """Verify downloading Audit Logs as a CSV works."""
        response = self.client.get(reverse('superadmin_dashboard'), {'log_export': 'csv', 'log_q': 'creation'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv')
        self.assertIn('attachment; filename="audit_logs_export.csv"', response['Content-Disposition'])
        
        # Read the CSV content
        content = response.content.decode('utf-8')
        self.assertIn('Test user creation logs text', content)
        self.assertNotIn('Test user edit details contents', content)

    def test_dashboard_ajax_scroll_loading_audit_logs(self):
        """Verify AJAX requests return JSON with rendered rows html."""
        response = self.client.get(reverse('superadmin_dashboard'), {'ajax': '1', 'log_page': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        
        data = response.json()
        self.assertIn('html', data)
        self.assertIn('has_next', data)
        self.assertIn('Test user creation logs text', data['html'])

    def test_live_dashboard_stats_ajax_endpoint(self):
        """Verify the AJAX stats endpoint returns JSON with all required keys."""
        response = self.client.get(reverse('live_dashboard_stats'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        data = response.json()
        self.assertIn('total_students', data)
        self.assertIn('active_students', data)
        self.assertIn('occupied_beds', data)
        self.assertIn('monthly_revenue', data)
        self.assertIn('open_complaints', data)
        self.assertIn('disk_pct', data)

    def test_revenue_matches_live_stats_across_calendar_months(self):
        from student.models import Student, StudentFeePayment

        student = Student.objects.create(name='Rani', email='rani@example.com', gender='Other')
        for day, amount in [
            ('2025-09-30', '50.00'),   # Before the six-month window
            ('2025-10-01', '100.00'),
            ('2025-12-31', '250.00'),
            ('2026-02-28', '200.00'),
            ('2026-03-01', '20.50'),
            ('2026-03-02', '10.25'),
            ('2026-03-03', '99.00'),   # Future payment
        ]:
            StudentFeePayment.objects.create(student=student, payment_date=day, amount_paid=amount)

        with patch('hms.views.timezone.localdate', return_value=date(2026, 3, 2)):
            page = self.client.get(reverse('superadmin_dashboard'))
            data = self.client.get(reverse('live_dashboard_stats')).json()

        self.assertEqual(data['monthly_labels'], [
            'Oct 2025', 'Nov 2025', 'Dec 2025', 'Jan 2026', 'Feb 2026', 'Mar 2026',
        ])
        self.assertEqual(data['monthly_data'], [100, 0, 250, 0, 200, 30.75])
        self.assertEqual(data['trend_total'], 580.75)
        self.assertEqual(data['total_revenue'], 630.75)
        self.assertEqual(data['monthly_revenue'], 30.75)
        self.assertEqual(data['today_revenue'], 10.25)
        self.assertEqual(data['gender_other'], 1)
        for key in ('monthly_labels', 'monthly_data', 'trend_total', 'total_revenue',
                    'monthly_revenue', 'today_revenue'):
            self.assertEqual(page.context[key], data[key])
        self.assertContains(page, '₹30.75')

    def test_financial_data_requires_fee_manager_permission(self):
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        self.role.name = 'Staff'
        self.role.is_superadmin = False
        self.role.save(update_fields=['name', 'is_superadmin'])

        page = self.client.get(reverse('superadmin_dashboard'))
        self.assertNotContains(page, 'id="revenueChart"')
        self.assertNotContains(page, 'monthly_revenue')
        data = self.client.get(reverse('live_dashboard_stats')).json()
        self.assertFalse(data['can_view_fees'])
        self.assertNotIn('total_revenue', data)
        self.assertNotIn('monthly_data', data)

    def test_empty_revenue_and_serverless_storage(self):
        with patch.dict('os.environ', {'VERCEL': '1'}):
            page = self.client.get(reverse('superadmin_dashboard'))
            data = self.client.get(reverse('live_dashboard_stats')).json()

        self.assertContains(page, 'No fee payments in the last 6 months')
        self.assertContains(page, 'Unavailable')
        self.assertEqual(data['monthly_data'], [0] * 6)
        self.assertIsNone(data['disk_pct'])
        self.assertIsNone(data['disk_used_gb'])
        self.assertIsNone(data['disk_total_gb'])

    def test_disk_read_failure_has_no_fabricated_capacity(self):
        with patch('hms.views.shutil.disk_usage', side_effect=OSError):
            data = self.client.get(reverse('live_dashboard_stats')).json()
        self.assertIsNone(data['disk_pct'])
        self.assertIsNone(data['disk_total_gb'])


class DutyAssignmentDashboardTests(TestCase):
    def setUp(self):
        from room.models import HostelBuilding, Room, Bed
        from hms.models import StaffProfile, Duty, DutyPermission, DutyAssignment
        from student.models import Student
        from leave.models import HostelLeave

        # Create basic roles
        self.role_warden = Role.objects.create(name='Warden', is_active=True)
        self.role_sec = Role.objects.create(name='Security', is_active=True)

        # Create users
        self.warden_user = User.objects.create_user(username='test_warden', email='warden@hms.com', password='password')
        self.sec_user = User.objects.create_user(username='test_sec', email='sec@hms.com', password='password')

        # Create UserProfiles
        self.warden_prof = UserProfile.objects.create(user=self.warden_user, role=self.role_warden)
        self.sec_prof = UserProfile.objects.create(user=self.sec_user, role=self.role_sec)

        # Create StaffProfiles with mandatory fields
        self.warden_staff = StaffProfile.objects.create(
            user=self.warden_user,
            name='Test Warden Staff',
            email='warden_staff@hms.com',
            phone='1234567890',
            designation='warden'
        )
        self.sec_staff = StaffProfile.objects.create(
            user=self.sec_user,
            name='Test Sec Staff',
            email='sec_staff@hms.com',
            phone='0987654321',
            designation='guard'
        )

        # Setup Building layout
        self.building_a = HostelBuilding.objects.create(name='Building A')
        self.building_b = HostelBuilding.objects.create(name='Building B')

        self.room_a = Room.objects.create(room_number='101', building=self.building_a, floor=1)
        self.room_b = Room.objects.create(room_number='201', building=self.building_b, floor=1)

        self.bed_a = Bed.objects.create(bed_number='101-A', room=self.room_a)
        self.bed_b = Bed.objects.create(bed_number='201-A', room=self.room_b)

        # Create test students
        self.student_a = Student.objects.create(name='Student A', email='student_a@hms.com', roll='123456', status='Active')
        self.student_b = Student.objects.create(name='Student B', email='student_b@hms.com', roll='789012', status='Active')

        # Allocate beds
        self.bed_a.student = self.student_a
        self.bed_a.save()
        self.bed_b.student = self.student_b
        self.bed_b.save()

        # Create duties
        self.duty_warden = Duty.objects.create(name='Warden Duty', category='warden', priority='High', status='active')
        self.duty_sec = Duty.objects.create(name='Gate Duty', category='security', priority='Medium', status='active')

        # Create duty permissions
        # Warden Duty can view and add student records, but no leaves or fees
        DutyPermission.objects.create(duty=self.duty_warden, module_name='students', can_view=True, can_add=True)
        # Sec Duty can view leaves only
        DutyPermission.objects.create(duty=self.duty_sec, module_name='leave', can_view=True)

        # Create Duty Assignments
        # Warden assigned to Building A only
        self.assign_warden = DutyAssignment.objects.create(
            staff=self.warden_staff,
            duty=self.duty_warden,
            duty_title='Warden Duty',
            specific_location='Building A',
            is_active=True
        )
        # Security assigned to Building B only
        self.assign_sec = DutyAssignment.objects.create(
            staff=self.sec_staff,
            duty=self.duty_sec,
            duty_title='Gate Duty',
            specific_location='Building B',
            is_active=True
        )

        # Create leave pass
        import datetime
        from django.utils import timezone
        today_date = timezone.localdate()
        self.leave_a = HostelLeave.objects.create(student=self.student_a, status='approved', exit_verified=False, leave_from=today_date)
        self.leave_b = HostelLeave.objects.create(student=self.student_b, status='approved', exit_verified=False, leave_from=today_date)

    def test_rbac_context_override_for_active_duty(self):
        """Verify rbac_context filters allowed modules based on the active duty permissions."""
        from authentication.context_processors import rbac_context
        from django.test import RequestFactory

        # Test for Warden (should have student view/add, but not leave)
        request = RequestFactory().get('/')
        request.user = self.warden_user
        context = rbac_context(request)

        perms = context['user_permissions']
        self.assertTrue(perms.get('student', {}).get('view'))
        self.assertTrue(perms.get('student', {}).get('add'))
        self.assertFalse(perms.get('leave', {}).get('view'))

        # Test for Security (should have leave view, but not student)
        request2 = RequestFactory().get('/')
        request2.user = self.sec_user
        context2 = rbac_context(request2)

        perms2 = context2['user_permissions']
        self.assertFalse(perms2.get('student', {}).get('view'))
        self.assertTrue(perms2.get('leave', {}).get('view'))

    def test_warden_dashboard_location_scoping(self):
        """Verify warden dashboard queries only return students within assigned Location scope."""
        self.client.force_login(self.warden_user)
        # Wardens now use the shared dashboard. Different statuses make a wrong
        # building visible even when both buildings have exactly one student.
        self.student_b.status = 'Inactive'
        self.student_b.save(update_fields=['status'])
        response = self.client.get(reverse('warden_dashboard'), follow=True)
        self.assertRedirects(response, reverse('dynamic_dashboard'))
        self.assertEqual(response.status_code, 200)

        self.assertEqual(response.context['ctx'].scoped_building_ids, [self.building_a.pk])
        kpis = response.context['kpis']['student']
        self.assertEqual(kpis['total'], 1)
        self.assertEqual(kpis['active'], 1)
        self.assertEqual(kpis['inactive'], 0)

    def test_security_dashboard_location_scoping(self):
        """Verify security dashboard queries only return leaves within assigned Location scope."""
        self.client.force_login(self.sec_user)
        response = self.client.get(reverse('security_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.student_b.name)
        self.assertNotContains(response, self.student_a.name)
        self.assertNotContains(response, 'id="scan-start"')
        self.assertEqual(self.client.get(reverse('security_dashboard'), {'token': 'GP-TEST'}).status_code, 403)

        # Security is assigned to Building B (Student B is in Building B)
        # pending_exits must filter out self.leave_a (which is Building A)
        pending_exits = response.context['pending_exits']
        leave_ids = [l.id for l in pending_exits]
        self.assertIn(self.leave_b.id, leave_ids)
        self.assertNotIn(self.leave_a.id, leave_ids)


