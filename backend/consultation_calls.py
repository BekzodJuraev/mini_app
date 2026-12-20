"""Shared server clock for both participants of a consultation."""
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import APIException

from .models import Consultation, ConsultationCall, ConsultationMessage


class CallConflict(APIException):
    status_code = 409
    default_detail = {
        'code': 'call_conflict',
        'message': 'Состояние звонка изменилось. Обновите чат.',
    }


def _iso(value):
    return value.isoformat() if value else None


def _snapshot(call, now):
    return {
        'call_id': call.pk if call else None,
        'call_offered_at': _iso(call.offered_at) if call else None,
        'call_accepted_at': _iso(call.accepted_at) if call else None,
        'call_started_at': _iso(call.started_at) if call else None,
        'call_ended_at': _iso(call.ended_at) if call else None,
        'call_duration_seconds': call.duration_seconds(now) if call else 0,
    }


def call_state(consultation, *, history=False):
    calls = list(consultation.calls.all()) if history else list(consultation.calls.order_by('-id')[:1])
    now = timezone.now()
    latest = calls[-1] if calls else None
    state = latest.status if latest else consultation.call_status
    payload = {
        'server_time': _iso(now),
        'call_status': state,
        'call_offered': state == 'offered',
        **_snapshot(latest, now),
    }
    if history:
        payload['call_history'] = [
            {'call_status': item.status, **_snapshot(item, now)} for item in calls
        ]
    return payload


def _set_status(consultation, call):
    consultation.call_status = call.status
    consultation.call_offered = call.status == 'offered'
    consultation.save(update_fields=['call_status', 'call_offered'])


@transaction.atomic
def change_call(consultation, action, call_id=None):
    # Take the write lock before reading the current attempt, also on SQLite.
    locked = Consultation.objects.filter(
        pk=consultation.pk, doctor_id=consultation.doctor_id, client_id=consultation.client_id,
    ).update(call_offered=F('call_offered'))
    if not locked:
        raise CallConflict()
    consultation.refresh_from_db()
    call = consultation.calls.order_by('-id').first()
    if call_id is not None and (not call or call.pk != call_id):
        raise CallConflict()
    if call and call.ended_at and (action == 'end' or (action == 'decline' and call.declined)):
        return call_state(consultation)
    if consultation.status != 'active' or not consultation.is_paid:
        raise CallConflict()

    now = timezone.now()
    if not call and consultation.call_status in ('offered', 'accepted'):
        # A call already in progress at deployment has no known start time.
        call = ConsultationCall.objects.create(
            consultation=consultation, offered_at=now,
            accepted_at=now if consultation.call_status == 'accepted' else None,
        )

    if action == 'offer':
        if call and not call.ended_at:
            # A retry must not reset the clock or post a duplicate invitation.
            return call_state(consultation)
        consultation.start_timer_if_needed()
        call = ConsultationCall.objects.create(consultation=consultation, offered_at=now)
        ConsultationMessage.objects.create(
            consultation=consultation, sender_role='system',
            text=f'{consultation.doctor.full_name} предлагает вам: Аудио звонок',
        )
    elif not call or call.ended_at:
        raise CallConflict()
    elif action == 'accept':
        if not call.accepted_at:
            call.accepted_at = now
            call.save(update_fields=['accepted_at'])
    elif action == 'connected':
        if not call.accepted_at or call_id is None:
            raise CallConflict()
        if not call.started_at:
            call.started_at = now
            call.save(update_fields=['started_at'])
    elif action in ('end', 'decline'):
        if action == 'decline':
            if call.accepted_at:
                raise CallConflict()
            call.declined = True
            ConsultationMessage.objects.create(
                consultation=consultation, sender_role='system', text='Пациент отклонил аудиозвонок.',
            )
        call.ended_at = now
        call.save(update_fields=['ended_at', 'declined'])
    else:
        raise CallConflict()
    _set_status(consultation, call)
    return call_state(consultation)


def close_consultation_call(consultation):
    """Called in the same transaction that sets completed_at and credits the doctor."""
    if consultation.call_status in ('offered', 'accepted'):
        consultation.calls.filter(ended_at__isnull=True).update(ended_at=consultation.completed_at)
        consultation.call_status = 'ended'
        consultation.call_offered = False
        consultation.save(update_fields=['call_status', 'call_offered'])
