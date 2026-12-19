import logging
from decimal import Decimal
from math import ceil

import requests

from django.core.cache import cache
from django.db import transaction
from django.db.models import Case, Exists, OuterRef, Q, When
from django.utils import timezone

import config
from .models import Consultation, ConsultationMessage, ConsultationPayment, DoctorProfile
from .yookassa_payments import (
    CREATE_RETRY_WINDOW, OPEN_STATUSES, CheckoutUnavailable, PaymentVerificationError, apply_verified_state,
    check_return_platform, checkout_return_url, create_remote_order, fetch_remote_payment, finalize_authorization, verify_remote_order,
)


logger = logging.getLogger(__name__)
BUSY = Q(status='active', is_paid=True) | Q(status='payment_processing')
PAYMENT_ERRORS = (CheckoutUnavailable, PaymentVerificationError, requests.RequestException, ValueError)


def payment_clock(consultation):
    deadline = consultation.payment_expires_at
    remaining = 0
    if deadline and not consultation.is_paid and consultation.status in ('waiting_payment', 'active'):
        remaining = max(0, ceil((deadline - timezone.now()).total_seconds()))
    return {
        'payment_expires_at': deadline.isoformat() if deadline else None,
        'payment_remaining_seconds': remaining,
        'payment_expired': consultation.payment_expired,
    }


def _expire_without_order(query):
    # Recheck status and open orders in one statement. A lost response to creation
    # cannot charge the customer: an eventual authorization still needs capture.
    remote_orders = ConsultationPayment.objects.filter(
        consultation_id=OuterRef('pk'), status__in=OPEN_STATUSES, provider_payment_id__isnull=False,
    )
    return query.filter(
        ~Exists(remote_orders), is_paid=False, payment_expires_at__lte=timezone.now(),
        status__in=('waiting_payment', 'active', 'payment_processing'),
    ).update(status='cancelled', payment_expired=True)


def check_consultation_deadline(consultation):
    """Run on access. Never hold a DB lock while asking the provider."""
    if not consultation.payment_time_up():
        return
    order = consultation.payments.filter(status__in=OPEN_STATUSES, provider_payment_id__isnull=False).first()
    if order:
        refresh_consultation_payment(order)
    else:
        _expire_without_order(Consultation.objects.filter(pk=consultation.pk))
    consultation.refresh_from_db()


def reconcile_on_search():
    _expire_without_order(Consultation.objects.all())
    # Limit external work per search and prioritize an unresolved capture that
    # actually holds a doctor. A failed lookup must not block unrelated doctors.
    stale = Consultation.objects.filter(
        is_paid=False, payment_expires_at__lte=timezone.now(),
        status__in=('payment_processing', 'waiting_payment', 'active'),
        doctor__is_online=True, doctor__is_active=True,
    ).order_by(Case(When(status='payment_processing', then=0), default=1), 'payment_expires_at')
    for visit in stale[:30]:
        if not cache.add(f'consultation-recheck:{visit.pk}', True, timeout=30):
            continue
        try:
            check_consultation_deadline(visit)
        except PAYMENT_ERRORS as exc:
            logger.warning('Consultation %s awaiting payment verification (%s)', visit.pk, type(exc).__name__)
        break


class ConsultationPaymentConflict(Exception):
    pass


def doctor_can_take_consultation(doctor, consultation):
    return doctor.is_online and doctor.is_active and not Consultation.objects.filter(
        BUSY, doctor=doctor,
    ).exclude(pk=consultation.pk).exists()


def _apply_payment(order, remote):
    with transaction.atomic():
        consultation = Consultation.objects.select_for_update().get(pk=order.consultation_id)
        order = ConsultationPayment.objects.select_for_update().get(pk=order.pk)
        provider_id, state, paid_at, confirmation_url = verify_remote_order(order, remote)
        if order.status == ConsultationPayment.Status.REFUNDED:
            return order, False
        was_open = order.status in OPEN_STATUSES
        held = was_open and remote['status'] == 'waiting_for_capture'
        if held and remote.get('paid') is not True:
            raise PaymentVerificationError
        if held and not order.authorization_action:
            doctor = DoctorProfile.objects.select_for_update().get(pk=consultation.doctor_id)
        # Preserve a capture committed before the deadline, including a retry
        # after a timeout. A new authorization after the deadline is canceled.
        if was_open and order.authorization_action != 'capture' and consultation.payment_time_up():
            consultation.status = 'cancelled'
            consultation.payment_expired = True
            consultation.save(update_fields=['status', 'payment_expired'])
        if consultation.payment_expired:
            confirmation_url = ''
        if held:
            if not order.authorization_action:
                if (
                    consultation.status == 'waiting_payment' and not consultation.is_paid
                    and consultation.price_for_client == order.amount and doctor_can_take_consultation(doctor, consultation)
                ):
                    consultation.status = 'payment_processing'
                    consultation.save(update_fields=['status'])
                    order.authorization_action = 'capture'
                else:
                    order.authorization_action = 'cancel'
                order.save(update_fields=['authorization_action'])
            order = apply_verified_state(order, provider_id, state, paid_at, '')
            return order, True

        if state == ConsultationPayment.Status.SUCCEEDED and order.status != ConsultationPayment.Status.SUCCEEDED:
            if not was_open or order.authorization_action != 'capture' or consultation.status != 'payment_processing':
                raise PaymentVerificationError
            consultation.status = 'active'
            consultation.is_paid = True
            consultation.payment_method = 'yookassa'
            consultation.save(update_fields=['status', 'is_paid', 'payment_method'])
            if not consultation.messages.exists() and (consultation.initial_complaint or consultation.initial_file):
                ConsultationMessage.objects.create(
                    consultation=consultation, sender_role='client',
                    text=consultation.initial_complaint, file_attachment=consultation.initial_file,
                )
        elif state == ConsultationPayment.Status.CANCELED and was_open and order.authorization_action == 'capture':
            if consultation.status == 'payment_processing':
                consultation.payment_expired = consultation.payment_time_up()
                consultation.status = 'cancelled' if consultation.payment_expired else 'waiting_payment'
                consultation.save(update_fields=['status', 'payment_expired'])
        elif state == ConsultationPayment.Status.REFUNDED:
            if (
                consultation.status == 'active' and order.status == ConsultationPayment.Status.SUCCEEDED
            ) or (
                consultation.status == 'payment_processing' and was_open and order.authorization_action == 'capture'
            ):
                consultation.status = 'cancelled'
                consultation.is_paid = False
                consultation.save(update_fields=['status', 'is_paid'])

        order = apply_verified_state(order, provider_id, state, paid_at, '' if order.authorization_action else confirmation_url)
        return order, False


def _sync_payment(order, remote):
    order, authorize = _apply_payment(order, remote)
    if authorize:
        # The action is committed before making the network call. Retries use the same action and key.
        remote = finalize_authorization(order)
        order, _ = _apply_payment(order, remote)
    return order


def refresh_consultation_payment(order, provider_id=None):
    return _sync_payment(order, fetch_remote_payment(order, provider_id))


def _get_checkout_order(consultation, return_url):
    with transaction.atomic():
        consultation = Consultation.objects.select_for_update().get(pk=consultation.pk)
        if consultation.status not in ('waiting_payment', 'payment_processing') or consultation.is_paid:
            raise ConsultationPaymentConflict
        if consultation.status == 'waiting_payment' and consultation.payment_time_up():
            raise ConsultationPaymentConflict

        orders = consultation.payments.filter(status__in=OPEN_STATUSES)
        orders.filter(provider_payment_id__isnull=True, created_at__lte=timezone.now() - CREATE_RETRY_WINDOW).update(
            status=ConsultationPayment.Status.CANCELED,
        )
        order = orders.first()
        created = order is None
        if order is None:
            doctor = DoctorProfile.objects.select_for_update().get(pk=consultation.doctor_id)
            if consultation.status != 'waiting_payment' or not doctor_can_take_consultation(doctor, consultation):
                raise ConsultationPaymentConflict
            if not 0 < consultation.price_for_client < 100000000:
                raise CheckoutUnavailable
            order = ConsultationPayment.objects.create(
                consultation=consultation, shop_id=config.YOOKASSA_SHOP_ID, test_mode=config.YOOKASSA_TEST_MODE,
                amount=Decimal(consultation.price_for_client), return_url=return_url,
            )
        return order, created


def checkout_consultation(consultation, *, platform=None):
    return_url = checkout_return_url(platform)
    order, created = _get_checkout_order(consultation, return_url)
    if order.provider_payment_id:
        remote = fetch_remote_payment(order)
        order = _sync_payment(order, remote)
        # Only an explicit Pay click can replace a verified, expired checkout.
        # Re-lock the consultation and reuse any new order created by a concurrent click.
        if (
            order.status == ConsultationPayment.Status.CANCELED and not order.authorization_action
            and not consultation.payment_time_up()
            and (remote.get('cancellation_details') or {}).get('reason') == 'expired_on_confirmation'
        ):
            order, created = _get_checkout_order(consultation, return_url)
            if order.provider_payment_id:
                order = refresh_consultation_payment(order)
    if not order.authorization_action:
        check_return_platform(order, return_url)
    if order.provider_payment_id:
        return order, created
    if order.shop_id != config.YOOKASSA_SHOP_ID or order.test_mode != config.YOOKASSA_TEST_MODE:
        raise CheckoutUnavailable
    remote = create_remote_order(order, 'Онлайн-консультация MedAvatar', consultation_id=consultation.pk)
    return _sync_payment(order, remote), created
