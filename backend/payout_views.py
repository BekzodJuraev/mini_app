import uuid

from django.shortcuts import get_object_or_404
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

import config
from . import doctor_payouts as payouts
from .max_bot import verified_webapp_id
from .models import DoctorProfile, DoctorWithdrawal
from .serializers import (
    DoctorWithdrawCreateSerializer, DoctorWithdrawalListSerializer, DoctorWithdrawalDetailSerializer,
    DoctorWithdrawalHistorySerializer, DoctorWithdrawalResultSerializer,
)


def _test_doctor_id():
    doctor_id = config.PAYOUT_TEST_DOCTOR_ID
    if doctor_id.isdecimal() and config.YOOKASSA_PAYOUT_TEST_MODE and payouts.configured():
        return doctor_id
    return None


AUTH = openapi.Parameter(
    'Authorization', openapi.IN_HEADER, required=not _test_doctor_id(), type=openapi.TYPE_STRING,
    description='Telegram <window.Telegram.WebApp.initData> или MAX <window.WebApp.initData>. '
                'Передайте исходную подписанную строку. В карточке врача укажите платформу и её ID.',
)
DOC = dict(tags=['Врач: выплаты ЮKassa'], security=[], manual_parameters=[AUTH])
if _test_doctor_id():
    DOC['manual_parameters'].append(openapi.Parameter(
        'telegram_id', openapi.IN_QUERY, type=openapi.TYPE_STRING,
        description='Только для тестового врача из PAYOUT_TEST_DOCTOR_ID. Оставьте Authorization пустым.',
    ))


def _doctor(request):
    authorization = request.headers.get('Authorization', '')
    if not authorization:
        test_id = _test_doctor_id()
        if test_id and request.query_params.getlist('telegram_id') == [test_id]:
            doctor = DoctorProfile.objects.filter(telegram_id=test_id, is_active=True).first()
            if doctor:
                return doctor
    platform, _, raw = authorization.partition(' ')
    platform = platform.lower()
    token = {'telegram': config.API_TOKEN, 'max': config.MAX_BOT}.get(platform)
    if not token or not raw or len(raw) > 16384:
        raise PermissionDenied('Откройте кабинет врача в Telegram или MAX.')
    try:
        user_id = verified_webapp_id(raw, token)
    except (KeyError, ValueError):
        raise PermissionDenied('Данные запуска недействительны. Переоткройте приложение.') from None
    doctor = DoctorProfile.objects.filter(
        telegram_id=str(user_id), id_platform=platform, is_active=True,
    ).first()
    if not doctor:
        raise PermissionDenied('Проверьте платформу и ID в карточке врача.')
    return doctor


def _balances(doctor):
    doctor.refresh_from_db(fields=['balance', 'reserved_balance'])
    return {
        'balance': doctor.balance, 'reserved_balance': doctor.reserved_balance,
        'available_balance': doctor.available_balance,
    }


class PrivatePayoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.doctor = _doctor(request)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'private, no-store'
        return response


class DoctorWithdrawalAPIView(PrivatePayoutView):
    @swagger_auto_schema(
        **DOC, operation_summary='Баланс, история и идентификатор для виджета выплат',
        operation_description='Используйте account_id для PayoutsData с type=payout. '
                              'Сумма, которую можно вывести сейчас, указана в available_balance.',
        responses={200: DoctorWithdrawalHistorySerializer, 403: 'Не подтверждён врач или платформа.'},
    )
    def get(self, request):
        return Response({
            **_balances(self.doctor),
            'account_id': config.AGENT_ID if payouts.configured() else None,
            'test_mode': config.YOOKASSA_PAYOUT_TEST_MODE,
            'withdrawals': DoctorWithdrawalListSerializer(self.doctor.withdrawals.all(), many=True).data,
        })

    @swagger_auto_schema(
        **DOC, operation_summary='Подтвердить выплату по токену виджета',
        operation_description='Передавайте payout_token только после подтверждения врачом. '
                              'Один request_id на одну операцию, включая повторы при потере связи. '
                              'Успех только при transaction.status=approved. При processing запрашивайте детали по id.',
        request_body=DoctorWithdrawCreateSerializer,
        responses={
            200: DoctorWithdrawalResultSerializer, 201: DoctorWithdrawalResultSerializer,
            202: DoctorWithdrawalResultSerializer, 400: 'Ошибка данных.', 403: 'Врач не подтверждён.',
            409: 'Недостаточно средств или request_id использован для другой операции.',
            422: DoctorWithdrawalResultSerializer, 503: 'Шлюз выплат не настроен.',
        },
    )
    def post(self, request):
        serializer = DoctorWithdrawCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            order, created = payouts.start_withdrawal(self.doctor, **serializer.validated_data)
        except payouts.InsufficientBalance:
            return Response({'code': 'insufficient_funds', 'message': 'Недостаточно доступных средств.',
                             **_balances(self.doctor)}, status=409)
        except payouts.RequestConflict:
            return Response({'code': 'request_conflict', 'message': 'Этот request_id уже использован.'}, status=409)
        except payouts.PayoutUnavailable:
            return Response({'code': 'payout_unavailable', 'message': 'Выплаты временно недоступны.'}, status=503)
        code, message = {
            'approved': (201 if created else 200, 'Выплата выполнена.'),
            'processing': (202, 'Выплата обрабатывается. Сумма зарезервирована.'),
            'rejected': (422, 'Выплата отклонена. Сумма снова доступна.'),
        }[order.status]
        return Response({
            'message': message, **_balances(self.doctor),
            'transaction': DoctorWithdrawalDetailSerializer(order).data,
        }, status=code)


class DoctorWithdrawalDetailAPIView(PrivatePayoutView):
    @swagger_auto_schema(
        **DOC, operation_summary='Проверить статус выплаты и получить детали',
        operation_description='processing — сумма зарезервирована, approved — списана, rejected — резерв снят. '
                              'После изменения статуса обновите баланс через GET /api/doctor/withdraw.',
        responses={200: DoctorWithdrawalDetailSerializer, 404: 'Выплата не найдена.'},
    )
    def get(self, request, withdrawal_id):
        order = get_object_or_404(self.doctor.withdrawals, pk=withdrawal_id)
        if order.operation_id and order.status == 'processing':
            payouts.sync_withdrawal(order.pk)
            order.refresh_from_db()
        return Response(DoctorWithdrawalDetailSerializer(order).data)


class PayoutWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    @swagger_auto_schema(auto_schema=None)
    def post(self, request):
        # Notification contents only identify the operation. Trust only a fresh authenticated GET.
        body = request.data
        if not isinstance(body, dict) or body.get('event') not in ('payout.succeeded', 'payout.canceled'):
            return Response(status=200)
        obj = body.get('object')
        if not isinstance(obj, dict):
            return Response(status=400)
        payout_id = obj.get('id')
        if not isinstance(payout_id, str) or not payouts.PAYOUT_ID.fullmatch(payout_id):
            return Response(status=400)
        pending = DoctorWithdrawal.objects.filter(status='processing', operation_id__isnull=False)
        order = pending.filter(payout_id=payout_id).first()
        if not order and isinstance(obj.get('metadata'), dict):
            try:
                ref = uuid.UUID(str(obj['metadata'].get(payouts.REFERENCE)))
            except ValueError:
                return Response(status=200)
            order = pending.filter(operation_id=ref, payout_id__isnull=True).first()
        if order:
            try:
                payouts.refresh_withdrawal(order, provider_id=payout_id)
            except payouts.UNCERTAIN:
                return Response(status=503)
            if order.status == 'processing':
                return Response(status=503)
        return Response(status=200)
