from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Module, PermissionElement, Role, RoleElementPermission, RolePermission, UserProfile


class RoleManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.system = Role.objects.create(name='Super Admin', is_superadmin=True)
        cls.admin = User.objects.create_superuser('admin', 'admin@example.com', 'TestOnly!389')
        UserProfile.objects.create(user=cls.admin, role=cls.system)
        cls.assigned = Role.objects.create(name="Warden's Assistant")
        cls.member = User.objects.create_user('member')
        UserProfile.objects.create(user=cls.member, role=cls.assigned)
        cls.free = Role.objects.create(name='Day staff', is_active=False)
        cls.module = Module.objects.create(name='Front Desk', code='front_desk')
        cls.element = PermissionElement.objects.create(name='Check in', code='check_in', category='button')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_roles_and_actions_reflect_current_assignments(self):
        response = self.client.get(reverse('role_list'))
        self.assertEqual({r.name: r.assigned_count for r in response.context['roles']}, {
            "Warden's Assistant": 1, 'Day staff': 0,
        })
        self.assertContains(response, 'In use (1)')
        self.assertNotContains(response, reverse('role_delete', args=[self.assigned.pk]))
        self.assertContains(response, reverse('role_delete', args=[self.free.pk]))
        self.assertContains(response, reverse('role_edit', args=[self.assigned.pk]))

    def test_invalid_name_preserves_inputs_without_overwriting_permissions(self):
        response = self.client.post(reverse('role_edit', args=[self.assigned.pk]), {
            'name': '  Day staff  ', 'description': 'Desk access',
            f'view_{self.module.pk}': 'on', f'element_{self.element.pk}': 'on',
        })
        self.assertContains(response, 'A role with this name already exists.')
        self.assertContains(response, 'Desk access')
        self.assertTrue(response.context['role_perms'][self.module.pk]['can_view'])
        self.assertIn(self.element.pk, response.context['role_element_perms'])
        self.assigned.refresh_from_db()
        self.assertEqual(self.assigned.name, "Warden's Assistant")
        self.assertTrue(self.assigned.is_active)
        self.assertFalse(self.assigned.permissions.exists())
        for name in ('   ', 'a' * 101, self.free.name):
            with self.subTest(name=name):
                response = self.client.post(reverse('role_create'), {'name': name})
                self.assertIn('name', response.context['form'].errors)
        self.assertEqual(Role.objects.count(), 3)

    def test_create_and_edit_permissions(self):
        response = self.client.post(reverse('role_create'), {
            'name': '  Front Desk  ', 'is_active': 'on',
            f'view_{self.module.pk}': 'on', f'element_{self.element.pk}': 'on',
        })
        self.assertRedirects(response, reverse('role_list'))
        role = Role.objects.get(name='Front Desk')
        self.assertTrue(role.is_active)
        self.assertTrue(role.permissions.get(module=self.module).can_view)
        self.assertTrue(role.element_permissions.get(element=self.element).is_enabled)
        response = self.client.post(reverse('role_edit', args=[role.pk]), {
            'name': role.name, f'edit_{self.module.pk}': 'on',
        })
        self.assertRedirects(response, reverse('role_list'))
        role.refresh_from_db()
        self.assertFalse(role.is_active)
        perm = role.permissions.get(module=self.module)
        self.assertFalse(perm.can_view)
        self.assertTrue(perm.can_edit)
        self.assertFalse(role.element_permissions.get(element=self.element).is_enabled)

    def test_clone_copies_both_permission_sets_without_users(self):
        RolePermission.objects.create(role=self.assigned, module=self.module, can_export=True, can_disable=True)
        RoleElementPermission.objects.create(role=self.assigned, element=self.element, is_enabled=True)
        url = reverse('role_clone', args=[self.assigned.pk])
        response = self.client.post(url, {'name': '  Evening shift  '})
        self.assertRedirects(response, reverse('role_list'))
        copy = Role.objects.get(name='Evening shift')
        self.assertFalse(copy.userprofile_set.exists())
        self.assertTrue(self.assigned.userprofile_set.exists())
        self.assertTrue(copy.element_permissions.get(element=self.element).is_enabled)
        perm = copy.permissions.get(module=self.module)
        self.assertTrue(perm.can_export)
        self.assertTrue(perm.can_disable)
        self.assertFalse(perm.can_delete)
        for invalid in (' ', copy.name, 'x' * 101):
            self.assertRedirects(self.client.post(url, {'name': invalid}), reverse('role_list'))
        self.assertEqual(Role.objects.count(), 4)

    def test_only_unassigned_roles_can_be_deleted_by_post(self):
        delete = reverse('role_delete', args=[self.free.pk])
        self.assertEqual(self.client.get(delete).status_code, 405)
        self.assertEqual(self.client.get(reverse('role_clone', args=[self.free.pk])).status_code, 405)
        self.assertTrue(Role.objects.filter(pk=self.free.pk).exists())
        for protected in (self.assigned, self.system):
            self.client.post(reverse('role_delete', args=[protected.pk]))
            self.assertTrue(Role.objects.filter(pk=protected.pk).exists())
        self.assertRedirects(self.client.post(delete), reverse('role_list'))
        self.assertFalse(Role.objects.filter(pk=self.free.pk).exists())

    def test_regular_user_cannot_manage_roles(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse('role_list')).status_code, 403)
        for action in ('role_edit', 'role_clone', 'role_delete'):
            response = self.client.post(reverse(action, args=[self.free.pk]), {'name': 'Blocked'})
            self.assertEqual(response.status_code, 403)
        self.assertTrue(Role.objects.filter(pk=self.free.pk, name=self.free.name).exists())
        self.assertFalse(Role.objects.filter(name='Blocked').exists())

    def test_system_role_stays_protected_from_edits_and_clones(self):
        for action in ('role_edit', 'role_clone'):
            response = self.client.post(reverse(action, args=[self.system.pk]), {'name': 'Changed'})
            self.assertRedirects(response, reverse('role_list'))
        self.system.refresh_from_db()
        self.assertEqual(self.system.name, 'Super Admin')
        self.assertFalse(Role.objects.filter(name='Changed').exists())
