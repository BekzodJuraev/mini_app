from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import fitz
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Calories, Chat, Profile
from .health_events import symptom_onset


AT = datetime(2026, 12, 15, 10, tzinfo=timezone.utc)
BREATH = 'Задыхаюсь даже в покое и не могу договорить фразу.'
CHEST = 'Сильное давление в груди, боль в руке и холодный пот.'
STOMACH = 'У меня сильная боль в животе и рвота, даже воду не получается пить.'
ANKLE = 'Лодыжка сильно опухла, болит даже в покое. Я совсем не могу наступить на ногу.'
BETTER = 'Меня осмотрели, давление в груди прошло.'
AIR = 'Дыхательная система'
HEART = 'Сердечно-сосудистая система'
GUT = 'Пищеварительная система'
JOINT = 'Опорно-двигательный аппарат'
TOTAL = 'Общий показатель'


class ReportEventTests(TestCase):
    def setUp(self):
        user = User.objects.create(username='report-events')
        self.scores = {
            AIR: dict.fromkeys((TOTAL, 'Легкие', 'Бронхи', 'Трахея', 'Рёбра', 'Диафрагма', 'Носоглотка'), 6.6),
            HEART: dict.fromkeys((TOTAL, 'Пульс', 'Систолическое давление', 'Диастолическое давление'), 6.3),
            GUT: dict.fromkeys((TOTAL, 'Желудок', 'Печень', 'Пищевод', 'Толстый кишечник', 'Тонкий кишечник', 'Ротовая полость'), 8.4),
            JOINT: dict.fromkeys((TOTAL, 'Гибкость суставов', 'Мышцы', 'Позвоночник', 'Защита', 'Амортизация', 'Скелет'), 8.7),
            'Иммунная система': 9.1, 'Общий тонус': 7.8,
        }
        self.profile = Profile.objects.bulk_create([Profile(
            username=user, timezone='Europe/Moscow', health_system=self.scores, health_recommendations='Тест',
        )])[0]
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=user).key}')
        self.start_patch('backend.views.send_pdf_to_messengers_async')
        self.start_patch('backend.update.Thread')
        self.start_patch('backend.views.Thread')
        self.detect = self.start_patch('backend.views.detect_context', return_value=['user_info'])
        self.start_patch('backend.views.chat_system', return_value='Ответ ассистента')
        self.summary = self.start_patch('backend.report.generate_scales_summary_ai', return_value={
            'brief_summary': 'Состояние стабильное.', 'dynamics_analysis': 'Значимых изменений не выявлено.',
            'norms_comparison': 'Нет измерений.', 'personal_recommendations': 'Тест.',
        })
        self.diet = self.start_patch('backend.report_calories.get_nutrition_ai_analysis', return_value={
            'diet_report': 'За 13 декабря было 8% от новой цели.', 'general_recommendations': 'Достичь 8 процентов.',
        })
        self.start_patch('backend.views.now', return_value=AT)
        self.start_patch('django.utils.timezone.now', return_value=AT)

    def start_patch(self, target, **kwargs):
        mock = patch(target, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def pdf(self, url='/api/report/personal'):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        with fitz.open(stream=b''.join(response.streaming_content), filetype='pdf') as doc:
            return [' '.join(page.get_text().split()) for page in doc]

    def say(self, text):
        result = self.client.post('/api/profile/chat', {'message': text}, format='json')
        self.assertEqual(result.status_code, 200)
        rows = self.client.get('/api/profile/healthsystem').data['health_system']
        return {item['name']: item['value'] for item in rows}

    def test_daily_text_uses_same_goals_as_graph_even_if_ai_invents_a_percent(self):
        for day, kcal, goal in [(11, 321, None), (12, 477, 1000), (13, 160, None), (14, 600, 2000)]:
            with patch('django.utils.timezone.now', return_value=AT.replace(day=day)):
                if goal:
                    self.client.post('/api/nutrition', {'calories': goal})
                Calories.objects.bulk_create([Calories(profile=self.profile, saved=True, total={'ккал': kcal})])
        for url in ('/api/report/personal', '/api/report/calories'):
            page = self.pdf(url)[2]
            self.assertIn('13.12 — 160 ккал (16%)', page)
            self.assertIn('12.12 — 477 ккал (47,7%)', page)
            self.assertIn('14.12 — 600 ккал (30%)', page)
            self.assertIn('11.12 — 321 ккал', page)
            self.assertNotIn('321 ккал (', page)
            self.assertNotIn('8% от новой цели', page)
            self.assertNotIn('8 процентов', page)
            self.assertNotIn('user_goal', self.diet.call_args.args[0])

    def test_reexport_includes_old_chat_and_new_improvement_even_on_ai_failure(self):
        other = Profile.objects.bulk_create([Profile(username=User.objects.create(username='another'))])[0]
        with patch('django.utils.timezone.now', return_value=AT - timedelta(days=30)):
            Chat.objects.bulk_create([Chat(profile=self.profile, question='Задыхаюсь за границей периода')])
        Chat.objects.bulk_create([
            Chat(profile=other, question='Задыхаюсь чужой профиль'),
            Chat(profile=self.profile, question='У ребёнка болит живот'),
            Chat(profile=self.profile, question='Где открыть меню?'),
            *[Chat(profile=self.profile, question=q, answer='Чужой ответ') for q in (BREATH, CHEST, STOMACH, ANKLE)],
        ])
        page = self.pdf()[1]
        overview = page.split('Анализ динамики здоровья')[0]
        for symptom in ('одышка', 'давление в груди', 'боль в животе', 'рвота', 'отёк лодыжки'):
            self.assertIn(symptom, overview)
        for phrase in ('Задыхаюсь', 'давление в груди', 'боль в животе', 'Лодыжка'):
            self.assertIn(phrase, page)
        for phrase in ('ребёнка', 'чужой профиль', 'границей периода', 'Чужой ответ', 'меню', 'изменений не выявлено'):
            self.assertNotIn(phrase, page)
        self.pdf()
        self.assertEqual(self.summary.call_count, 1)
        Chat.objects.bulk_create([Chat(profile=self.profile, question='Меня осмотрели, одышка прошла.')])
        self.summary.side_effect = TimeoutError
        with self.assertLogs('backend.report', level='ERROR'):
            updated = self.pdf()[1]
        self.assertLess(updated.index('Задыхаюсь'), updated.index('одышка прошла'))
        self.assertNotIn('стабильн', updated)
        self.summary.side_effect = None
        self.assertIn('одышка прошла', self.pdf()[1])
        self.assertEqual(self.summary.call_count, 3)

    def test_only_in_period_chat_is_included_using_local_midnight(self):
        first = (AT - timedelta(days=30)).replace(hour=21)
        for instant, phrase in ((first - timedelta(seconds=1), 'Очень давно'), (first, 'Первая запись'),
                                (AT + timedelta(seconds=1), 'Будущая запись')):
            with patch('django.utils.timezone.now', return_value=instant):
                Chat.objects.bulk_create([Chat(profile=self.profile, question=f'{phrase}. {CHEST}')])
        page = self.pdf()[1]
        self.assertIn('16.11.2026 00:00', page)
        self.assertIn('Первая запись', page)
        self.assertNotIn('Очень давно', page)
        self.assertNotIn('Будущая запись', page)

    def test_onset_is_relative_to_chat_date_and_infection_is_not_a_diagnosis(self):
        with patch('django.utils.timezone.now', return_value=AT - timedelta(hours=12)):
            # Dec 14 UTC, already Dec 15 in Moscow.
            Chat.objects.bulk_create([Chat(
                profile=self.profile, question='Со вчерашнего вечера болит горло, кашель, насморк и температура 38,2.',
            )])
        self.summary.return_value = {
            'brief_summary': '15 декабря появились симптомы инфекции верхних дыхательных путей.',
            'dynamics_analysis': 'Симптомы начались 15.12.2026. Пациент отметил кашель.',
            'norms_comparison': 'Нет измерений.', 'personal_recommendations': 'Тест.',
        }
        page = self.pdf()[1]
        event = self.summary.call_args.args[0]['сообщения_о_самочувствии_за_30_дней'][0]
        self.assertEqual(event['дата_сообщения'], '15.12.2026 01:00')
        self.assertEqual(event['начало_симптомов'], '14.12.2026 вечером')
        overview = page.split('Анализ динамики здоровья')[0]
        for text in ('кашель', 'боль в горле', 'насморк', 'температура 38,2', 'только как предположение'):
            self.assertIn(text, overview)
        self.assertIn('симптомы начались 14.12.2026 вечером', page)
        self.assertIn('Сообщение 15.12.2026 01:00', page)
        self.assertNotIn('начались 15.12', page)
        self.assertNotIn('симптомы инфекции', page)
        self.assertEqual(self.pdf()[1], page)
        self.assertEqual(self.summary.call_count, 1)

    def test_relative_onset_date_rollover_and_explicit_dates(self):
        sent = AT.replace(month=1, day=1).date()
        for phrase, expected in (
            ('Со вчерашнего вечера', '31.12.2025 вечером'),
            ('С вчерашнего утра', '31.12.2025 утром'),
            ('Одышка появилась позавчера ночью', '30.12.2025 ночью'),
            ('С 31 декабря', '31.12.2025'), ('С 31.12.2025', '31.12.2025'),
            ('Болит живот', None), ('Вчера меня осмотрели', None), ('С 30 февраля', None),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(symptom_onset(phrase, sent), expected)

    def test_question_after_complaint_and_followup_are_included_even_in_old_rows(self):
        for stored in (None, {}):
            with self.subTest(stored=stored):
                self.profile.chat.all().delete()
                Chat.objects.bulk_create([
                    Chat(profile=self.profile, health_events=stored, question=(
                        'Со вчерашнего вечера болит горло, кашель, насморк и температура 38,2. '
                        'Может быть, это инфекция?'
                    )),
                    Chat(profile=self.profile, question='Меня осмотрели, стало легче, горло уже не болит.'),
                ])
                page = self.pdf()[1]
                self.assertIn('14.12.2026 вечером', page)
                self.assertIn('стало легче', page)
                self.assertIn('только как предположение', page)
                self.assertNotIn('Состояние стабильное', page)

    def test_onset_survives_ai_outage_and_recovery_has_no_invented_onset(self):
        self.say('Со вчерашнего вечера сильная одышка, задыхаюсь в покое.')
        self.say('Меня осмотрели, одышка прошла.')
        self.summary.side_effect = TimeoutError
        with self.assertLogs('backend.report', level='ERROR'):
            page = self.pdf()[1]
        self.assertIn('14.12.2026 вечером', page)
        self.assertIn('одышка прошла', page)
        self.assertEqual(page.count('Начало симптомов со слов пользователя'), 1)
        self.assertNotIn('Инфекция', page)

    def test_implicit_improvement_uses_last_topic_and_does_not_inflate_all_scores(self):
        self.say(CHEST)
        low = self.say(BREATH)
        better = self.say('После осмотра стало легче.')
        self.assertGreater(better[AIR][TOTAL], low[AIR][TOTAL])
        self.assertLess(better[AIR][TOTAL], 6.6)
        self.assertEqual(better[HEART], low[HEART])
        normal = self.say('Меня осмотрели, одышка прошла.')
        self.assertEqual(normal[AIR][TOTAL], 6.6)
        self.assertEqual(normal[HEART], low[HEART])
        self.assertIn('После осмотра стало легче', self.pdf()[1])

    def test_semantic_tags_work_without_russian_keywords_and_on_flat_scales(self):
        Profile.objects.filter(pk=self.profile.pk).update(health_system={HEART: 6.3, GUT: 8.4})
        self.detect.return_value = ['user_info', 'health_update', 'event:chest:severe']
        low = self.say('Intense chest pressure with cold sweats.')
        self.assertLessEqual(low[HEART], 3.9)
        self.assertEqual(low[GUT], 8.4)
        self.detect.return_value = ['user_info', 'health_update', 'event:chest:resolved']
        self.assertEqual(self.say('The pressure has gone away.')[HEART], 6.3)

    def test_recovery_for_an_episode_from_before_event_tracking(self):
        Chat.objects.bulk_create([Chat(profile=self.profile, question=CHEST)])
        after = self.say(BETTER)
        self.assertGreater(after[HEART][TOTAL], 6.3)
        self.assertEqual(self.say(BETTER), after)
        self.assertEqual(after[AIR], self.scores[AIR])

    def test_new_chat_changes_pdf_even_for_unchanged_scores(self):
        self.say(CHEST)
        self.pdf()
        self.say('По-прежнему сильное давление в груди и холодный пот.')
        page = self.pdf()[1]
        self.assertIn('По-прежнему', page)
        self.assertEqual(self.summary.call_count, 2)
        self.assertEqual(len(self.summary.call_args.args[0]['сообщения_о_самочувствии_за_30_дней']), 2)

    def test_severe_complaints_and_recovery_are_visible_immediately_and_independently(self):
        for text, name in ((BREATH, AIR), (CHEST, HEART), (STOMACH, GUT), (ANKLE, JOINT)):
            scores = self.say(text)
            self.assertLessEqual(scores[name][TOTAL], 3.9)
            self.assertEqual(scores['Иммунная система'], 9.1)
        self.assertEqual(scores[HEART]['Пульс'], 6.3)
        improved = self.say(BETTER)
        self.assertGreater(improved[HEART][TOTAL], scores[HEART][TOTAL])
        self.assertLessEqual(improved[HEART][TOTAL], 6.3)
        for name in (GUT, JOINT, AIR):
            self.assertEqual(improved[name], scores[name])
        self.assertEqual(improved, self.say(BETTER))
        self.assertIn('давление в груди прошло', self.pdf()[1])

    def test_each_complaint_only_affects_its_own_scale(self):
        for text, target in ((ANKLE, JOINT), (BREATH, AIR), (CHEST, HEART), (STOMACH, GUT)):
            with self.subTest(target=target):
                Profile.objects.filter(pk=self.profile.pk).update(health_system=self.scores)
                scores = self.say(text)
                self.assertLessEqual(scores[target][TOTAL], 3.9)
                for name in (AIR, HEART, JOINT, GUT):
                    if name != target:
                        self.assertEqual(scores[name], self.scores[name])

    def test_third_party_hypothetical_and_negative_complaints_are_excluded(self):
        for text in ('У мамы сильное давление в груди и холодный пот.', 'У ребёнка сильно опухла лодыжка.',
                     'Что делать, если не могу дышать?', 'Одышки нет, грудь не болит, хожу как обычно.'):
            self.assertEqual(self.say(text), self.scores)
        self.assertNotIn('холодный пот', self.pdf()[1])

    def test_two_symptoms_in_one_message_recover_independently(self):
        low = self.say(BREATH + ' ' + CHEST)
        self.assertLessEqual(low[AIR][TOTAL], 3.9)
        self.assertLessEqual(low[HEART][TOTAL], 3.9)
        scores = self.say('Одышка прошла, но сильное давление в груди не прошло.')
        self.assertGreater(scores[AIR][TOTAL], low[AIR][TOTAL])
        self.assertEqual(scores[HEART], low[HEART])
