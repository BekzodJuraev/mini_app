from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

import requests
from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

import config
from . import max_bot
from .models import Profile, SubscriptionPayment
from .profile_time import get_profile_timezone


YOO_API = 'https://api.yookassa.ru/v3'
ORDER_METADATA_KEY = 'medavatar_payment_id'
OPEN_STATUSES = (SubscriptionPayment.Status.CREATING, SubscriptionPayment.Status.PENDING)
CREATE_RETRY_WINDOW = timedelta(hours=23)


class CheckoutUnavailable(Exception):
    pass


class MaxReturnUnavailable(CheckoutUnavailable):
    pass


class PaymentVerificationError(Exception):
    pass


class PaymentPlatformConflict(Exception):
    """A pending provider checkout already has an immutable return URL."""


def check_return_platform(order, return_url):
    if order.status in OPEN_STATUSES and (
        (urlsplit(order.return_url).hostname == 'max.ru') != (urlsplit(return_url).hostname == 'max.ru')
    ):
        raise PaymentPlatformConflict
    return order


def _merchant_configured():
    return (
        config.YOOKASSA_SHOP_ID.isascii() and config.YOOKASSA_SHOP_ID.isdigit()
        and len(config.YOOKASSA_SHOP_ID) <= 32 and config.YOOKASSA_SECRET_KEY
        and config.YOOKASSA_SECRET_KEY.startswith('test_') == config.YOOKASSA_TEST_MODE
    )


def _https_url(value):
    url = urlsplit(value)
    if url.scheme != 'https' or not url.hostname or url.username or url.password or len(value) > 2048:
        raise ValueError('Expected a valid HTTPS URL.')
    return url


def checkout_return_url(platform=None):
    if not _merchant_configured():
        raise CheckoutUnavailable
    if platform == 'max':
        value = config.YOOKASSA_RETURN_URL_MAX
        try:
            if not value:
                username, _ = max_bot.bot_identity()
                value = f'https://max.ru/{username}?startapp=payment'
            url = _https_url(value)
            if url.hostname != 'max.ru' or not url.path.strip('/'):
                raise MaxReturnUnavailable
        except (requests.RequestException, ValueError) as error:
            raise MaxReturnUnavailable from error
        return value
    try:
        _https_url(config.YOOKASSA_RETURN_URL)
    except ValueError as error:
        raise CheckoutUnavailable from error
    return config.YOOKASSA_RETURN_URL


def _checkout_terms(platform):
    return_url = checkout_return_url(platform)
    try:
        price = Decimal(config.MEDAVATAR_PLUS_PRICE_RUB)
        if not price.is_finite() or not 0 < price <= Decimal('99999999.99') or price != price.quantize(Decimal('.01')):
            raise ValueError('Invalid MedAvatar+ price.')
    except (ValueError, InvalidOperation) as error:
        raise CheckoutUnavailable from error
    return price, return_url


def _api_request(method, path, **kwargs):
    if not _merchant_configured():
        raise CheckoutUnavailable
    response = requests.request(
        method, f'{YOO_API}{path}',
        auth=(config.YOOKASSA_SHOP_ID, config.YOOKASSA_SECRET_KEY),
        timeout=(5, 14), allow_redirects=False, **kwargs,
    )
    response.raise_for_status()
    if not 200 <= response.status_code < 300:
        raise PaymentVerificationError
    result = response.json()
    if not isinstance(result, dict):
        raise PaymentVerificationError
    return result


def _return_url(order, consultation_id=None):
    url = _https_url(order.return_url)
    if url.hostname == 'max.ru':
        # MAX forwards the startapp payload to the WebApp, not arbitrary URL parameters.
        payload = f'consultation_{consultation_id}_{order.pk}' if consultation_id else f'payment_{order.pk}'
        return urlunsplit(url._replace(query=urlencode({'startapp': payload}), fragment=''))
    query = [(key, value) for key, value in parse_qsl(url.query, keep_blank_values=True) if key != 'payment_id']
    query.append(('payment_id', str(order.pk)))
    if consultation_id:
        query = [(key, value) for key, value in query if key != 'consultation_id']
        query.append(('consultation_id', str(consultation_id)))
    return urlunsplit(url._replace(query=urlencode(query)))


def create_remote_order(order, description, *, consultation_id=None):
    data = {
        'amount': {'value': f'{order.amount:.2f}', 'currency': 'RUB'},
        'capture': consultation_id is None,
        'confirmation': {'type': 'redirect', 'return_url': _return_url(order, consultation_id)},
        'description': description,
        'metadata': {ORDER_METADATA_KEY: str(order.pk)},
    }
    if consultation_id:
        data['payment_method_data'] = {'type': 'bank_card'}
    return _api_request('POST', '/payments', json=data, headers={'Idempotence-Key': str(order.pk)})


def verify_remote_order(order, remote):
    try:
        provider_id = UUID(remote['id'])
        amount = remote['amount']
        if (
            (order.provider_payment_id and provider_id != order.provider_payment_id)
            or remote['metadata'][ORDER_METADATA_KEY] != str(order.pk)
            or str(remote['recipient']['account_id']) != order.shop_id
            or remote['test'] is not order.test_mode
            or amount['currency'] != 'RUB' or Decimal(amount['value']) != order.amount
        ):
            raise PaymentVerificationError

        state = remote['status']
        paid_at = order.paid_at
        confirmation_url = ''
        if state == 'succeeded' and remote.get('paid') is True:
            refunded = remote.get('refunded_amount')
            fully_refunded = refunded and refunded['currency'] == 'RUB' and Decimal(refunded['value']) == order.amount
            state = SubscriptionPayment.Status.REFUNDED if fully_refunded else SubscriptionPayment.Status.SUCCEEDED
            captured_at = parse_datetime(remote.get('captured_at') or '')
            paid_at = paid_at or (captured_at if captured_at and timezone.is_aware(captured_at) else timezone.now())
        elif state in ('pending', 'waiting_for_capture'):
            state = SubscriptionPayment.Status.PENDING
            confirmation_url = (remote.get('confirmation') or {}).get('confirmation_url') or order.confirmation_url
            if confirmation_url:
                _https_url(confirmation_url)
        elif state != 'canceled':
            raise PaymentVerificationError
    except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError) as error:
        raise PaymentVerificationError from error
    return provider_id, state, paid_at, confirmation_url


def apply_verified_state(order, provider_id, state, paid_at, confirmation_url):
    if order.status == SubscriptionPayment.Status.REFUNDED:
        return order
    if order.status == SubscriptionPayment.Status.CANCELED and (
        order.provider_payment_id or state == SubscriptionPayment.Status.PENDING
    ):
        return order
    if order.status == SubscriptionPayment.Status.SUCCEEDED and state not in (
        SubscriptionPayment.Status.SUCCEEDED, SubscriptionPayment.Status.REFUNDED,
    ):
        return order

    order.provider_payment_id = provider_id
    order.status = state
    order.paid_at = paid_at
    order.confirmation_url = confirmation_url
    order.save(update_fields=['provider_payment_id', 'status', 'paid_at', 'confirmation_url'])
    return order


def _update_order(order_id, remote):
    with transaction.atomic():
        order = SubscriptionPayment.objects.select_for_update().get(pk=order_id)
        return apply_verified_state(order, *verify_remote_order(order, remote))


def fetch_remote_payment(order, provider_id=None):
    if order.shop_id != config.YOOKASSA_SHOP_ID or order.test_mode != config.YOOKASSA_TEST_MODE:
        raise CheckoutUnavailable
    provider_id = provider_id or order.provider_payment_id
    remote = _api_request('GET', f'/payments/{provider_id}')
    if remote.get('id') != str(provider_id):
        raise PaymentVerificationError
    return remote


def refresh_payment(order, provider_id=None):
    return _update_order(order.pk, fetch_remote_payment(order, provider_id))


def finalize_authorization(order):
    action = order.authorization_action
    if action not in ('capture', 'cancel') or not order.provider_payment_id:
        raise PaymentVerificationError
    body = {'amount': {'value': f'{order.amount:.2f}', 'currency': 'RUB'}} if action == 'capture' else {}
    return _api_request(
        'POST', f'/payments/{order.provider_payment_id}/{action}', json=body,
        headers={'Idempotence-Key': f'{order.pk}-{action}'},
    )


def checkout(profile, *, trial_only=False, platform=None):
    with transaction.atomic():
        profile = Profile.objects.select_for_update().get(pk=profile.pk)
        if profile.trial_available:
            started = timezone.localtime(timezone=get_profile_timezone(profile))
            expires = started + relativedelta(months=3)
            return SubscriptionPayment.objects.get_or_create(
                profile=profile, trial_until__isnull=False, test_mode=config.YOOKASSA_TEST_MODE,
                defaults={
                    'shop_id': '', 'return_url': '', 'amount': Decimal('0.00'),
                    'status': SubscriptionPayment.Status.SUCCEEDED, 'paid_at': started,
                    'period_days': (expires.date() - started.date()).days, 'trial_until': expires,
                },
            )
        if trial_only:
            # A retried free confirmation must never create a paid checkout.
            trial = profile.subscription_payments.filter(
                trial_until__isnull=False, test_mode=config.YOOKASSA_TEST_MODE,
            ).first()
            return trial, False
        price, return_url = _checkout_terms(platform)
        orders = SubscriptionPayment.objects.filter(
            profile=profile, shop_id=config.YOOKASSA_SHOP_ID, test_mode=config.YOOKASSA_TEST_MODE,
        )
        # No payment URL was issued for these orders. Do not retry them beyond YooKassa's idempotency window.
        orders.filter(
            status=SubscriptionPayment.Status.CREATING, provider_payment_id__isnull=True,
            created_at__lte=timezone.now() - CREATE_RETRY_WINDOW,
        ).update(status=SubscriptionPayment.Status.CANCELED)
        order, created = orders.get_or_create(
            profile=profile, shop_id=config.YOOKASSA_SHOP_ID, test_mode=config.YOOKASSA_TEST_MODE, status__in=OPEN_STATUSES,
            defaults={'amount': price, 'return_url': return_url},
        )

    if order.provider_payment_id:
        payment = refresh_payment(order)
        return check_return_platform(payment, return_url), created
    check_return_platform(order, return_url)
    # A timed-out provider request can be retried safely only within YooKassa's idempotency window.
    if timezone.now() - order.created_at >= CREATE_RETRY_WINDOW:
        raise CheckoutUnavailable
    return _update_order(order.pk, create_remote_order(order, f'MedAvatar+ на {order.period_days} дней')), created
