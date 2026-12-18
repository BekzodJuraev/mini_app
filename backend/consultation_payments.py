from decimal import Decimal

from django.db import transaction
from django.utils import timezone

import config
from .models import Consultation, ConsultationMessage, ConsultationPayment, DoctorProfile
from .yookassa_payments import (
    CREATE_RETRY_WINDOW, OPEN_STATUSES, CheckoutUnavailable, PaymentVerificationError, apply_verified_state,
    check_return_platform, checkout_return_url, create_remote_order, fetch_remote_payment, finalize_authorization, verify_remote_order,
)


BUSY_CONSULTATION_STATUSES = ('active', 'payment_processing')


class ConsultationPaymentConflict(Exception):
    pass


def doctor_can_take_consultation(doctor, consultation):
    return doctor.is_online and doctor.is_active and not Consultation.objects.filter(
        doctor=doctor, status__in=BUSY_CONSULTATION_STATUSES,
    ).exclude(pk=consultation.pk).exists()


def _apply_payment(order, remote):
    with transaction.atomic():
        consultation = Consultation.objects.select_for_update().get(pk=order.consultation_id)
        order = ConsultationPayment.objects.select_for_update().get(pk=order.pk)
        provider_id, state, paid_at, confirmation_url = verify_remote_order(order, remote)
        if order.status == ConsultationPayment.Status.REFUNDED:
            return order, False
        was_open = order.status in OPEN_STATUSES
        if remote['status'] == 'waiting_for_capture' and was_open:
            if remote.get('paid') is not True:
                raise PaymentVerificationError
            if not order.authorization_action:
                doctor = DoctorProfile.objects.select_for_update().get(pk=consultation.doctor_id)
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
                consultation.status = 'waiting_payment'
                consultation.save(update_fields=['status'])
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
