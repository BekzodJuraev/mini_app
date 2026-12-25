from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from PIL import Image
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Consultation, ConsultationPayment, DoctorProfile, Profile


@patch.multiple(
    'config', YOOKASSA_SHOP_ID='12345', YOOKASSA_SECRET_KEY='test_fixture_key',
    YOOKASSA_RETURN_URL='https://app.example.com/return', YOOKASSA_TEST_MODE=True,
)
@patch('backend.yookassa_payments.requests.request')
class ConsultationPaymentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='patient-pay-test')
        self.profile = Profile.objects.bulk_create([Profile(username=self.user)])[0]
        self.doctor = DoctorProfile.objects.create(
            telegram_id='123', full_name='Тестовый врач', specialization='Терапевт', is_online=True, is_active=True,
            consultation_price=450,
        )
        self.consultation = Consultation.objects.create(
            doctor=self.doctor, client=self.profile, status='waiting_payment', is_paid=False,
            price_for_client=450, initial_complaint='Приватная жалоба',
        )
        DoctorProfile.objects.filter(pk=self.doctor.pk).update(consultation_price=650)
        self.client = APIClient()
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        self.url = f'/api/client/consultations/{self.consultation.pk}/pay'
        self.chat = f'/api/client/consultations/{self.consultation.pk}/chat'
        self.provider_id = uuid4()

    def reply(self, order_id, state='pending', **extra):
        response = Mock(status_code=200)
        response.json.return_value = {
            'id': str(self.provider_id), 'status': state, 'paid': state in ('waiting_for_capture', 'succeeded'),
            'recipient': {'account_id': '12345'}, 'test': True,
            'amount': {'value': '450.00', 'currency': 'RUB'},
            'metadata': {'medavatar_payment_id': str(order_id)},
            'confirmation': {'confirmation_url': 'https://yoomoney.ru/checkout/example'},
            **extra,
        }
        return response

    def open_checkout(self, api):
        api.side_effect = lambda *_args, **kwargs: self.reply(kwargs['json']['metadata']['medavatar_payment_id'])
        response = self.client.post(self.url, {'is_paid': True, 'amount': '1.00'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['payment_status'], 'pending')
        self.assertFalse(response.data['is_paid'])
        self.assertIsNone(response.data['room_name'])
        self.assertEqual(response.data['next_action'], 'open_payment')
        self.assertFalse(response.data['is_chat_active'])
        self.assertEqual(response.data['confirmation_url'], 'https://yoomoney.ru/checkout/example')
        restore = self.client.get(self.chat)
        self.assertEqual(restore.status_code, 409)
        self.assertEqual(restore.data['next_action'], 'open_payment')
        self.assertEqual(restore.data['confirmation_url'], response.data['confirmation_url'])
        self.assertEqual(restore.data['doctor']['full_name'], self.doctor.full_name)
        self.assertEqual(APIClient().get(f'/api/doctor/chat/{self.consultation.pk}?telegram_id=123').status_code, 409)
        return ConsultationPayment.objects.get()

    def notify(self, event, **obj):
        return APIClient().post('/api/subscription/yookassa/webhook', {
            'type': 'notification', 'event': event, 'object': {'id': str(self.provider_id), **obj},
        }, format='json')

    def test_creates_two_stage_payment_at_order_price_and_reuses_it(self, api):
        order = self.open_checkout(api)
        request = api.call_args.kwargs['json']
        self.assertEqual(request['amount'], {'value': '450.00', 'currency': 'RUB'})
        self.assertFalse(request['capture'])
        self.assertNotIn(self.consultation.initial_complaint, str(request))
        self.assertIn(f'consultation_id={self.consultation.pk}', request['confirmation']['return_url'])

        api.side_effect = None
        api.return_value = self.reply(order.pk)
        response = self.client.post(self.url)
        self.assertEqual(response.data['payment_id'], str(order.pk))
        self.assertEqual(api.call_args.args[0], 'GET')
        self.assertEqual(ConsultationPayment.objects.count(), 1)

    def expire(self):
        Consultation.objects.filter(pk=self.consultation.pk).update(payment_expires_at=timezone.now() - timedelta(seconds=1))

    def assert_expired(self, result, code=409):
        self.assertEqual(result.status_code, code)
        self.assertTrue(result.data['payment_expired'])
        self.assertEqual(result.data['code'], 'consultation_expired')
        self.assertEqual(result.data['next_action'], 'new_consultation')
        self.assertEqual(result.data['payment_remaining_seconds'], 0)
        self.assertEqual(result.data['status'], 'cancelled')
        self.assertFalse(result.data['confirmation_url'])
        self.assertFalse(result.data['is_chat_active'])

    def test_completed_visit_ignores_obsolete_pending_checkout(self, api):
        self.open_checkout(api)
        api.reset_mock()
        Consultation.objects.filter(pk=self.consultation.pk).update(
            status='completed', is_paid=True, completed_at=timezone.now(),
        )
        result = self.client.get(self.url)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.data['is_paid'])
        self.assertEqual(result.data['status'], 'completed')
        self.assertEqual(result.data['next_action'], 'open_result')
        self.assertFalse(result.data['is_chat_active'])
        self.assertFalse(result.data['confirmation_url'])
        self.assertIsNone(result.data['payment_status'])
        api.assert_not_called()

    def test_payment_after_doctor_completion_shows_result(self, api):
        order = self.open_checkout(api)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'succeeded')]
        self.assertEqual(self.client.get(self.url).data['next_action'], 'open_chat')
        complete = f'/api/doctor/competechat/{self.consultation.pk}?telegram_id=123'
        self.assertEqual(APIClient().post(complete, {'doctor_conclusion': 'Тест'}).status_code, 200)
        api.reset_mock()
        for _ in range(2):
            result = self.client.get(self.url)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data['status'], 'completed')
            self.assertIs(result.data['is_paid'], True)
            self.assertEqual(result.data['next_action'], 'open_result')
            self.assertEqual(result.data['payment_status'], 'succeeded')
            self.assertEqual(result.data['payment_id'], str(order.pk))
            self.assertFalse(result.data['confirmation_url'])
        api.assert_not_called()

    def test_doctor_preview_reused_across_endpoints_and_changes_on_replacement(self, api):
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            original = BytesIO()
            Image.effect_noise((1600, 1200), 48).convert('RGB').save(original, 'JPEG', quality=95)
            self.doctor.photo.save('portrait.jpg', ContentFile(original.getvalue()))
            Consultation.objects.filter(pk=self.consultation.pk).update(status='active', is_paid=True)
            cabinet = '/api/doctor/cabinet?telegram_id=123'
            url = APIClient().get(cabinet).data['photo']
            self.assertTrue(url.startswith('http://testserver/media/doctors/previews/'))
            preview = Path(root, urlparse(url).path.removeprefix('/media/'))
            self.assertLess(preview.stat().st_size, len(original.getvalue()))
            self.assertEqual(Path(self.doctor.photo.path).read_bytes(), original.getvalue())
            with Image.open(preview) as image:
                self.assertEqual(image.format, 'WEBP')
                self.assertEqual(image.size, (384, 288))
            with patch('backend.doctor_photos.Image.open', side_effect=AssertionError('thumbnail cache missed')):
                for path in (self.chat, self.url, self.chat.replace('/chat', '/livekit-token')):
                    with patch('backend.views.generate_livekit_token', return_value='test'):
                        self.assertEqual(self.client.get(path).data['doctor']['photo'], url)
            self.doctor.photo.save('new.jpg', ContentFile(original.getvalue()))
            self.assertNotEqual(self.client.get(self.chat).data['doctor']['photo'], url)
            api.assert_not_called()

    def test_exact_deadline_and_reentry_without_any_checkout(self, api):
        deadline = self.consultation.created_at + timedelta(minutes=10)
        self.assertEqual(self.consultation.payment_expires_at, deadline)
        with patch('django.utils.timezone.now', return_value=deadline - timedelta(milliseconds=1)):
            info = self.client.get(self.url).data
            self.assertEqual(info['payment_remaining_seconds'], 1)
            self.assertFalse(info['payment_expired'])
        with patch('django.utils.timezone.now', return_value=deadline):
            self.assert_expired(self.client.post(self.url))
            self.assert_expired(self.client.get(self.url), 200)
            self.assert_expired(self.client.get(self.chat))
            self.assert_expired(self.client.post(self.chat, {'text': 'test'}))
            self.assert_expired(APIClient().get(f'/api/doctor/chat/{self.consultation.pk}?telegram_id=123'))
        self.assertFalse(ConsultationPayment.objects.exists())
        api.assert_not_called()

    def test_pending_checkout_expires_without_new_link_and_late_hold_is_canceled(self, api):
        order = self.open_checkout(api)
        self.expire()
        api.reset_mock()
        api.side_effect = [self.reply(order.pk)]
        self.assert_expired(self.client.get(self.chat))
        self.assert_expired(self.client.post(self.url))
        api.assert_called_once()
        self.assertEqual(api.call_args.args[0], 'GET')
        order.refresh_from_db()
        self.assertFalse(order.confirmation_url)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'canceled')]
        self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 200)
        self.assertTrue(api.call_args.args[1].endswith('/cancel'))
        self.assert_expired(self.client.get(self.url), 200)
        self.assertFalse(self.consultation.messages.exists())

    def test_late_webhook_without_any_intervening_api_request_cancels_instead_of_capturing(self, api):
        order = self.open_checkout(api)
        self.expire()
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'canceled')]
        self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 200)
        self.assertTrue(api.call_args.args[1].endswith('/cancel'))
        self.assert_expired(self.client.get(self.url), 200)

    def test_slow_invoice_creation_must_not_return_a_link_past_deadline(self, api):
        def slow_create(*args, **kwargs):
            self.expire()
            return self.reply(kwargs['json']['metadata']['medavatar_payment_id'])
        api.side_effect = slow_create
        self.assert_expired(self.client.post(self.url))
        self.assertEqual(ConsultationPayment.objects.count(), 1)

    def test_timeout_before_deadline_then_verified_success_after_deadline(self, api):
        order = self.open_checkout(api)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), requests.Timeout()]
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 502)
        self.expire()
        api.side_effect = [requests.Timeout()]
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.client.get(self.url).status_code, 502)
        self.consultation.refresh_from_db()
        self.assertEqual(self.consultation.status, 'payment_processing')
        api.side_effect = [self.reply(order.pk, 'succeeded')]
        result = self.client.get(self.url)
        self.assertTrue(result.data['is_paid'])
        self.assertFalse(result.data['payment_expired'])
        self.assertEqual(result.data['next_action'], 'open_chat')
        self.assertEqual(self.client.get(self.chat).status_code, 200)
        self.assertEqual(self.consultation.messages.count(), 1)

    @patch('backend.doctor_search.openai.ChatCompletion.create')
    def test_second_patient_can_find_unpaid_doctor_and_search_closes_stale_visit(self, generate, api):
        generate.return_value = {'choices': [{'message': {'content': '{"suitable_doctor_ids": [%s]}' % self.doctor.pk}}]}
        patient = User.objects.create(username='second-patient')
        Profile.objects.bulk_create([Profile(username=patient)])
        second = APIClient()
        second.force_authenticate(patient)
        for expired in (False, True):
            if expired:
                self.expire()
            result = second.post('/api/client/consultations/create', {'complaint': 'Терапевт'}, format='multipart')
            self.assertEqual(result.status_code, 201)
            self.assertEqual(result.data['doctor']['id'], self.doctor.pk)
            self.assertEqual(result.data['payment_remaining_seconds'], 600)
            self.assertFalse(result.data['payment_expired'])
            self.consultation.refresh_from_db()
            self.assertEqual(self.consultation.payment_expired, expired)
        api.assert_not_called()

    @patch('backend.doctor_search.openai.ChatCompletion.create')
    def test_search_releases_doctor_after_verified_failed_capture(self, generate, api):
        from django.core.cache import cache
        cache.delete(f'consultation-recheck:{self.consultation.pk}')
        order = self.open_checkout(api)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), requests.Timeout()]
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 502)
        self.expire()
        api.side_effect = [self.reply(order.pk, 'canceled')]
        generate.return_value = {'choices': [{'message': {'content': '{"suitable_doctor_ids": [%s]}' % self.doctor.pk}}]}
        result = self.client.post('/api/client/consultations/create', {'complaint': 'Терапевт'}, format='multipart')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['doctor']['id'], self.doctor.pk)
        self.assert_expired(self.client.get(self.url), 200)

    @patch('config.YOOKASSA_RETURN_URL_MAX', 'https://max.ru/test_bot?startapp=payment')
    def test_max_consultation_return_includes_consultation_and_order(self, api):
        api.side_effect = lambda *_args, **kwargs: self.reply(kwargs['json']['metadata']['medavatar_payment_id'])
        response = self.client.post(self.url, {'platform': 'max'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(api.call_args.kwargs['json']['confirmation']['return_url'],
                         f'https://max.ru/test_bot?startapp=consultation_{self.consultation.pk}_{response.data["payment_id"]}')
        self.assertEqual(response.data['next_action'], 'open_payment')

    @patch('config.YOOKASSA_RETURN_URL_MAX', '')
    @patch('backend.max_bot.bot_identity', return_value=('app_bot', 555))
    def test_max_uses_current_bot_for_500_ruble_checkout_without_configured_return(self, identity, api):
        Consultation.objects.filter(pk=self.consultation.pk).update(price_for_client=500)
        api.side_effect = lambda *_args, **kwargs: self.reply(
            kwargs['json']['metadata']['medavatar_payment_id'], amount={'value': '500.00', 'currency': 'RUB'},
        )
        result = self.client.post(self.url, {'platform': 'max'}, format='json')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['next_action'], 'open_payment')
        self.assertTrue(result.data['confirmation_url'])
        data = api.call_args.kwargs['json']
        self.assertEqual(data['amount']['value'], '500.00')
        self.assertFalse(data['capture'])
        self.assertEqual(data['confirmation']['return_url'],
                         f'https://max.ru/app_bot?startapp=consultation_{self.consultation.pk}_{result.data["payment_id"]}')

    @patch('config.YOOKASSA_RETURN_URL_MAX', '')
    @patch('backend.max_bot.bot_identity', side_effect=requests.Timeout)
    def test_no_max_address_does_not_send_user_to_telegram(self, identity, api):
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            result = self.client.post(self.url, {'platform': 'max'}, format='json')
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.data['reason'], 'max_return_unavailable')
        self.assertIn('MAX', result.data['message'])
        api.assert_not_called()
        self.assertFalse(ConsultationPayment.objects.exists())

    @patch('config.YOOKASSA_RETURN_URL_MAX', 'https://max.ru/app_bot')
    def test_expired_checkout_replaced_on_explicit_click_only(self, api):
        old = self.open_checkout(api)
        new_id = uuid4()
        def provider(method, url, **kwargs):
            if method == 'GET':
                return self.reply(old.pk, 'canceled', cancellation_details={'reason': 'expired_on_confirmation'})
            return self.reply(kwargs['json']['metadata']['medavatar_payment_id'], id=str(new_id))
        api.reset_mock()
        api.side_effect = provider
        result = self.client.post(self.url, {'platform': 'max'}, format='json')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['next_action'], 'open_payment')
        self.assertNotEqual(result.data['payment_id'], str(old.pk))
        self.assertFalse(result.data['is_paid'])
        self.assertEqual([call.args[0] for call in api.call_args_list], ['GET', 'POST'])
        old.refresh_from_db()
        self.assertEqual(old.status, 'canceled')
        self.assertEqual(ConsultationPayment.objects.filter(status='pending').count(), 1)

    def test_get_expired_order_does_not_create_a_new_payment(self, api):
        old = self.open_checkout(api)
        api.reset_mock()
        api.side_effect = None
        api.return_value = self.reply(old.pk, 'canceled', cancellation_details={'reason': 'expired_on_confirmation'})
        self.assertEqual(self.client.get(self.url).data['next_action'], 'pay')
        api.assert_called_once()
        self.assertEqual(api.call_args.args[0], 'GET')
        self.assertEqual(ConsultationPayment.objects.count(), 1)

    def test_resume_after_network_timeout_reuses_order_and_stays_out_of_chat(self, api):
        self.assertEqual(self.client.get(self.chat).data['next_action'], 'pay')
        api.side_effect = requests.ReadTimeout
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.client.post(self.url).status_code, 502)
        order = ConsultationPayment.objects.get()
        self.assertEqual(self.client.get(self.url).data['next_action'], 'pay')
        self.assertFalse(self.client.get(self.chat).data['is_chat_active'])
        api.side_effect = None
        api.return_value = self.reply(order.pk)
        retry = self.client.post(self.url)
        self.assertEqual(api.call_args.kwargs['headers']['Idempotence-Key'], str(order.pk))
        self.assertEqual(retry.data['next_action'], 'open_payment')
        self.assertEqual(ConsultationPayment.objects.count(), 1)
        api.return_value = self.reply(order.pk, confirmation={})
        self.assertEqual(self.client.get(self.url).data['confirmation_url'], retry.data['confirmation_url'])
        api.return_value = self.reply(order.pk, state='canceled')
        self.assertEqual(self.client.get(self.url).data['next_action'], 'pay')
        self.assertFalse(self.client.get(self.chat).data['confirmation_url'])

    def test_verified_capture_activates_chat_once(self, api):
        order = self.open_checkout(api)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'succeeded')]
        self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 200)
        self.assertTrue(api.call_args.args[1].endswith('/capture'))
        self.assertEqual(api.call_args.kwargs['headers']['Idempotence-Key'], f'{order.pk}-capture')
        self.consultation.refresh_from_db()
        self.assertTrue(self.consultation.is_paid)
        self.assertEqual(self.consultation.status, 'active')
        self.assertEqual(self.consultation.messages.count(), 1)
        self.assertEqual(self.client.get(self.chat).status_code, 200)
        self.assertEqual(self.client.get(self.url).data['next_action'], 'open_chat')

        api.side_effect = None
        api.return_value = self.reply(order.pk, 'succeeded')
        self.assertEqual(self.notify('payment.succeeded').status_code, 200)
        self.assertEqual(api.call_args.args[0], 'GET')
        self.assertEqual(self.consultation.messages.count(), 1)

    def test_authorization_is_canceled_if_doctor_is_no_longer_available(self, api):
        order = self.open_checkout(api)
        DoctorProfile.objects.filter(pk=self.doctor.pk).update(is_online=False)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'canceled')]
        self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 200)
        self.assertTrue(api.call_args.args[1].endswith('/cancel'))
        self.consultation.refresh_from_db()
        self.assertEqual(self.consultation.status, 'waiting_payment')
        self.assertFalse(self.consultation.is_paid)
        self.assertEqual(self.client.get(self.chat).status_code, 409)
        self.assertEqual(self.client.get(self.url).data['next_action'], 'pay')

    def test_second_patient_paid_first_no_double_booking_or_charge(self, api):
        order = self.open_checkout(api)
        patient = User.objects.create(username='already-paid')
        profile = Profile.objects.bulk_create([Profile(username=patient)])[0]
        Consultation.objects.create(doctor=self.doctor, client=profile, status='active', is_paid=True)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'canceled')]
        self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 200)
        self.assertTrue(api.call_args.args[1].endswith('/cancel'))
        self.assertEqual(Consultation.objects.filter(doctor=self.doctor, status='active').count(), 1)
        self.assertFalse(self.client.get(self.url).data['is_paid'])

    def test_old_active_unpaid_does_not_block_paid_doctor_or_open_a_call(self, api):
        from .consultation_payments import doctor_can_take_consultation
        Consultation.objects.filter(pk=self.consultation.pk).update(status='active')
        candidate = Consultation.objects.create(doctor=self.doctor, client=self.profile,
                                                status='waiting_payment', is_paid=False)
        self.assertTrue(doctor_can_take_consultation(self.doctor, candidate))
        self.assertEqual(self.client.get(self.chat.replace('/chat', '/livekit-token')).status_code, 400)
        self.expire()
        self.assert_expired(self.client.get(self.url), 200)
        api.assert_not_called()

    @patch('backend.views.match_online_doctor_with_ai')
    def test_replacement_before_checkout_requires_client_to_accept_new_price(self, match, api):
        DoctorProfile.objects.filter(pk=self.doctor.pk).update(is_online=False)
        replacement = DoctorProfile.objects.create(
            telegram_id='124', full_name='Другой врач', specialization='Терапевт', is_online=True, is_active=True,
            consultation_price=700,
        )
        match.return_value = replacement
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.data['doctor_replaced'])
        self.assertEqual(response.data['price'], 700)
        self.assertEqual(response.data['payment_expires_at'], self.consultation.payment_expires_at.isoformat())
        self.consultation.refresh_from_db()
        self.assertEqual(self.consultation.doctor, replacement)
        api.assert_not_called()

    def test_retries_capture_after_timeout_without_reopening_checkout(self, api):
        order = self.open_checkout(api)
        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), requests.Timeout()]
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 502)
        key = api.call_args.kwargs['headers']['Idempotence-Key']
        self.consultation.refresh_from_db()
        self.assertEqual(self.consultation.status, 'payment_processing')
        self.assertFalse(self.consultation.is_paid)
        self.assertEqual(self.client.get(self.chat).data['next_action'], 'check_payment')

        api.side_effect = [self.reply(order.pk, 'waiting_for_capture'), self.reply(order.pk, 'succeeded')]
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment_status'], 'succeeded')
        self.assertTrue(response.data['is_paid'])
        self.assertEqual(api.call_args.kwargs['headers']['Idempotence-Key'], key)
        self.assertEqual(self.consultation.messages.count(), 1)

    def test_webhook_cannot_open_chat_without_verified_payment(self, api):
        order = self.open_checkout(api)
        api.side_effect = None
        api.return_value = self.reply(order.pk)
        self.assertEqual(self.notify('payment.succeeded', paid=True).status_code, 200)
        self.consultation.refresh_from_db()
        self.assertFalse(self.consultation.is_paid)

        api.return_value = self.reply(order.pk, 'waiting_for_capture', amount={'value': '1.00', 'currency': 'RUB'})
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.notify('payment.waiting_for_capture').status_code, 502)
        self.assertEqual(api.call_args.args[0], 'GET')
        self.consultation.refresh_from_db()
        self.assertFalse(self.consultation.is_paid)

    def test_account_token_can_open_test_checkout_without_marking_it_paid(self, api):
        api.side_effect = lambda *_args, **kwargs: self.reply(kwargs['json']['metadata']['medavatar_payment_id'])
        checkout = self.client.post(self.url, {'is_paid': True}, format='json')
        self.assertEqual(checkout.status_code, 201)
        self.assertTrue(checkout.data['test_mode'])
        self.assertFalse(checkout.data['is_paid'])
        self.assertTrue(checkout.data['confirmation_url'])
        self.assertFalse(Consultation.objects.get(pk=self.consultation.pk).is_paid)

        api.side_effect = None
        api.return_value = self.reply(checkout.data['payment_id'])
        status = self.client.get(self.url)
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.data['payment_status'], 'pending')
        self.assertFalse(status.data['is_paid'])

    def test_account_token_can_create_and_confirm_live_checkout(self, api):
        with patch.multiple('config', YOOKASSA_TEST_MODE=False, YOOKASSA_SECRET_KEY='live_fixture_key'):
            api.side_effect = lambda *_args, **kwargs: self.reply(
                kwargs['json']['metadata']['medavatar_payment_id'], test=False,
            )
            checkout = self.client.post(self.url)
            self.assertEqual(checkout.status_code, 201)
            self.assertFalse(checkout.data['test_mode'])
            self.assertFalse(checkout.data['is_paid'])
            order = ConsultationPayment.objects.get()

            api.side_effect = [
                self.reply(order.pk, 'waiting_for_capture', test=False),
                self.reply(order.pk, 'succeeded', test=False),
            ]
            status = self.client.get(self.url)
            self.assertEqual(status.status_code, 200)
            self.assertEqual(status.data['payment_id'], str(order.pk))
            self.assertEqual(status.data['payment_status'], 'succeeded')
            self.assertTrue(status.data['is_paid'])

    def test_only_consultation_owner_can_create_or_check_checkout(self, api):
        client = APIClient()
        self.assertEqual(client.post(self.url).status_code, 401)
        self.assertEqual(client.get(self.url).status_code, 401)

        other_user = User.objects.create(username='other-patient')
        Profile.objects.bulk_create([Profile(username=other_user)])
        client.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=other_user).key}')
        self.assertEqual(client.post(self.url).status_code, 404)
        self.assertEqual(client.get(self.url).status_code, 404)
        api.assert_not_called()
        self.assertFalse(ConsultationPayment.objects.exists())
