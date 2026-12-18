from django.db import models

from django.contrib.auth.models import User, Group

from django.utils import timezone

from hms.utils import normalize_phone_number





class Module(models.Model):

    name = models.CharField(max_length=100, unique=True)

    code = models.SlugField(max_length=100, unique=True)  # e.g. 'student', 'room', 'leave'



    # Sidebar / navigation metadata

    menu_label = models.CharField(max_length=100, blank=True, help_text="Label shown in sidebar menu")

    icon = models.CharField(max_length=60, blank=True, help_text="Bootstrap icon class e.g. bi-people")

    url_name = models.CharField(max_length=100, blank=True, help_text="Django URL name for the module index page")

    order = models.PositiveSmallIntegerField(default=0, help_text="Sidebar display order (lower = higher)")

    parent_code = models.SlugField(max_length=100, blank=True, help_text="Parent module code for sub-menus")



    class Meta:

        ordering = ['order', 'name']



    def __str__(self):

        return self.name





class Role(models.Model):

    name = models.CharField(max_length=100, unique=True)

    description = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)

    is_superadmin = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)



    def __str__(self):

        return self.name





class RolePermission(models.Model):

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='permissions')

    module = models.ForeignKey(Module, on_delete=models.CASCADE)



    can_view = models.BooleanField(default=False)

    can_add = models.BooleanField(default=False)

    can_edit = models.BooleanField(default=False)

    can_delete = models.BooleanField(default=False)

    can_approve = models.BooleanField(default=False)

    can_reject = models.BooleanField(default=False)

    can_export = models.BooleanField(default=False)

    can_print = models.BooleanField(default=False)

    can_import = models.BooleanField(default=False)

    can_hide = models.BooleanField(default=False)

    can_disable = models.BooleanField(default=False)



    class Meta:

        unique_together = ('role', 'module')



    def __str__(self):

        return f"{self.role.name} - {self.module.name}"





class UserProfile(models.Model):

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')

    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True)



    hostel = models.ForeignKey(

        'authentication.Hostel', on_delete=models.SET_NULL,

        null=True, blank=True, related_name='user_profiles',

        help_text='Hostel scope for non-super-admin users'

    )



    # Extended fields for User Management

    phone = models.CharField(max_length=20, blank=True)

    photo = models.ImageField(upload_to='user_photos/', blank=True, null=True)

    photo_data = models.TextField(blank=True, null=True, help_text="Base64 Data URI for persistent serverless photo storage")

    is_locked = models.BooleanField(default=False)  # Locked accounts cannot log in
    password_changed_at = models.DateTimeField(default=timezone.now, null=True, blank=True, help_text="Timestamp of last password change for expiry cycle enforcement")



    @property
    def photo_url(self):
        try:
            val = getattr(self, 'photo_data', None)
            if val and len(val) > 20:
                return val
        except Exception:
            pass
        try:
            if self.photo and hasattr(self.photo, 'name') and self.photo.name:
                import os, base64, mimetypes
                from django.conf import settings
                full_path = os.path.join(str(settings.MEDIA_ROOT), str(self.photo.name))
                if os.path.exists(full_path):
                    try:
                        with open(full_path, 'rb') as f:
                            raw = f.read()
                        if raw:
                            mime, _ = mimetypes.guess_type(self.photo.name)
                            mime = mime or 'image/jpeg'
                            b64 = f"data:{mime};base64,{base64.b64encode(raw).decode('utf-8')}"
                            self.photo_data = b64
                            UserProfile.objects.filter(pk=self.pk).update(photo_data=b64)
                            return b64
                    except Exception:
                        pass
                if hasattr(self.photo, 'url'):
                    return self.photo.url
        except Exception:
            pass
        return '/static/image/User.jpg'



    def __str__(self):

        return f"{self.user.username} - {self.role.name if self.role else 'No Role'}"



    def save(self, *args, **kwargs):
        if self.phone:
            try:
                self.phone = normalize_phone_number(self.phone)
            except Exception:
                pass

        # Convert uploaded photo into persistent Base64 photo_data for PostgreSQL
        if self.photo:
            try:
                if hasattr(self.photo, 'file'):
                    import base64, mimetypes
                    file_obj = self.photo.file
                    file_obj.seek(0)
                    raw_bytes = file_obj.read()
                    file_obj.seek(0)
                    if raw_bytes:
                        mime_type, _ = mimetypes.guess_type(self.photo.name or '')
                        if not mime_type or not mime_type.startswith('image/'):
                            mime_type = 'image/jpeg'
                        b64_str = base64.b64encode(raw_bytes).decode('utf-8')
                        self.photo_data = f"data:{mime_type};base64,{b64_str}"
                elif not self.photo_data and hasattr(self.photo, 'name') and self.photo.name:
                    import os, base64, mimetypes
                    from django.conf import settings
                    full_path = os.path.join(str(settings.MEDIA_ROOT), str(self.photo.name))
                    if os.path.exists(full_path):
                        with open(full_path, 'rb') as f:
                            raw_bytes = f.read()
                        if raw_bytes:
                            mime, _ = mimetypes.guess_type(self.photo.name)
                            mime = mime or 'image/jpeg'
                            b64_str = base64.b64encode(raw_bytes).decode('utf-8')
                            self.photo_data = f"data:{mime};base64,{b64_str}"
            except Exception:
                pass

        super().save(*args, **kwargs)



    @property

    def display_name(self):

        full = self.user.get_full_name()

        return full if full else self.user.username





class WardenProfile(models.Model):

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='warden_profile')



    def __str__(self):

        return f"Warden: {self.user.username}"





class AuditLog(models.Model):

    """Records every significant administrative action for accountability."""



    ACTION_CHOICES = [

        ('create', 'User Created'),

        ('edit', 'User Edited'),

        ('delete', 'User Deleted'),

        ('activate', 'User Activated'),

        ('deactivate', 'User Deactivated'),

        ('lock', 'User Locked'),

        ('unlock', 'User Unlocked'),

        ('role_change', 'Role Changed'),

        ('password_reset', 'Password Reset'),

        ('export', 'Data Exported'),

        ('login', 'User Logged In'),

        ('logout', 'User Logged Out'),

        ('gate_pass', 'Gate Pass Action'),
        ('maintenance_enabled', 'Maintenance Enabled'),
        ('maintenance_disabled', 'Maintenance Disabled'),
        ('maintenance_auto_recovered', 'Maintenance Auto Recovered'),
        ('health_check_failed', 'Health Check Failed'),
        ('secure_access_login', 'Secure Access Login'),
        ('security_violation', 'Security Violation Attempt'),
    ]



    actor = models.ForeignKey(

        User, on_delete=models.SET_NULL, null=True,

        related_name='audit_actions', verbose_name='Performed By'

    )

    target_user = models.ForeignKey(

        User, on_delete=models.SET_NULL, null=True, blank=True,

        related_name='audit_records', verbose_name='Affected User'

    )



    hostel = models.ForeignKey(

        'authentication.Hostel', on_delete=models.SET_NULL,

        null=True, blank=True, related_name='audit_logs'

    )

    action = models.CharField(max_length=30, choices=ACTION_CHOICES)

    details = models.TextField(blank=True)

    timestamp = models.DateTimeField(default=timezone.now)

    ip_address = models.GenericIPAddressField(null=True, blank=True)



    class Meta:

        ordering = ['-timestamp']



    def __str__(self):

        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {self.actor} → {self.action} on {self.target_user}"



class Notification(models.Model):

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')

    message = models.TextField()

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)



    class Meta:

        ordering = ['-created_at']



    def __str__(self):

        return f"Notification for {self.user.username}: {self.message[:20]}"





class Hostel(models.Model):

    HOSTEL_TYPES = [

        ('Boys', 'Boys'),

        ('Girls', 'Girls'),

        ('Mixed', 'Mixed'),

    ]







    name = models.CharField(max_length=100, unique=True)

    code = models.CharField(max_length=20, unique=True, default='H01')

    hostel_type = models.CharField(max_length=10, choices=HOSTEL_TYPES, default='Mixed')

    address = models.TextField(blank=True)

    phone_number = models.CharField(max_length=20, blank=True)

    email = models.EmailField(blank=True)

    branding_logo = models.ImageField(upload_to='hostel_logos/', blank=True, null=True)

    hostel_image = models.ImageField(upload_to='hostel_images/', blank=True, null=True)

    description = models.TextField(blank=True)

    theme_color = models.CharField(max_length=7, default='#0d6efd', help_text="Hex color code")

    capacity = models.IntegerField(default=100)

    is_active = models.BooleanField(default=True)

    

    # Configurations

    separate_academic_year = models.BooleanField(default=False)

    separate_fee_structure = models.BooleanField(default=False)

    separate_staff_assignment = models.BooleanField(default=False)

    separate_inventory = models.BooleanField(default=False)

    separate_notifications = models.BooleanField(default=False)

    separate_visitor_policy = models.BooleanField(default=False)

    separate_leave_policy = models.BooleanField(default=False)

    separate_attendance_rules = models.BooleanField(default=False)



    created_at = models.DateTimeField(auto_now_add=True)



    def __str__(self):

        return f"{self.name} ({self.code})"



    def save(self, *args, **kwargs):

        if self.phone_number:

            try:

                self.phone_number = normalize_phone_number(self.phone_number)

            except Exception:

                pass

        super().save(*args, **kwargs)





class SystemSettings(models.Model):

    system_name = models.CharField(max_length=100, default='Apex Hostel')

    organization_name = models.CharField(max_length=150, default='Management System')

    logo = models.ImageField(upload_to='system_logos/', blank=True, null=True)

    favicon = models.ImageField(upload_to='system_favicons/', blank=True, null=True)

    logo_data = models.TextField(blank=True, null=True, help_text="Base64 Data URI for persistent serverless logo storage")

    favicon_data = models.TextField(blank=True, null=True, help_text="Base64 Data URI for persistent serverless favicon storage")

    theme_color = models.CharField(max_length=7, default='#6366f1', help_text="Hex color code")

    dark_mode_default = models.BooleanField(default=True)
    show_theme_toggle = models.BooleanField(default=True, help_text="Show Dark/Light Mode toggle button in navigation")

    timezone = models.CharField(max_length=100, default='Asia/Kolkata')

    date_format = models.CharField(max_length=50, default='Y-m-d')

    time_format = models.CharField(max_length=50, default='H:i:s')

    currency = models.CharField(max_length=10, default='USD')

    language = models.CharField(max_length=10, default='en')

    # System Maintenance & Recovery Settings
    MAINTENANCE_STATUS_CHOICES = [
        ('active', 'Maintenance Active'),
        ('scheduled', 'Scheduled Maintenance'),
        ('recovering', 'Recovering / Verifying'),
        ('restored', 'Service Restored'),
    ]

    MAINTENANCE_TYPE_CHOICES = [
        ('manual', 'Manual (Admin Controlled)'),
        ('automatic', 'Automatic (System Managed)'),
    ]

    maintenance_mode = models.BooleanField(default=False)
    auto_recovery_enabled = models.BooleanField(default=True, help_text="Automatically disable maintenance when health checks pass consecutively")
    maintenance_type = models.CharField(max_length=20, choices=MAINTENANCE_TYPE_CHOICES, default='manual')
    maintenance_status = models.CharField(max_length=20, choices=MAINTENANCE_STATUS_CHOICES, default='active')
    maintenance_title = models.CharField(max_length=150, default="System Under Maintenance", blank=True)
    maintenance_reason = models.CharField(max_length=255, default="Scheduled Infrastructure & Security Maintenance", blank=True)
    maintenance_message = models.TextField(default="We are currently performing scheduled system maintenance and upgrades. We will be back online shortly.", blank=True)
    maintenance_stage = models.CharField(max_length=150, default="System Diagnostics & Integrity Checks", blank=True)
    maintenance_progress = models.IntegerField(default=50, help_text="Progress percentage (0-100)")
    estimated_restoration_time = models.CharField(max_length=100, default="", blank=True)

    # Health Monitoring & Recovery Configuration
    health_check_interval = models.IntegerField(default=30, help_text="Health check interval in seconds")
    consecutive_success_required = models.IntegerField(default=3, help_text="Number of consecutive successful checks required to declare system healthy")
    consecutive_success_count = models.IntegerField(default=0, help_text="Current count of consecutive successful checks")
    last_health_check_at = models.DateTimeField(null=True, blank=True)
    last_health_status = models.TextField(blank=True, default="", help_text="Sanitized summary or JSON of latest health check results")
    maintenance_activated_at = models.DateTimeField(null=True, blank=True)
    maintenance_restored_at = models.DateTimeField(null=True, blank=True)

    # Support & Contact Details
    support_email = models.EmailField(blank=True, default="support@hostel.com")
    support_phone = models.CharField(max_length=30, blank=True, default="+1 (800) 555-0199")
    helpdesk_url = models.CharField(max_length=255, blank=True, default="")

    system_version = models.CharField(max_length=20, default='1.0.0')

    license_key = models.TextField(blank=True)

    license_expiry = models.DateField(null=True, blank=True)



    # Security Settings

    session_timeout = models.IntegerField(default=1800, help_text="Session timeout in seconds")

    login_attempt_limit = models.IntegerField(default=5, help_text="Max login attempts before lockout")

    allowed_ips = models.TextField(blank=True, help_text="Allowed IP ranges/CSV list (blank to disable check)")

    enable_audit_logs = models.BooleanField(default=True, help_text="Toggle logging system events")

    password_expiry_days = models.IntegerField(default=90, help_text="Force password reset after X days (0 to disable)")

    backup_frequency = models.CharField(max_length=20, default='daily', help_text="Frequency of database backups")



    class Meta:

        verbose_name = "Global System Settings"

        verbose_name_plural = "Global System Settings"



    def save(self, *args, **kwargs):

        self.pk = 1

        super().save(*args, **kwargs)
        try:
            from django.core.cache import cache
            cache.set('global_system_settings_cache', self, 60)
        except Exception:
            pass



    @classmethod

    def get_settings(cls):
        from django.core.cache import cache
        cached = cache.get('global_system_settings_cache')
        if cached is not None:
            return cached
        settings, created = cls.objects.get_or_create(pk=1)
        try:
            cache.set('global_system_settings_cache', settings, 60)
        except Exception:
            pass
        return settings



    @property

    def logo_url(self):

        """Return base64 data URI if stored, or a valid media URL only when the file
        physically exists on disk. Guards against broken URLs on serverless/ephemeral
        storage (e.g. Vercel) where /tmp/media is wiped on cold start."""

        import os as _os

        try:

            val = getattr(self, 'logo_data', None)

            if val:

                return val

        except Exception:

            pass

        try:

            if self.logo and hasattr(self.logo, 'url') and self.logo.name:

                from django.conf import settings as _djsettings

                file_path = _os.path.join(str(_djsettings.MEDIA_ROOT), str(self.logo.name))

                if _os.path.exists(file_path):

                    return self.logo.url

        except Exception:

            pass

        return None



    @property

    def favicon_url(self):

        """Return base64 data URI if stored, or a valid media URL only when the file
        physically exists on disk. Guards against broken URLs on serverless/ephemeral
        storage (e.g. Vercel) where /tmp/media is wiped on cold start."""

        import os as _os

        try:

            val = getattr(self, 'favicon_data', None)

            if val:

                return val

        except Exception:

            pass

        try:

            if self.favicon and hasattr(self.favicon, 'url') and self.favicon.name:

                from django.conf import settings as _djsettings

                file_path = _os.path.join(str(_djsettings.MEDIA_ROOT), str(self.favicon.name))

                if _os.path.exists(file_path):

                    return self.favicon.url

        except Exception:

            pass

        return None

    @property
    def theme_color_rgb(self):
        """Return comma-separated R, G, B string for CSS rgb() / rgba() usage."""
        hex_code = (self.theme_color or '#6366f1').strip().lstrip('#')
        if len(hex_code) == 3:
            hex_code = ''.join([c * 2 for c in hex_code])
        if len(hex_code) != 6:
            return '99, 102, 241'
        try:
            r = int(hex_code[0:2], 16)
            g = int(hex_code[2:4], 16)
            b = int(hex_code[4:6], 16)
            return f"{r}, {g}, {b}"
        except Exception:
            return '99, 102, 241'

    @property
    def theme_color_hover(self):
        """Return a slightly darker/deeper shade of the theme color for hover/active states."""
        hex_code = (self.theme_color or '#6366f1').strip().lstrip('#')
        if len(hex_code) == 3:
            hex_code = ''.join([c * 2 for c in hex_code])
        if len(hex_code) != 6:
            return '#4f46e5'
        try:
            r = max(0, int(int(hex_code[0:2], 16) * 0.85))
            g = max(0, int(int(hex_code[2:4], 16) * 0.85))
            b = max(0, int(int(hex_code[4:6], 16) * 0.85))
            return f"#{r:02x}{g:02x}{b:02x}"
        except Exception:
            return '#4f46e5'

    @property
    def theme_color_glow(self):
        """Return CSS rgba string for soft glow / shadow effects."""
        return f"rgba({self.theme_color_rgb}, 0.35)"

    @property
    def theme_color_subtle(self):
        """Return CSS rgba string for subtle tint / hover backgrounds."""
        return f"rgba({self.theme_color_rgb}, 0.12)"






class PermissionElement(models.Model):

    CATEGORY_CHOICES = [

        ('page', 'Page / View'),

        ('button', 'Button / CTA'),

        ('item', 'Minor UI Item / Section'),

        ('api', 'API Endpoint / Action'),

    ]

    code = models.SlugField(max_length=100, unique=True, help_text="Unique permission code e.g. btn_create_room")

    name = models.CharField(max_length=150, help_text="Human readable name e.g. New Room Button")

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='button')

    description = models.TextField(blank=True, help_text="What this permission controls")

    module = models.ForeignKey('Module', on_delete=models.SET_NULL, null=True, blank=True, related_name='elements')



    def __str__(self):

        return f"{self.get_category_display()} - {self.name} ({self.code})"





class RoleElementPermission(models.Model):

    role = models.ForeignKey('Role', on_delete=models.CASCADE, related_name='element_permissions')

    element = models.ForeignKey(PermissionElement, on_delete=models.CASCADE, related_name='role_permissions')

    is_enabled = models.BooleanField(default=False)



    class Meta:

        unique_together = ('role', 'element')



    def __str__(self):

        return f"{self.role.name} -> {self.element.code}: {self.is_enabled}"





def get_or_create_student_role():

    """

    Checks if a Role with name 'Student' exists.

    If not found, creates it automatically with active status and default module permissions.

    Returns the Student Role instance.

    """

    role = Role.objects.filter(name='Student').first()

    if not role:

        role = Role.objects.create(

            name='Student',

            description='Default Student Role with access to personal dashboard and leave requests.',

            is_active=True,

            is_superadmin=False

        )

        student_module = Module.objects.filter(code='student').first()

        leave_module = Module.objects.filter(code='leave').first()

        

        if student_module:

            RolePermission.objects.get_or_create(

                role=role,

                module=student_module,

                defaults={'can_view': True}

            )

        if leave_module:

            RolePermission.objects.get_or_create(

                role=role,

                module=leave_module,

                defaults={'can_view': True, 'can_add': True, 'can_edit': True}

            )

    return role


class PasswordResetOTP(models.Model):
    """Stores hashed, short-lived mobile OTPs for self-service password reset."""

    MAX_ATTEMPTS = 5
    EXPIRY_MINUTES = 10
    RESEND_COOLDOWN_SECONDS = 60

    phone_number = models.CharField(max_length=20, db_index=True)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='password_reset_otps',
    )
    otp_hash = models.CharField(max_length=128)
    token = models.CharField(max_length=64, unique=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    is_verified = models.BooleanField(default=False)
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"PasswordResetOTP({self.phone_number}, verified={self.is_verified}, used={self.is_used})"

    def is_expired(self):
        return timezone.now() > self.expires_at

    def set_otp(self, raw_otp):
        from django.contrib.auth.hashers import make_password
        self.otp_hash = make_password(str(raw_otp))

    def check_otp(self, raw_otp):
        from django.contrib.auth.hashers import check_password
        return check_password(str(raw_otp), self.otp_hash)






