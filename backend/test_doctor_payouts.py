from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from django.contrib.auth.models import User
from django.test import TestCase
from django_q.models import Schedule
from rest_framework.test import APIClient

from . import doctor_payouts as payouts
from .models import Consultation, DoctorProfile, DoctorWithdrawal, Profile
from .test_max import BOT_TOKEN, max_launch


URL = '/api/doctor/withdraw'


@patch.multiple('config', MAX_BOT=BOT_TOKEN, API_TOKEN='tg-fake', AGENT_ID='123',
                SECRET_KEY_WITHDRAW='test_payout_secret', YOOKASSA_PAYOUT_TEST_MODE=True,
                PAYOUT_TEST_DOCTOR_ID='')
class PayoutTests(TestCase):
    def setUp(self):
        self.doctor = DoctorProfile.objects.create(
            telegram_id='888', id_platform='max', full_name='Иван', specialization='Терапевт',
            balance=500, consultation_price=500,
        )
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='MAX ' + max_launch(888))
        self.data = {'amount': 400, 'request_id': str(uuid4()), 'payout_token': 'Widget.token_123'}
        self.provider_id = 'po-' + str(uuid4())
        mock = patch('backend.doctor_payouts.requests.request')
        self.api = mock.start()
        self.addCleanup(mock.stop)
        self.api.side_effect = lambda *a, **kw: self.reply(self.remote())

    def remote(self, state='pending', **changes):
        order = DoctorWithdrawal.objects.get()
        return {
            'id': self.provider_id, 'test': True, 'status': state,
            'metadata': {payouts.REFERENCE: str(order.operation_id)},
            'amount': {'value': '400.00', 'currency': 'RUB'},
            'payout_destination': {'type': 'bank_card', 'card': {'first6': '555555', 'last4': '4477'}},
            **changes,
        }

    def reply(self, data, code=200):
        result = Mock(status_code=code)
        result.json.return_value = data
        return result

    def submit(self, **changes):
        return self.client.post(URL, {**self.data, **changes}, format='json')

    def notify(self, data):
        return APIClient().post(URL + '/webhook', {'event': 'payout.succeeded', 'object': data}, format='json')

    def balances(self, posted, reserved):
        self.doctor.refresh_from_db()
        self.assertEqual((self.doctor.balance, self.doctor.reserved_balance, self.doctor.available_balance),
                         (posted, reserved, posted - reserved))

    def test_postman_test_doctor_without_platform(self):
        DoctorProfile.objects.filter(pk=self.doctor.pk).update(id_platform='')
        self.client.credentials()
        query = '?telegram_id=888'
        with patch('config.PAYOUT_TEST_DOCTOR_ID', '888'):
            self.assertEqual(self.client.get(URL + query).data['available_balance'], 500)
            result = self.client.post(URL + query, self.data, format='json')
            self.assertEqual(result.status_code, 202)
            pk = result.data['transaction']['id']
            self.assertEqual(self.client.get(f'{URL}/{pk}' + query).data['status'], 'processing')
            self.assertEqual(self.client.get(URL + query).data['withdrawals'][0]['id'], pk)
            self.balances(500, 400)
        self.assertEqual(self.client.get(URL + query).status_code, 403)

    def test_postman_is_restricted_to_configured_test_doctor_and_test_credentials(self):
        self.client.credentials()
        path = URL + '?telegram_id=888'
        for test_id, mode, key in [('999', True, 'test_key'), ('888', False, 'live_key'),
                                   ('888', True, 'live_key'), ('888', False, 'test_key')]:
            with patch.multiple('config', PAYOUT_TEST_DOCTOR_ID=test_id,
                                YOOKASSA_PAYOUT_TEST_MODE=mode, SECRET_KEY_WITHDRAW=key):
                self.assertEqual(self.client.get(path).status_code, 403)
                self.assertEqual(self.client.post(path, self.data, format='json').status_code, 403)
        with patch('config.PAYOUT_TEST_DOCTOR_ID', '888'):
            self.assertEqual(self.client.get(path, HTTP_AUTHORIZATION='MAX invalid').status_code, 403)
            DoctorProfile.objects.filter(pk=self.doctor.pk).update(is_active=False)
            self.assertEqual(self.client.get(path).status_code, 403)
        self.api.assert_not_called()
        self.balances(500, 0)

    def test_id_alone_invalid_signature_expiry_and_ambiguous_platform_denied(self):
        for header in ['', 'MAX ' + max_launch(123), 'MAX ' + max_launch(888) + 'x',
                       'MAX ' + max_launch(888, timedelta(hours=2)), 'Telegram ' + max_launch(888)]:
            self.client.credentials(HTTP_AUTHORIZATION=header)
            self.assertEqual(self.client.get(URL + '?telegram_id=888').status_code, 403)
            self.assertEqual(self.submit().status_code, 403)
        self.client.credentials(HTTP_AUTHORIZATION='MAX ' + max_launch(888))
        DoctorProfile.objects.filter(pk=self.doctor.pk).update(id_platform='')
        self.assertEqual(self.submit().status_code, 403)
        self.api.assert_not_called()

    @patch('backend.test_max.BOT_TOKEN', 'tg-fake')
    def test_signed_telegram_and_no_cross_doctor_history(self):
        row = DoctorWithdrawal.objects.create(doctor=self.doctor, amount=100, status='approved')
        DoctorProfile.objects.create(telegram_id='999', id_platform='telegram', full_name='Ольга', specialization='Врач')
        self.client.credentials(HTTP_AUTHORIZATION='Telegram ' + max_launch(999))
        self.assertEqual(self.client.get(URL).data['withdrawals'], [])
        self.assertEqual(self.client.get(f'{URL}/{row.pk}').status_code, 404)

    def test_rejects_card_details_and_out_of_range_values(self):
        for changes in ({'card_number': '5555555555554477'}, {'payout_token': '5555555555554477'},
                        {'amount': 4}, {'amount': 500001}, {'amount': '5.01'}, {'request_id': ''}):
            self.assertEqual(self.submit(**changes).status_code, 400)
        self.assertEqual(self.submit(amount=501).status_code, 409)
        self.api.assert_not_called()
        self.balances(500, 0)

    def test_pending_reserves_and_repeated_confirmation_does_not_transfer_twice(self):
        self.assertEqual(self.submit().status_code, 202)
        row = DoctorWithdrawal.objects.get()
        self.balances(500, 400)
        self.assertEqual(row.card_number, '4477')
        self.assertEqual(row.status, 'processing')
        self.assertTrue(Schedule.objects.filter(func=payouts.SYNC_FUNC).exists())
        self.assertEqual(self.submit().status_code, 202)
        self.assertEqual(self.submit(payout_token='other').status_code, 409)
        self.assertEqual(self.submit(amount=401).status_code, 409)
        self.assertEqual(self.submit(request_id=str(uuid4())).status_code, 409)
        self.api.assert_called_once()
        args = self.api.call_args
        self.assertEqual(args.args, ('POST', 'https://api.yookassa.ru/v3/payouts'))
        self.assertEqual(args.kwargs['auth'], ('123', 'test_payout_secret'))
        self.assertEqual(args.kwargs['headers']['Idempotence-Key'], str(row.operation_id))
        self.assertEqual(args.kwargs['json']['amount']['value'], '400.00')
        self.assertEqual(args.kwargs['json']['payout_token'], self.data['payout_token'])
        self.assertNotIn('card_number', args.kwargs['json'])
        history = self.client.get(URL)
        self.assertEqual(history.data['account_id'], '123')
        self.assertEqual(history.data['available_balance'], 100)
        self.assertNotIn(self.data['payout_token'], str(history.data))
        self.assertNotIn('test_payout_secret', str(history.data))

    def test_success_after_pending_verifies_webhook_and_debits_once(self):
        self.submit()
        order = DoctorWithdrawal.objects.get()
        event = self.remote('succeeded')
        self.assertEqual(self.notify(event).status_code, 503)
        self.balances(500, 400)
        self.api.side_effect = None
        self.api.return_value = self.reply(event)
        self.assertEqual(self.notify(event).status_code, 200)
        self.assertEqual(self.api.call_args.args, ('GET', payouts.PAYOUTS_URL + '/' + self.provider_id))
        self.api.reset_mock()
        self.assertEqual(self.notify(event).status_code, 200)
        self.assertEqual(self.submit().status_code, 200)
        payouts.sync_withdrawal(order.pk)
        self.api.assert_not_called()
        self.balances(100, 0)
        self.assertFalse(Schedule.objects.filter(func=payouts.SYNC_FUNC).exists())
        detail = self.client.get(f'{URL}/{order.pk}').data
        self.assertEqual(detail['status'], 'approved')
        self.assertNotIn('card_number', detail)
        self.assertEqual(detail['full_masked_card'], '**** 4477')

    def test_immediate_success(self):
        self.api.side_effect = lambda *a, **kw: self.reply(self.remote('succeeded'))
        result = self.submit()
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['transaction']['status'], 'approved')
        self.balances(100, 0)
        self.assertEqual(self.submit().status_code, 200)
        self.api.assert_called_once()

    def test_canceled_releases_once_and_records_reason(self):
        self.submit()
        row = DoctorWithdrawal.objects.get()
        self.api.side_effect = None
        self.api.return_value = self.reply(self.remote('canceled', cancellation_details={'reason': 'card_expired'}))
        for _ in range(2):
            result = self.client.get(f'{URL}/{row.pk}')
            self.assertEqual(result.data['status'], 'rejected')
            self.assertEqual(result.data['failure_reason'], 'card_expired')
        self.assertEqual(self.submit().status_code, 422)
        self.balances(500, 0)

    def test_direct_validation_rejection_returns_funds(self):
        self.api.side_effect = None
        self.api.return_value = self.reply({'type': 'error', 'code': 'invalid_request'}, 400)
        self.assertEqual(self.submit().status_code, 422)
        self.balances(500, 0)

    def test_lost_create_response_recovers_by_metadata_without_second_post(self):
        self.api.side_effect = requests.Timeout
        self.assertEqual(self.submit().status_code, 202)
        self.balances(500, 400)
        order = DoctorWithdrawal.objects.get()
        self.assertEqual(self.submit().status_code, 202)
        self.api.assert_called_once()
        self.api.side_effect = None
        self.api.return_value = self.reply({'items': [self.remote('succeeded')]})
        payouts.sync_withdrawal(order.pk)
        self.assertEqual(self.api.call_args.args, ('GET', payouts.PAYOUTS_URL + '/search'))
        self.assertEqual(self.api.call_args.kwargs['params'],
                         {'metadata[medavatar_withdrawal_id]': str(order.operation_id)})
        self.balances(100, 0)

    def test_failed_connection_releases_reservation(self):
        self.api.side_effect = requests.ConnectTimeout
        self.assertEqual(self.submit().status_code, 422)
        self.balances(500, 0)

    def test_lost_response_webhook_recovers_id_and_cancellation(self):
        self.api.side_effect = requests.ReadTimeout
        self.assertEqual(self.submit().status_code, 202)
        self.api.side_effect = None
        remote = self.remote('canceled')
        self.api.return_value = self.reply(remote)
        self.assertEqual(self.notify(self.remote('succeeded')).status_code, 200)
        self.assertEqual(DoctorWithdrawal.objects.get().status, 'rejected')
        self.balances(500, 0)

    def test_mismatched_status_never_changes_funds(self):
        self.submit()
        row = DoctorWithdrawal.objects.get()
        self.api.side_effect = None
        for changes in ({'test': False}, {'id': 'po-other'}, {'metadata': {}},
                        {'amount': {'currency': 'RUB', 'value': '5.00'}}, {'payout_destination': {'type': 'sbp'}}):
            self.api.return_value = self.reply(self.remote('succeeded', **changes))
            payouts.sync_withdrawal(row.pk)
            self.balances(500, 400)

    def test_key_mode_mismatch_fails_before_reservation(self):
        with patch('config.YOOKASSA_PAYOUT_TEST_MODE', False):
            self.assertEqual(self.submit().status_code, 503)
        self.balances(500, 0)
        self.api.assert_not_called()

    def test_legacy_card_masked_in_history_and_details(self):
        row = DoctorWithdrawal.objects.create(doctor=self.doctor, amount=30, card_number='5555555555554477', status='approved')
        for path in [URL, f'{URL}/{row.pk}']:
            content = self.client.get(path).content.decode()
            self.assertNotIn(row.card_number, content)
            self.assertIn('**** 4477', content)
        self.api.assert_not_called()

    def test_consultation_credit_cannot_overwrite_reservation_or_be_duplicated(self):
        self.submit()
        user = User.objects.create(username='patient')
        patient = Profile.objects.bulk_create([Profile(username=user)])[0]
        visit = Consultation.objects.create(client=patient, doctor=self.doctor, status='active', is_paid=True)
        path = f'/api/doctor/competechat/{visit.pk}?telegram_id=888'
        body = {'doctor_conclusion': 'Тест'}
        self.assertEqual(APIClient().post(path, body).status_code, 200)
        self.assertEqual(APIClient().post(path, body).status_code, 400)
        self.balances(500 + visit.doctor_earning, 400)
