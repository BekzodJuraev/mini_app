from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Consultation, DoctorProfile, Profile


class ConsultationCallTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 17, 57, tzinfo=timezone.utc)
        clock = patch('django.utils.timezone.now', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        tokens = patch('backend.views.generate_livekit_token', return_value='test-token')
        tokens.start()
        self.addCleanup(tokens.stop)
        self.doctor = DoctorProfile.objects.create(telegram_id='888', id_platform='max', full_name='Врач')
        user = User.objects.create(username='patient')
        patient = Profile.objects.bulk_create([Profile(username=user, telegram_id=999)])[0]
        self.visit = Consultation.objects.create(client=patient, doctor=self.doctor, status='active', is_paid=True)
        self.patient = APIClient()
        self.patient.force_authenticate(user)
        self.doc = APIClient()
        pk = self.visit.pk
        self.offer = f'/api/doctor/offercall/{pk}?telegram_id=888'
        self.doctor_action = f'/api/doctor/consultations/{pk}/livekit-token?telegram_id=888'
        self.doctor_chat = f'/api/doctor/chat/{pk}?telegram_id=888'
        self.client_chat = f'/api/client/consultations/{pk}/chat'
        self.client_action = f'/api/client/consultations/{pk}/call-action'
        self.complete = f'/api/doctor/competechat/{pk}?telegram_id=888'

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)

    def post(self, action, doctor=False, expected=200, **extra):
        client, url = (self.doc, self.doctor_action) if doctor else (self.patient, self.client_action)
        result = client.post(url, {'action': action, 'call_id': self.call_id, **extra}, format='json')
        self.assertEqual(result.status_code, expected, result.data)
        return result.data

    def invite(self):
        response = self.doc.post(self.offer)
        self.assertEqual(response.status_code, 200)
        self.call_id = response.data['call_id']
        return response.data

    def both_chats(self):
        doctor = self.doc.get(self.doctor_chat).data
        client = self.patient.get(self.client_chat).data
        for key in ('call_id', 'call_status', 'call_offered', 'call_started_at', 'call_ended_at',
                    'call_duration_seconds', 'server_time', 'call_history', 'remaining_seconds'):
            self.assertEqual(doctor[key], client[key], key)
        return client

    def test_shared_clock_reconnect_and_first_end_wins(self):
        self.assertEqual(self.both_chats()['call_history'], [])
        offer = self.invite()
        self.advance(9)
        self.assertEqual(self.invite()['call_id'], offer['call_id'])
        self.assertEqual(self.visit.messages.count(), 1)
        self.assertTrue(self.both_chats()['incoming_call_banner']['show_banner'])
        accepted = self.post('accept')
        self.assertEqual(offer['room_name'], accepted['room_name'])
        self.assertIsNone(accepted['call_started_at'])
        self.advance(4)
        start = self.post('connected', doctor=True)
        self.assertEqual(start['call_started_at'], self.now.isoformat())
        self.advance(2.4)
        self.assertEqual(self.post('connected')['call_started_at'], start['call_started_at'])
        self.assertEqual(self.post('accept')['call_started_at'], start['call_started_at'])
        for client, path in [(self.doc, self.doctor_action),
                             (self.patient, self.client_chat.replace('/chat', '/livekit-token'))]:
            self.assertEqual(client.get(path).data['call_duration_seconds'], 2)
        self.advance(58.6)
        chat = self.both_chats()
        self.assertEqual(chat['call_duration_seconds'], 61)
        self.assertEqual(chat['remaining_seconds'], 1800 - 74)
        end = self.post('end', call_duration_seconds=99999)
        self.advance(10)
        again = self.post('end', doctor=True)
        self.assertEqual(end['call_ended_at'], again['call_ended_at'])
        self.assertEqual(again['call_duration_seconds'], 61)
        self.assertEqual(self.both_chats()['call_history'][0]['call_duration_seconds'], 61)

    def test_declined_failed_and_stale_actions(self):
        first = self.invite()['call_id']
        self.post('connected', expected=409)
        self.advance(3)
        self.post('decline')
        self.post('decline')
        self.assertEqual(self.visit.messages.count(), 2)
        self.post('accept', expected=409)
        self.invite()
        self.assertNotEqual(first, self.call_id)
        self.post('accept')
        self.post('decline', expected=409)
        self.post('end', doctor=True, expected=409, call_id=first)
        self.post('connected', expected=409, call_id=first)
        self.advance(15)
        self.assertEqual(self.doc.post(self.doctor_action).status_code, 200)
        self.invite()
        self.post('accept')
        self.post('connected')
        self.advance(8)
        self.post('end', doctor=True)
        history = self.both_chats()['call_history']
        self.assertEqual([h['call_status'] for h in history], ['declined', 'ended', 'ended'])
        self.assertEqual([h['call_duration_seconds'] for h in history], [0, 0, 8])
        self.assertIsNone(history[1]['call_started_at'])

    def test_access_and_required_call_id(self):
        self.invite()
        for client, path in [(self.patient, self.client_action), (self.doc, self.doctor_action)]:
            self.assertEqual(client.post(path, {'action': 'connected'}, format='json').status_code, 400)
        self.assertEqual(self.doc.post(self.doctor_action.replace('888', '999')).status_code, 403)
        self.visit.is_paid = False
        self.visit.save(update_fields=['is_paid'])
        self.post('accept', expected=400)
        self.post('connected', doctor=True, expected=409)
        self.assertEqual(self.visit.calls.get().status, 'offered')

    def test_legacy_accept_and_consultation_completion(self):
        self.invite()
        response = self.patient.post(self.client_action, {'action': 'accept'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.post('connected')
        self.advance(17)
        result = self.doc.post(self.complete, {'doctor_conclusion': 'OK'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data['call_duration_seconds'], 17)
        self.advance(10)
        self.assertEqual(self.both_chats()['call_duration_seconds'], 17)
        self.assertEqual(self.visit.calls.get().status, 'ended')

    def test_invitation_time_uses_same_zone_as_iso(self):
        with self.settings(TIME_ZONE='Asia/Tashkent'):
            self.invite()
            msg = self.both_chats()['messages'][0]
            self.assertEqual(msg['time_display'], '22:57')
            self.assertEqual(datetime.fromisoformat(msg['created_at_iso']), self.now)
