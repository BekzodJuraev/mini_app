from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Profile, SubscriptionPayment


CHECKOUT_URL = '/api/subscription/yookassa/checkout'
WEBHOOK_URL = '/api/subscription/yookassa/webhook'


@patch.multiple(
    'config', YOOKASSA_SHOP_ID='12345', YOOKASSA_SECRET_KEY='test_fixture_key',
    YOOKASSA_RETURN_URL='https://app.example.com/subscription?source=max',
    YOOKASSA_TEST_MODE=True, MEDAVATAR_PLUS_PRICE_RUB='149.00',
)
@patch('backend.yookassa_payments.requests.request')
class SubscriptionPaymentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='subscription-test', password='test-account-password')
        self.profile = Profile.objects.bulk_create([Profile(
            username=self.user, date_birth=date(1990, 1, 1), telegram_id=1234,
        )])[0]
        token = Token.objects.create(user=self.user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        self.provider_id = uuid4()
        # Existing subscribers should get the paid flow even after a full refund.
        self.previous = SubscriptionPayment.objects.create(
            profile=self.profile, shop_id='12345', test_mode=True, amount=Decimal('149.00'),
            status='refunded', paid_at=timezone.now() - timedelta(days=120),
        )
        self.orders = SubscriptionPayment.objects.exclude(pk=self.previous.pk)

    @staticmethod
    def reply(payload):
        response = Mock(status_code=200)
        response.json.return_value = payload
        return response

    def provider_payment(self, payment_id, state='pending', **overrides):
        return {
            'id': str(self.provider_id), 'status': state, 'recipient': {'account_id': '12345'}, 'test': True,
            'paid': state == 'succeeded', 'amount': {'value': '149.00', 'currency': 'RUB'},
            'metadata': {'medavatar_payment_id': str(payment_id)},
            'confirmation': {'confirmation_url': 'https://yoomoney.ru/checkout/example'},
            **overrides,
        }

    def create_order(self, api):
        api.side_effect = lambda _method, _url, **kwargs: self.reply(self.provider_payment(
            kwargs['json']['metadata']['medavatar_payment_id'],
        ))
        response = self.client.post(CHECKOUT_URL, {'amount': '0.01'}, format='json')
        self.assertEqual(response.status_code, 201)
        order = self.orders.get()
        self.assertEqual(response.data['id'], str(order.pk))
        return order

    def notify(self, event='payment.succeeded', **fields):
        return APIClient().post(WEBHOOK_URL, {
            'type': 'notification', 'event': event, 'object': {'id': str(self.provider_id), **fields},
        }, format='json')

    def profile_status(self):
        response = self.client.get('/api/profile/update')
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_first_confirmation_is_free_for_three_calendar_months_once(self, api):
        self.previous.delete()
        start = timezone.make_aware(datetime(2028, 1, 31, 23, 30))
        expected = timezone.make_aware(datetime(2028, 4, 30, 23, 30))
        with patch('django.utils.timezone.now', return_value=start):
            before = self.client.get('/api/profile/main').data
            self.assertTrue(before['trial_available'])
            self.assertIsNone(before['subscription_until'])
            response = self.client.post(CHECKOUT_URL, {'trial_only': True}, format='json')
            self.assertEqual(response.status_code, 201)
            self.assertTrue(response.data['is_trial'])
            self.assertTrue(response.data['has_subscription'])
            self.assertEqual(response.data['amount'], '0.00')
            self.assertEqual(response.data['confirmation_url'], '')
            self.assertEqual(response.data['status'], 'succeeded')
            repeat = self.client.post(CHECKOUT_URL, {'trial_only': True}, format='json')
            self.assertEqual(repeat.status_code, 200)
            self.assertEqual(response.data, repeat.data)
            for path in ('/api/profile/main', '/api/profile/update'):
                data = self.client.get(path).data
                self.assertFalse(data['trial_available'])
                self.assertTrue(data['has_subscription'])
                self.assertEqual(data['subscription_until'], response.data['subscription_until'])
                self.assertEqual(parse_datetime(data['subscription_until']), expected)
        self.assertEqual(self.orders.count(), 1)
        api.assert_not_called()

    def test_trial_only_cannot_charge_an_existing_customer(self, api):
        self.assertEqual(self.client.post(CHECKOUT_URL, {'trial_only': True}, format='json').status_code, 409)
        api.assert_not_called()

    def test_trial_uses_profile_calendar_and_does_not_require_a_configured_shop(self, api):
        self.previous.delete()
        Profile.objects.filter(pk=self.profile.pk).update(timezone='Europe/Berlin')
        # March 1 in Tashkent, still February 28 in Berlin. The trial crosses a DST change.
        start = timezone.make_aware(datetime(2027, 3, 1, 0, 30))
        with patch('config.YOOKASSA_SECRET_KEY', ''), patch('django.utils.timezone.now', return_value=start):
            response = self.client.post(CHECKOUT_URL, {'trial_only': True}, format='json')
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.data['period_days'], 89)
            self.assertEqual(parse_datetime(response.data['subscription_until']), start + timedelta(days=89, hours=-1))
        api.assert_not_called()

    def test_extension_adds_to_active_trial_and_cancel_or_error_keeps_date(self, api):
        self.previous.delete()
        trial = self.client.post(CHECKOUT_URL)
        self.assertEqual(trial.status_code, 201)
        api.assert_not_called()
        until = parse_datetime(trial.data['subscription_until'])
        self.orders = self.orders.filter(trial_until__isnull=True)
        order = self.create_order(api)
        url = f'/api/subscription/payments/{order.pk}'
        api.side_effect = requests.Timeout
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.client.get(url).status_code, 502)
        self.assertEqual(parse_datetime(self.profile_status()['subscription_until']), until)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='canceled'))
        self.assertEqual(parse_datetime(self.client.get(url).data['subscription_until']), until)
        self.provider_id = uuid4()
        self.orders = self.orders.exclude(pk=order.pk)
        order = self.create_order(api)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        renewed = self.client.get(f'/api/subscription/payments/{order.pk}')
        self.assertEqual(parse_datetime(renewed.data['subscription_until']), until + timedelta(days=30))
        self.assertEqual(renewed.data['subscription_until'], self.profile_status()['subscription_until'])

    def test_expired_subscription_restarts_at_payment_time(self, api):
        self.previous.status = 'succeeded'
        self.previous.save(update_fields=['status'])
        self.assertFalse(self.profile_status()['has_subscription'])
        order = self.create_order(api)
        paid = timezone.now() - timedelta(minutes=10)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded', captured_at=paid.isoformat()))
        self.assertEqual(self.notify().status_code, 200)
        self.assertEqual(parse_datetime(self.profile_status()['subscription_until']), paid + timedelta(days=30))

    def test_checkout_uses_server_price_and_reuses_pending_payment(self, api):
        order = self.create_order(api)
        post = api.call_args
        self.assertEqual(post.args, ('POST', 'https://api.yookassa.ru/v3/payments'))
        self.assertEqual(post.kwargs['headers']['Idempotence-Key'], str(order.pk))
        self.assertEqual(post.kwargs['json']['amount'], {'value': '149.00', 'currency': 'RUB'})
        self.assertIn(f'payment_id={order.pk}', post.kwargs['json']['confirmation']['return_url'])
        self.assertTrue(order.test_mode)

        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk))
        response = self.client.post(CHECKOUT_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['id'], str(order.pk))
        self.assertEqual(response.data['confirmation_url'], 'https://yoomoney.ru/checkout/example')
        self.assertEqual(api.call_args.args, ('GET', f'https://api.yookassa.ru/v3/payments/{self.provider_id}'))
        self.assertFalse(self.profile_status()['has_subscription'])
        self.assertEqual(self.orders.count(), 1)

    @patch('config.YOOKASSA_RETURN_URL_MAX', 'https://max.ru/test_bot?startapp=payment')
    def test_max_return_survives_lost_browser_storage_and_conflicting_platform(self, api):
        Profile.objects.filter(pk=self.profile.pk).update(max_id=1234567)
        self.previous.status = 'succeeded'
        self.previous.paid_at = timezone.now()
        self.previous.save(update_fields=['status', 'paid_at'])
        previous_end = parse_datetime(self.profile_status()['subscription_until'])
        api.side_effect = lambda *_args, **kwargs: self.reply(self.provider_payment(
            kwargs['json']['metadata']['medavatar_payment_id'],
        ))
        response = self.client.post(CHECKOUT_URL, {'platform': 'max', 'return_url': 'https://wrong.invalid'}, format='json')
        self.assertEqual(response.status_code, 201)
        link = api.call_args.kwargs['json']['confirmation']['return_url']
        self.assertEqual(link, 'https://max.ru/test_bot?startapp=payment_' + response.data['id'])
        payment_id = link.split('payment_')[1]
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(payment_id))
        duplicate = self.client.post(CHECKOUT_URL, {'platform': 'max'}, format='json')
        self.assertEqual(duplicate.data['id'], payment_id)
        other_platform = self.client.post(CHECKOUT_URL, {'platform': 'telegram'}, format='json')
        self.assertEqual(other_platform.status_code, 409)
        self.assertEqual(other_platform.data['code'], 'payment_platform_conflict')
        self.assertEqual(self.orders.count(), 1)
        api.return_value = self.reply(self.provider_payment(payment_id, state='succeeded'))
        paid = self.client.get(f'/api/subscription/payments/{payment_id}')
        self.assertTrue(paid.data['has_subscription'])
        self.assertEqual(parse_datetime(paid.data['subscription_until']), previous_end + timedelta(days=30))

    @patch('config.MAX_BOT', '')
    def test_telegram_on_dual_account_and_invalid_max_configuration(self, api):
        Profile.objects.filter(pk=self.profile.pk).update(max_id=1234567)
        self.assertEqual(self.client.post(CHECKOUT_URL, {'platform': 'invalid'}).status_code, 400)
        for invalid in ('', 'https://t.me/wrong', 'http://max.ru/test_bot'):
            with patch('config.YOOKASSA_RETURN_URL_MAX', invalid):
                self.assertEqual(self.client.post(CHECKOUT_URL, {'platform': 'max'}).status_code, 503)
        api.assert_not_called()
        api.side_effect = lambda *_args, **kwargs: self.reply(self.provider_payment(
            kwargs['json']['metadata']['medavatar_payment_id'],
        ))
        with patch('config.YOOKASSA_RETURN_URL', 'https://t.me/MedAvatarNew_bot?startapp=payment'):
            response = self.client.post(CHECKOUT_URL, {'platform': 'telegram'}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(api.call_args.kwargs['json']['confirmation']['return_url'],
                         'https://t.me/MedAvatarNew_bot?startapp=payment&payment_id=' + response.data['id'])

    def test_webhook_checks_provider_status_and_only_activates_one_period(self, api):
        order = self.create_order(api)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk))
        self.assertEqual(self.notify(status='succeeded', paid=True).status_code, 200)
        self.assertFalse(self.profile_status()['has_subscription'])

        now = timezone.now()
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded', captured_at=now.isoformat()))
        self.assertEqual(self.notify().status_code, 200)
        before = self.profile_status()['subscription_until']
        self.assertTrue(self.profile_status()['has_subscription'])
        self.assertEqual(Profile.objects.get(pk=self.profile.pk).subscription_until, now + timedelta(days=30))
        self.assertEqual(self.notify().status_code, 200)
        self.assertEqual(self.profile_status()['subscription_until'], before)

        status_response = self.client.get(f'/api/subscription/payments/{order.pk}')
        self.assertEqual(status_response.data['status'], 'succeeded')

    def test_cannot_activate_with_wrong_amount_or_payment_from_other_shop(self, api):
        order = self.create_order(api)
        api.side_effect = None
        for overrides in ({'amount': {'value': '0.01', 'currency': 'RUB'}},
                          {'recipient': {'account_id': '999'}}, {'test': False}):
            with self.subTest(overrides=overrides):
                api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded', **overrides))
                with self.assertLogs('backend.subscription_views', level='WARNING'):
                    self.assertEqual(self.notify().status_code, 502)
                self.assertFalse(self.profile_status()['has_subscription'])

    def test_owner_can_poll_payment_if_webhook_has_not_arrived(self, api):
        order = self.create_order(api)
        shared_url = f'/api/subscription/payments/{order.pk}'
        other = APIClient()
        other.force_authenticate(User.objects.create(username='other-payer'))
        self.assertEqual(other.get(shared_url).status_code, 404)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        self.assertEqual(self.client.get(shared_url).data['status'], 'succeeded')
        self.assertTrue(self.profile_status()['has_subscription'])

    def test_retry_after_timeout_uses_saved_idempotency_key(self, api):
        api.side_effect = requests.Timeout
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            response = self.client.post(CHECKOUT_URL)
        self.assertEqual(response.status_code, 502)
        order = self.orders.get()
        key = api.call_args.kwargs['headers']['Idempotence-Key']
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk))
        self.assertEqual(self.client.post(CHECKOUT_URL).status_code, 200)
        self.assertEqual(api.call_args.kwargs['headers']['Idempotence-Key'], key)
        self.assertEqual(self.orders.count(), 1)

    def test_webhook_can_recover_payment_created_before_local_timeout(self, api):
        api.side_effect = requests.Timeout
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.client.post(CHECKOUT_URL).status_code, 502)
        order = self.orders.get()
        self.assertIsNone(order.provider_payment_id)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        self.assertEqual(self.notify(metadata={'medavatar_payment_id': str(order.pk)}).status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.provider_payment_id, self.provider_id)
        self.assertEqual(order.status, 'succeeded')

    def test_checkout_replaces_unresolved_order_after_idempotency_window(self, api):
        api.side_effect = requests.Timeout
        with self.assertLogs('backend.subscription_views', level='WARNING'):
            self.assertEqual(self.client.post(CHECKOUT_URL).status_code, 502)
        expired_order = self.orders.get()
        SubscriptionPayment.objects.filter(pk=expired_order.pk).update(created_at=timezone.now() - timedelta(days=1))

        api.side_effect = lambda _method, _url, **kwargs: self.reply(self.provider_payment(
            kwargs['json']['metadata']['medavatar_payment_id'],
        ))
        response = self.client.post(CHECKOUT_URL)
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.data['id'], str(expired_order.pk))
        expired_order.refresh_from_db()
        self.assertEqual(expired_order.status, 'canceled')

    def test_ignores_duplicate_and_partial_refund_then_revokes_full_refund(self, api):
        order = self.create_order(api)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        self.assertEqual(self.notify().status_code, 200)
        before = self.profile_status()['subscription_until']

        for refunded_amount, expected_until in (('1.00', before), ('149.00', None)):
            with self.subTest(refunded_amount=refunded_amount):
                api.return_value = self.reply(self.provider_payment(
                    order.pk, state='succeeded', refunded_amount={'value': refunded_amount, 'currency': 'RUB'},
                ))
                self.assertEqual(self.notify('refund.succeeded', payment_id=str(self.provider_id)).status_code, 200)
                self.assertEqual(self.profile_status()['subscription_until'], expected_until)

        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        self.assertEqual(self.notify().status_code, 200)
        self.assertFalse(self.profile_status()['has_subscription'])

    def test_checkout_requires_authenticated_account_and_explicit_price(self, api):
        self.assertEqual(APIClient().post(CHECKOUT_URL).status_code, 401)
        telegram = APIClient()
        token = Token.objects.get(user=self.user)
        telegram.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        with patch('config.MEDAVATAR_PLUS_PRICE_RUB', ''):
            self.assertEqual(telegram.post(CHECKOUT_URL).status_code, 503)
        with patch('config.YOOKASSA_SECRET_KEY', 'live_example'):
            self.assertEqual(self.client.post(CHECKOUT_URL).status_code, 503)
        api.assert_not_called()

    def test_browser_login_reuses_checkout_for_the_same_account(self, api):
        browser = APIClient()
        login = browser.post('/api/login', {
            'login': self.user.username, 'password': 'test-account-password',
        }, format='json')
        self.assertEqual(login.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.telegram_id, 1234)
        browser.credentials(HTTP_AUTHORIZATION=f'Token {login.data["token"]}')

        api.side_effect = lambda _method, _url, **kwargs: self.reply(self.provider_payment(
            kwargs['json']['metadata']['medavatar_payment_id'],
        ))
        response = browser.post(CHECKOUT_URL, {}, format='json')
        self.assertEqual(response.status_code, 201)
        payment_id = response.data['id']
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(payment_id))
        response = self.client.post(CHECKOUT_URL, {}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['id'], payment_id)
        self.assertEqual(self.orders.count(), 1)

    def test_sandbox_payment_does_not_unlock_live_subscription(self, api):
        order = self.create_order(api)
        api.side_effect = None
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded'))
        self.assertEqual(self.notify().status_code, 200)
        with patch('config.YOOKASSA_TEST_MODE', False):
            self.assertFalse(self.profile_status()['has_subscription'])
        self.assertTrue(self.profile_status()['has_subscription'])

    def test_expired_entitlement_comes_from_the_paid_date(self, api):
        order = self.create_order(api)
        api.side_effect = None
        paid_at = timezone.now() - timedelta(days=31)
        api.return_value = self.reply(self.provider_payment(order.pk, state='succeeded', captured_at=paid_at.isoformat()))
        self.assertEqual(self.notify().status_code, 200)
        self.assertFalse(self.profile_status()['has_subscription'])
        self.assertIsNotNone(self.profile_status()['subscription_until'])
