from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from . import tasks
from .avatar_generator import avatar_gender, generate_avatars_for_profile
from .models import Notification, Profile, Tests
from .validate_photo import select_avatar_face


class AppTestCase(TestCase):
    def setUp(self):
        user = User.objects.create(username='local-test')
        self.profile = Profile.objects.bulk_create([
            Profile(username=user, telegram_id=321, max_id=654),
        ])[0]
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=user).key)


class AvatarPhotoTests(AppTestCase):
    @staticmethod
    def face(width, height, score):
        return SimpleNamespace(bbox=[0, 0, width, height], det_score=score)

    @patch('backend.update.Thread')
    @patch('backend.validate_photo.InsightFaceSingleton.get_app')
    def test_upload_ignores_poster_but_rejects_second_person(self, get_app, _):
        image = cv2.imencode('.jpg', np.zeros((303, 227, 3), dtype=np.uint8))[1].tobytes()

        def upload(faces):
            get_app.return_value.get.return_value = faces
            photo = SimpleUploadedFile('portrait.jpg', image, content_type='image/jpeg')
            return self.client.patch('/api/profile/update', {'photo': photo}, format='multipart')

        main = self.face(34, 46, 0.859)
        with TemporaryDirectory() as temp, self.settings(MEDIA_ROOT=temp):
            accepted = upload([self.face(12, 14, 0.512), main])
            self.assertEqual(accepted.status_code, 200, accepted.data)
            self.profile.refresh_from_db()
            saved = self.profile.photo.name
            self.assertEqual(Path(self.profile.photo.path).read_bytes(), image)
            rejected = upload([main, self.face(28, 40, 0.92)])
            self.assertEqual(rejected.status_code, 400)
            self.assertIn('несколько лиц', rejected.data['errors']['photo'][0])
            self.profile.refresh_from_db()
            self.assertEqual(self.profile.photo.name, saved)

    def test_face_selection_by_confidence_and_relative_area(self):
        main = self.face(100, 100, 0.85)
        for other in (self.face(30, 40, 0.98), self.face(110, 110, 0.55)):
            for faces in ([main, other], [other, main]):
                self.assertIs(select_avatar_face(faces)[0], main)
        self.assertIsNone(select_avatar_face([main, self.face(40, 50, 0.6)])[0])
        self.assertIn('не найдено', select_avatar_face([])[1])
        unclear = self.face(100, 100, 0.55)
        for faces in ([unclear], [unclear, self.face(20, 20, 0.99)]):
            self.assertIn('неуверенно', select_avatar_face(faces)[1])


class AvatarGenderTests(AppTestCase):
    def test_template_folder(self):
        for value in ('Мужчина', ' мальчик ', 'Мужской', 'male', 'MALE'):
            self.assertEqual(avatar_gender(value), 'male')
        for value in ('Женщина', 'ДЕВОЧКА', 'женский', 'female', ' girl '):
            self.assertEqual(avatar_gender(value), 'female')
        for value in (None, '', 'unknown', '../male'):
            self.assertIsNone(avatar_gender(value))

    @patch('backend.views.Thread')
    @patch('backend.update.Thread')
    @patch('backend.avatar_generator.get_swapper')
    @patch('backend.avatar_generator.InsightFaceSingleton.get_app')
    def test_api_and_generator_use_the_family_profiles_own_templates(self, face_app, swapper, _, worker):
        person = SimpleNamespace(bbox=[0, 0, 2, 2], det_score=0.86)
        weak_detection = SimpleNamespace(bbox=[0, 0, 3, 3], det_score=0.51)
        face_app.return_value.get.side_effect = [[weak_detection, person], [person]] * 2
        swapper.return_value.get.side_effect = lambda img, *args, **kwargs: img
        Profile.objects.filter(pk=self.profile.pk).update(generated_avatars=['/parent/normal.png'])
        with TemporaryDirectory() as temp, self.settings(BASE_DIR=temp, MEDIA_ROOT=temp):
            image = np.zeros((4, 4, 3), dtype=np.uint8)
            cv2.imwrite(str(Path(temp, 'face.png')), image)
            for gender, folder in [('Мужчина', 'male'), ('Девочка', 'female')]:
                templates = Path(temp, 'templates_avatar', folder)
                templates.mkdir(parents=True)
                cv2.imwrite(str(templates / f'normal-{folder}.png'), image)
                user = User.objects.create(username=folder)
                member = Profile.objects.bulk_create([Profile(
                    username=user, family=self.profile, gender=gender, photo='face.png',
                )])[0]
                child = APIClient()
                child.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=user).key)
                self.assertEqual(child.post('/api/profile/avatar').status_code, 202)
                self.assertEqual(worker.call_args.kwargs['args'], (member.pk,))
                self.assertTrue(generate_avatars_for_profile(member))
                self.assertIs(swapper.return_value.get.call_args.args[2], person)
                result = child.get('/api/profile/main/avatar').json()
                self.assertIn(f'/result_avatar/{member.pk}/normal-{folder}_', result['main_avatar'])
                member.refresh_from_db()
                self.assertEqual(member.gender, gender)
        self.assertEqual(self.client.get('/api/profile/main/avatar').json()['main_avatar'], '/parent/normal.png')

    def test_unknown_gender_does_not_clear_existing_avatar(self):
        Profile.objects.filter(pk=self.profile.pk).update(photo='face.png', generated_avatars=['saved.png'])
        self.assertEqual(self.client.post('/api/profile/avatar').status_code, 400)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.generated_avatars, ['saved.png'])


class NotificationLanguageTests(AppTestCase):
    @patch('backend.tranlater.translate_text_on_the_fly', side_effect=AssertionError('unexpected external translation'))
    def test_bell_and_main_labels_follow_language_without_changing_stored_titles(self, _):
        ru = ['Обновление данных', 'Напоминание о приёме лекарства', 'Сегодня нет записей о питании']
        Tests.objects.bulk_create([Tests(profile=self.profile, name=t) for t in ru])
        Notification.objects.bulk_create([Notification(profile=self.profile, notification_name=t) for t in ru])
        for language, expected, button in [
            ('en-US,en;q=0.9', ['Data update', 'Medication reminder', 'No meals logged today'], 'Enter data'),
            ('uz-Latn', ['Ma’lumotlarni yangilash', 'Dori qabul qilish eslatmasi', 'Bugun ovqatlanish qayd etilmagan'], 'Ma’lumotlarni kiritish'),
            ('ru', ru, 'Ввести данные'),
        ]:
            with self.subTest(language=language):
                for route, field in [('/api/notification', 'name'), ('/api/notification/second', 'notification_name')]:
                    result = self.client.get(route, HTTP_ACCEPT_LANGUAGE=language)
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result['Content-Language'], language[:2])
                    items = {row[field]: row['button_text'] for row in result.json()}
                    self.assertCountEqual(items, expected)
                    self.assertEqual(items[expected[0]], button)
                    self.assertIsNone(items[expected[1]])
                labels = self.client.get('/api/profile/main', HTTP_ACCEPT_LANGUAGE=language).json()['notification_labels']
                self.assertEqual([labels[k] for k in ('data_update', 'medication', 'food')], expected)
                self.assertEqual(labels['enter_data'], button)
        self.assertCountEqual(Tests.objects.values_list('name', flat=True), ru)
        self.assertCountEqual(Notification.objects.values_list('notification_name', flat=True), ru)

    def test_search_matches_displayed_and_stored_titles(self):
        Tests.objects.bulk_create([
            Tests(profile=self.profile, name='Напоминание о приеме лекарства'),
            Tests(profile=self.profile, name='Обновление данных'),
        ])
        for text in ('Medication', 'лекарства'):
            result = self.client.get('/api/notification', {'filter': text}, HTTP_ACCEPT_LANGUAGE='en')
            self.assertEqual([item['name'] for item in result.json()], ['Medication reminder'])

    def test_second_post_recognizes_spelling_and_preserves_custom_titles(self):
        for original, expected in [('💊 *Напоминание о приеме лекарства:*', '💊 *Medication reminder:*'),
                                   ('Мой текст', 'Мой текст')]:
            response = self.client.post('/api/notification/second?lang=en', {
                'notification_name': original, 'check_is': True,
            }, format='json')
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()['notification_name'], expected)
            self.assertTrue(Notification.objects.filter(notification_name=original, check_is=True).exists())

    @patch('config.MAX_BOT', 'test')
    @patch('backend.tasks.bot.send_message')
    @patch('backend.tasks.max_bot.send_message')
    def test_reminders_use_saved_preference_at_delivery(self, max_send, telegram):
        Notification.objects.create(profile=self.profile, notification_name='Обновление данных')
        for lang, title, food, button in [
            ('en', 'Medication reminder', 'No meals logged today', 'Enter data'),
            ('uz', 'Dori qabul qilish eslatmasi', 'Bugun ovqatlanish qayd etilmagan', 'Ma’lumotlarni kiritish'),
        ]:
            saved = self.client.patch('/api/profile/update', {'notification_language': lang}, format='json')
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(self.client.get('/api/notification/second').json()[0]['button_text'], button)
            tasks.send_morning_food_reminder(profile_id=self.profile.pk)
            self.assertIn(food, max_send.call_args.args[1])
            tasks.send_medication_reminder(None, 'Тест', 'Препарат', 3, 2, 'После еды', profile_id=self.profile.pk)
            message = max_send.call_args.args[1]
            self.assertEqual(message, telegram.call_args.kwargs['text'])
            self.assertIn(title, message)
            self.assertIn('Препарат', message)
            self.assertIn('После еды', message)
        invalid = self.client.patch('/api/profile/update', {'notification_language': 'xx'}, format='json')
        self.assertEqual(invalid.status_code, 400)
