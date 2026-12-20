from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve, reverse

from authentication.models import Module


class SidebarTests(SimpleTestCase):
    def render_menu(self, route, *, superadmin=True, tab=None):
        request = RequestFactory().get(reverse(route), {'tab': tab} if tab else {})
        request.resolver_match = resolve(request.path)
        role = SimpleNamespace(name='Super Admin' if superadmin else 'Staff')
        request.user = SimpleNamespace(profile=SimpleNamespace(role=role), username='admin')
        modules = [
            Module(code='user_management', url_name='user_management', name='User Management'),
            Module(code='rbac', url_name='role_list', name='Role Management'),
            Module(code='student', url_name='student_list', name='Student Registry'),
            Module(code='fee_manager', url_name='fee_manager', name='Fee Manager'),
            Module(code='hostel_manager', url_name='hostel_manager', name='Hostel Infra'),
        ]
        return render_to_string('side_navbar.html', {
            'request': request, 'user': request.user,
            'visible_modules': modules, 'is_superadmin': superadmin,
        })

    def test_superadmin_links_are_unique_and_valid(self):
        html = self.render_menu('superadmin_dashboard')
        for route in ('user_management', 'role_list', 'student_list'):
            self.assertEqual(html.count(f'href="{reverse(route)}"'), 1)
        self.assertIn('System Controls', html)
        self.assertNotIn('href="#"', html)

    def test_staff_keep_their_allowed_management_links(self):
        html = self.render_menu('staff_list', superadmin=False)
        self.assertNotIn('System Controls', html)
        self.assertIn('User Management', html)
        self.assertIn('Role Management', html)

    def test_fees_do_not_also_highlight_student_registry(self):
        html = self.render_menu('fee_transactions')
        self.assertIn('class="collapse show" id="feeManagementCollapse"', html)
        self.assertRegex(html, r'class="nav-link active"\s+href="[^"]+" title="Transaction History"')
        self.assertNotRegex(html, r'class="nav-link active"\s+href="[^"]+" title="Student Registry"')

    def test_settings_open_on_the_current_tab(self):
        for tab, title in [(None, 'Identity & Branding'), ('security', 'Security & Sessions')]:
            with self.subTest(tab=tab):
                html = self.render_menu('system_settings_view', tab=tab)
                self.assertIn('class="nav-link nav-link-collapse active"', html)
                self.assertRegex(html, rf'class="nav-link active"\s+href="[^"]+" title="{title}"')
