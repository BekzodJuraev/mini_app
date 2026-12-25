import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Chat, Profile


class ProfileScaleTests(TestCase):
    def setUp(self):
        parent_user = User.objects.create(username='parent')
        user = User.objects.create(username=str(uuid4()))
        self.parent = Profile.objects.bulk_create([Profile(
            username=parent_user, name='Родитель', health_system={'Общий тонус': 9.8},
        )])[0]
        self.scores = {
            'Общий тонус': 3.7, 'Дыхательная система': {'Общий показатель': 3.4, 'Бронхи': 4},
            'Иммунная система': 2.5,
        }
        self.previous = {'Общий тонус': 7.1}
        self.member = Profile.objects.bulk_create([Profile(
            username=user, name='Артём', family=self.parent, gender='Мальчик', who_is='Сын',
            date_birth=date(date.today().year - 18, 1, 1),
            health_system=self.scores, previous_health_system=self.previous,
        )])[0]
        self.client = APIClient()
        self.parent_client = APIClient()
        self.parent_client.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=parent_user).key)
        self.token = Token.objects.create(user=user).key
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token)
        self.path = '/api/profile/healthsystem'

    def upgrade(self):
        response = self.client.post('/api/profile/upgrade-adult', {
            'login': 'grown-up', 'password': 'sample-123', 'password2': 'sample-123',
        }, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['token'], self.token)
        self.assertEqual(response.data['profile_id'], self.member.pk)
        return response.data['health_system']

    def test_upgrade_and_reopen_from_family_preserve_scores_and_history(self):
        previous = self.client.get(self.path).data
        self.assertEqual(self.upgrade(), previous['health_system'])
        row = self.parent_client.get('/api/relationship/list').data[0]
        self.assertEqual(row['health_system'], self.scores)
        self.assertEqual(row['profile_id'], self.member.pk)
        self.assertEqual(row['who_is'], 'son')
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + row['token'])
        self.assertEqual(self.client.get(self.path).data, previous)
        self.member.refresh_from_db()
        self.assertEqual(self.member.health_system, self.scores)
        self.assertEqual(self.member.previous_health_system, self.previous)
        self.assertEqual(self.member.gender, 'Мужчина')
        self.assertEqual(self.parent_client.get(self.path).data['health_system'][0]['value'], 9.8)

    def test_legacy_values_keep_their_scores_when_upgrading(self):
        raw = json.dumps([{'name': 'Общий тонус', 'value': '8,5'},
                          {'name': 'Иммунная система', 'value': '0'},
                          {'name': 'Дыхательная система', 'value': {'Общий показатель': '9.2'}}])
        Profile.objects.filter(pk=self.member.pk).update(health_system=raw)
        before = self.client.get(self.path).data['health_system']
        self.assertEqual([row['value'] for row in before], [8.5, 0, {'Общий показатель': 9.2}])
        self.assertEqual(self.upgrade(), before)
        self.assertEqual(self.client.get(self.path).data['health_system'], before)
        self.member.refresh_from_db()
        self.assertEqual(self.member.health_system, raw)

    @patch('backend.update.Thread')
    @patch('backend.views.Thread')
    @patch('backend.prompt.openai.ChatCompletion.create')
    def test_chat_sees_the_current_token_scores_even_with_empty_classification(self, complete, worker, _):
        def reply(content):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

        self.upgrade()
        question = 'Почему у меня все шкалы красные?'
        for client, label, value in [(self.client, 'none', 37), (self.parent_client, 'health_update', 98)]:
            complete.side_effect = [reply(label), reply('Тестовый ответ')]
            result = client.post('/api/profile/chat', {'message': question}, format='json')
            self.assertEqual(result.status_code, 200)
            messages = complete.call_args.kwargs['messages']
            data = json.loads(messages[1]['content'].split('\n\n', 1)[1])
            self.assertNotIn('user_family_members', data)
            self.assertEqual(data['current_profile_scales']['Общий тонус']['percent'], value)
            if client is self.client:
                self.assertEqual(data['user_info']['health_indicators_score'], self.scores)
                self.assertEqual(data['current_profile_scales']['Дыхательная система'],
                                 {'score': 3.4, 'percent': 34, 'color': 'red'})
        worker.assert_not_called()
        self.assertEqual(Chat.objects.filter(profile=self.member).count(), 1)
        self.member.refresh_from_db()
        self.assertEqual(self.member.health_system, self.scores)

    @patch('backend.update.Thread')
    @patch('backend.views.detect_context', return_value=[])
    @patch('backend.views.chat_system', return_value='Ответ')
    def test_empty_then_updated_scores_do_not_reuse_previous_or_parent_values(self, chat, *_):
        for raw, expected in [(None, {}), ({'Общий тонус': 8}, {
            'Общий тонус': {'score': 8, 'percent': 80, 'color': 'blue'},
        })]:
            Profile.objects.filter(pk=self.member.pk).update(health_system=raw)
            self.client.post('/api/profile/chat', {'message': 'А сейчас?'}, format='json')
            self.assertEqual(chat.call_args.kwargs['context_data']['current_profile_scales'], expected)
            if raw is None:
                self.assertEqual(self.client.get(self.path).data['health_system'], [])
