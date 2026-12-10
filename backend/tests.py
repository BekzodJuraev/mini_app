from copy import deepcopy
from datetime import date, datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import patch

import fitz
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import (
    Calories, Chat, Check_Drugs, ChildMeasurement, Consultation, DoctorProfile, Drugs,
    Notification_drugs, NutritionGoal, Profile,
)
from .report import format_smoking_from_history
from .report_calories import calculate_monthly_nutrition_stats, update_nutrition_ai_report_for_profile
from .report_medications import calculate_monthly_medication_stats
from .views import build_medication_chart


class HealthReportRegressionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='report-test')
        self.profile = Profile.objects.bulk_create([Profile(username=self.user, timezone='Asia/Tashkent')])[0]
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def read_pdf(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        with fitz.open(stream=b''.join(response.streaming_content), filetype='pdf') as pdf:
            return '\n'.join(page.get_text() for page in pdf)

    def test_smoking_duration_uses_russian_year_forms(self):
        for years, suffix in ((1, 'год'), (3, 'года'), (5, 'лет'), (11, 'лет'), (21, 'год'), (24, 'года')):
            with self.subTest(years=years):
                history = {'now_smoke': 'yes', 'smoke_per_day_count': 8, 'exp_smoke_years': str(years)}
                self.assertEqual(format_smoking_from_history(history, None), f'Курит: 8 сигарет в день, стаж {years} {suffix}')

    def test_report_counts_only_due_medication_checks_after_local_midnight(self):
        report_at = datetime(2026, 12, 2, 19, 3, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=report_at):
            response = self.client.post('/api/drugs/create', {
                'name': 'Тест', 'catigories': 'Тест', 'time_day': 3, 'day': 1, 'intake': 'Тест',
            })
            self.assertEqual(response.status_code, 201)
            course = Drugs.objects.get(pk=response.data['id'])
            taken, missed, future = Notification_drugs.objects.bulk_create([
                Notification_drugs(drugs=course, time=scheduled)
                for scheduled in ('00:01', '00:02', '23:59')
            ])
            self.assertEqual(self.client.post(f'/api/drugs/check/{taken.pk}').status_code, 200)
            self.assertEqual(Check_Drugs.objects.get(notification=taken).date, course.created_at)
            saved = self.client.get('/api/drugs/list').data[0]['notification']
            self.assertEqual({dose['id']: dose['is_taken'] for dose in saved}, {
                taken.pk: True, missed.pk: False, future.pk: False,
            })

            first = calculate_monthly_medication_stats(self.profile, report_at)
            self.assertEqual(first['percentages_list'][-1], 50.0)
            self.assertEqual((first['total_taken'], first['total_planned']), (1, 2))
            self.assertEqual(self.client.post(f'/api/drugs/check/{future.pk}').status_code, 200)
            self.assertEqual(calculate_monthly_medication_stats(self.profile, report_at)['percentages_list'][-1], 50.0)
            self.assertEqual(self.client.post(f'/api/drugs/check/{missed.pk}').status_code, 200)
            self.assertEqual(calculate_monthly_medication_stats(self.profile, report_at)['percentages_list'][-1], 100.0)

    def test_nutrition_chart_uses_historical_goal_and_water_once(self):
        entry_at = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
        change_at = datetime(2026, 12, 3, 1, tzinfo=timezone.utc)
        with patch('django.utils.timezone.now', return_value=entry_at):
            goal = NutritionGoal.objects.create(profile=self.profile, calories=1000)
            Calories.objects.bulk_create([Calories(
                profile=self.profile, saved=True, detail=[{'вода': 0.03}], total={'ккал': 477}, water_intake=0.35,
            )])
        with patch('django.utils.timezone.now', return_value=change_at):
            goal.calories = 2000
            goal.save()
            stats = calculate_monthly_nutrition_stats(self.profile)

        index = stats['dates_list'].index(entry_at.date())
        self.assertEqual(stats['percentages_list'][index], 47.7)
        self.assertIsNone(stats['percentages_list'][index - 1])
        self.assertEqual(stats['goal']['calories'], 2000)
        self.assertEqual(stats['averages']['water_liters'], 0.35)
        with patch('backend.report_calories.get_nutrition_ai_analysis', return_value={
            'diet_report': 'Среднее потребление воды 0,38 л.',
            'general_recommendations': 'Поддерживайте регулярный режим питания.',
        }) as generate:
            report = update_nutrition_ai_report_for_profile(self.profile, stats)
        self.assertNotIn('water_liters', generate.call_args.args[0]['monthly_averages'])
        self.assertEqual(report.diet_report, '')
        self.assertTrue(report.general_recommendations)

    @patch('backend.views.send_pdf_to_messengers_async')
    @patch('backend.views.update_nutrition_ai_report_for_profile', return_value=None)
    @patch('backend.views.get_or_update_scales_summary_report', return_value=SimpleNamespace(
        brief_summary='', dynamics_analysis='', norms_comparison='', personal_recommendations='',
    ))
    @patch('backend.views.build_medication_chart', wraps=build_medication_chart)
    def test_nutrition_statistics_and_both_pdfs_keep_old_goal_and_show_record_without_goal(self, chart, *_):
        Profile.objects.filter(pk=self.profile.pk).update(timezone='Europe/Moscow')
        self.profile.refresh_from_db()
        statistics_url = '/api/calories/statistics/monthly?year=2026&month=12'
        no_goal_at = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        old_goal_at = datetime(2026, 12, 6, 20, 30, tzinfo=timezone.utc)
        new_goal_at = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)

        with patch('django.utils.timezone.now', return_value=no_goal_at):
            Calories.objects.bulk_create([Calories(profile=self.profile, saved=True, total={'ккал': 100})])
        with patch('django.utils.timezone.now', return_value=old_goal_at):
            self.assertEqual(self.client.post('/api/nutrition', {'calories': 1000}).status_code, 201)
            Calories.objects.bulk_create([
                Calories(profile=self.profile, saved=True, total={'ккал': 160}),
                Calories(profile=self.profile, saved=False, total={'ккал': 800}),
            ])
            self.assertEqual(self.client.get(statistics_url).data['daily_details']['2026-12-06']['percentage'], 16)

        with patch('django.utils.timezone.now', return_value=new_goal_at), patch('backend.views.now', return_value=new_goal_at):
            self.assertEqual(self.client.patch('/api/nutrition', {'calories': 2000}, format='json').status_code, 200)
            Calories.objects.bulk_create([Calories(profile=self.profile, saved=True, total={'ккал': 400})])
            statistics = self.client.get(statistics_url).data
            days = statistics['daily_details']
            self.assertIsNone(days['2026-12-05']['percentage'])
            self.assertEqual(days['2026-12-05']['fact']['calories'], 100)
            self.assertEqual(days['2026-12-06']['percentage'], 16)
            self.assertEqual(days['2026-12-06']['goal']['calories'], 1000)
            self.assertEqual(days['2026-12-07']['percentage'], 20)
            self.assertEqual(statistics['average_monthly_percent'], 18)

            for url in ('/api/report/personal', '/api/report/calories'):
                with self.subTest(url=url):
                    rendered = self.read_pdf(self.client.get(url))
                    self.assertIn('05.12 — 100 ккал', rendered)
                    self.assertIn('Оранжевые отметки', rendered)
                    dates, percentages = chart.call_args.args
                    values = dict(zip(dates, percentages))
                    self.assertIsNone(values[date(2026, 12, 5)])
                    self.assertEqual(values[date(2026, 12, 6)], 16)
                    self.assertEqual(values[date(2026, 12, 7)], 20)
                    self.assertEqual(chart.call_args.kwargs['recorded_dates'][date(2026, 12, 5)], 100)

    @patch('backend.views.Thread')
    @patch('backend.update.Thread')
    @patch('backend.views.evaluate_food_healthiness', return_value='good')
    @patch('backend.views.calories_edit')
    @patch('backend.models.async_task', side_effect=OSError(5, 'Input/output error'))
    def test_photo_portions_update_same_record_before_and_after_save(self, queue, ai_edit, *_):
        water = {'еда': 'Вода', 'вес': 300, 'ккал': 0, 'вода': 0.3}
        banana = {'еда': 'Бананы', 'вес': 100, 'ккал': 90, 'белок': 1, 'углеводы': 23}
        record = Calories.objects.create(profile=self.profile, detail=[water, banana], water_intake=0.3)
        NutritionGoal.objects.create(profile=self.profile, calories=50)
        edit_url = f'/api/calories/edit?id={record.pk}'
        self.assertEqual(self.client.get(edit_url).status_code, 200)

        draft = self.client.post(edit_url, {
            'message': 'Вода — 600, Бананы — 100',
            'current_details': [{'еда': 'Вода', 'вес': 600}, {'еда': 'Бананы', 'вес': 100, 'ккал': 0}],
        }, format='json')
        self.assertEqual(draft.status_code, 200)
        self.assertEqual((draft.data['id'], draft.data['detail'][0]['вес'], draft.data['water_intake']), (record.pk, 600, 0.6))
        record.refresh_from_db()
        self.assertFalse(record.saved)
        self.assertEqual(record.detail, draft.data['detail'])
        self.assertEqual(self.client.get('/api/calories/chat').data[0]['detail'][0]['вес'], 600)

        with self.assertLogs('backend.models', level='ERROR'):
            self.assertEqual(self.client.patch(f'/api/calories/{record.pk}').status_code, 200)
            result = self.client.post(edit_url, {
                'message': 'Вода — 600, Бананы — 590',
                'current_details': [draft.data['detail'][0], banana, {**banana, 'вес': 590}],
            }, format='json')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.data['detail']), 2)
        updated_banana = result.data['detail'][1]
        self.assertEqual((updated_banana['вес'], updated_banana['ккал'], updated_banana['белок']), (590, 531, 5.9))
        self.assertEqual(result.data['total']['углеводы'], 135.7)
        self.assertEqual(Calories.objects.filter(profile=self.profile).count(), 1)
        record.refresh_from_db()
        self.assertTrue(record.saved)
        self.assertEqual(record.detail, result.data['detail'])
        self.assertEqual(self.client.get('/api/calories/chat').data[0]['detail'], result.data['detail'])
        self.assertEqual(queue.call_count, 2)
        ai_edit.assert_not_called()

    @override_settings(CACHES={
        'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'pdf-locale-test'},
    })
    @patch('backend.views.send_pdf_to_messengers_async')
    @patch('backend.views.get_or_update_scales_summary_report')
    @patch('backend.pdf_localization.openai.ChatCompletion.create')
    def test_pdf_download_survives_translation_errors_and_retries_translation(self, translate, health_report, _telegram):
        health_report.return_value = SimpleNamespace(
            brief_summary='Тестовое описание шкал.', dynamics_analysis='',
            norms_comparison='', personal_recommendations='',
        )

        def pdf_text(lang):
            response = self.client.get('/api/report/personal', HTTP_ACCEPT_LANGUAGE=lang)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['Content-Language'], lang.split('-')[0])
            pdf_bytes = b''.join(response.streaming_content)
            with fitz.open(stream=pdf_bytes, filetype='pdf') as report:
                return '\n'.join(page.get_text() for page in report)

        for lang, section, translated, footer, unavailable in (
            ('en-US', 'General health', 'Test overview.', 'Page 1/4', 'Translation of this section is temporarily unavailable.'),
            ('uz-Latn', 'Umumiy salomatlik holati', 'Sinov xulosasi.', 'bet 1/4', 'Bu bo‘lim tarjimasi vaqtincha mavjud emas.'),
        ):
            with self.subTest(lang=lang):
                cache.clear()
                translate.reset_mock()
                translate.side_effect = TimeoutError

                with self.assertLogs('backend.pdf_localization', level='WARNING'):
                    rendered = pdf_text(lang)
                self.assertIn(section, rendered)
                self.assertIn(footer, rendered)
                self.assertIn(unavailable, rendered)
                self.assertNotIn('Тестовое описание шкал', rendered)
                self.assertEqual(translate.call_count, 1)

                translate.side_effect = lambda **kwargs: {'choices': [{'message': {
                    'content': json.dumps({key: translated for key in json.loads(kwargs['messages'][-1]['content'])}),
                }}]}
                self.assertIn(translated, pdf_text(lang))
                self.assertIn(translated, pdf_text(lang))
                self.assertEqual(translate.call_count, 2)

    @patch('backend.views.send_pdf_to_messengers_async')
    @patch('backend.views.get_or_update_scales_summary_report', return_value=SimpleNamespace(
        brief_summary='', dynamics_analysis='', norms_comparison='', personal_recommendations='',
    ))
    @patch('backend.pdf_localization.openai.ChatCompletion.create', side_effect=TimeoutError)
    def test_general_pdf_localizes_city_and_transliterates_name_without_translation_service(self, *_):
        full_name = 'Медаватар Дарья Тестовна'
        Profile.objects.filter(pk=self.profile.pk).update(
            name='Дарья', lastname='Медаватар', middle_name='Тестовна', place_of_residence='Москва',
        )
        self.profile.refresh_from_db()
        for lang, city, expected_name in (
            ('ru', 'Москва', full_name),
            ('en', 'Moscow', 'Medavatar Darya Testovna'),
            ('uz', 'Moskva', 'Medavatar Darya Testovna'),
        ):
            with self.subTest(lang=lang):
                rendered = self.read_pdf(self.client.get('/api/report/personal', HTTP_ACCEPT_LANGUAGE=lang))
                self.assertIn(city, rendered)
                self.assertIn(expected_name, rendered)
                if lang != 'ru':
                    self.assertNotIn(full_name, rendered)
                    self.assertNotIn('Москва', rendered)

    @patch('backend.views.send_pdf_to_messengers_async')
    @patch('backend.pdf_localization.openai.ChatCompletion.create', side_effect=TimeoutError)
    def test_child_tracking_pdf_exports_partially_filled_measurements_on_all_three_languages(self, translate, _telegram):
        Profile.objects.filter(pk=self.profile.pk).update(name='Дарья', date_birth=date(2025, 6, 2))
        self.profile.refresh_from_db()
        measurement = ChildMeasurement.objects.create(
            child=self.profile, scheduled_date=date(2026, 12, 6), actual_date=date(2026, 12, 6),
        )
        ChildMeasurement.objects.create(child=self.profile, scheduled_date=date(2026, 12, 22))
        url = '/api/baby/tracking/download'
        self.assertEqual(self.client.get(url, HTTP_ACCEPT_LANGUAGE='en').status_code, 400)
        self.assertEqual(self.client.post(
            f'/api/baby/tracking/physical/{measurement.pk}', {'height_cm': 72, 'weight_kg': 9.2}, format='json',
        ).status_code, 200)
        self.assertEqual(self.client.post(
            f'/api/baby/tracking/regime/{measurement.pk}',
            {'feeding_type': ['Грудное молоко', 'Вода'], 'sleep_quality': 'Хороший'}, format='json',
        ).status_code, 200)
        measurement.refresh_from_db()
        self.assertEqual(measurement.status, 'pending')

        for lang, title in (
            ('ru', 'Отчёт наблюдений ребёнка'), ('en', 'Child tracking report'), ('uz', 'Bola kuzatuvi hisoboti'),
        ):
            with self.subTest(lang=lang):
                translate.reset_mock()
                if lang == 'ru':
                    response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
                    translate.assert_not_called()
                else:
                    with self.assertLogs('backend.pdf_localization', level='WARNING'):
                        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=lang)
                    translate.assert_called_once()
                self.assertEqual(response['Content-Language'], lang)
                rendered = self.read_pdf(response)
                self.assertIn(title, rendered)
                self.assertIn('Дарья' if lang == 'ru' else 'Darya', rendered)
                self.assertIn('72', rendered)
                self.assertIn('9.2', rendered)
                self.assertNotIn('22.12.2026', rendered)


class ChatHealthUpdateTests(TestCase):
    system_name = 'Опорно-двигательный аппарат'
    complaint = 'Уже неделю болит колено, боль 7 из 10, оно отекает и мешает ходить.'
    generic_reply = 'Понял. Уточните детали.'

    def setUp(self):
        user = User.objects.create(username='chat-health-test')
        self.initial_scores = {
            self.system_name: dict.fromkeys((
                'Общий показатель', 'Скелет', 'Мышцы', 'Защита', 'Гибкость суставов', 'Амортизация', 'Позвоночник',
            ), 9.6),
            'Иммунная система': 9.6,
            'Общий тонус': 9.6,
        }
        self.profile = Profile.objects.bulk_create([Profile(
            username=user, gender='male', date_birth=date(1990, 1, 1),
            health_system=deepcopy(self.initial_scores), health_recommendations='Тест',
        )])[0]
        token = Token.objects.create(user=user)
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    @staticmethod
    def reply(content):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    @patch('backend.views.db.connections.close_all')
    @patch('backend.update.Thread')
    @patch('backend.views.Thread')
    @patch('backend.prompt.openai.ChatCompletion.create')
    def test_chat_updates_joint_score_from_own_complaint_with_generic_answer(self, completion, thread, *_):
        updated = deepcopy(self.initial_scores)
        updated[self.system_name]['Гибкость суставов'] = 7.8
        completion.side_effect = [
            self.reply('user_info, health_update.'),
            self.reply(self.generic_reply),
            {'choices': [{'message': {'content': json.dumps(updated, ensure_ascii=False)}}]},
        ]
        response = self.client.post('/api/profile/chat', {'message': f' {self.complaint} '}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['message'], self.generic_reply)
        self.assertEqual(Chat.objects.get(profile=self.profile).question, self.complaint)
        thread.return_value.start.assert_called_once()
        thread.call_args.kwargs['target']()

        update_prompt = completion.call_args.kwargs['messages'][-1]['content']
        self.assertIn(f'Сообщение-лог пользователя: "{self.complaint}"', update_prompt)
        self.assertNotIn(self.generic_reply, update_prompt)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.previous_health_system, self.initial_scores)
        response = self.client.get('/api/profile/healthsystem')
        stats = {row['name']: row['value'] for row in response.data['health_system']}
        self.assertEqual(stats[self.system_name]['Гибкость суставов'], 7.8)
        self.assertEqual(stats[self.system_name]['Общий показатель'], 9.3)
        self.assertEqual(stats[self.system_name]['Мышцы'], 9.6)
        self.assertEqual(stats['Иммунная система'], 9.6)

    @patch('backend.views.db.connections.close_all')
    @patch('backend.update.Thread')
    @patch('backend.views.Thread')
    @patch('backend.prompt.openai.ChatCompletion.create')
    def test_severe_loss_of_weight_bearing_reduces_joint_score_more_than_mild_pain(self, completion, thread, *_):
        initial = {self.system_name: dict.fromkeys(self.initial_scores[self.system_name], 8.7), 'Иммунная система': 9.6}
        Profile.objects.filter(pk=self.profile.pk).update(health_system=initial)

        for complaint, severe, joint_score, overall in (
            ('Лодыжка немного болит, отёка нет, хожу как обычно.', False, 8.7, 8.7),
            ('Лодыжка сильно опухла, болит даже в покое. Я совсем не могу наступить на ногу.', True, 2.5, 7.7),
        ):
            with self.subTest(complaint=complaint):
                updated = deepcopy(initial)
                updated['severe_joint_mobility_limitation'] = severe
                if severe:
                    updated[self.system_name]['Гибкость суставов'] = 8.6
                completion.side_effect = [
                    self.reply('user_info, health_update'), self.reply(self.generic_reply),
                    {'choices': [{'message': {'content': json.dumps(updated, ensure_ascii=False)}}]},
                ]
                self.assertEqual(self.client.post('/api/profile/chat', {'message': complaint}, format='json').status_code, 200)
                thread.call_args.kwargs['target']()
                response = self.client.get('/api/profile/healthsystem')
                stats = {item['name']: item['value'] for item in response.data['health_system']}
                self.assertEqual(stats[self.system_name]['Гибкость суставов'], joint_score)
                self.assertEqual(stats[self.system_name]['Общий показатель'], overall)
                self.assertEqual(stats[self.system_name]['Мышцы'], 8.7)
                self.assertEqual(stats['Иммунная система'], 9.6)
                self.assertNotIn('severe_joint_mobility_limitation', stats)

    @patch('backend.update.Thread')
    @patch('backend.views.Thread')
    @patch('backend.prompt.openai.ChatCompletion.create')
    def test_child_complaint_does_not_schedule_adult_health_update(self, completion, thread, _profile_thread):
        completion.side_effect = [self.reply('user_family_members,user_children_health'), self.reply(self.generic_reply)]
        response = self.client.post('/api/profile/chat', {'message': 'У ребёнка болит и отекает колено.'}, format='json')

        self.assertEqual(response.status_code, 200)
        thread.assert_not_called()
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.health_system, self.initial_scores)


class ConsultationMatchingTests(TestCase):
    def setUp(self):
        patient = User.objects.create(username='consultation-matching-test')
        self.profile = Profile.objects.bulk_create([Profile(username=patient)])[0]
        self.client = APIClient()
        self.client.force_authenticate(patient)
        self.neurologist = DoctorProfile.objects.create(
            telegram_id='901', full_name='Тестовый невролог', specialization='Невролог', is_online=True,
        )
        self.cardiologist = DoctorProfile.objects.create(
            telegram_id='902', full_name='Тестовый кардиолог', specialization='Кардиолог', is_online=True,
        )
        Consultation.objects.create(client=self.profile, doctor=self.neurologist, status='completed')
        self.create_url = '/api/client/consultations/create'

    @patch('backend.doctor_search.openai.ChatCompletion.create')
    def test_uses_complaint_to_match_free_doctor_after_completed_consultation(self, generate):
        generate.return_value = {'choices': [{'message': {
            'content': json.dumps({'suitable_doctor_ids': [self.neurologist.pk]}),
        }}]}
        result = self.client.post(self.create_url, {'complaint': 'нужен невролог'}, format='multipart')

        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['doctor']['id'], self.neurologist.pk)
        self.assertEqual(result.data['status'], 'waiting_payment')
        self.assertIn('"complaint": "нужен невролог"', generate.call_args.kwargs['messages'][1]['content'])
        self.assertFalse(Consultation.objects.get(pk=result.data['consultation_id']).initial_file)

    @patch('backend.doctor_search.openai.ChatCompletion.create')
    def test_distinguishes_empty_match_from_invalid_ai_response(self, generate):
        for doctor_ids, expected_status in (([], 200), ([9999], 503), ('invalid', 503)):
            with self.subTest(doctor_ids=doctor_ids):
                generate.return_value = {'choices': [{'message': {
                    'content': json.dumps({'suitable_doctor_ids': doctor_ids}),
                }}]}
                result = self.client.post(self.create_url, {'complaint': 'нужен невролог'}, format='multipart')
                self.assertEqual(result.status_code, expected_status)
                if expected_status == 200:
                    self.assertFalse(result.data['doctor_found'])
                else:
                    self.assertEqual(result.data['detail'].code, 'doctor_matching_unavailable')
        self.assertFalse(Consultation.objects.filter(client=self.profile, status='waiting_payment').exists())

    @patch('backend.doctor_search.openai.ChatCompletion.create', side_effect=TimeoutError)
    def test_provider_timeout_neither_creates_nor_reassigns_consultation(self, _generate):
        result = self.client.post(self.create_url, {'complaint': 'нужен невролог'}, format='multipart')
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.data['detail'].code, 'doctor_matching_unavailable')
        self.assertFalse(Consultation.objects.filter(client=self.profile, status='waiting_payment').exists())

        self.neurologist.is_online = False
        self.neurologist.save(update_fields=['is_online'])
        pending = Consultation.objects.create(
            client=self.profile, doctor=self.neurologist, status='waiting_payment', is_paid=False,
        )
        result = self.client.post(f'/api/client/consultations/{pending.pk}/pay', {'payment_method': 'card'})
        self.assertEqual(result.status_code, 503)
        pending.refresh_from_db()
        self.assertEqual(pending.doctor_id, self.neurologist.pk)
        self.assertEqual(pending.status, 'waiting_payment')
