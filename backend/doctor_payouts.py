"""YooKassa card payouts. Only the first POST carries the transient widget token."""
import hashlib
import logging
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import requests
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django_q.models import Schedule

import config
from .models import DoctorProfile, DoctorWithdrawal


logger = logging.getLogger(__name__)
PAYOUTS_URL = 'https://api.yookassa.ru/v3/payouts'
REFERENCE = 'medavatar_withdrawal_id'
SYNC_FUNC = 'backend.doctor_payouts.sync_withdrawal'
PAYOUT_ID = re.compile(r'po-[a-zA-Z0-9-]{1,61}')
MIN_RUB = 5
MAX_RUB = 500_000


class PayoutUnavailable(Exception):
    pass


class InsufficientBalance(Exception):
    pass


class RequestConflict(Exception):
    pass


def configured():
    return bool(
        re.fullmatch(r'[0-9]{1,32}', config.AGENT_ID)
        and config.SECRET_KEY_WITHDRAW
        and config.SECRET_KEY_WITHDRAW.startswith('test_') == config.YOOKASSA_PAYOUT_TEST_MODE
    )


def _job_name(pk):
    return f'doctor-withdraw-{pk}'


@transaction.atomic
def _reserve(doctor, amount, request_id, digest):
    # Lock the ledger before reading the request key, including on SQLite.
    locked = DoctorProfile.objects.filter(
        pk=doctor.pk, is_active=True, telegram_id=doctor.telegram_id, id_platform=doctor.id_platform,
    )
    if not locked.update(reserved_balance=F('reserved_balance')):
        raise PayoutUnavailable
    previous = DoctorWithdrawal.objects.filter(doctor=doctor, request_id=request_id).first()
    if previous:
        if previous.amount != amount or previous.token_digest != digest:
            raise RequestConflict
        return previous, False
    if not configured():
        raise PayoutUnavailable
    if not locked.filter(balance__gte=F('reserved_balance') + amount).update(
        reserved_balance=F('reserved_balance') + amount,
    ):
        raise InsufficientBalance
    order = DoctorWithdrawal.objects.create(
        doctor=doctor, amount=amount, request_id=request_id, operation_id=uuid.uuid4(),
        status='processing', token_digest=digest, agent_id=config.AGENT_ID,
        test_mode=config.YOOKASSA_PAYOUT_TEST_MODE,
    )
    Schedule.objects.create(
        name=_job_name(order.pk), func=SYNC_FUNC, args=str(order.pk), schedule_type=Schedule.MINUTES,
        minutes=2, repeats=-1, next_run=timezone.now() + timedelta(minutes=2),
    )
    return order, True


def _request(order, method, path='', **kwargs):
    if not configured() or order.agent_id != config.AGENT_ID or order.test_mode != config.YOOKASSA_PAYOUT_TEST_MODE:
        raise PayoutUnavailable
    return requests.request(
        method, PAYOUTS_URL + path, auth=(config.AGENT_ID, config.SECRET_KEY_WITHDRAW),
        timeout=(5, 15), allow_redirects=False, **kwargs,
    )


def _read(response):
    if not 200 <= response.status_code < 300:
        raise PayoutUnavailable
    data = response.json()
    if not isinstance(data, dict):
        raise PayoutUnavailable
    return data


@transaction.atomic
def _apply(order, status, *, payout_id=None, last4='', reason=''):
    # A webhook, a status read and the worker may all see the same terminal result.
    pending = DoctorWithdrawal.objects.filter(pk=order.pk, status='processing')
    if payout_id:
        pending = pending.filter(Q(payout_id=payout_id) | Q(payout_id__isnull=True))
    else:
        pending = pending.filter(payout_id__isnull=True)
    fields = {'payout_id': payout_id, 'status': status, 'failure_reason': reason}
    if last4:
        fields['card_number'] = last4
    if status != 'processing':
        fields['finished_at'] = timezone.now()
    if pending.update(**fields) and status != 'processing':
        changes = {'reserved_balance': F('reserved_balance') - order.amount}
        if status == 'approved':
            changes['balance'] = F('balance') - order.amount
        if not DoctorProfile.objects.filter(pk=order.doctor_id, reserved_balance__gte=order.amount).update(**changes):
            raise RuntimeError('Payout reservation is missing')
        Schedule.objects.filter(name=_job_name(order.pk), func=SYNC_FUNC).delete()
    order.refresh_from_db()
    return order


def _verify(order, data, expected_id=None):
    payout_id = data.get('id')
    amount = data.get('amount')
    metadata = data.get('metadata')
    destination = data.get('payout_destination') or {}
    status = {'pending': 'processing', 'succeeded': 'approved', 'canceled': 'rejected'}.get(data.get('status'))
    if (
        not status or not isinstance(payout_id, str) or not PAYOUT_ID.fullmatch(payout_id)
        or (expected_id and payout_id != expected_id)
        or (order.payout_id and payout_id != order.payout_id)
        or data.get('test') is not order.test_mode
        or not isinstance(metadata, dict) or metadata.get(REFERENCE) != str(order.operation_id)
        or not isinstance(amount, dict) or amount.get('currency') != 'RUB'
        or Decimal(str(amount.get('value'))) != order.amount
        or not isinstance(destination, dict)
        or (destination.get('type') != 'bank_card' and not (status == 'rejected' and not destination))
    ):
        raise PayoutUnavailable
    card = destination.get('card') or {}
    last4 = card.get('last4', '') if isinstance(card, dict) else ''
    if not isinstance(last4, str) or (last4 and not re.fullmatch('[0-9]{4}', last4)):
        raise PayoutUnavailable
    cancel = data.get('cancellation_details') or {}
    reason = cancel.get('reason') if isinstance(cancel, dict) else None
    if not isinstance(reason, str) or not re.fullmatch('[a-z_]{1,80}', reason):
        reason = 'canceled'
    return _apply(order, status, payout_id=payout_id, last4=last4, reason=reason if status == 'rejected' else '')


UNCERTAIN = (requests.RequestException, PayoutUnavailable, InvalidOperation, ValueError, TypeError)


def start_withdrawal(doctor, amount, request_id, payout_token):
    digest = hashlib.sha256(payout_token.encode()).hexdigest()
    order, created = _reserve(doctor, amount, request_id, digest)
    if not created:
        return order, False
    try:
        response = _request(order, 'POST', headers={'Idempotence-Key': str(order.operation_id)}, json={
            'amount': {'value': f'{order.amount}.00', 'currency': 'RUB'},
            'description': f'MedAvatar. Выплата врачу №{order.pk}',
            'payout_token': payout_token,
            'metadata': {REFERENCE: str(order.operation_id)},
        })
        # A definitive validation/auth rejection has no payout. A timeout or 5xx might have one.
        if response.status_code in (400, 401, 403, 404, 405, 415, 422, 429):
            error = response.json()
            if isinstance(error, dict) and error.get('type') == 'error' and not error.get('status'):
                logger.warning('Rejected payout request %s, HTTP %s', order.pk, response.status_code)
                return _apply(order, 'rejected', reason='request_rejected'), True
        return _verify(order, _read(response)), True
    except requests.ConnectTimeout:
        # No connection was established and the create request never left the client.
        return _apply(order, 'rejected', reason='connect_timeout'), True
    except UNCERTAIN as exc:
        logger.warning('Payout %s awaiting reconciliation (%s)', order.pk, type(exc).__name__)
        order.refresh_from_db()
        return order, True


def refresh_withdrawal(order, provider_id=None):
    if not order.operation_id or order.status != 'processing':
        return order
    payout_id = order.payout_id or provider_id
    if payout_id:
        if not PAYOUT_ID.fullmatch(payout_id):
            raise PayoutUnavailable
        data = _read(_request(order, 'GET', '/' + payout_id))
    else:
        # Recover a lost create response without resending the token or creating a second payout.
        result = _read(_request(order, 'GET', '/search', params={
            f'metadata[{REFERENCE}]': str(order.operation_id),
        }))
        items = result.get('items')
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            raise PayoutUnavailable
        data = items[0]
    return _verify(order, data, payout_id)


def sync_withdrawal(pk):
    order = DoctorWithdrawal.objects.filter(pk=pk, operation_id__isnull=False, status='processing').first()
    if not order:
        Schedule.objects.filter(name=_job_name(pk), func=SYNC_FUNC).delete()
        return
    try:
        refresh_withdrawal(order)
    except UNCERTAIN as exc:
        logger.warning('Payout %s still unverified (%s)', pk, type(exc).__name__)
