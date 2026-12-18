import ast
import hashlib
import hmac
import json
from datetime import date, timedelta
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from django_q.models import Schedule
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from . import max_bot, tasks
from .models import Drugs, Notification_drugs, Profile
from .services import schedule_all_morning_reminders


BOT_TOKEN = 'max-test-bot-token'


def max_launch(max_id, since=timedelta()):
    fields = {
        'auth_date': str(int((timezone.now() - since).timestamp())),
        'query_id': 'test-max-launch',
        'user': json.dumps({'id': max_id, 'first_name': 'Тест + MAX'}, ensure_ascii=False),
    }
    secret = hmac.digest(b'WebAppData', BOT_TOKEN.encode(), 'sha256')
    check_string = '\n'.join(f'{key}={value}' for key, value in sorted(fields.items()))
    fields['hash'] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@patch('config.MAX_BOT', BOT_TOKEN)
class MaxAuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('messenger-qa', password='test-account-password')
        self.profile = Profile.objects.bulk_create([Profile(
            username=self.user, name='Общий профиль', telegram_id=1234, health_system={'Иммунная система': 8},
        )])[0]
        self.client = APIClient()
        self.telegram = APIClient()
        self.token = Token.objects.create(user=self.user).key
        self.telegram.credentials(HTTP_AUTHORIZATION=f'Token {self.token}')
        self.max_id = 6000000001

    def login(self, **fields):
        return self.client.post('/api/login', {
            'login': self.user.username, 'password': 'test-account-password', **fields,
        }, format='json')

    def restore(self, launch=None):
        return APIClient().post('/api/login/max', {'init_data': launch or max_launch(self.max_id)}, format='json')

    def test_switch_with_older_signed_launch_restore_fresh_then_logout(self):
        marina = User.objects.create_user('marina', password='second-password')
        Profile.objects.bulk_create([Profile(username=marina, max_id=self.max_id, date_birth=date(1990, 1, 1))])
        self.assertEqual(self.restore().status_code, 404)
        self.login(init_data=max_launch(self.max_id))
        self.assertEqual(self.restore().data['token'], self.token)
        self.assertEqual(self.telegram.post('/api/logout').status_code, 200)
        self.assertEqual(self.restore().status_code, 404)

        old = max_launch(self.max_id, since=timedelta(hours=3))
        switched = self.login(login='marina', password='second-password', init_data=old)
        self.assertEqual(switched.status_code, 200)
        self.assertNotEqual(switched.data['token'], self.token)
        self.assertEqual(self.restore(old).status_code, 401)
        self.assertEqual(self.restore().data, {'token': switched.data['token'], 'profile_completed': True})
        self.assertEqual(self.restore(max_launch(self.max_id + 1)).status_code, 404)
        self.assertEqual(self.restore(old + '&auth_date=2').status_code, 401)
        self.assertEqual(self.login(init_data=old, password='wrong').status_code, 401)
        self.assertEqual(self.restore().data['token'], switched.data['token'])
        self.assertEqual(self.login(init_data=old).status_code, 200)
        self.assertEqual(self.restore().data['token'], Token.objects.get(user=self.user).key)
        Token.objects.get(user=marina).delete()
        self.assertEqual(self.restore().status_code, 200)
        Token.objects.get(user=self.user).delete()
        self.login()
        self.assertEqual(self.restore().status_code, 404)

    def test_restore_ignores_inactive_or_relinked_accounts_and_rejects_bad_signatures(self):
        launch = max_launch(self.max_id)
        self.login(init_data=launch)
        bad = launch.replace(str(self.max_id), '7000000001')
        self.assertEqual(self.restore(bad).status_code, 401)
        self.assertEqual(self.login(init_data=bad).status_code, 401)
        self.assertEqual(self.restore(max_launch(self.max_id, since=-timedelta(hours=1))).status_code, 401)
        self.assertEqual(self.client.post('/api/login/max', {'max_id': self.max_id}).status_code, 400)
        self.login(init_data=max_launch(self.max_id + 1))
        self.assertEqual(self.restore().status_code, 404)
        self.assertEqual(self.restore(max_launch(self.max_id + 1)).data['token'], self.token)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.restore(max_launch(self.max_id + 1)).status_code, 404)

    @patch('backend.update.Thread')
    def test_links_max_for_delivery_and_returns_the_same_account_token(self, start_analysis):
        response = self.login(init_data=max_launch(self.max_id))
        self.assertEqual(response.status_code, 200)
        start_analysis.assert_not_called()
        self.assertEqual(response.data['token'], self.token)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.max_id, self.max_id)
        self.assertEqual(self.profile.telegram_id, 1234)
        max_client = APIClient()
        max_client.credentials(HTTP_AUTHORIZATION=f'Token {response.data["token"]}')
        self.assertEqual(max_client.get('/api/profile/healthsystem').data['name'], 'Общий профиль')
        self.assertEqual(max_client.post('/api/logout').status_code, 200)
        self.assertEqual(max_client.get('/api/profile/healthsystem').status_code, 401)
        self.assertEqual(self.telegram.get('/api/profile/healthsystem').status_code, 401)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.telegram_id, 1234)
        self.assertEqual(self.profile.max_id, self.max_id)

    def test_telegram_login_updates_telegram_recipient_and_keeps_max_binding(self):
        self.assertEqual(self.login(init_data=max_launch(self.max_id)).status_code, 200)
        response = self.login(telegram_id=5678)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['token'], self.token)
        for fields in ({}, {'telegram_id': None}, {'telegram_id': 0}):
            with self.subTest(fields=fields):
                self.assertEqual(self.login(**fields).status_code, 200)
                self.profile.refresh_from_db()
                self.assertEqual(self.profile.telegram_id, 5678)
        self.assertEqual(self.login(telegram_id=9999, password='wrong-password').status_code, 401)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.telegram_id, 5678)
        self.assertEqual(self.profile.max_id, self.max_id)

    def test_rejects_bad_launch_but_allows_same_max_for_two_profiles(self):
        self.assertEqual(self.client.post('/api/login', {'init_data': max_launch(self.max_id)}, format='json').status_code, 400)
        valid = max_launch(self.max_id)
        for launch in (valid.replace(str(self.max_id), '7000000001'), valid + '&auth_date=1',
                       max_launch(self.max_id, since=timedelta(hours=2))):
            with self.subTest(launch=launch):
                response = self.login(init_data=launch)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.data['code'], 'invalid_max_init_data')
        self.profile.refresh_from_db()
        self.assertIsNone(self.profile.max_id)

        other_user = User.objects.create_user('different-account')
        other_profile = Profile.objects.bulk_create([Profile(username=other_user, max_id=self.max_id)])[0]
        response = self.login(init_data=valid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['token'], self.token)
        self.assertCountEqual(Profile.objects.filter(max_id=self.max_id).values_list('pk', flat=True),
                              [other_profile.pk, self.profile.pk])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.telegram_id, 1234)
        self.assertEqual(self.profile.max_id, self.max_id)

    def test_rejects_invalid_max_registration_without_creating_account(self):
        response = self.client.post('/api/register/first', {
            'login': 'invalid-launch', 'email': 'bad-max@example.invalid', 'init_data': 'bad',
            'password': 'test-account-password', 'password2': 'test-account-password',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('init_data', response.data)
        self.assertFalse(User.objects.filter(username='invalid-launch').exists())

    def test_basic_login_works_without_configuring_max_bot(self):
        with patch('config.MAX_BOT', ''):
            self.assertEqual(self.login().status_code, 200)
            response = self.login(init_data=max_launch(self.max_id))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'max_unavailable')

    @patch('backend.serializers.Thread')
    @patch('backend.update.Thread')
    def test_new_max_account_can_complete_existing_profile_registration(self, *_):
        self.assertEqual(self.login(init_data=max_launch(self.max_id)).status_code, 200)
        client = APIClient()
        response = client.post('/api/register/first', {
            'login': 'max-only-qa', 'email': 'qa-max@example.invalid',
            'init_data': max_launch(self.max_id),
            'password': 'test-account-password', 'password2': 'test-account-password',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Profile.objects.get(username__username='max-only-qa').max_id, self.max_id)
        self.assertEqual(self.restore().data, {'token': response.data['token'], 'profile_completed': False})
        response = client.post('/api/login', {
            'init_data': max_launch(self.max_id), 'login': 'max-only-qa', 'password': 'test-account-password',
        }, format='json')
        self.assertEqual(response.status_code, 200)
        pending_profile = Profile.objects.get(username__username='max-only-qa')
        self.assertEqual(pending_profile.max_id, self.max_id)
        self.assertIsNone(pending_profile.date_birth)
        client.credentials(HTTP_AUTHORIZATION=f'Token {response.data["token"]}')
        response = client.post('/api/register/second', {
            'name': 'Дарья', 'lastname': 'Фамилия', 'middle_name': 'Отчество', 'gender': 'female',
            'place_of_residence': 'Москва', 'date_birth': date(1990, 1, 1), 'height': 165, 'weight': 60,
            'recent_smoke': 'no', 'now_smoke': 'no',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        profile = Profile.objects.get(username__username='max-only-qa')
        self.assertEqual(profile.pk, pending_profile.pk)
        self.assertFalse(profile.telegram_id)
        self.assertEqual(profile.max_id, self.max_id)
        self.assertEqual(client.post('/api/logout').status_code, 200)
        client.credentials()
        login = client.post('/api/login', {
            'init_data': max_launch(self.max_id), 'login': 'max-only-qa', 'password': 'test-account-password',
        }, format='json')
        self.assertEqual(login.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f'Token {login.data["token"]}')
        self.assertEqual(client.get('/api/profile/main').data['place_of_residence'], 'Москва')
        self.assertEqual(self.login(init_data=max_launch(self.max_id)).status_code, 200)

    @patch('backend.serializers.Thread')
    @patch('backend.update.Thread')
    def test_init_data_can_be_sent_only_on_second_step(self, *_):
        response = self.client.post('/api/register/first', {
            'login': 'second-qa', 'email': 'second-max@example.invalid',
            'password': 'test-account-password', 'password2': 'test-account-password',
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {response.data["token"]}')
        result = self.client.post('/api/register/second', {
            'name': 'Дарья', 'lastname': 'Фамилия', 'middle_name': 'Отчество', 'gender': 'female',
            'place_of_residence': 'Москва', 'date_birth': '1990-01-01', 'height': 165, 'weight': 60,
            'recent_smoke': 'no', 'now_smoke': 'no', 'init_data': max_launch(self.max_id),
        }, format='json')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(Profile.objects.get(username__username='second-qa').max_id, self.max_id)
        self.assertEqual(self.restore().data, {'token': response.data['token'], 'profile_completed': True})


@patch('config.MAX_BOT', BOT_TOKEN)
class MessengerNotificationTests(TestCase):
    def create_profile(self, name, telegram_id=None, max_id=None):
        user = User.objects.create(username=name)
        return Profile.objects.bulk_create([
            Profile(username=user, telegram_id=telegram_id, max_id=max_id, timezone='Asia/Tashkent'),
        ])[0]

    @patch('backend.tasks.max_bot.send_message')
    @patch('backend.tasks.bot.send_message')
    def test_delivers_by_linked_channel_without_confusing_overlapping_ids(self, telegram, max_send):
        tg_only = self.create_profile('telegram-only', telegram_id=101)
        max_only = self.create_profile('max-only', max_id=101)
        both = self.create_profile('both-platforms', telegram_id=202, max_id=303)
        for profile, tg_id, max_id in ((tg_only, 101, None), (max_only, None, 101), (both, 202, 303)):
            with self.subTest(profile=profile.pk):
                telegram.reset_mock()
                max_send.reset_mock()
                tasks.send_user_notification(None, 'Напоминание', profile_id=profile.pk)
                if tg_id:
                    telegram.assert_called_once_with(chat_id=tg_id, text='Напоминание', parse_mode='Markdown')
                else:
                    telegram.assert_not_called()
                if max_id:
                    max_send.assert_called_once_with(max_id, 'Напоминание')
                else:
                    max_send.assert_not_called()

    @patch('backend.tasks.max_bot.send_message')
    @patch('backend.tasks.bot.send_message')
    def test_channel_failure_does_not_block_other_channel(self, telegram, max_send):
        profile = self.create_profile('both-failure', telegram_id=202, max_id=303)
        telegram.side_effect = TimeoutError
        with self.assertLogs('backend.tasks', level='WARNING'):
            tasks.send_user_notification(None, 'Напоминание', profile_id=profile.pk)
        max_send.assert_called_once_with(303, 'Напоминание')

        telegram.side_effect = None
        max_send.side_effect = TimeoutError
        with self.assertLogs('backend.tasks', level='WARNING'):
            tasks.send_user_notification(None, 'Напоминание', profile_id=profile.pk)
        self.assertEqual(telegram.call_count, 2)

    @patch('backend.tasks.max_bot.send_message')
    @patch('backend.tasks.bot.send_message')
    def test_scheduler_stores_profile_id_and_keeps_one_job_for_both_channels(self, telegram, max_send):
        profile = self.create_profile('both-scheduled', telegram_id=202, max_id=303)
        max_only = self.create_profile('max-scheduled', max_id=404)
        Profile.objects.filter(pk=max_only.pk).update(timezone=None)
        Schedule.objects.create(name='calories_morning_202', func='backend.tasks.send_morning_food_reminder', args='202')
        for _ in range(2):
            schedule_all_morning_reminders()
        jobs = Schedule.objects.filter(func='backend.tasks.send_morning_food_reminder').order_by('pk')
        self.assertEqual(jobs.count(), 2)
        self.assertEqual([ast.literal_eval(job.kwargs)['profile_id'] for job in jobs], [profile.pk, max_only.pk])

        job = jobs.get(name=f'calories_morning_profile_{profile.pk}')
        Profile.objects.filter(pk=profile.pk).update(telegram_id=None)
        tasks.send_morning_food_reminder(**ast.literal_eval(job.kwargs))
        telegram.assert_not_called()
        self.assertEqual(max_send.call_args.args[0], 303)

    @patch('backend.tasks.max_bot.send_message')
    @patch('backend.tasks.bot.send_message')
    def test_scheduled_medication_reminder_uses_max_for_max_only_profile(self, telegram, max_send):
        profile = self.create_profile('max-medication', max_id=404)
        course = Drugs.objects.bulk_create([Drugs(
            profile=profile, name='Тестовый препарат', catigories='Тест', day=1, time_day=1, intake='Тест',
        )])[0]
        Notification_drugs.objects.bulk_create([Notification_drugs(drugs=course, time='12:30')])
        schedule_all_morning_reminders()

        job = Schedule.objects.get(func='backend.tasks.send_medication_reminder')
        tasks.send_medication_reminder(*ast.literal_eval(job.args), **ast.literal_eval(job.kwargs))
        telegram.assert_not_called()
        self.assertEqual(max_send.call_args.args[0], 404)
        self.assertIn(course.name, max_send.call_args.args[1])

    @patch('backend.tasks.max_bot.send_message')
    @patch('backend.tasks.bot.send_message')
    def test_legacy_telegram_task_and_empty_max_configuration_are_compatible(self, telegram, max_send):
        profile = self.create_profile('legacy-telegram', telegram_id=202, max_id=303)
        tasks.send_morning_food_reminder(202)
        telegram.assert_called_once()
        max_send.assert_not_called()
        with patch('config.MAX_BOT', ''):
            tasks.send_morning_food_reminder(profile_id=profile.pk)
        self.assertEqual(telegram.call_count, 2)
        max_send.assert_not_called()

    @patch('backend.tasks.Thread')
    @patch('backend.tasks.max_bot.send_pdf')
    @patch('backend.tasks.bot.send_document')
    def test_pdf_delivery_uses_both_linked_messengers(self, telegram, max_send, thread):
        profile = self.create_profile('pdf-both', telegram_id=202, max_id=303)
        tasks.send_pdf_to_messengers_async(profile, b'%PDF', 'report.pdf', 'Отчёт')
        telegram.assert_not_called()
        thread.call_args.kwargs['target']()
        self.assertEqual(telegram.call_args.kwargs['chat_id'], 202)
        max_send.assert_called_once_with(303, b'%PDF', 'report.pdf', 'Отчёт')


@patch('config.MAX_BOT', BOT_TOKEN)
class MaxBotClientTests(SimpleTestCase):
    @patch('backend.max_bot.requests.get')
    def test_bot_identity_cached_per_token(self, get):
        token = 'identity-only-test-token'
        key = 'max-bot-identity:' + hashlib.sha256(token.encode()).hexdigest()
        cache.delete(key)
        self.addCleanup(cache.delete, key)
        get.return_value.status_code = 200
        get.return_value.json.return_value = {'username': 'app_bot', 'user_id': 99, 'is_bot': True}
        with patch('config.MAX_BOT', token):
            self.assertEqual(max_bot.bot_identity(), ('app_bot', 99))
            self.assertEqual(max_bot.bot_identity(), ('app_bot', 99))
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], max_bot.MAX_API_URL + '/me')
        self.assertFalse(get.call_args.kwargs['allow_redirects'])

    @patch('backend.max_bot.bot_identity', return_value=('app_bot', 99))
    @patch('backend.max_bot.requests.post')
    def test_register_webhook_and_receive_start(self, post, identity):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'success': True}
        call_command('setup_max_webhook', 'https://backend.example.com/', stdout=Mock())
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['url'], 'https://backend.example.com/api/max/webhook')
        self.assertEqual(payload['update_types'], ['bot_started', 'message_created'])
        post.reset_mock()
        client = APIClient()
        url = '/api/max/webhook'
        start = {'update_type': 'bot_started', 'timestamp': 123, 'user': {'user_id': 445}}
        self.assertEqual(client.post(url, start, format='json').status_code, 403)
        post.assert_not_called()
        client.credentials(HTTP_X_MAX_BOT_API_SECRET=payload['secret'])
        for _ in range(2):
            self.assertEqual(client.post(url, start, format='json').status_code, 200)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs['params'], {'user_id': 445})
        body = post.call_args.kwargs['json']
        self.assertEqual(body['text'], 'Добро пожаловать! Нажмите на кнопку ниже для открытия Web App.')
        button = body['attachments'][0]['payload']['buttons'][0][0]
        self.assertEqual(button['type'], 'open_app')
        self.assertEqual(button['text'], 'Открыть Web App')
        self.assertEqual(button['web_app'], 'app_bot')
        self.assertEqual(button['contact_id'], 99)
        valid = ('/start', '/start payload', '/start@app_bot', '  /Start@APP_BOT payload')
        for command in (*valid, '/start@other_bot', '/starter', 'привет'):
            post.reset_mock()
            event = {'update_type': 'message_created', 'message': {
                'body': {'text': command, 'mid': command}, 'sender': {'user_id': 446},
                'recipient': {'chat_type': 'dialog'},
            }}
            self.assertEqual(client.post(url, event, format='json').status_code, 200)
            if command in valid:
                post.assert_called_once()
                self.assertEqual(post.call_args.kwargs['params'], {'user_id': 446})
                self.assertEqual(post.call_args.kwargs['json'], body)
            else:
                post.assert_not_called()

    @patch('backend.max_bot.bot_identity', return_value=('app_bot', 99))
    @patch('backend.max_bot.requests.post')
    def test_rejected_keyboard_replaced_with_plain_link_once(self, post, identity):
        post.side_effect = [Mock(status_code=400), Mock(status_code=200)]
        client = APIClient()
        client.credentials(HTTP_X_MAX_BOT_API_SECRET=max_bot.webhook_secret())
        event = {'update_type': 'bot_started', 'user': {'user_id': 453}, 'timestamp': 12345}
        with self.assertLogs('backend.max_bot', level='WARNING'):
            for _ in range(2):
                self.assertEqual(client.post('/api/max/webhook', event, format='json').status_code, 200)
        self.assertEqual(post.call_count, 2)
        self.assertNotIn('attachments', post.call_args.kwargs['json'])
        self.assertIn('https://max.ru/app_bot?startapp=start', post.call_args.kwargs['json']['text'])
        self.assertEqual(post.call_args.kwargs['params'], {'user_id': 453})

    @patch('backend.max_bot.bot_identity', side_effect=ValueError)
    @patch('backend.max_bot.requests.post')
    def test_start_still_delivers_text_when_bot_info_unavailable(self, post, identity):
        post.return_value.status_code = 200
        with self.assertLogs('backend.max_bot', level='WARNING'):
            max_bot.send_welcome(123)
        self.assertIn('Добро пожаловать', post.call_args.kwargs['json']['text'])
        self.assertNotIn('attachments', post.call_args.kwargs['json'])

    @patch('backend.max_bot.requests.post')
    def test_sends_message_to_max_user_id_using_bot_token(self, post):
        post.return_value.status_code = 200
        max_bot.send_message(6000000001, 'Напоминание')
        self.assertEqual(post.call_args.args[0], 'https://platform-api2.max.ru/messages')
        self.assertEqual(post.call_args.kwargs['params'], {'user_id': 6000000001})
        self.assertEqual(post.call_args.kwargs['headers'], {'Authorization': BOT_TOKEN})
        self.assertEqual(post.call_args.kwargs['verify'], max_bot.MAX_CA)

    @patch('backend.max_bot.sleep')
    @patch('backend.max_bot.requests.post')
    def test_retries_attachment_while_max_processes_uploaded_pdf(self, post, sleep):
        def reply(status_code, body):
            response = Mock(status_code=status_code)
            response.json.return_value = body
            return response

        upload_url = 'https://omu.okcdn.ru/upload.do?sig=example'
        post.side_effect = [
            reply(200, {'url': upload_url}), reply(200, {'token': 'file-token'}),
            reply(400, {'code': 'attachment.not.ready'}), reply(200, {}),
        ]
        max_bot.send_pdf(303, b'%PDF', 'report.pdf', 'Отчёт')
        request_upload = post.call_args_list[1]
        self.assertEqual(request_upload.args[0], upload_url)
        self.assertEqual(request_upload.kwargs['files']['data'], ('report.pdf', b'%PDF', 'application/pdf'))
        self.assertNotIn('headers', request_upload.kwargs)
        self.assertEqual(post.call_args.kwargs['json']['attachments'][0]['payload']['token'], 'file-token')
        sleep.assert_called_once_with(0.5)
