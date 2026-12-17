from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import DoctorProfile


class DoctorAdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser(username="admin-test"))
        self.doctor = DoctorProfile.objects.create(
            telegram_id="123456789", full_name="Тестовый врач", specialization="Невролог",
        )
        self.url = reverse("admin:backend_doctorprofile_change", args=[self.doctor.pk])

    def test_existing_doctor_has_neutral_id(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Тестовый врач (Невролог) [ID: 123456789]")
        self.assertNotContains(response, "[TG:")

    def test_platform_available_on_add_and_edit(self):
        self.assertContains(self.client.get(reverse("admin:backend_doctorprofile_add")), 'name="id_platform"')
        for value, label in (("max", "MAX ID"), ("telegram", "Telegram ID"), ("", "ID")):
            with self.subTest(platform=value):
                response = self.client.post(self.url, {
                    "telegram_id": self.doctor.telegram_id,
                    "id_platform": value,
                    "full_name": self.doctor.full_name,
                    "specialization": self.doctor.specialization,
                    "is_active": "on",
                    "_continue": "1",
                }, follow=True)
                self.assertContains(response, f"Тестовый врач (Невролог) [{label}: 123456789]")
                self.doctor.refresh_from_db()
                self.assertEqual(self.doctor.id_platform, value)
                self.assertEqual(self.doctor.telegram_id, "123456789")
