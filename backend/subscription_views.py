import logging
from uuid import UUID

import requests
from django.shortcuts import get_object_or_404
from drf_yasg import openapi
from drf_yasg.utils import swagger_auto_schema
from rest_framework import serializers, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .consultation_payments import refresh_consultation_payment
from .models import ConsultationPayment, Profile, SubscriptionPayment
from .yookassa_payments import (
    CheckoutUnavailable, MaxReturnUnavailable, OPEN_STATUSES, ORDER_METADATA_KEY, PaymentPlatformConflict, PaymentVerificationError, checkout, refresh_payment,
)


logger = logging.getLogger(__name__)


class PaymentPlatformSerializer(serializers.Serializer):
    platform = serializers.ChoiceField(
        choices=['max', 'telegram', 'web'], required=False,
        help_text='Передайте max из MAX и telegram из Telegram. По умолчанию используется YOOKASSA_RETURN_URL.',
    )


class SubscriptionCheckoutSerializer(PaymentPlatformSerializer):
    trial_only = serializers.BooleanField(
        required=False, default=False,
        help_text='Передайте true при подтверждении бесплатного периода. Повтор запроса вернёт тот же результат.',
    )


class SubscriptionPaymentSerializer(serializers.ModelSerializer):
    is_trial = serializers.BooleanField(read_only=True)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    currency = serializers.ReadOnlyField(default='RUB')
    subscription_until = serializers.DateTimeField(source='profile.subscription_until', read_only=True, format='iso-8601')
    has_subscription = serializers.BooleanField(source='profile.has_subscription', read_only=True)

    class Meta:
        model = SubscriptionPayment
        fields = ['id', 'status', 'amount', 'currency', 'period_days', 'confirmation_url', 'test_mode',
                  'is_trial', 'has_subscription', 'subscription_until']


def payment_error(error):
    if isinstance(error, PaymentPlatformConflict):
        return Response({
            'code': 'payment_platform_conflict',
            'message': 'Счёт уже открыт на другой платформе. Завершите оплату там или дождитесь отмены счёта.',
        }, status=status.HTTP_409_CONFLICT)
    if isinstance(error, MaxReturnUnavailable):
        logger.warning('MAX checkout unavailable: check YOOKASSA_RETURN_URL_MAX and MAX_BOT')
        return Response({
            'code': 'payment_unavailable', 'reason': 'max_return_unavailable',
            'message': 'Не удалось определить адрес возврата в MAX. Попробуйте позже или обратитесь в поддержку.',
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(error, CheckoutUnavailable):
        logger.warning('YooKassa checkout unavailable (%s)', type(error).__name__)
        return Response({
            'code': 'payment_unavailable', 'message': 'Оплата через ЮKassa временно недоступна. Попробуйте позже.',
        }, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    response = getattr(error, 'response', None)
    logger.warning('YooKassa request failed (%s, HTTP %s)', type(error).__name__, getattr(response, 'status_code', None))
    return Response({
        'code': 'payment_provider_error',
        'message': 'ЮKassa не подтвердила статус платежа. Проверьте его повторно перед новой оплатой.',
    }, status=status.HTTP_502_BAD_GATEWAY)


class YooKassaCheckoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=['Подписка MedAvatar+'],
        operation_summary='Оформить или продлить подписку MedAvatar+',
        operation_description=(
            'При trial_available=true в профиле покажите «Первые 3 месяца бесплатно». По подтверждению '
            'отправьте {"trial_only": true}. Первый период активируется без списания, статус succeeded, '
            'is_trial=true, ссылка пустая. Обновите профиль.\n\n'
            'Для продления из MAX передайте {"platform":"max"}, из Telegram {"platform":"telegram"}. '
            'В MAX после возврата прочитайте window.WebApp.initDataUnsafe.start_param в формате payment_<UUID>. '
            'Откройте экран подписки и проверьте статус по UUID до показа подтверждения. '
            'При первом оформлении пустой POST также активирует бесплатный период. '
            'Оплаченные дни добавляются к действующему сроку или отсчитываются от оплаты после истечения.\n\n'
            'Сохраните `id` из ответа как `payment_id` и откройте `confirmation_url`, если она заполнена. '
            'ЮKassa вернёт пользователя на настроенную страницу фронта с параметром `payment_id`. '
            'Передайте его в `GET /api/subscription/payments/{payment_id}` для проверки оплаты.'
        ),
        request_body=SubscriptionCheckoutSerializer,
        responses={
            200: openapi.Response('Найден ранее созданный платёж. В ответе его текущий статус.', SubscriptionPaymentSerializer),
            201: openapi.Response('Активирован бесплатный период или создан счёт.', SubscriptionPaymentSerializer),
            409: 'trial_unavailable — уже была подписка. payment_platform_conflict — открыт счёт другой платформы.',
            401: 'Требуется действующий токен аккаунта.',
            404: 'Профиль аккаунта не найден.',
            502: '`payment_provider_error` — ошибка запроса или проверки ответа ЮKassa.',
            503: '`payment_unavailable` — создание платежа недоступно с текущими настройками.',
        },
    )
    def post(self, request):
        profile = get_object_or_404(Profile, username=request.user)
        serializer = SubscriptionCheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payment, created = checkout(profile, **serializer.validated_data)
        except (CheckoutUnavailable, PaymentPlatformConflict, PaymentVerificationError, requests.RequestException, ValueError) as error:
            return payment_error(error)
        if payment is None:
            return Response({'code': 'trial_unavailable'}, status=status.HTTP_409_CONFLICT)
        return Response(SubscriptionPaymentSerializer(payment).data, status=201 if created else 200)


class SubscriptionPaymentStatusAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=['Подписка MedAvatar+'],
        operation_summary='Проверить оплату подписки после возврата из ЮKassa',
        operation_description=(
            'Вызовите метод после возврата из ЮKassa с токеном аккаунта, создавшего платёж. '
            'Для ожидающего платежа бэкенд проверяет статус в ЮKassa, поэтому метод работает и без вебхука.\n\n'
            '- `creating` или `pending` — оплата ещё не подтверждена. Повторите запрос через несколько секунд.\n'
            '- `succeeded` — оплата подтверждена. Обновите `GET /api/profile/main` и используйте '
            '`has_subscription` и `subscription_until` для отображения подписки.\n'
            '- `canceled` или `refunded` — платёж отменён или полностью возвращён.'
        ),
        manual_parameters=[
            openapi.Parameter(
                'payment_id', openapi.IN_PATH, type=openapi.TYPE_STRING, format=openapi.FORMAT_UUID,
                required=True, description='ID из параметра `payment_id` в URL возврата или поля `id` ответа checkout.',
            ),
        ],
        responses={
            200: SubscriptionPaymentSerializer,
            401: 'Требуется действующий токен аккаунта.',
            404: 'Платёж отсутствует или принадлежит другому аккаунту.',
            502: '`payment_provider_error` — ошибка запроса или проверки ответа ЮKassa.',
            503: '`payment_unavailable` — сверка платежа недоступна с текущими настройками.',
        },
    )
    def get(self, request, payment_id):
        payment = get_object_or_404(SubscriptionPayment, pk=payment_id, profile__username=request.user)
        if payment.provider_payment_id and payment.status in OPEN_STATUSES:
            try:
                payment = refresh_payment(payment)
            except (CheckoutUnavailable, PaymentVerificationError, requests.RequestException, ValueError) as error:
                return payment_error(error)
        return Response(SubscriptionPaymentSerializer(payment).data)


class YooKassaWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    @swagger_auto_schema(
        tags=['Уведомления ЮKassa'],
        operation_summary='Принять уведомление от ЮKassa',
        operation_description=(
            'Служебный endpoint для уведомлений ЮKassa. Укажите его публичный HTTPS-адрес в разделе '
            '**Интеграция → HTTP-уведомления** магазина. Для автоматической активации подписки включите '
            '`payment.succeeded`. Для оплаты консультаций также включите `payment.waiting_for_capture`, '
            'чтобы бэкенд мог завершить двухстадийную оплату. При уведомлении сервер сверяет статус '
            'платежа напрямую в ЮKassa.'
        ),
        security=[],
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            required=['type', 'event', 'object'],
            properties={
                'type': openapi.Schema(type=openapi.TYPE_STRING, enum=['notification']),
                'event': openapi.Schema(type=openapi.TYPE_STRING, example='payment.succeeded'),
                'object': openapi.Schema(
                    type=openapi.TYPE_OBJECT,
                    description='Объект ЮKassa. Идентификатор платежа передаётся в `id`, для возврата — в `payment_id`.',
                ),
            },
        ),
        responses={
            200: 'Уведомление принято.',
            400: 'Неверный формат уведомления.',
            502: '`payment_provider_error` — ошибка запроса или проверки ответа ЮKassa.',
            503: '`payment_unavailable` — сверка платежа недоступна с текущими настройками.',
        },
    )
    def post(self, request):
        data = request.data
        if not isinstance(data, dict) or data.get('type') != 'notification':
            return Response(status=status.HTTP_400_BAD_REQUEST)
        event = data.get('event')
        if event not in ('payment.waiting_for_capture', 'payment.succeeded', 'payment.canceled', 'refund.succeeded'):
            return Response(status=status.HTTP_200_OK)
        obj = data.get('object')
        if not isinstance(obj, dict):
            return Response(status=status.HTTP_400_BAD_REQUEST)

        try:
            provider_id = UUID(obj.get('payment_id' if event == 'refund.succeeded' else 'id', ''))
        except (ValueError, TypeError, AttributeError):
            return Response(status=status.HTTP_400_BAD_REQUEST)
        order_id = None
        if event != 'refund.succeeded':
            metadata = obj.get('metadata')
            try:
                order_id = UUID(metadata.get(ORDER_METADATA_KEY, '')) if isinstance(metadata, dict) else None
            except (ValueError, TypeError, AttributeError):
                order_id = None
        order = None
        for model, refresh in ((ConsultationPayment, refresh_consultation_payment), (SubscriptionPayment, refresh_payment)):
            order = model.objects.filter(provider_payment_id=provider_id).first()
            if order is None and order_id:
                order = model.objects.filter(pk=order_id, provider_payment_id__isnull=True).first()
            if order is not None:
                break
        if order is None or getattr(order, 'is_trial', False):
            return Response(status=status.HTTP_200_OK)
        try:
            refresh(order, provider_id)
        except (CheckoutUnavailable, PaymentVerificationError, requests.RequestException, ValueError) as error:
            return payment_error(error)
        return Response(status=status.HTTP_200_OK)
