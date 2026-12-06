from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone


def get_profile_timezone(profile):
    if profile.timezone:
        try:
            return ZoneInfo(profile.timezone)
        except (ValueError, ZoneInfoNotFoundError):
            pass
    return timezone.get_default_timezone()
