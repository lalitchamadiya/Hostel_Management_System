import logging
import os

import requests
from django.conf import settings
from django.core.exceptions import ValidationError

from hms.utils import normalize_phone_number

logger = logging.getLogger(__name__)


def build_phone_candidates(phone_str):
    """
    Normalizes an input phone number and returns (normalized_phone, candidate_set)
    to match both normalized (+91...) and legacy un-normalized DB values.
    Raises ValidationError if the phone number format is invalid.
    """
    normalized = normalize_phone_number(phone_str)
    if not normalized:
        raise ValidationError("Please enter a valid mobile number.")

    candidates = {normalized}
    if normalized.startswith('+91') and len(normalized) == 13:
        local_10 = normalized[3:]
        candidates.add(local_10)
        candidates.add(f"0{local_10}")
        candidates.add(f"91{local_10}")
    return normalized, candidates


def mask_phone_number(phone_number):
    """Returns a privacy-masked phone number like '+91 ******1562'."""
    if not phone_number:
        return ''
    s = str(phone_number).strip()
    if len(s) <= 4:
        return '*' * len(s)
    prefix = s[:3] if s.startswith('+') and len(s) > 7 else ''
    tail = s[-4:]
    masked_len = max(4, len(s) - len(prefix) - len(tail))
    return f"{prefix}{'*' * masked_len}{tail}"


def find_users_by_phone(phone_str):
    """
    Looks up active, unlocked User accounts matching the given phone number
    across UserProfile, Student, and StaffProfile.

    Returns (normalized_phone, active_users_list, has_locked_match).
    """
    from authentication.models import UserProfile
    from hms.models import StaffProfile
    from student.models import Student

    normalized, candidates = build_phone_candidates(phone_str)

    matched_users = []
    seen_ids = set()
    has_locked = False

    def _consider_user(user):
        nonlocal has_locked
        if not user or not user.is_active or user.id in seen_ids:
            return
        profile = getattr(user, 'profile', None)
        if profile and profile.is_locked:
            has_locked = True
            return
        seen_ids.add(user.id)
        matched_users.append(user)

    for up in UserProfile.objects.filter(phone__in=candidates).select_related('user', 'role'):
        _consider_user(up.user)

    for st in Student.objects.filter(phone_number__in=candidates, user__isnull=False).select_related('user'):
        _consider_user(st.user)

    for sp in StaffProfile.objects.filter(phone__in=candidates, user__isnull=False).select_related('user'):
        _consider_user(sp.user)

    return normalized, matched_users, has_locked


def send_otp_sms(phone_number, otp, system_name='Hostel Management System'):
    """
    Dispatches a password-reset OTP SMS using configured provider env vars:
      1. Twilio: TWILIO_ACCOUNT_SID + (TWILIO_AUTH_TOKEN or TWILIO_API_KEY + TWILIO_API_SECRET)
         and (TWILIO_FROM_NUMBER or TWILIO_MESSAGING_SERVICE_SID)
      2. Fast2SMS: FAST2SMS_API_KEY
      3. Custom Webhook: SMS_WEBHOOK_URL (optional SMS_WEBHOOK_AUTH_TOKEN)
      4. Dev/Demo fallback when DEBUG=True or OTP_DEMO_MODE=True

    Returns a dict: {'sent': bool, 'provider': str, 'demo_otp': str|None, 'error': str|None}
    """
    message_text = (
        f"Your {system_name} password reset OTP is {otp}. "
        "It is valid for 10 minutes. Do not share it with anyone."
    )

    twilio_sid = os.getenv('TWILIO_ACCOUNT_SID', '').strip()
    twilio_token = os.getenv('TWILIO_AUTH_TOKEN', '').strip()
    twilio_api_key = (os.getenv('TWILIO_API_KEY', '') or os.getenv('TWILIO_API_KEY_SID', '')).strip()
    twilio_api_secret = (os.getenv('TWILIO_API_SECRET', '') or os.getenv('TWILIO_API_KEY_SECRET', '')).strip()
    twilio_from = os.getenv('TWILIO_FROM_NUMBER', '').strip()
    twilio_msid = os.getenv('TWILIO_MESSAGING_SERVICE_SID', '').strip()

    twilio_auth = None
    if twilio_sid and twilio_api_key and twilio_api_secret:
        twilio_auth = (twilio_api_key, twilio_api_secret)
    elif twilio_sid and twilio_token:
        twilio_auth = (twilio_sid, twilio_token)

    if twilio_auth and (twilio_from or twilio_msid):
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            payload = {'To': phone_number, 'Body': message_text}
            if twilio_msid:
                payload['MessagingServiceSid'] = twilio_msid
            else:
                payload['From'] = twilio_from

            resp = requests.post(
                url,
                data=payload,
                auth=twilio_auth,
                timeout=10,
            )
            if 200 <= resp.status_code < 300:
                return {'sent': True, 'provider': 'twilio', 'demo_otp': None, 'error': None}
            logger.error("Twilio SMS failed (%s): %s", resp.status_code, resp.text)
            return {'sent': False, 'provider': 'twilio', 'demo_otp': None, 'error': 'Unable to send OTP via SMS right now. Please try again shortly.'}
        except Exception as exc:
            logger.exception("Twilio SMS exception: %s", exc)
            return {'sent': False, 'provider': 'twilio', 'demo_otp': None, 'error': 'Unable to reach SMS gateway. Please try again later.'}

    fast2sms_key = os.getenv('FAST2SMS_API_KEY', '').strip()
    if fast2sms_key:
        try:
            digits = ''.join(ch for ch in str(phone_number) if ch.isdigit())
            local_number = digits[-10:] if len(digits) >= 10 else digits
            resp = requests.post(
                'https://www.fast2sms.com/dev/bulkV2',
                headers={'authorization': fast2sms_key, 'Content-Type': 'application/json'},
                json={
                    'route': 'otp',
                    'variables_values': str(otp),
                    'numbers': local_number,
                },
                timeout=10,
            )
            if 200 <= resp.status_code < 300 and resp.json().get('return') is True:
                return {'sent': True, 'provider': 'fast2sms', 'demo_otp': None, 'error': None}
            logger.error("Fast2SMS failed (%s): %s", resp.status_code, resp.text)
            return {'sent': False, 'provider': 'fast2sms', 'demo_otp': None, 'error': 'Unable to send OTP via SMS right now. Please try again shortly.'}
        except Exception as exc:
            logger.exception("Fast2SMS exception: %s", exc)
            return {'sent': False, 'provider': 'fast2sms', 'demo_otp': None, 'error': 'Unable to reach SMS gateway. Please try again later.'}

    webhook_url = os.getenv('SMS_WEBHOOK_URL', '').strip()
    if webhook_url:
        try:
            headers = {'Content-Type': 'application/json'}
            webhook_token = os.getenv('SMS_WEBHOOK_AUTH_TOKEN', '').strip()
            if webhook_token:
                headers['Authorization'] = f"Bearer {webhook_token}"
            resp = requests.post(
                webhook_url,
                headers=headers,
                json={'to': phone_number, 'otp': str(otp), 'message': message_text},
                timeout=10,
            )
            if 200 <= resp.status_code < 300:
                return {'sent': True, 'provider': 'webhook', 'demo_otp': None, 'error': None}
            logger.error("SMS webhook failed (%s): %s", resp.status_code, resp.text)
            return {'sent': False, 'provider': 'webhook', 'demo_otp': None, 'error': 'Unable to send OTP via SMS right now. Please try again shortly.'}
        except Exception as exc:
            logger.exception("SMS webhook exception: %s", exc)
            return {'sent': False, 'provider': 'webhook', 'demo_otp': None, 'error': 'Unable to reach SMS gateway. Please try again later.'}

    demo_enabled = getattr(settings, 'DEBUG', False) or os.getenv('OTP_DEMO_MODE', 'False').lower() in ('true', '1', 'yes')
    logger.info("OTP generated for %s (demo_enabled=%s): %s", mask_phone_number(phone_number), demo_enabled, otp)
    if demo_enabled:
        return {'sent': True, 'provider': 'demo', 'demo_otp': str(otp), 'error': None}

    return {
        'sent': False,
        'provider': 'unconfigured',
        'demo_otp': None,
        'error': 'SMS service is not configured yet. Please contact your hostel administrator.',
    }

