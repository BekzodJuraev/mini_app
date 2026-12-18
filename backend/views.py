from rest_framework.permissions import IsAuthenticated
from django.db.models import ExpressionWrapper, F, DurationField, DateField
from datetime import date, datetime, time as day_time, timedelta
from django.db import transaction
from rest_framework.parsers import MultiPartParser, FormParser
from collections import defaultdict
from django.contrib.auth import authenticate,login,logout
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.http import FileResponse
import io
import logging
from functools import partial
from xml.sax.saxutils import escape

import os
import uuid
import config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String, Group
import calendar
import copy
from django.core.files.base import ContentFile
from .tranlater import translate_api_response,translate_health_keys_api
from django.db.models import Avg
from drf_yasg import openapi
from config import EMAIL_HOST_USER,LIVEKIT_URL,LIVEKIT_API_KEY,LIVEKIT_API_SECRET
from .avatar_generator import avatar_gender, generate_avatars_for_profile
from .notification_text import localized_title
import random
from .livekit_call import generate_livekit_token
from django import db
from django.core.mail import send_mail
from django.core.cache import cache
from .report import collect_all_user_health_data, get_or_update_scales_summary_report, summary_with_chat
from .max_bot import verified_max_id
from .models import MaxLastLogin
from .consultation_payments import (
    ConsultationPaymentConflict, checkout_consultation, doctor_can_take_consultation, refresh_consultation_payment,
)
from .subscription_views import PaymentPlatformSerializer, payment_error
from .yookassa_payments import CheckoutUnavailable, OPEN_STATUSES, PaymentPlatformConflict, PaymentVerificationError
from requests import RequestException
from .serializers import (
    MaxLoginSerializer,
    SetResetPasswordSer,
    VerifyCodeSerializer,
    ResetPasswordRequestSerializer,
    RegistrationFirstSer,
    RegistrationSerializer,
    LoginSer,
    ProfileSer,
    ProfileUpdateSer,
    ProfileMainSystemSer,
    ChatSer,
    CrashTestSer,
    QuestSer,
    SymptomsTestSer,
    LifeStyleTestSer,
    HeartLestTestSer,
    HeartBreathTestSer,
    HeartGenchiTestSer,
    HeartRufeTestSer,
    HeartKotovaTestSer,
    HeartMartineTestSer,
    HeartKuperTestSer,
    NotificationSer,
    ChatGETSer,
    HabitSer,
    TrackingSer,
    GetHabitSer,
    CountHabitSer,
    RelationshipSer,
    RelationshipBabySer,
    GetRelationship,
    DrugsSer,
    GetDrugSer,
    DrugById,
    RefGet,
    DailyCheckSer,
    RentgenSer,
    RentgenSerGet,
    PetSerCreate,
    PetSerGet,
    PetstyleSer,
    PetEmotionSer,
    PetHabitSer,
    PetCatEmotSer,
    PetCatSleepSer,
    PetCatApetitSer,
    PetGrizunSer,
    CaloriesSer,
    GetCaloriesSer,
    CaloriesListSer,
    PetChatGet,
    PetDrugSer,
    GetPetDrugSer,
    CaloriesChatSer,
    PetGetCaloriesSer,
    PublicNotifcationSer,
    PublicNotificationDrugSer,
    PublicNotificationPetDrugSer,
    Notification_drugs_Ser,
    DrugUpdateSer,
    EditCaloriesSer,
    NutritionGoalSerializer,
    AdminTestsSer,
    AdminTestByIDSer,
    AIInputSer,
    NotificatonSer,
    NutritionGoalPetSerializer,
    EditCaloriesPetSer,
    Notification_drugs_pet_Ser,
    DrugUpdatePetSer,
    NotificationPEtSer,
    HearthTestSer,
    Add_familyrefSer,
    Add_familyrefPetSer,
    ChatGETSerQuestion,
    CriticalAnalsisSer,
    MaleSystemSer,
    CriticalAnalysisDetailSerializer,
    CyclePeriodSer,
    DailyLogSer,
    ActivityFemaleSer,
    MoodFemaleSer,
    PainFemaleSer,
    PergenancyFemaleSer,
    DailyLogCreateSer,
    FemaleSystemSer,
    NotificationFemaleSer,
    ChildMeasurementListSerializer,
    PhysicalDevelopmentDataSerializer,
    VitalSignsDataSerializer,
    RegimeAndBehaviorDataSerializer,
    ChildIllnessSurveySerializer,
    ChildHealthAnalysisProfileSerializer,
    ChildCalendarEventSerializer,
    CompleteCheckupSerializer,
    AddVaccineReactionSerializer,
    UpdateAdultCredentialsSer



)
from threading import Thread
from datetime import date
from django.utils import timezone
from .tasks import send_pdf_to_messengers_async
from .main_function import build_user_data_payload
from rest_framework.views import APIView
from drf_yasg.utils import swagger_auto_schema
from django.db.models import Exists, OuterRef
from .report_calories import (
    calculate_monthly_nutrition_stats, calorie_goal_percentage, calorie_goals_by_date,
    update_nutrition_ai_report_for_profile,
)
from .report_medications import calculate_monthly_medication_stats
from .profile_time import get_profile_timezone
from .calorie_portions import edit_food_portions
from .pdf_localization import normalize_pdf_language, pdf_label, pdf_translator, transliterate_pdf_text
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token
from .models import Profile,Quest,Categories_Quest,Tests,Chat,Tracking_Habit,Habit,Drugs,Check_Drugs,Daily_check,Rentgen_Image,Rentgen,Pet,Calories,PetChat,Pet_Drugs,Pet_Check_Drugs,PetRentgen,PetRentgen_Image,PetDaily_check,PetCalories,Notification_drugs,NutritionGoal,Test,Notification,NutritionGoalPet,Notification_Pet_drugs,Tests_Pet,BloodPressure,PetShare,Critical_analysis,CyclePeriod,DailyLog,MenHealthProfile,FemaleHealthProfile,NotificationFemale,ChildMeasurement,ChildIllnessReport,ChildHealthAnalysisProfile,ChildCalendarEvent
from django.db.models.functions import Coalesce, ExtractYear, TruncDate
from django.utils.timezone import now
import time
from .prompt import chat_system,crash_test,lifestyle_test,symptoms_test,lestnica_test,breath_test,genchi_test,ruffier_test,kotova_test,martinet_test,cooper_test,chat_update,daily_check,rentgen,get_health_scale_pet,lifestyle_test_dog,habit_test_dog,emotion_test_dog,emotion_test_cat,sleep_test_cat,apetit_test_cat,povidenie_test_grizuna,apetit_test_grizuna,forma_test_grizuna,calories,petrentgen,petdaily_check,pet_calories,chat_update_pet,chat_system_pet,calories_edit,testadmin,calories_pet_edit,blood_pressure_test,life_expectancy,single_pressure_analysis,detect_context,evaluate_food_healthiness,critical_analysis_ai,get_full_men_health_analysis,get_female_health_analysis,get_main_avatar_url,get_child_health_analysis
from .tools import nutrition_chat_system
from django.utils.timezone import localtime, now
from django.shortcuts import get_object_or_404
import json
from django.db.models import Sum,Q,Count,F,Max,Prefetch,OuterRef, Subquery,Value
from .generate_avatar import (
    generate_direct_dalle_avatar
)
from .baby_calendar import generate_child_calendar_events
from .generate_system import generate_system_avatars
from .chat import get_user_and_pet_context
from .health_events import save_chat

class LeavePetFamilyView(APIView):
    permission_classes = [IsAuthenticated]

    # Передаем ref_pet_family прямо в URL (например, /api/pets/leave/some-uuid/)
    def delete(self, request, ref_pet_family):
        my_profile = request.user.profile

        # 1. Находим питомца
        pet = get_object_or_404(Pet, pet_family_ref=ref_pet_family)

        # 2. Ищем связь текущего пользователя с питомцем
        pet_share = PetShare.objects.filter(profile=my_profile, pet=pet).first()

        # Если связи нет, но пользователь каким-то образом пытается удалить (например, он владелец, но не в share)
        # На всякий случай проверяем и связь, и статус владельца
        if pet_share or pet.profile == my_profile:
            pet_name = pet.klichka

            # Если связь в PetShare существовала, удаляем её
            if pet_share:
                pet_share.delete()

            # 3. ПРОВЕРКА НА OWNER'А: Если этот профиль — владелец, сносим питомца целиком
            if pet.profile == my_profile:
                pet.delete()
                return Response({
                    'status': 'success',
                    'message': f'Вы были владельцем, поэтому питомец {pet_name} полностью удален из базы.'
                }, status=status.HTTP_200_OK)

            # Если это был обычный член семьи (не owner)
            return Response({
                'status': 'success',
                'message': f'Вы успешно покинули семью питомца {pet_name}. Сам питомец не удален.'
            }, status=status.HTTP_200_OK)

        else:
            return Response({
                'status': 'error',
                'message': 'Этот питомец не найден в вашей семье.'
            }, status=status.HTTP_400_BAD_REQUEST)
class JoinPetFamilyView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = Add_familyrefPetSer

    def post(self, request):
        current_profile = request.user.profile
        serializer = self.serializer_class(data=request.data)


        # 1. Валидируем входящие данные (проверяем, что оба UUID пришли и они корректны)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # 2. Достаем UUID из отвалидированных данных сериализатора
        target_family_ref = serializer.validated_data.get('family_ref')
        target_pet_ref = serializer.validated_data.get('pet_family_ref')


        # 3. Находим принимающую семью (профиль) и питомца в базе данных
        target_profile = get_object_or_404(Profile, family_ref=target_family_ref)
        pet = get_object_or_404(Pet, pet_family_ref=target_pet_ref)

        # 4. Проверки безопасности:
        # Проверяем, не является ли принимающий профиль уже главным хозяином питомца
        if pet.profile == target_profile:
            return Response(
                {'message': f'Питомец {pet.klichka} уже находится в этой семье (он её главный владелец).'},
                status=status.HTTP_200_OK
            )

        # 5. ЛОГИКА ДОБAВЛЕНИЯ (или создания запроса на апрув)
        # Если у тебя логика создаёт связь сразу, то пишем в PetShare:
        pet_share, created = PetShare.objects.get_or_create(
            profile=target_profile,  # Семья, КУДА добавляем
            pet=pet  # ПИТОМЕЦ, которого добавляем
        )

        # Если тебе нужно именно состояние "Ожидает апрува", здесь вместо PetShare
        # должна создаваться запись в модели запросов, например:
        # PetShareRequest.objects.get_or_create(from_profile=current_profile, to_profile=target_profile, pet=pet, status='pending')

        if created:
            return Response({
                'status': 'success',
                'message': f'Запрос на добавление питомца {pet.klichka} в семью успешно отправлен/создан!',
                'pet_id': pet.id,
                'family_id': target_profile.id
            }, status=status.HTTP_201_CREATED)
        else:
            return Response({
                'status': 'already_exists',
                'message': f'Этот питомец уже добавлен (или запрос уже существует) в данной семье.',
                'pet_id': pet.id
            }, status=status.HTTP_200_OK)

# class JoinPetFamilyView(APIView):
#     permission_classes = [IsAuthenticated]
#
#     def post(self, request, family_ref):
#         profile = request.user.profile
#         ref_uuid = family_ref
#
#         if not ref_uuid:
#             return Response({'error': 'Параметр pet_family_ref обязателен'}, status=status.HTTP_400_BAD_REQUEST)
#
#
#         pet = get_object_or_404(Pet, family_ref=ref_uuid)
#
#         if pet.profile == profile:
#             return Response({'message': 'Вы уже являетесь главным владельцем этого питомца'}, status=status.HTTP_200_OK)
#
#
#         pet_share, created = PetShare.objects.get_or_create(profile=profile, pet=pet)
#
#         if created:
#             return Response({
#                 'message': f'Питомец {pet.klichka} успешно добавлен в вашу семью!',
#                 'pet_id': pet.id
#             }, status=status.HTTP_201_CREATED)
#         else:
#             return Response({
#                 'message': f'Питомец {pet.klichka} уже был добавлен вами ранее.',
#                 'pet_id': pet.id
#             }, status=status.HTTP_200_OK)

# def update_life_expectancy(f):
#
#     def wrapper(self, request, *args, **kwargs):
#         response = f(self, request, *args, **kwargs)
#
#         if response.status_code == 200:
#             profile = request.user.profile
#
#             def update():
#                 user_data = {
#                     "age": profile.age,
#                     "gender": profile.gender,
#                     "region": profile.region,
#                     "height": profile.height,
#                     "weight": profile.weight,
#                     "blood_pressure": profile.blood_pressure,
#                     "pulse": profile.pulse,
#                 }
#
#                 result = life_expectancy(user_data)
#
#                 profile.life_expectancy_json = result["message"]
#                 profile.save(update_fields=["life_expectancy"])
#
#             Thread(target=update, daemon=True).start()
#
#         return response
#
#     return wrapper


def get_chat_history(profile):
    """
    Вытаскивает последние 5 диалогов (до 10 сообщений) и форматирует их для OpenAI.
    Очищает контекст от пустых записей, чтобы не ломать структуру промпта.
    """
    from .models import Chat  # Защита от Circular Import

    # Берем последние 5 записей чата (каждая запись содержит вопрос и ответ)
    chats = list(
        Chat.objects.filter(profile=profile)
        .exclude(question=None)
        .order_by('-created_at')[:5]
    )
    chats.reverse()  # Разворачиваем в хронологический порядок (от старых к новым)

    history = []
    for chat in chats:
        # Добавляем вопрос пользователя, только если он не пустой
        q_text = chat.question.strip() if chat.question else ""
        if q_text:
            history.append({"role": "user", "content": q_text})

        # Добавляем ответ ассистента, только если он уже сгенерирован и сохранен
        a_text = chat.answer.strip() if chat.answer else ""
        if a_text:
            history.append({"role": "assistant", "content": a_text})

    return history


# def get_user_and_pet_context(profile):
#     """
#     ОПТИМИЗИРОВАННЫЙ медицинский контекст:
#     - Питомцы полностью переведены на ForeignKey (profile.pets.all() без лишних аннотаций).
#     - Для питомцев добавлены лекарства (drugs), привычки (habit) и актуальная медкарта.
#     - Калории и питание сжаты до последних 3 дней (основная экономия токенов для Prompt Caching).
#     - Данные структурированы от статичных к динамичным.
#     """
#     # ЛОКАЛЬНЫЕ ИМПОРТЫ МОДЕЛЕЙ (Защита от Circular Import)
#     from django.db.models import Count, Q
#     from django.utils import timezone
#     from datetime import timedelta
#     from .models import Calories, Rentgen, Tracking_Habit, Drugs, Pet
#
#     # Жестко сжимаем отрезок для питания и калорий до 3 дней ради экономии бюджета
#     strict_short_date = timezone.now().date() - timedelta(days=3)
#
#     # Вспомогательная функция для сборки лекарств (работает универсально)
#     def get_object_drugs(obj):
#         if not hasattr(obj, 'drugs'):
#             return []
#         drugs_queryset = obj.drugs.all()[:10]  # Лимитируем до 10 активных лекарств
#         return [
#             {
#                 "category": d.catigories,
#                 "name": d.name,
#                 "times_per_day": d.time_day,
#                 "duration_days": d.day,
#                 "intake_instructions": d.intake,
#                 "interval": str(d.interval) if d.interval else None
#             }
#             for d in drugs_queryset
#         ]
#
#     # === 1. ЦЕЛИ ПОЛЬЗОВАТЕЛЯ (КБЖУ + Вода) ===
#     user_nutrition_goals = {}
#     if hasattr(profile, 'nutrition_goal') and profile.nutrition_goal:
#         goal = profile.nutrition_goal
#         user_nutrition_goals = {
#             "target_calories": goal.calories,
#             "target_proteins": goal.proteins,
#             "target_fats": goal.fats,
#             "target_carbs": goal.carbs,
#             "target_fiber": goal.fiber,
#         }
#     user_nutrition_goals["target_water_liters"] = getattr(profile, 'water_goal', None)
#
#     # === 2. ДАННЫЕ О СЕМЬЕ И ИХ ЛЕКАРСТВАХ ===
#     family_data = []
#     family_members = set()
#     if profile.family:
#         family_members.add(profile.family)
#
#     for member in profile.family_family.all():
#         family_members.add(member)
#
#     for member in family_members:
#         m_tests = list(member.tests.exclude(message=None).order_by('-created_at')[:3])
#         m_tests_history = [f"{t.name}: {t.message}" for t in m_tests]
#
#         m_habits_with_counts = member.habit.all().annotate(
#             completed_days_count=Count(
#                 'habit_tracking',
#                 filter=Q(habit_tracking__profile=member, habit_tracking__check_is=True)
#             )
#         )
#         m_habits = [
#             f"Привычка: '{h.name_habit}' [Уже сформирована: {h.lenght} дней] "
#             f"[Тип: {'Полезная' if h.type == 'good' else 'Вредная'}] — выполнено дней: {h.completed_days_count}"
#             for h in m_habits_with_counts
#         ]
#
#         family_data.append({
#             "name": member.name,
#             "gender": member.gender,
#             "birth_date": member.date_birth.strftime('%Y-%m-%d') if member.date_birth else None,
#             "height": member.height,
#             "weight": member.weight,
#             "medical_history_anamnesis": member.medical_history or {},
#             "health_indicators_score": member.health_system or {},
#             "environmental_risks": member.risk_test,
#             "health_recommendations_summary": member.health_recommendations,
#             "active_drugs_list": get_object_drugs(member),
#             "habits": m_habits,
#             "recent_medical_tests": m_tests_history,
#         })
#
#     # === 3. ДАННЫЕ О ПИТОМЦАХ (ЧИСТЫЙ FOREIGN KEY БЕЗ ЛИШНИХ АННОТАЦИЙ) ===
#     pets_data = []
#
#     # Спокойно итерируемся по ForeignKey-связи без лишнего оверхеда
#     for pet in profile.pets.all():
#         # Подробные медицинские тесты питомца (топ-3)
#         pet_tests = list(pet.tests_pet.exclude(message=None).order_by('-created_at')[:3])
#         pet_tests_history = [f"{pt.name}: {pt.message}" for pt in pet_tests]
#
#         # Питание питомца (сжато до 3 дней)
#         pet_calories_short = pet.pet_calories.filter(
#             created_at__gte=strict_short_date,
#             saved=True
#         ).order_by('-created_at')
#
#         pet_food_history = [
#             {"date": pc.created_at.strftime('%Y-%m-%d'), "detail": pc.detail}
#             for pc in pet_calories_short if pc.detail
#         ]
#
#         # Цели питания питомца
#         pet_nutrition_goals = {}
#         if hasattr(pet, 'nutrition_goal_pet') and pet.nutrition_goal_pet:
#             p_goal = pet.nutrition_goal_pet
#             pet_nutrition_goals = {
#                 "target_calories": p_goal.calories,
#                 "target_proteins": p_goal.proteins,
#                 "target_fats": p_goal.fats,
#                 "target_carbs": p_goal.carbs,
#                 "target_fiber": p_goal.fiber
#             }
#
#         # Привычки питомца со стажем выполнения трекера
#         pet_habits_with_counts = pet.habit.all().annotate(
#             completed_days_count=Count(
#                 'habit_tracking',
#                 filter=Q(habit_tracking__check_is=True)
#             )
#         ) if hasattr(pet, 'habit') else []
#
#         pet_habits_list = [
#             f"Привычка питомца: '{h.name_habit}' [Уже есть у животного: {h.lenght} дней] "
#             f"[Тип: {'Полезная' if h.type == 'good' else 'Вредная'}] — выполнено дней: {h.completed_days_count}"
#             for h in pet_habits_with_counts
#         ]
#
#         pets_data.append({
#             "name": pet.klichka,
#             "type": pet.pet,
#             "gender": pet.gender,
#             "birth_date": pet.age.strftime('%Y-%m-%d') if pet.age else None,
#             "medical_history_anamnesis": pet.medical_history or {},  # Твое явное JSON-поле
#             "health_system_metrics": pet.health_system or {},
#             "active_drugs_list": get_object_drugs(pet),
#             "habits_list": pet_habits_list,
#             "last_medical_tests_details": pet_tests_history,
#             "nutrition_history_last_3_days": pet_food_history,
#             "nutrition_goals": pet_nutrition_goals
#         })
#
#     # === 4. ДИНАМИЧЕСКИЕ ЗАПИСИ ПОЛЬЗОВАТЕЛЯ (Урезанные лимиты) ===
#     human_tests = list(profile.tests.exclude(message=None).order_by('-created_at')[:5])
#     human_tests_history = [f"{t.name}: {t.message}" for t in human_tests]
#
#     rentgen_records = list(profile.rentgen.exclude(answer=None).order_by('-created_at')[:3])
#     rentgen_history = [f"{r.message}: {r.answer}" for r in rentgen_records]
#
#     pressure_records = list(profile.pressure_history.order_by('-created_at')[:5])
#     pressure_history = [f"{p.pressure_top}/{p.pressure_bottom}" for p in pressure_records]
#
#     habits_with_counts = profile.habit.all().annotate(
#         completed_days_count=Count(
#             'habit_tracking',
#             filter=Q(habit_tracking__profile=profile, habit_tracking__check_is=True)
#         )
#     )
#     habits_list = [
#         f"Привычка: '{h.name_habit}' [Уже сформирована: {h.lenght} дней] "
#         f"[Тип: {'Полезная' if h.type == 'good' else 'Вредная'}] — выполнено дней: {h.completed_days_count}"
#         for h in habits_with_counts
#     ]
#
#     daily_checks = list(profile.daily_check.exclude(message=None).order_by('-created_at', '-id')[:5])
#     daily_checks.reverse()
#     daily_checks_history = [
#         {"date": check.created_at.strftime('%Y-%m-%d') if check.created_at else "Неизвестно", "report": check.message}
#         for check in daily_checks
#     ]
#
#     calories_short_days = Calories.objects.filter(
#         profile=profile,
#         created_at__date__gte=strict_short_date,
#         saved=True
#     ).order_by('-created_at')
#
#     human_food_history = []
#     total_water_short_days = 0.0
#
#     for c in calories_short_days:
#         if c.detail:
#             human_food_history.append({
#                 "date": c.created_at.strftime('%Y-%m-%d'),
#                 "detail": c.detail
#             })
#         if c.water_intake:
#             total_water_short_days += c.water_intake
#
#     # === 5. СБОРКА ИТОГОВОГО ВЫХОДА (Структурировано под Prompt Caching) ===
#     return {
#         "user_info": {
#             "name": profile.name,
#             "gender": profile.gender,
#             "birth_date": profile.date_birth.strftime('%Y-%m-%d') if profile.date_birth else None,
#             "height": profile.height,
#             "weight": profile.weight,
#             "place_of_residence": profile.place_of_residence,
#             "medical_history_anamnesis": profile.medical_history or {},
#             "health_indicators_score": profile.health_system or {},
#             "calculated_life_expectancy": profile.life_expectancy,
#             "environmental_risks": profile.risk_test,
#             "health_recommendations_summary": profile.health_recommendations,
#             "active_drugs_list": get_object_drugs(profile)
#         },
#         "user_nutrition_and_water_goals": user_nutrition_goals,
#         "user_family_members": family_data,
#         "user_pets": pets_data,
#         "user_daily_checkups_recent_days": daily_checks_history,
#         "user_medical_tests": human_tests_history,
#         "user_rentgen_and_mri_reports": rentgen_history,
#         "user_blood_pressure_history": pressure_history,
#         "user_habits": habits_list,
#         "user_nutrition_history_recent_days": {
#             "food_records": human_food_history,
#             "total_water_intake_liters_recent_days": total_water_short_days
#         }
#     }




def build_context(profile, sections):

    full = get_user_and_pet_context(profile)
    if "manage_nutrition_diary" in sections:

        return sections

    context = {}
    for key in sections:
        if key in full:
            context[key] = full[key]

    return context
def update_system(f):
    def wrapper(self, request, *args, **kwargs):
        message = f(self, request, *args, **kwargs)
        if message.status_code == 200 and 'message' in message.data:
            profile = request.user.profile
            user_message = message.data['message']

            def update():
                # 1. Снимаем глубокую копию ТЕКУЩЕГО состояния ДО обновления
                previous_state = copy.deepcopy(profile.health_system or {})

                # 2. Получаем обновленные данные от GPT-5.4-mini
                update_health = chat_update(previous_state, user_message)

                # 3. Фиксируем предыдущее и новое состояние в БД
                # Do not overwrite a more recent chat event while the model was responding.
                Profile.objects.filter(pk=profile.pk, health_system=profile.health_system).update(
                    health_system=update_health, previous_health_system=previous_state,
                )

            Thread(target=update).start()

        return message
    return wrapper
def pet_update_system(f):
    def wrapper(self,request, message_id,*args,**kwargs):
        pet = get_object_or_404(Pet, id=message_id, profile=request.user.profile)
        message = f(self,request,message_id, *args, **kwargs)

        if message.status_code == 200 and 'message' in message.data:


            def update():
                health_system = chat_update_pet(pet.health_system,message.data['message'])
                pet.health_system = health_system
                pet.save(update_fields=['health_system'])

            # asd
            Thread(target=update).start()


        return message
    return wrapper
class AddRefamilyvView(APIView):
    serializer_class = Add_familyrefSer
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile = request.user.profile
        serializer = self.serializer_class(data=request.data)

        if serializer.is_valid():
            family_ref = serializer.validated_data['family_ref']
            family = Profile.objects.filter(family_ref=family_ref).first()
            profile.recommended_by_family=family
            profile.family=family
            profile.save(update_fields=['recommended_by_family','family'])
            # Создаем кастомный ответ с сообщением
            response_data = {
                "status": "Добавлен в семью",
                "data": serializer.data
            }
            return Response(response_data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class DeleteFromFamilyView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, *args, **kwargs):
        profile=request.user.profile


        # Remove them from the family without deleting the user row
        profile.family = None
        profile.save(update_fields=['family'])

        return Response(
            {"detail": "User's family association cleared. Account is safe."},
            status=status.HTTP_200_OK
        )

class AdminTestsView(APIView):
    serializer_class = AdminTestsSer

    permission_classes = [IsAuthenticated]


    @swagger_auto_schema(
        responses={status.HTTP_200_OK: AdminTestsSer()}
    )
    @translate_api_response(fields=['title','description','system_display'])
    def get(self, request):
        query=Test.objects.all()
        serializer = self.serializer_class(query,many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


def _notification_language(request, profile):
    return normalize_pdf_language(
        request.query_params.get('lang') or request.headers.get('Accept-Language') or profile.notification_language
    )


_NOTIFICATION_LANGUAGE = openapi.Parameter(
    'Accept-Language', openapi.IN_HEADER, type=openapi.TYPE_STRING, enum=['ru', 'en', 'uz'],
    description='Язык подписей в колокольчике. Без заголовка используется notification_language профиля.',
)


class NotificationAPIViewSecond(APIView):
    serializer_class = NotificatonSer
    permission_classes = [IsAuthenticated]
    @swagger_auto_schema(
        manual_parameters=[_NOTIFICATION_LANGUAGE],
        responses={status.HTTP_200_OK: NotificatonSer(many=True)}
    )

    def get(self, request):

        profile = request.user.profile
        today = localtime(now()).date()
        notifications = Notification.objects.filter(profile=profile,created_at=today)

        language = _notification_language(request, profile)
        serializer = self.serializer_class(notifications, many=True, context={'language': language})
        return Response(serializer.data, headers={'Content-Language': language, 'Vary': 'Accept-Language'})

    @swagger_auto_schema(
        manual_parameters=[_NOTIFICATION_LANGUAGE],
        request_body=NotificatonSer,
        responses={status.HTTP_201_CREATED: NotificatonSer()}
    )
    def post(self, request):
        profile = request.user.profile
        language = _notification_language(request, profile)
        serializer = self.serializer_class(data=request.data, context={'language': language})
        if serializer.is_valid():
            serializer.save(profile=profile)
            return Response(serializer.data, status=status.HTTP_201_CREATED, headers={'Content-Language': language})

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class AdminTestDetailAPIView(APIView):
    serializer_class = AdminTestByIDSer

    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: AdminTestByIDSer()}
    )
    @translate_api_response(fields=['question.text', 'question.choices.text'])
    def get(self, request, pk):
        # Используем prefetch_related, чтобы за 1 запрос вытащить
        # сам тест, все вопросы к нему и все варианты ответов (choices)
        test = Test.objects.prefetch_related(
            'questions',           # Подгружаем вопросы (используй свой related_name)
            'questions__choices'   # Подгружаем варианты ответов для этих вопросов
        ).get(pk=pk) # Либо get_object_or_404(Test.objects.prefetch_related(...), pk=pk)

        serializer = self.serializer_class(test)
        return Response(serializer.data)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: AIInputSer()}
    )
    @update_system
    @translate_api_response(fields=['summary'])
    def post(self, request, pk, pet_id=None):
        test = get_object_or_404(Test, pk=pk)


        # Валидируем только наличие поля 'answers' как JSON
        input_serializer = AIInputSer(data=request.data)


        if input_serializer.is_valid():
            # Собираем контекст из модели
            # Добавляем which_animal только если роль — животное
            role_info = test.get_role_display()
            if test.role == 'animal' and hasattr(test, 'which_animal'):
                role_info = f"{role_info} ({test.get_which_animal_display()})"

            # 3. Формируем "Жирный" JSON для ИИ
            full_context_for_ai = {
                "metadata": {
                    "title": test.title,
                    "description": test.description,
                    "role": role_info,
                    "system": test.get_system_display(),
                    "subsection": test.get_subsection_display(),
                },
                "instructions": {
                    "expert_rule": test.example_answer  # Твой главный промпт-инструкция
                },
                "user_data": {
                    "answers": input_serializer.validated_data['answers']  # Весь JSONField от фронта
                }
            }
            test_ai=testadmin(full_context_for_ai)
            if test.role == "animal":
                profile = request.user.profile
                message_id=pet_id
                shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

                pet = get_object_or_404(
                    Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                    id=message_id
                )
                Tests_Pet.objects.create(pet=pet, name=test.title, message=test_ai['summary'])
            else:
                Tests.objects.create(profile=request.user.profile, name=test.title, message=test_ai['summary'])



            # Отправляем этот "компот" в ИИ или возвращаем для проверки
            return Response(test_ai, status=status.HTTP_200_OK)

        return Response(input_serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class SetPasswordView(APIView):
    serializer_class = SetResetPasswordSer
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        request_body=SetResetPasswordSer,
        responses={status.HTTP_200_OK: "Password updated successfully"}
    )
    def post(self, request, *args, **kwargs):
        serializer = self.serializer_class(data=request.data)

        if serializer.is_valid():

            new_password = serializer.validated_data['password']


            user = request.user


            user.set_password(new_password)
            user.save()

            return Response(
                {"message": "Your password has been reset successfully."},
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class RegisterAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RegistrationSerializer

    @swagger_auto_schema(
        request_body=RegistrationSerializer,
        operation_description='Заполните профиль. Можно передать init_data из MAX, если его пропустили на первом шаге.',
        responses={201: 'Профиль заполнен.'},
    )
    def post(self,request,*args,**kwargs):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save(user=request.user)
            if 'max_id' in serializer.validated_data:
                MaxLastLogin.remember(serializer.validated_data['max_id'], request.auth)

        return Response({'message': 'Profile Created'}, status=status.HTTP_201_CREATED)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RegistrationSerializer()}
    )
    def put(self,request,*args,**kwargs):
        profile=request.user.profile
        serializer = self.serializer_class(profile, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response({'message': 'Profile Updated'}, status=status.HTTP_201_CREATED)

class RegisterFirstAPIView(APIView):
    serializer_class = RegistrationFirstSer

    @swagger_auto_schema(
        request_body=RegistrationFirstSer,
        operation_description='Передайте логин, почту и пароль. В MAX добавьте init_data из window.WebApp.initData.',
        responses={201: 'Аккаунт создан. Для второго шага используйте token из ответа.'},
    )
    def post(self,request,*args,**kwargs):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user = serializer.save()
            token, _ = Token.objects.get_or_create(user=user)
            if 'max_id' in serializer.validated_data:
                MaxLastLogin.remember(serializer.validated_data['max_id'], token)

        return Response({'message': 'Registration successful', 'token': token.key}, status=status.HTTP_201_CREATED)

def is_uuid_username(username) -> bool:
    if not username:
        return False
    try:
        uuid.UUID(str(username))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


class UpdateAdultCredentialsAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UpdateAdultCredentialsSer

    def _get_age(self, birth_date):
        if not birth_date:
            return None
        today = date.today()
        return today.year - birth_date.year - (
            (today.month, today.day) < (birth_date.month, birth_date.day)
        )

    def get(self, request):
        """Проверка: нужно ли переводить профиль во взрослый (18+ и логин всё ещё UUID)."""
        user = request.user
        profile = user.profile
        age = self._get_age(profile.date_birth)
        is_uuid = is_uuid_username(user.username)

        return Response(
            {
                "needs_upgrade": bool(age is not None and age >= 18 and is_uuid),
                "is_adult": bool(age is not None and age >= 18),
                "already_upgraded": not is_uuid,
            },
            status=status.HTTP_200_OK,
        )

    @swagger_auto_schema(
        request_body=UpdateAdultCredentialsSer,
        responses={status.HTTP_200_OK: '{"message": "Логин, пароль и Telegram ID успешно обновлены.", "token": "..."}'}
    )
    def post(self, request, *args, **kwargs):
        user = request.user
        profile = user.profile

        # 1. Проверка UUID: если username уже не UUID — аккаунт уже переведён во взрослый
        if not is_uuid_username(user.username):
            return Response(
                {"error": "Аккаунт уже переведён во взрослый, логин и пароль уже заданы."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 2. Проверка возраста (>= 18 лет)
        age = self._get_age(profile.date_birth)
        if age is None:
            return Response(
                {"error": "Дата рождения не указана в профиле."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if age < 18:
            return Response(
                {"error": "Переход на взрослый аккаунт доступен только с 18 лет."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 3. Валидация новых данных
        serializer = self.serializer_class(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        v_data = serializer.validated_data

        # Защита: новый логин сам не должен быть UUID
        if is_uuid_username(v_data['login']):
            return Response(
                {"error": "Логин не может быть в формате UUID."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 4. Обновляем User (после этого username перестаёт быть UUID — повторный вызов не пройдёт)
        user.username = v_data['login']
        if v_data.get('email'):
            user.email = v_data['email']
        user.set_password(v_data['password'])
        user.save()

        # 5. Обновляем telegram_id, пол и who_is в Profile
        update_fields = []
        telegram_id = v_data.get('telegram_id')
        if telegram_id is not None:
            profile.telegram_id = telegram_id
            update_fields.append('telegram_id')

        gender_lower = str(profile.gender or '').strip().lower()
        if gender_lower == 'мальчик':
            profile.gender = 'Мужчина'
            update_fields.append('gender')
        elif gender_lower == 'девочка':
            profile.gender = 'Женщина'
            update_fields.append('gender')

        who_is_lower = str(profile.who_is or '').strip().lower()
        if who_is_lower == 'сын':
            profile.who_is = 'son'
            update_fields.append('who_is')
        elif who_is_lower == 'дочка':
            profile.who_is = 'daughter'
            update_fields.append('who_is')

        if update_fields:
            profile.save(update_fields=update_fields)

        token, _ = Token.objects.get_or_create(user=user)
        message = "Логин и пароль успешно обновлены."
        if telegram_id is not None:
            message = "Логин, пароль и Telegram ID успешно обновлены."

        return Response(
            {
                "message": message,
                "token": token.key,
            },
            status=status.HTTP_200_OK,
        )
class MaxLoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        security=[], request_body=MaxLoginSerializer,
        operation_summary='Восстановить последний вход в MAX после перезагрузки',
        operation_description=(
            'При запуске в MAX без локального токена передайте window.WebApp.initData. '
            'Сохраните token как при обычном входе. При profile_completed=false продолжите анкету. '
            'При 404 покажите обычный вход. После явного выхода автовход отключён до следующего входа с init_data.'
        ),
        responses={
            200: openapi.Response('Действующий токен.', examples={'application/json': {
                'token': '...', 'profile_completed': True,
            }}),
            400: 'Требуется init_data.',
            401: 'invalid_max_init_data — подпись или срок действия запуска некорректны.',
            404: 'max_session_not_found — нет действующего входа.',
            503: 'max_unavailable — MAX не настроен.',
        },
    )
    def post(self, request):
        serializer = MaxLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not config.MAX_BOT:
            return Response({'code': 'max_unavailable'}, status=503)
        try:
            max_id = verified_max_id(serializer.validated_data['init_data'], config.MAX_BOT)
        except (ValueError, KeyError):
            return Response({'code': 'invalid_max_init_data'}, status=401)
        session = MaxLastLogin.objects.select_related('token__user__profile').filter(
            max_id=max_id, token__user__is_active=True, token__user__profile__max_id=max_id,
        ).first()
        if not session:
            return Response({'code': 'max_session_not_found'}, status=404)
        return Response({
            'token': session.token_id,
            'profile_completed': session.token.user.profile.date_birth is not None,
        }, headers={'Cache-Control': 'no-store'})


class LoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = LoginSer

    @swagger_auto_schema(
        security=[],
        operation_summary='Войти в аккаунт из браузера, Telegram или MAX',
        operation_description=(
            'Передайте логин и пароль. Для входа из Telegram можно добавить `telegram_id`, чтобы обновить '
            'адрес доставки. Для привязки MAX передайте исходную строку `window.WebApp.initData` '
            'в поле `init_data`. Бэкенд проверит подпись, сохранит MAX ID и выдаст обычный токен аккаунта. '
            'Один пользователь MAX может входить в несколько аккаунтов MedAvatar по их логину и паролю. '
            'Последний вход с init_data запоминается для POST /api/login/max. '
            'При входе без этих полей адреса доставки сохраняются.\n\n'
            'Фронт сохраняет `token` и передаёт его в `Authorization: Token <токен>` в следующих запросах.'
        ),
        request_body=LoginSer,
        responses={
            200: openapi.Response('Вход выполнен.', examples={'application/json': {'message': 'Login successful', 'token': '...'}}),
            400: 'Некорректное тело запроса.',
            401: 'Неверный логин, пароль или подписанные данные MAX (`invalid_max_init_data`).',
            503: '`max_unavailable` — для привязки MAX на сервере требуется `MAX_BOT`.',
        },
    )
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if not serializer.is_valid():
            return Response({'message': 'Invalid form data', 'errors': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        user = authenticate(username=data['login'], password=data['password'])
        if user is None:
            return Response({'message': 'Пользователь не зарегистрирован'}, status=status.HTTP_401_UNAUTHORIZED)

        with transaction.atomic():
            max_id = None
            if 'init_data' in data:
                if not config.MAX_BOT:
                    return Response({'code': 'max_unavailable'}, status=503)
                User.objects.select_for_update().get(pk=user.pk)
                linked = Profile.objects.filter(username=user).values_list('max_id', flat=True).first()
                try:
                    max_id = verified_max_id(data['init_data'], config.MAX_BOT, password_verified_max_id=linked)
                except (ValueError, KeyError):
                    return Response({'code': 'invalid_max_init_data'}, status=401)
                if not Profile.objects.filter(username=user).update(max_id=max_id):
                    Profile.objects.bulk_create([Profile(username=user, max_id=max_id)])
            if data.get('telegram_id'):
                Profile.objects.filter(username=user).update(telegram_id=data['telegram_id'])
            token, _ = Token.objects.get_or_create(user=user)
            if max_id is not None:
                MaxLastLogin.remember(max_id, token)

        return Response({'message': 'Login successful', 'token': token.key}, headers={'Cache-Control': 'no-store'})



class RequestPasswordReset(APIView):
    serializer_class = ResetPasswordRequestSerializer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ResetPasswordRequestSerializer()}
    )

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({"message": "User not found"}, status=status.HTTP_404_NOT_FOUND)


        reset_code = str(random.randint(100000, 999999))


        cache.set(f"reset_code_{email}", reset_code, timeout=600)


        send_mail(
            'Password Reset Code',
            f'Your 6-digit verification code is: {reset_code}',
            EMAIL_HOST_USER,
            [email],
            fail_silently=False,
        )

        return Response({'message': 'Code sent to email'}, status=status.HTTP_200_OK)


class VerifyResetCode(APIView):
    serializer_class = VerifyCodeSerializer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: VerifyCodeSerializer()}
    )

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data['email']
        input_code = serializer.validated_data['code']


        cached_code = cache.get(f"reset_code_{email}")



        if cached_code and input_code == cached_code:
            cache.set(f"verified_email_{email}", True, timeout=300)
            user=User.objects.filter(email=email).first()
            if not user:
                return Response({"error": "User no longer exists."}, status=404)
            token, created = Token.objects.get_or_create(user=user)
            return Response({
                "message": "Code verified. You can now change your password.",
                "email": email,
                "token":token.key
            }, status=status.HTTP_200_OK)

        return Response(
            {"error": "Invalid or expired code."},
            status=status.HTTP_400_BAD_REQUEST
        )


from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated


class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_summary='Выйти из аккаунта',
        operation_description='Отзывает общий токен аккаунта и сбрасывает автовход MAX для него. Адреса доставки сохраняются.',
        responses={200: 'Выход выполнен.'},
    )
    def post(self, request):
        request.auth.delete()

        return Response({"message": "Successfully logged out."}, status=status.HTTP_200_OK)

class ProfileAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSer
    @swagger_auto_schema(
        manual_parameters=[_NOTIFICATION_LANGUAGE],
        operation_summary='Получить основной профиль и статус подписки',
        operation_description=(
            'Поля `has_subscription` и `subscription_until` показывают состояние подписки текущего аккаунта. '
            '`subscription_until` — время окончания в ISO 8601 с часовым поясом или `null`. '
            'При `trial_available=true` покажите «Первые 3 месяца бесплатно». Для продления под датой '
            'покажите «Продлить подписку» и откройте тот же экран оформления. '
            'После подтверждения оплаты через webhook или `GET /api/subscription/payments/{payment_id}` '
            'запросите профиль заново, чтобы обновить экран.'
        ),
        responses={status.HTTP_200_OK: ProfileSer()}
    )
    @translate_api_response(fields=['pressure_test','life_expectancy_json','health_recommendations','risk_test','pressure_plus','diary_plus'])
    def get(self,request):
        def calculate_age(birth_date):
            today = date.today()
            return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))

        profile = get_object_or_404(Profile, username=request.user)
        age = calculate_age(profile.date_birth) if profile.date_birth else None
        profile.age = age
        serializer = self.serializer_class(profile, context={'language': _notification_language(request, profile)})
        return Response(serializer.data, headers={'Vary': 'Accept-Language'})

class ProfileUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=ProfileUpdateSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ProfileUpdateSer()}
    )
    def get(self,request):
        profile=request.user.profile
        serializer=self.serializer_class(profile)
        return Response(serializer.data, status=status.HTTP_200_OK)


    @swagger_auto_schema(
        request_body=ProfileUpdateSer,
        operation_description=(
            'Можно передать только изменённые поля. При смене языка приложения сохраните '
            'notification_language (ru, en или uz) для следующих напоминаний в Telegram и MAX.'
        ),
    )
    def patch(self,request):
        profile=request.user.profile
        serializer = self.serializer_class(profile,data=request.data,partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response({
                "message": "Profile updated successfully!",
                "data": serializer.data
            }, status=status.HTTP_200_OK)

        return Response({
            "message": "Profile update failed!",
            "errors": serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)





class ProfileMainSystemAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileMainSystemSer
    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ProfileMainSystemSer()}
    )

    def get(self, request):
        profile = request.user.profile
        serializer = self.serializer_class(profile)

        try:
            health_system = serializer.data.get('health_system', {})

            # Convert dictionary into a list of {"name": key, "value": value} dictionaries
            transformed_health_system = [{"name": key, "value": value} for key, value in health_system.items()]

            return Response({
                "name": serializer.data["name"],
                "health_system": transformed_health_system
            }, status=status.HTTP_200_OK)
        except:
            return Response({"message": "waiting data"}, status=status.HTTP_200_OK)
    # def get(self, request):
    #     profile = request.user.profile
    #
    #     for _ in range(20):
    #         profile.refresh_from_db()
    #         serializer = self.serializer_class(profile)
    #         health_system = profile.health_system
    #
    #
    #
    #
    #         if health_system:
    #             transformed_health_system = [
    #                 {"name": key, "value": value}
    #                 for key, value in health_system.items()
    #             ]
    #
    #             return Response({
    #                 "name": serializer.data["name"],
    #                 "health_system": transformed_health_system
    #             }, status=status.HTTP_200_OK)
    #
    #         time.sleep(1)
    #
    #         # If still no data after retries, return pending
    #     return Response({"message": "pending"}, status=status.HTTP_200_OK)



class ChatAPIViewQuestion(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ChatGETSer(many=True)}
    )
    def get(self,request):
        profile=request.user.profile
        query=Chat.objects.filter(profile=profile).order_by('created_at')
        serializer=ChatGETSerQuestion(query,many=True)

        return Response(serializer.data,status=status.HTTP_200_OK)


def update_system_chat(f):
    def wrapper(self, request, *args, **kwargs):
        response = f(self, request, *args, **kwargs)
        chat = getattr(request, 'pending_health_chat', None)
        if chat and response.status_code == status.HTTP_200_OK:
            profile_id = request.user.profile.pk

            def update():
                try:
                    profile = Profile.objects.get(pk=profile_id)
                    if profile.chat.filter(pk__gt=chat.pk).exclude(health_events={}).exists():
                        return
                    previous_state = copy.deepcopy(profile.health_system or {})
                    updated = chat_update(previous_state, chat.question)
                    if updated != previous_state:
                        Profile.objects.filter(pk=profile_id, health_system=profile.health_system).update(
                            health_system=updated, previous_health_system=previous_state,
                        )
                except Exception as error:
                    logging.getLogger(__name__).warning(
                        'Could not update health scales for profile %s (%s)', profile_id, type(error).__name__,
                    )
                finally:
                    db.connections.close_all()

            Thread(target=update).start()

        return response

    return wrapper

class ChatAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ChatSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ChatGETSer(many=True)}
    )
    def get(self,request):
        profile=request.user.profile
        query=Chat.objects.filter(profile=profile).order_by('created_at')
        serializer=ChatGETSer(query,many=True)

        return Response(serializer.data,status=status.HTTP_200_OK)
    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ChatSer()}
    )
    @update_system_chat
    def post(self, request):
        serializer = self.serializer_class(data=request.data)

        if serializer.is_valid():
            profile = request.user.profile
            message = serializer.validated_data["message"]

            history = get_chat_history(profile)
            sections = detect_context(message)

            if "manage_nutrition_diary" in sections:
                # 1. Запускаем специализированный обработчик с NUTRITION_TOOLS
                response_data = nutrition_chat_system(
                    message=message,
                    profile_obj=profile,
                    history=history
                )


            else:
                context_data = build_context(profile, sections)
                response_data = chat_system(
                    message=message,
                    context_data=context_data,
                    history=history
                )

            chat, needs_analysis = save_chat(profile, message, response_data, sections)
            if needs_analysis:
                request.pending_health_chat = chat
            return Response({"message": response_data}, status=status.HTTP_200_OK)
        return Response(
            {"message": "Invalid form data"},
            status=status.HTTP_400_BAD_REQUEST
        )

class CrashTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CrashTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CrashTestSer()}
    )
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=crash_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=1)
            Tests.objects.create(profile=profile, name="Краш тест", created_at=today, message=test['message'])
            profile.life_expectancy=test['life_expectancy']
            profile.IK=serializer.validated_data.get('ik',0)
            profile.save(update_fields=['life_expectancy','IK'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


#asd
class SymptomsTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SymptomsTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: SymptomsTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test = symptoms_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile,  tests_id=2)
            Tests.objects.create(profile=profile, name="Выбор симптомов", created_at=today, message=test['message'])
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class BloodPressureTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HearthTestSer  # Убедитесь, что в нем есть pressure_top и pressure_bottom

    def get(self, request):
        profile = request.user.profile

        # 1. Получаем средние значения по дням из модели BloodPressure
        # Используем trunc_date, чтобы группировать именно по календарным дням
        daily_stats = (
            BloodPressure.objects.filter(profile=profile)
            .values("created_at")  # Группировка по дате без учета времени
            .annotate(
                avg_top=Avg("pressure_top"),
                avg_bottom=Avg("pressure_bottom")
            )
            .order_by("-created_at")
        )

        # 2. Группируем данные по месяцам
        structured_data = defaultdict(list)
        for entry in daily_stats:
            day_date = entry["created_at"]
            month_key = day_date.strftime("%Y-%m")

            structured_data[month_key].append({
                "date": day_date,
                "pressure_top": round(entry["avg_top"]),
                "pressure_bottom": round(entry["avg_bottom"])
            })

        # 3. Формируем итоговый список
        result = []
        for month, days in structured_data.items():
            month_avg_top = sum(d["pressure_top"] for d in days) / len(days)
            month_avg_bottom = sum(d["pressure_bottom"] for d in days) / len(days)

            result.append({
                "month": month,
                "month_average": {
                    "pressure_top": round(month_avg_top),
                    "pressure_bottom": round(month_avg_bottom)
                },
                "days": days
            })

        return Response(result)

    @swagger_auto_schema(
        responses={status.HTTP_201_CREATED: HearthTestSer()}
    )
    @translate_api_response(fields=['result'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)

        if serializer.is_valid():
            profile = request.user.profile
            p_top = serializer.validated_data["pressure_top"]
            p_bottom = serializer.validated_data["pressure_bottom"]
            test=single_pressure_analysis(p_top,p_bottom)

            # 1. Сохраняем новое измерение
            BloodPressure.objects.create(
                profile=profile,
                pressure_top=p_top,
                pressure_bottom=p_bottom
            )

            # 2. Получаем начало ТЕКУЩЕГО месяца
            # Например, если сегодня 15 июня, возьмет 1 июня 00:00
            start_of_month = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

            # 3. Берем все записи только за этот календарный месяц
            month_history = BloodPressure.objects.filter(
                profile=profile,
                created_at__gte=start_of_month
            )

            # 4. Отправляем список записей в функцию ИИ
            ai_analysis = blood_pressure_test(month_history)

            # 5. Логируем результат анализа в модель Tests
            profile.pressure_test=ai_analysis.get("message")
            profile.save(update_fields=['pressure_test'])

            return Response(
                {
                    "message": "Измерение сохранено, анализ за месяц обновлен",
                    "current": {"top": p_top, "bottom": p_bottom},
                    "result":test.get('message')
                },
                status=status.HTTP_201_CREATED
            )

class LifeStyleTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = LifeStyleTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: LifeStyleTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=lifestyle_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=4)
            Tests.objects.create(profile=profile,name="Оценка образа жизни",created_at=today,message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class HeartLestTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartLestTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartLestTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=lestnica_test(serializer.validated_data['pulse'])
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Тест на лестнице", created_at=today, message=test['message'])
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class HeartRelaxTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartLestTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartLestTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=lestnica_test(serializer.validated_data['pulse'])
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Тест в состоянии покоя", created_at=today, message=test['message'])
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class HeartBreathTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartBreathTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartBreathTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=breath_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Проба Штанге", created_at=today, message=test['message'])
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class HeartGenchiTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartGenchiTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartGenchiTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=genchi_test(serializer.data)
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Проба Генчи", created_at=today, message=test['message'])
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class HeartRufeTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartRufeTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartRufeTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=ruffier_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile,  tests_id=3)
            Tests.objects.create(profile=profile, name="Тест Руфье", created_at=today, message=test['message'])


            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class HeartKotovaTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartKotovaTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartKotovaTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test = kotova_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Проба Котова", created_at=today, message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)



class HeartMartineTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartMartineTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartMartineTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=martinet_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Проба Мартинэ", created_at=today, message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class HeartKuperTestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HeartKuperTestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HeartKuperTestSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            test=cooper_test(serializer.validated_data)
            Quest.objects.get_or_create(profile=profile, tests_id=3)
            Tests.objects.create(profile=profile, name="Тест Купера", created_at=today, message=test['message'])

            # def update():
            #     update_health = chat_update(profile.health_system, test['message'])
            #     profile.health_system = update_health
            #
            #     profile.save(update_fields=['health_system'])
            #
            #
            #
            # #asd
            # Thread(target=update).start()
            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class QuestAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = QuestSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: QuestSer(many=True)}
    )
    def get(self,request):
        profile = request.user.profile
        today = localtime(now()).date()

        # Annotate all categories with a status field (True if at least one related Quest exists today)
        categories = Categories_Quest.objects.annotate(
            status=Exists(
                Quest.objects.filter(
                    profile=profile,
                    tests=OuterRef('pk')  # Matches each category with its related Quests
                )
            )
        ).values('name', 'status')


        serializer = self.serializer_class(categories,many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)






class NotificationPetAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationPEtSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: NotificationPEtSer(many=True)}
    )
    def get(self,request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        cat = Tests_Pet.objects.filter(pet=pet).order_by('-id')
        filter = request.query_params.get('filter')

        if filter:
            cat=Tests_Pet.objects.filter(pet=pet,name__icontains=filter).order_by('-id')




        serializer = self.serializer_class(cat,many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class MessagePetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, message_id,test_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        message = get_object_or_404(Tests_Pet, id=test_id, pet=pet)
        if message.read == False:
            message.read=True
            message.save(update_fields=['read'])
        return Response({'message': message.message},status=status.HTTP_200_OK)
class NotificationAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSer

    @swagger_auto_schema(
        manual_parameters=[_NOTIFICATION_LANGUAGE],
        responses={status.HTTP_200_OK: NotificationSer(many=True)}
    )

    def get(self, request):
        profile = request.user.profile
        language = _notification_language(request, profile)
        notifications = Tests.objects.filter(profile=profile).defer('message').order_by('-id')
        search = request.query_params.get('filter', '').strip().casefold()
        if search:
            # Support both the displayed title and existing clients filtering by the stored name.
            names = notifications.order_by().values_list('name', flat=True).distinct()
            matches = [
                name for name in names
                if search in name.casefold() or search in localized_title(name, language)[0].casefold()
            ]
            notifications = notifications.filter(name__in=matches)
        serializer = self.serializer_class(notifications, many=True, context={'language': language})
        return Response(serializer.data, headers={'Content-Language': language, 'Vary': 'Accept-Language'})



class MessageView(APIView):
    permission_classes = [IsAuthenticated]

    @translate_api_response(fields=['message'])
    def get(self, request, message_id):
        profile=request.user.profile
        message = get_object_or_404(Tests, id=message_id, profile=profile)
        if message.read == False:
            message.read=True
            message.save(update_fields=['read'])
        return Response({'message': message.message},status=status.HTTP_200_OK)


class HabitView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = HabitSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: HabitSer()}
    )

    def post(self,request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            serializer.save(profile=request.user.profile)

            return Response({'message':'Saved a habit'}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class Tracking_checkView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TrackingSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: TrackingSer()}
    )
    @update_system
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            target_date = serializer.validated_data.get('date')
            check_is_val = serializer.validated_data.get('check_is')

            profile = request.user.profile
            habit = Habit.objects.filter(name_habit=serializer.validated_data['habit']).first()

            if habit:
                # 1. Забираем или создаем объект трекера
                obj, created = Tracking_Habit.objects.get_or_create(
                    profile=profile,
                    habit=habit,
                    created_at=target_date,
                    defaults={'check_is': check_is_val}
                )

                # Если запись уже была, но юзер изменил статус (например, передумал и отметил) — обновляем
                if not created and obj.check_is != check_is_val:
                    obj.check_is = check_is_val
                    obj.save(update_fields=['check_is'])

                # 2. Считаем общее количество дней выполнения этой привычки
                total_completed_days = Tracking_Habit.objects.filter(
                    profile=profile,
                    habit=habit,
                    check_is=True
                ).count()
                total_missed_days = Tracking_Habit.objects.filter(
                    profile=profile,
                    habit=habit,
                    check_is=False
                ).count()

                # 3. Формируем единый, жирный message для твоего ИИ-декоратора
                status_text = "выполнена успешно" if obj.check_is else "не выполнена / пропущена"
                habit_type_ru = "Полезная" if habit.type == "good" else "Вредная"
                ai_message = (
                    f"Привычка '{habit.name_habit}' ({habit.lenght}). "
                    f"Тип привычки: {habit_type_ru} . "
                    f"Статус за дату {obj.created_at}: {status_text}. "
                    f"Статистика за всё время — выполнено дней: {total_completed_days}, пропущено дней: {total_missed_days}."
                )

                # 4. Отдаем полный фарш в Response
                response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
                return Response({
                    'success': obj.check_is,  # Поле успеха (True/False)
                    'message': ai_message,  # Полный текст для chat_update промпта
                }, status=response_status)

            return Response({'message': 'Habit not found', 'success': False}, status=status.HTTP_404_NOT_FOUND)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class GetTrackingView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = GetHabitSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: GetHabitSer(many=True)}
    )

    def get(self,request):
        profile=request.user.profile
        tracking=Tracking_Habit.objects.filter(habit__profile=profile)
        serializer = self.serializer_class(tracking,many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class GetTrackingCount(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CountHabitSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CountHabitSer(many=True)}
    )
    def get(self,request):
        profile = request.user.profile
        tracking = Habit.objects.filter(profile=profile).annotate(day=Count('habit_tracking',filter=Q(habit_tracking__check_is=False))).values('id','type','name_habit','day','lenght')




        serializer = self.serializer_class(tracking, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
class RelationshipView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=RelationshipSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RelationshipSer()}
    )

    def post(self,request):
        #print(request.user)
        serializer = self.serializer_class(data=request.data,context={'request': request})
        serializer.is_valid(raise_exception=True)

        user = serializer.save()
        #token, created = Token.objects.get_or_create(user=user)
        return Response({'message': "Created"}, status=status.HTTP_201_CREATED)


class RelationshipBabyView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=RelationshipBabySer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RelationshipBabySer()}
    )

    def post(self,request):
        serializer = self.serializer_class(data=request.data,context={'request': request})
        serializer.is_valid(raise_exception=True)
        user=serializer.save()
        token, created = Token.objects.get_or_create(user=user)
        return Response({'token': token.key}, status=status.HTTP_201_CREATED)

class GetRelationshipListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=GetRelationship

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: GetRelationship(many=True)}
    )

    def get(self, request):
        profile = request.user.profile
        # Получаем QuerySet
        query = Profile.objects.filter(family=profile).annotate(tests_count=Count('tests')
        ).order_by('-id')

        # Передаем QuerySet в сериализатор (убедись, что self.serializer_class равен ProfileWithTokenSerializer)
        serializer = self.serializer_class(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)



class PetDrugsAPiView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetDrugSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetDrugSer()}
    )

    def post(self,request,message_id):
        serializer = self.serializer_class(data=request.data)
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        if serializer.is_valid():
            drug_instance=serializer.save(pet_id=message_id)

            return Response({
                'message': 'Saved drug',
                'id': drug_instance.id  # Фронтенд возьмет этот ID для создания уведомлений
            }, status=status.HTTP_201_CREATED)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class DeleteDrugsView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        item = get_object_or_404(Drugs, pk=pk,profile=request.user.profile)
        item.delete()
        return Response({'message':'Drug deleted'}, status=status.HTTP_200_OK)


class DeleteHabitView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        item = get_object_or_404(Habit, pk=pk,profile=request.user.profile)
        item.delete()
        return Response({'message':'Habit deleted'}, status=status.HTTP_200_OK)



class DrugsAPiView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DrugsSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: DrugsSer()}
    )

    def post(self,request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = timezone.localdate(timezone=get_profile_timezone(profile))
            drug_instance = serializer.save(profile=profile, created_at=today)

            return Response({
                'message': 'Saved drug',
                'id': drug_instance.id  # Фронтенд возьмет этот ID для создания уведомлений
            }, status=status.HTTP_201_CREATED)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetDrugsAPIListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = GetPetDrugSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: GetPetDrugSer()}
    )

    def get(self,request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        today = localtime(now()).date()
        query = Pet_Drugs.objects.filter(pet=pet).prefetch_related(
            Prefetch(
                'notifications_pet_drugs',  # Убедись, что в модели Drugs это имя в related_name
                queryset=Notification_Pet_drugs.objects.prefetch_related(
                    Prefetch('checks', queryset=Pet_Check_Drugs.objects.filter(date=today))
                )
            )
        )
        serializer = self.serializer_class(query, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)



class Notification_create(APIView):
    permission_classes = [IsAuthenticated]

    # Используем many=True в схеме, так как ожидаем список времен
    @swagger_auto_schema(
        request_body=Notification_drugs_Ser(many=True),
        responses={status.HTTP_201_CREATED: Notification_drugs_Ser(many=True)}
    )
    def post(self, request, drug_id):  # переименовал message_id в drug_id для ясности
        profile = request.user.profile

        # Проверяем, что лекарство принадлежит именно этому профилю
        drug = get_object_or_404(Drugs, id=drug_id, profile=profile)

        # Передаем данные в сериализатор. many=True позволяет принять список [{}, {}]
        serializer = Notification_drugs_Ser(data=request.data, many=True)

        if serializer.is_valid():
            # При сохранении передаем drug, чтобы связать уведомления с объектом
            serializer.save(drugs=drug)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class Notification_Pet_create(APIView):
    permission_classes = [IsAuthenticated]

    # Используем many=True в схеме, так как ожидаем список времен
    @swagger_auto_schema(
        request_body=Notification_drugs_Ser(many=True),
        responses={status.HTTP_201_CREATED: Notification_drugs_Ser(many=True)}
    )
    def post(self, request, message_id,drug_id):  # переименовал message_id в drug_id для ясности
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )

        # Проверяем, что лекарство принадлежит именно этому профилю
        drug = get_object_or_404(Pet_Drugs, id=drug_id, pet=pet)

        # Передаем данные в сериализатор. many=True позволяет принять список [{}, {}]
        serializer = Notification_drugs_pet_Ser(data=request.data, many=True)

        if serializer.is_valid():
            # При сохранении передаем drug, чтобы связать уведомления с объектом
            serializer.save(drugs=drug)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class MonthlyStatisticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        profile_tz = get_profile_timezone(profile)
        today = timezone.localdate(now(), profile_tz)

        try:
            year = int(request.query_params.get("year", today.year))
            month = int(request.query_params.get("month", today.month))
            start_of_month = today.replace(year=year, month=month, day=1)
            last_day = calendar.monthrange(year, month)[1]
            end_of_month = today.replace(year=year, month=month, day=last_day)
        except ValueError:
            return Response(
                {"error": "Неверный формат года или месяца"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        goal = getattr(profile, "nutrition_goal", None)

        queryset = Calories.objects.filter(
            profile=profile,
            created_at__gte=datetime.combine(start_of_month, day_time.min, tzinfo=profile_tz),
            created_at__lt=datetime.combine(end_of_month + timedelta(days=1), day_time.min, tzinfo=profile_tz),
            saved=True,
        ).values("created_at", "total")

        daily_data = defaultdict(
            lambda: {
                "calories": 0.0,
                "belok": 0.0,
                "jir": 0.0,
                "uglevod": 0.0,
                "klechatka": 0.0,
            }
        )

        for entry in queryset:
            day = timezone.localdate(entry["created_at"], profile_tz)
            t = entry["total"] or {}

            daily_data[day]["calories"] += float(t.get("ккал", 0))
            daily_data[day]["belok"] += float(t.get("белок", 0))
            daily_data[day]["jir"] += float(t.get("жир", 0))
            daily_data[day]["uglevod"] += float(t.get("углеводы", 0))
            daily_data[day]["klechatka"] += float(t.get("клетчатка", 0))

        daily_goals = calorie_goals_by_date(profile, daily_data)
        percentages = []
        daily_details = {}

        for day, stats in daily_data.items():
            day_goal = daily_goals[day]
            day_percent = calorie_goal_percentage(stats["calories"], day_goal)
            if day_percent is not None:
                percentages.append(day_percent)
                goal_data = {
                    "calories": day_goal,
                    "belok": getattr(goal, "proteins", 0),
                    "jir": getattr(goal, "fats", 0),
                    "uglevod": getattr(goal, "carbs", 0),
                    "klechatka": getattr(goal, "fiber", 0),
                }
            else:
                goal_data = None

            daily_details[day.strftime("%Y-%m-%d")] = {
                "fact": stats,
                "goal": goal_data,
                "percentage": day_percent,
            }

        average_monthly_percent = round(sum(percentages) / len(percentages), 1) if percentages else None

        return Response(
            {
                "average_monthly_percent": average_monthly_percent,
                "monthly_label": start_of_month.strftime("%B %Y"),
                "daily_details": daily_details,
                "marked_days": list(daily_details.keys()),
            },
            status=status.HTTP_200_OK,
        )
class MonthlyStatisticsPetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        today = localtime(now()).date()


        # 1. Параметры месяца (можно передавать через ?month=12&year=2025)
        year = int(request.query_params.get('year', today.year))
        month = int(request.query_params.get('month', today.month))

        start_of_month = today.replace(year=year, month=month, day=1)
        last_day = calendar.monthrange(year, month)[1]
        end_of_month = today.replace(year=year, month=month, day=last_day)

        # 2. Цели пользователя
        goal = getattr(pet, 'nutrition_goal_pet', None)
        if not goal or goal.calories == 0:
            return Response({"error": "Цель не установлена"}, status=200)

        # 3. Выборка данных
        queryset = PetCalories.objects.filter(
            pet=pet,
            created_at__range=[start_of_month, end_of_month],
            saved=True
        ).values('created_at', 'total')

        # 4. Группировка всех нутриентов по дням
        # Используем лямбда-функцию, чтобы структура БЖУ создавалась для каждого нового дня
        daily_data = defaultdict(lambda: {
            "calories": 0.0, "belok": 0.0, "jir": 0.0, "uglevod": 0.0, "klechatka": 0.0,"vitamin":0.0,"mineral":0.0
        })

        for entry in queryset:
            day = entry['created_at']
            t = entry['total'] or {}

            daily_data[day]["calories"] += float(t.get('ккал', 0))
            daily_data[day]["belok"] += float(t.get('белок', 0))
            daily_data[day]["jir"] += float(t.get('жир', 0))
            daily_data[day]["uglevod"] += float(t.get('углеводы', 0))
            daily_data[day]["klechatka"] += float(t.get('клетчатка', 0))
            daily_data[day]["vitamin"] += float(t.get('витамины', 0))
            daily_data[day]["mineral"] += float(t.get('минералы', 0))

        # 5. Формируем детальный ответ по дням и считаем общий средний %
        total_monthly_percent = 0
        daily_details = {}

        for day, stats in daily_data.items():
            # Процент выполнения за конкретный день
            raw_percent = (stats["calories"] / goal.calories) * 100
            day_percent = min(round(raw_percent, 1), 100.0)

            # Сохраняем детали дня (для нижней части изображение_5.png)
            daily_details[day.strftime('%Y-%m-%d')] = {
                "fact": stats,
                "goal": {
                    "calories": goal.calories,
                    "belok": goal.proteins,
                    "jir": goal.fats,
                    "uglevod": goal.carbs,
                    "klechatka": goal.fiber,
                    "vitamin":goal.vitamin,
                    "mineral":goal.mineral

                },
                "percentage": day_percent
            }

            # Для общего итога месяца суммируем, ограничивая 100% (как в ТЗ)
            total_monthly_percent += min(day_percent, 100)

        # Средний процент за месяц
        days_tracked = len(daily_data)
        average_monthly_percent = round(total_monthly_percent / days_tracked, 1) if days_tracked > 0 else 0

        return Response({
            "average_monthly_percent": average_monthly_percent,  # Для топ-бара
            "monthly_label": start_of_month.strftime('%B %Y'),
            "daily_details": daily_details,  # Объект, где ключи - даты
            "marked_days": list(daily_details.keys())  # Список дат с данными
        }, status=status.HTTP_200_OK)


class Water_view(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        # Общая цель берется один раз из профиля
        goal = getattr(profile, 'water_goal', 2.0)

        # Агрегируем выпитое по дням
        stats = Calories.objects.filter(profile=profile, saved=True) \
            .annotate(date=TruncDate('created_at')) \
            .values('date') \
            .annotate(total_intake=Sum('water_intake')) \
            .order_by('-date')

        # Формируем список дней
        days_history = []
        for entry in stats:
            current = entry['total_intake'] or 0.0
            days_history.append({
                "date": entry['date'],
                "current_liters": round(current, 2),
                # Процент для конкретного дня
                "percentage": round((current / goal * 100), 1) if goal > 0 else 0
            })

        # Итоговая структура: цель отдельно, история отдельно
        return Response({
            "goal_liters": round(goal, 2),
            "history": days_history
        })
class Notification_Detail(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        request_body=Notification_drugs_Ser()
    )
    def patch(self, request, pk):
        """Изменение конкретного уведомления по его ID"""
        profile = request.user.profile

        # Ищем уведомление, проверяя через связь, что оно принадлежит лекарству этого юзера
        notification = get_object_or_404(
            Notification_drugs,
            id=pk,
            drugs__profile=profile
        )

        # Передаем объект в сериализатор для частичного обновления
        serializer = Notification_drugs_Ser(notification, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        # Ищем уведомление по его ID
        # Добавляем фильтр drugs__profile, чтобы юзер не мог удалить чужое уведомление
        notification = get_object_or_404(
            Notification_drugs,
            id=pk,
            drugs__profile=request.user.profile
        )

        notification.delete()

        return Response(
            {"message": f"Deleted {pk} "},
            status=status.HTTP_200_OK
        )

class Notification_Pet_Detail(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        request_body=Notification_drugs_pet_Ser()
    )
    def patch(self, request, message_id, pk):
        """Изменение конкретного уведомления по его ID"""
        profile = request.user.profile
        pet=get_object_or_404(Pet,profile=profile,id=message_id)

        notification = get_object_or_404(
            Notification_Pet_drugs,
            id=pk,
            drugs__pet=pet
        )

        # Передаем объект в сериализатор для частичного обновления
        serializer = Notification_drugs_pet_Ser(notification, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, message_id, pk):
        profile = request.user.profile
        pet = get_object_or_404(Pet, profile=profile, id=message_id)
        notification = get_object_or_404(
            Notification_Pet_drugs,
            id=pk,
            drugs__pet=pet
        )

        notification.delete()

        return Response(
            {"message": f"Deleted {pk} "},
            status=status.HTTP_200_OK
        )
# class DrugsAPIListView(APIView):
#     permission_classes = [IsAuthenticated]
#     serializer_class = GetDrugSer
#
#     @swagger_auto_schema(
#         responses={status.HTTP_200_OK: GetDrugSer()}
#     )
#
#     def get(self,request):
#         profile = request.user.profile
#         today = localtime(now()).date()
#         query = Drugs.objects.filter(profile=profile).annotate(end_day=ExpressionWrapper(F('created_at') + F('interval'), output_field=DateField()), status=Exists(
#                 Check_Drugs.objects.filter(
#                     profile=profile,
#                     drugs=OuterRef('pk'),
#                     created_at=today
#                     # Matches each category with its related Quests
#                 )
#             ))
#         serializer = self.serializer_class(query, many=True)
#         return Response(serializer.data, status=status.HTTP_200_OK)

class DrugsAPIListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = GetDrugSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: GetDrugSer()})
    def get(self, request):


        profile = request.user.profile
        today = timezone.localdate(timezone=get_profile_timezone(profile))
        query = Drugs.objects.filter(profile=profile).prefetch_related(
            Prefetch(
                'notifications_drugs',  # Убедись, что в модели Drugs это имя в related_name
                queryset=Notification_drugs.objects.prefetch_related(
                    Prefetch('checks', queryset=Check_Drugs.objects.filter(date=today))
                )
            )
        )
        serializer = self.serializer_class(query, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DrugEditView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(request_body=DrugUpdateSer)
    def patch(self, request, drug_id):
        profile = request.user.profile
        # Ищем лекарство именно этого пользователя
        drug = get_object_or_404(Drugs, id=drug_id, profile=profile)

        # partial=True позволяет обновлять только часть полей
        serializer = DrugUpdateSer(drug, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response({
                "message": "Данные лекарства обновлены",
                "data": serializer.data
            }, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # Если нужен полный апдейт (PUT)
    def put(self, request, drug_id):
        profile = request.user.profile
        drug = get_object_or_404(Drugs, id=drug_id, profile=profile)
        serializer = DrugUpdateSer(drug, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class DrugEditPetView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(request_body=DrugUpdatePetSer)
    def patch(self, request, message_id, drug_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        # Ищем лекарство именно этого пользователя
        drug = get_object_or_404(Pet_Drugs, id=drug_id, pet=pet)

        # partial=True позволяет обновлять только часть полей
        serializer = DrugUpdatePetSer(drug, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response({
                "message": "Данные лекарства обновлены",
                "data": serializer.data
            }, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # Если нужен полный апдейт (PUT)
    def put(self, request, message_id, drug_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        drug = get_object_or_404(Pet_Drugs, id=drug_id, pet=pet)
        serializer = DrugUpdateSer(drug, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class DeletePetDrugsView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        profile = request.user.profile

        # 1. Собираем ID всех питомцев, к которым у юзера есть доступ по рефу
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        # 2. Ищем лекарство: питомец должен либо принадлежать юзеру напрямую,
        # либо находиться в списке расшаренных по рефу.
        item = get_object_or_404(
            Pet_Drugs.objects.filter(
                Q(pet__profile=profile) | Q(pet_id__in=shared_pet_ids)
            ),
            pk=pk
        )

        # 3. Удаляем
        item.delete()

        return Response({'message': 'Drug deleted'}, status=status.HTTP_200_OK)





class PetDrugCheckbyDayView(APIView):
    permission_classes = [IsAuthenticated]



    def post(self,request,message_id,notification_id):
        today = localtime(now()).date()
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        get_object_or_404(Notification_Pet_drugs,drugs__pet=pet)
        try:
            Pet_Check_Drugs.objects.get_or_create(
                notification_id=notification_id,
                date=today,
            )
            return Response({'message': 'Notification drug is checked'}, status=200)
        except:

            return Response({'message': 'Not Found'}, status=404)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class DrugCheckbyDayView(APIView):
    permission_classes = [IsAuthenticated]



    def post(self, request, notification_id):
        profile = request.user.profile
        today = timezone.localdate(timezone=get_profile_timezone(profile))

        notification = get_object_or_404(
            Notification_drugs,
            id=notification_id,
            drugs__profile=profile,
        )

        Check_Drugs.objects.update_or_create(
            notification=notification,
            date=today,
            defaults={'is_taken': True},
        )

        return Response({'message': 'Notification drug is checked'}, status=status.HTTP_200_OK)












class RefGetView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RefGet

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RefGet()}
    )

    def get(self,request):
        profile = request.user.profile

        counts = Profile.objects.aggregate(
            family_ref_count=Count('id', filter=Q(recommended_by_family=profile)),
            partner_ref_count=Count('id', filter=Q(recommended_by_partner=profile)),
        )

        total = counts['family_ref_count'] + counts['partner_ref_count']

        data = {
            "total": total,
            "ref": profile.ref,
            "family_ref": profile.family_ref
        }

        serializer = self.serializer_class(data)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DailyCheckView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DailyCheckSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: DailyCheckSer()}
    )
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            today = localtime(now()).date()
            daily=Daily_check.objects.filter(profile=profile).first()
            if daily:
                test = daily_check(serializer.validated_data, daily.message)
            else:
                test = daily_check(serializer.validated_data)


            Daily_check.objects.get_or_create(profile=profile, message=test['message'],created_at=today)

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetDailyCheckView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DailyCheckSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: DailyCheckSer()}
    )
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            today = localtime(now()).date()
            daily=PetDaily_check.objects.filter(pet_id=message_id).first()
            if daily:
                test = petdaily_check(serializer.validated_data, daily.message)
            else:
                test = petdaily_check(serializer.validated_data)


            PetDaily_check.objects.get_or_create(pet_id=message_id, message=test['message'],created_at=today)

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class ChatRentgenView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RentgenSer
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RentgenSerGet(many=True)}
    )
    @translate_api_response(fields=['message','answer'])
    def get(self, request):
        profile = request.user.profile
        query = Rentgen.objects.filter(profile=profile).prefetch_related('rentgen_image').order_by('created_at')
        serializer = RentgenSerGet(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RentgenSer()}
    )
    @update_system
    @translate_api_response(fields=['message'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            current_message = serializer.validated_data.get('message')
            files = serializer.validated_data.get('file')

            # 1. Извлекаем чистые заключения (только answer)
            past_records = Rentgen.objects.filter(profile=profile).exclude(answer=None).order_by('-created_at')[:3]

            history_lines = [
                f"Дата: {r.created_at.strftime('%Y-%m-%d')} -> Заключение: {r.answer}"
                for r in reversed(past_records)
            ]
            records_context = "\n".join(history_lines)

            profile_data = (
                f"Возраст: {profile.date_birth}, Пол: {profile.gender}, "
                f"Рост/вес: {profile.height} см / {profile.weight} кг, "
                f"Медицинская карта: {profile.medical_history}"
            )
            rentgen_history_context = ""
            if profile.analysis_risk:
                rentgen_history_context += f"ПОСЛЕДНИЙ СФОРМИРОВАННЫЙ АНАЛИЗ РИСКОВ ИЗ ПРОФИЛЯ:\n{profile.analysis_risk}\n\n"

            rentgen_history_context += f"ИСТОРИЯ ПРЕДЫДУЩИХ ЗАКЛЮЧЕНИЙ:\n{records_context}"

            # 3. Отправляем в OpenAI (функция деф rentgen остается прежней)
            test = rentgen(files, current_message, rentgen_history_context,profile_data)

            # 4. Обновляем глобальный накопительный отчет в профиле
            new_analysis_risk = test.get('analysis_risk')
            if new_analysis_risk:
                profile.analysis_risk = new_analysis_risk
                profile.save(update_fields=['analysis_risk'])

            # 5. Сохраняем текущее исследование в базу
            r = Rentgen.objects.create(
                profile=profile,
                message=current_message,
                answer=test.get('message'),
                title=test.get('title')
            )

            # 6. Сохраняем картинки/документы пачкой
            consumables = [
                Rentgen_Image(rentgen=r, images=image)
                for image in files
            ]
            Rentgen_Image.objects.bulk_create(consumables)

            return Response({'message': test['message']}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetRentgenView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = RentgenSer
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RentgenSerGet(many=True)}
    )
    @translate_api_response(fields=['message','answer'])
    def get(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        query = PetRentgen.objects.filter(pet_id=message_id).prefetch_related('rentgen_image').order_by('created_at')
        serializer = RentgenSerGet(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: RentgenSer()}
    )
    @translate_api_response(fields=['message'])
    @pet_update_system
    def post(self,request,message_id):
        serializer = self.serializer_class(data=request.data)
        profile = request.user.profile
        if serializer.is_valid():
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )

            # 1. Собираем профиль питомца
            pet_profile = (
                f"Вид: {pet.pet}, Возраст: {pet.age}, Регион: {profile.place_of_residence}, "
                f"Пол: {pet.gender}, Медицинская карта: {pet.medical_history}"
            )

            # 2. Собираем историю предыдущих обследований
            past_pet_records = PetRentgen.objects.filter(pet_id=message_id).exclude(answer=None).order_by(
                '-created_at')[:3]
            pet_history_lines = [
                f"Дата: {r.created_at.strftime('%Y-%m-%d')} -> Заключение: {r.answer}"
                for r in reversed(past_pet_records)
            ]
            records_context = "\n".join(pet_history_lines)

            pet_history_context = ""
            if pet.analysis_risk:
                pet_history_context += f"ПОСЛЕДНИЙ СФОРМИРОВАННЫЙ АНАЛИЗ РИСКОВ ИЗ ПРОФИЛЯ ПИТОМЦА:\n{pet.analysis_risk}\n\n"
            pet_history_context += f"ИСТОРИЯ ПРЕДЫДУЩИХ ЗАКЛЮЧЕНИЙ:\n{records_context}"

            # 3. Вызываем ИИ уже с профилем и историей
            test = petrentgen(
                serializer.validated_data.get('file'),
                serializer.validated_data.get('message'),
                pet_history_context,
                pet_profile,
            )

            # 4. Сохраняем заключение
            r = PetRentgen.objects.create(
                pet_id=message_id,
                message=serializer.validated_data.get('message'),
                answer=test['message'],
            )

            # 5. Обновляем глобальный анализ рисков в профиле питомца
            pet.analysis_risk = test.get('analysis_risk', pet.analysis_risk)
            pet.save(update_fields=['analysis_risk'])

            # 6. Сохраняем изображения
            consumables = [
                PetRentgen_Image(rentgen=r, images=image)
                for image in serializer.validated_data.get('file')
            ]
            PetRentgen_Image.objects.bulk_create(consumables)

            return Response({'message': test['message']}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetSerCreate

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetSerGet(many=True)}
    )
    @translate_api_response(fields=['risk_test'])
    def get(self, request):
        profile = request.user.profile

        # 1. Быстро собираем ID всех питомцев, которых этот профиль добавил себе по рефу
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        # 2. Достаем питомцев: где профиль является создателем ИЛИ ID питомца есть в добавленных по рефу
        query = Pet.objects.filter(
            Q(profile=profile) | Q(id__in=shared_pet_ids)
        ).distinct().annotate(
            tests_count=Count('tests_pet')  # Твоя аннотация счетчика тестов остается на месте
        )

        # 3. Сериализуем общий список
        serializer = PetSerGet(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetSerCreate()}
    )


    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            medical_history = {
                "breed": serializer.validated_data.get('poroda'),
                "known_diseases": serializer.validated_data.get('disease'),
                "body_condition_notes": serializer.validated_data.get('body'),
            }
            pet = Pet.objects.create(
                profile=profile,  # Передаем объект профиля напрямую в ForeignKey поле
                photo=serializer.validated_data.get('photo'),
                klichka=serializer.validated_data.get('klichka'),
                pet=serializer.validated_data.get('pet'),
                gender=serializer.validated_data.get('gender'),
                age=serializer.validated_data.get('age'),
                medical_history=medical_history
            )

            health_system = get_health_scale_pet(serializer.validated_data)
            pet.health_system = health_system
            pet.save(update_fields=['health_system'])

            # def update():
            #     health_system = get_health_scale_pet(serializer.validated_data)
            #     pet.health_system = health_system
            #     pet.save(update_fields=['health_system'])
            #
            #
            #
            # #asd
            # Thread(target=update).start()




            return Response({'message': 'Pet created'}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class PetstyleView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetstyleSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetstyleSer()}
    )

    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            test=lifestyle_test_dog(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet,name="Энергетический уровень и активность собаки",message=test['message'])





            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetEmotionView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetEmotionSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetEmotionSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=emotion_test_dog(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Эмоциональное состояние и стресс",
                                     message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class PetHabitView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetHabitSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetHabitSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=habit_test_dog(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Пищевые привычкии здоровье ЖКТ",message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class PetCatEmotView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetCatEmotSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetCatEmotSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=emotion_test_cat(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Поведение и эмоциональное состояние кошки", message=test['message'])


            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class PetCatSleepView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetCatSleepSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetCatSleepSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=sleep_test_cat(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Качество сна и суточная активность", message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)



class PetCatApetitView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetCatApetitSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetCatApetitSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=apetit_test_cat(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Аппетит и пищеварение кошки", message=test['message'])


            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class PetGrizunPovidenieView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetGrizunSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetGrizunSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=povidenie_test_grizuna(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Поведение и признаки комфорта", message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

class PetGrizunFormaView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetGrizunSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetGrizunSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=forma_test_grizuna(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Активность и физическая форма", message=test['message'])

            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)
class PetGrizunApetitView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PetGrizunSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetGrizunSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            #profile = request.user.profile
            test=apetit_test_grizuna(serializer.validated_data)
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )
            Tests_Pet.objects.create(pet=pet, name="Аппетит и пищеварение", message=test['message'])


            return Response(test, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)


class CaroiesView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=CaloriesSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: GetCaloriesSer()}
    )
    def get(self, request):
        profile = request.user.profile
        today = localtime(now()).date()

        # 1. Собираем данные о потребленных калориях (Факт)
        # Получаем все JSON-поля 'total' за сегодня, которые были сохранены
        query = Calories.objects.filter(
            profile=profile,
            created_at__date=today,
            saved=True
        ).values_list('total', flat=True)

        calories = belok = jir = uglevod = klechatka = 0

        for item in query:
            if item:  # Проверка на случай, если JSON пустой
                calories += item.get('ккал', 0)
                belok += item.get('белок', 0)
                jir += item.get('жир', 0)
                uglevod += item.get('углеводы', 0)
                klechatka += item.get('клетчатка', 0)

        # 2. Получаем цели из NutritionGoal (Норма)
        # Используем select_related('nutrition_goal') в идеале,
        # но тут просто берем связанный объект
        goal = getattr(profile, 'nutrition_goal', None)

        # Если цель не установлена, везде будут нули
        g_cal = goal.calories if goal else 0
        g_belok = goal.proteins if goal else 0
        g_jir = goal.fats if goal else 0
        g_uglevod = goal.carbs if goal else 0
        g_fiber = goal.fiber if goal else 0

        # 3. Считаем процент выполнения для круга (81% на макете)
        percentage = 0
        if g_cal > 0:
            percentage = round((calories / g_cal) * 100) if g_cal > 0 else 0
            # Ограничиваем 100%, если нужно для красоты диаграммы,
            # либо оставляем как есть, если важен перебор
            if percentage > 100:
                percentage = 100

                # 4. Формируем ответ вручную
        response_data = {
            "calories": calories,
            "goal_calories": g_cal,

            "belok": round(belok, 1),
            "goal_belok": g_belok,

            "jir": round(jir, 1),
            "goal_jir": g_jir,

            "uglevod": round(uglevod, 1),
            "goal_uglevod": g_uglevod,

            "klechatka": round(klechatka, 1),
            "goal_klechatka": g_fiber,

            "percentage": percentage,
            "has_goal": goal is not None
        }

        return Response(response_data, status=status.HTTP_200_OK)


    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesSer()}
    )
    #@update_system
    @translate_api_response(fields=['detail.еда'])
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            profile = request.user.profile
            test=calories(serializer.validated_data['photo'])
            if not test.get('detail'):
                return Response({'message': test.get('message', 'Еда на фото не распознана.')}, status=status.HTTP_400_BAD_REQUEST)
            cal = Calories.objects.create(
                profile=profile, detail=test['detail'], total=test.get('total', {}),
                images=serializer.validated_data['photo'], water_intake=test.get('water_intake') or 0,
            )

            return Response(
                {   'id':cal.id,
                    'detail':test['detail'],
                    'total':test['total']}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, id):
        profile = request.user.profile
        with transaction.atomic():
            cal_record = get_object_or_404(Calories.objects.select_for_update(), id=id, profile=profile)
            if cal_record.saved:
                return Response({'id': cal_record.pk, 'message': cal_record.detail}, status=status.HTTP_200_OK)
            return self._save_result(request, profile, cal_record)

    @update_system
    def _save_result(self, request, profile, cal_record):
        food_type = evaluate_food_healthiness(cal_record.detail)
        cal_record.saved = True
        cal_record.save(update_fields=['saved'])
        if food_type == 'good':
            profile.food_percentage = min(profile.food_percentage + 10, 100)
        else:
            profile.food_percentage = max(profile.food_percentage - 10, 0)
        profile.save(update_fields=['food_percentage'])
        return Response({'id': cal_record.pk, 'message': cal_record.detail}, status=status.HTTP_200_OK)


class CaroiesListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=CaloriesListSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesListSer(many=True)}
    )
    @translate_api_response(fields=['foods.meals.detail.еда'])
    def get(self, request):
        profile = request.user.profile
        query=Calories.objects.filter(profile=profile,saved=True).exclude(detail=[]).order_by('-created_at')

        dic = defaultdict(lambda: {
            'meals': [],
            'total_daily': {
                "вес": 0,
                "ккал": 0,
                "белок": 0,
                "жир": 0,
                "углеводы": 0,
                "клетчатка": 0
            }
        })

        for item in query:
            dic[item.created_at]['meals'].append({
                'id': item.pk,
                'detail': item.detail,
                'total': item.total
            })

            dic[item.created_at]['total_daily']['вес']+=item.total.get('вес',0)
            dic[item.created_at]['total_daily']['ккал'] += item.total.get('ккал', 0)
            dic[item.created_at]['total_daily']['белок'] += item.total.get('белок', 0)
            dic[item.created_at]['total_daily']['жир'] += item.total.get('жир', 0)
            dic[item.created_at]['total_daily']['углеводы'] += item.total.get('углеводы', 0)
            dic[item.created_at]['total_daily']['клетчатка'] += item.total.get('клетчатка', 0)


        result=[]
        for key,item in dic.items():
            result.append({
                'created_at':key,
                'foods':item

            })







        serializer = self.serializer_class(result,many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

class ChatPetAPIView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ChatSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetChatGet(many=True)}
    )

    def get(self,request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        query=PetChat.objects.filter(pet_id=message_id).order_by('created_at')
        serializer=PetChatGet(query,many=True)

        return Response(serializer.data,status=status.HTTP_200_OK)
    @swagger_auto_schema(
        responses={status.HTTP_200_OK: ChatSer()}
    )
    @pet_update_system
    @translate_api_response(fields=['message'])
    def post(self, request, message_id):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            from django.db.models import Q
            message = serializer.validated_data.get('message')

            # 1. Достаем питомца по его ID и проверяем владельца
            profile = request.user.profile
            shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

            pet = get_object_or_404(
                Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
                id=message_id
            )

            # 2. ЖЕСТКАЯ ОПТИМИЗАЦИЯ СРОКОВ: сжимаем историю питания до 3 дней ради Prompt Caching
            strict_short_date = timezone.now().date() - timedelta(days=3)

            # А) Медицинские тесты питомца — урезаем до 3 самых свежих
            pet_tests = pet.tests_pet.exclude(message=None).order_by('-created_at')[:3]
            pet_tests_history = [f"{pt.name}: {pt.message}" for pt in pet_tests]

            # Б) История питания за последние 3 дня (вместо 30 дней портянки!)
            pet_calories = pet.pet_calories.filter(created_at__gte=strict_short_date, saved=True).order_by(
                '-created_at')
            pet_food_history = [
                {"date": pc.created_at.strftime('%Y-%m-%d'), "detail": pc.detail}
                for pc in pet_calories if pc.detail
            ]

            # В) Цели по КБЖУ питомца
            pet_nutrition_goals = {}
            if hasattr(pet, 'nutrition_goal_pet') and pet.nutrition_goal_pet:
                p_goal = pet.nutrition_goal_pet
                pet_nutrition_goals = {
                    "target_calories": p_goal.calories,
                    "target_proteins": p_goal.proteins,
                    "target_fats": p_goal.fats,
                    "target_carbs": p_goal.carbs,
                    "target_fiber": p_goal.fiber
                }

            # Г) ЛЕКАРСТВА ПИТОМЦА (Лимитируем до 5 активных записей)
            pet_drugs_queryset = pet.drugs.all()[:5] if hasattr(pet, 'drugs') else []
            pet_drugs_list = [
                {
                    "category": d.catigories,
                    "name": d.name,
                    "times_per_day": d.time_day,
                    "duration_days": d.day,
                    "intake_instructions": d.intake,
                    "interval": str(d.interval) if d.interval else None
                }
                for d in pet_drugs_queryset
            ]

            # Д) ПРИВЫЧКИ ПИТОМЦА (С четкой семантикой, чтобы ИИ не гадал про «уровни»)

            # pet_habits_queryset = pet.habit.all().annotate(
            #     completed_days_count=Count(
            #         'habit_tracking',
            #         filter=Q(habit_tracking__check_is=True)
            #     )
            # ) if hasattr(pet, 'habit') else []
            #
            # pet_habits_list = [
            #     f"Привычка питомца: '{h.name_habit}' [Уже есть у животного: {h.lenght} дней] "
            #     f"[Тип: {'Полезная' if h.type == 'good' else 'Вредная'}] — по трекеру выполнено дней: {h.completed_days_count}"
            #     for h in pet_habits_queryset
            # ]

            # Е) Собираем итоговый компактный JSON-контекст (Статика сверху, динамика снизу)
            pet_ai_context = {
                "name": pet.klichka,
                "type": pet.pet,
                "gender": pet.gender,
                "birth_date": pet.age.strftime('%Y-%m-%d') if pet.age else None,
                "place_of_residence": profile.place_of_residence,

                # ДОБАВЛЕНО: Полная медицинская карта (анамнез, порода, болезни из risk_test)
                "medical_history_anamnesis": pet.medical_history or {},

                "health_system_metrics": pet.health_system or {},
                "active_drugs_list": pet_drugs_list,  # Лекарства зверя
                #"habits_list": pet_habits_list,  # Привычки со стажем
                "nutrition_goals": pet_nutrition_goals,
                "last_medical_tests": pet_tests_history,
                "nutrition_history_recent_days": pet_food_history  # Только свежая еда (3 дня)
            }

            # 3. Отправляем в чат сообщение пользователя и собранный контекст
            response_data = chat_system_pet(message, pet_ai_context)

            # 4. Сохраняем историю общения в базу данных
            PetChat.objects.create(
                pet_id=message_id,
                question=message,
                answer=response_data
            )

            return Response({'message': response_data}, status=status.HTTP_200_OK)

        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)



class CaloriesEdit(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EditCaloriesSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: EditCaloriesSer()}
    )
    def get(self, request):
        profile = request.user.profile
        record_id = request.query_params.get('id')
        if record_id:
            cal = get_object_or_404(Calories, pk=record_id, profile=profile)
        else:
            cal = Calories.objects.filter(profile=profile, saved=True).last()
        serializer = self.serializer_class(cal)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        request_body=EditCaloriesSer(),
        responses={status.HTTP_200_OK: EditCaloriesSer()}
    )
    def post(self, request):
        profile = request.user.profile
        record_id = request.data.get('id') or request.query_params.get('id')

        if record_id:
            cal = get_object_or_404(Calories, pk=record_id, profile=profile)
        else:
            cal = Calories.objects.filter(profile=profile, saved=True).last()

        if not cal:
            return Response({'message': 'Record not found'}, status=404)

        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            user_input = serializer.validated_data.get('message', '')
            current_details = serializer.validated_data.get('current_details')
            previous_details = cal.detail or []
            test = None
            if current_details is not None:
                try:
                    test = edit_food_portions(previous_details, current_details, cal.water_intake)
                except (ValueError, TypeError):
                    # Older entries can lack usable per-portion nutrition values.
                    pass

            if test is None:
                try:
                    active_details = previous_details if current_details is None else current_details
                    test = calories_edit(user_input, previous_details, active_details)
                except Exception:
                    logging.getLogger(__name__).exception('Failed to edit calorie record %s', cal.pk)
                    return Response({'message': 'Не удалось пересчитать данные о питании.'}, status=status.HTTP_502_BAD_GATEWAY)

            if test.get('detail') is not None:
                cal.detail = test.get('detail', [])
                cal.total = test.get('total', {})
                if 'water_intake' in test:
                    cal.water_intake = float(test.get('water_intake') or 0)

                cal.save(update_fields=['detail', 'total', 'water_intake'])

                return Response({
                    'id': cal.pk,
                    'message': test.get('message', ''),
                    'detail': cal.detail,
                    'total': cal.total,
                    'water_intake': cal.water_intake
                }, status=status.HTTP_200_OK)

            error_status = status.HTTP_422_UNPROCESSABLE_ENTITY if current_details is not None else status.HTTP_200_OK
            return Response({'message': test.get('message', 'Не удалось пересчитать данные о питании.')}, status=error_status)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class CaloriesPetEdit(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = EditCaloriesPetSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: EditCaloriesPetSer()}
    )


    def get(self,request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        cal = PetCalories.objects.filter(pet=pet,saved=True).last()
        serializer = self.serializer_class(cal)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        # request_body определяет, что мы ЖДЕМ от пользователя (detail тут исчезнет)
        request_body=EditCaloriesPetSer(),
        # responses определяет, что мы ОТДАДИМ (тут detail будет виден)
        responses={status.HTTP_200_OK: EditCaloriesPetSer()}
    )

    def post(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        # Берем последнюю запись (обычно ту, что сейчас на экране)
        cal = PetCalories.objects.filter(pet=pet).last()

        if not cal:
            return Response({'message': 'Record not found'}, status=404)

        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            user_input = serializer.validated_data.get('message', '')

            active_details = serializer.validated_data.get('current_details', cal.detail)


            # Вызываем AI, передавая ему и текст, и текущую структуру
            test = calories_pet_edit(user_input, cal.detail,active_details)

            if test.get('detail'):
                cal.detail = test.get('detail', [])
                cal.total = test.get('total', {})


                cal.save(update_fields=['detail', 'total'])

                return Response({
                    'message': test['message'],
                    'detail': cal.detail,
                    'total': cal.total
                }, status=status.HTTP_200_OK)

            return Response({'message': test.get('message', 'Error analyzing data')}, status=200)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class NutritionGoalView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NutritionGoalSerializer

    def get(self, request):
        profile = request.user.profile
        goal = NutritionGoal.objects.filter(profile=profile).first()
        if not goal:
            return Response({
                "calories": 0, "proteins": 0, "fats": 0, "carbs": 0, "fiber": 0
            }, status=status.HTTP_200_OK)

        serializer = self.serializer_class(goal)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(request_body=NutritionGoalSerializer)
    def post(self, request):
        """
        Создание или полное обновление целей питания.
        Работает для кнопки 'Подтвердить цель'.
        """
        profile = request.user.profile

        # update_or_create ищет запись по profile,
        # если находит — обновляет поля из defaults, если нет — создает.
        goal, created = NutritionGoal.objects.update_or_create(
            profile=profile,
            defaults={
                'calories': request.data.get('calories', 0),
                'proteins': request.data.get('proteins', 0),
                'fats': request.data.get('fats', 0),
                'carbs': request.data.get('carbs', 0),
                'fiber': request.data.get('fiber', 0),
            }
        )

        serializer = self.serializer_class(goal)
        return Response(serializer.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def patch(self, request):
        """Для частичного обновления (например, только калории)"""
        profile = request.user.profile
        goal = get_object_or_404(NutritionGoal, profile=profile)
        serializer = self.serializer_class(goal, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class NutritionGoalPETView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NutritionGoalPetSerializer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: NutritionGoalPetSerializer()}
    )

    def get(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        goal = NutritionGoalPet.objects.filter(pet=pet).first()
        if not goal:
            return Response({
                "calories": 0, "proteins": 0, "fats": 0, "carbs": 0, "fiber": 0,"vitamin":0,"mineral":0
            }, status=status.HTTP_200_OK)

        serializer = self.serializer_class(goal)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(request_body=NutritionGoalPetSerializer)
    def post(self, request,message_id):
        """
        Создание или полное обновление целей питания.
        Работает для кнопки 'Подтвердить цель'.
        """
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )

        # update_or_create ищет запись по profile,
        # если находит — обновляет поля из defaults, если нет — создает.
        goal, created = NutritionGoalPet.objects.update_or_create(
            pet=pet,
            defaults={
                'calories': request.data.get('calories', 0),
                'proteins': request.data.get('proteins', 0),
                'fats': request.data.get('fats', 0),
                'carbs': request.data.get('carbs', 0),
                'fiber': request.data.get('fiber', 0),
                'vitamin': request.data.get('vitamin', 0),
                'mineral': request.data.get('mineral', 0),
            }
        )

        serializer = self.serializer_class(goal)
        return Response(serializer.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def patch(self, request,message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )

        goal = get_object_or_404(NutritionGoalPet, pet=pet)
        serializer = self.serializer_class(goal, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
class CaloriesChatView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CaloriesChatSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesChatSer(many=True)}
    )
    @translate_api_response(fields=['detail.еда'])
    def get(self,request):
        profile = request.user.profile
        profile_tz = get_profile_timezone(profile)
        today = timezone.localdate(timezone=profile_tz)
        start = datetime.combine(today - timedelta(days=2), datetime.min.time(), tzinfo=profile_tz)
        query = Calories.objects.filter(profile=profile, created_at__gte=start).order_by('created_at')
        serializer=CaloriesChatSer(query,many=True)

        return Response(serializer.data,status=status.HTTP_200_OK)



class PetCaroiesView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=CaloriesSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PetGetCaloriesSer()}
    )
    def get(self, request, message_id):
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        today = localtime(now()).date()

        # 1. Собираем данные о потребленных нутриентах
        query = PetCalories.objects.filter(
            pet_id=message_id,
            created_at=today,
            saved=True
        ).values_list('total', flat=True)

        calories = belok = jir = uglevod = klechatka = vitamin = mineral = 0

        for item in query:
            if item:
                calories += item.get('ккал', 0)
                belok += item.get('белок', 0)
                jir += item.get('жир', 0)
                uglevod += item.get('углеводы', 0)
                klechatka += item.get('клетчатка', 0)
                vitamin += item.get('витамины', 0)
                mineral += item.get('минералы', 0)

        # 2. Получаем цели (нормы) для питомца
        # Предположим, у модели Pet есть связь с NutritionGoal или поля внутри модели
        # Если цели хранятся в связанной модели, например pet.nutrition_goal:
        goal = getattr(pet, 'nutrition_goal_pet', None)

        g_cal = goal.calories if goal else 0
        g_belok = goal.proteins if goal else 0
        g_jir = goal.fats if goal else 0
        g_uglevod = goal.carbs if goal else 0
        g_fiber = goal.fiber if goal else 0

        # 3. Считаем общий процент выполнения по калориям
        percentage = 0
        if g_cal > 0:
            percentage = min(int((calories / g_cal) * 100), 100)

        # 4. Формируем словарь для сериализатора
        data = {
            "calories": round(calories, 1),
            "goal_calories": g_cal,

            "belok": round(belok, 1),
            "goal_belok": g_belok,

            "jir": round(jir, 1),
            "goal_jir": g_jir,

            "uglevod": round(uglevod, 1),
            "goal_uglevod": g_uglevod,

            "klechatka": round(klechatka, 1),
            "goal_klechatka": g_fiber,

            "vitamin": round(vitamin, 1),
            "mineral": round(mineral, 1),

            "percentage": percentage,
            "has_goal": goal is not None
        }

        # Если вы используете сериализатор, передайте данные в него
        # Убедитесь, что в PetGetCaloriesSer описаны все эти поля

        return Response(data, status=status.HTTP_200_OK)
    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesSer()}
    )
    @translate_api_response(fields=['detail.еда'])
    def post(self, request,message_id):
        serializer = self.serializer_class(data=request.data)
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        if serializer.is_valid():

            test=pet_calories(serializer.validated_data['photo'])

            if test.get('detail'):

                pet_cal=PetCalories.objects.create(pet_id=message_id, detail=test.get('detail', []), total=test.get('total', []),
                                        images=serializer.validated_data['photo'])
                return Response(
                    {'id': pet_cal.id,
                     'detail': test['detail'],
                     'total': test['total']}, status=status.HTTP_200_OK)



        return Response({'message': 'Invalid form data'}, status=status.HTTP_400_BAD_REQUEST)

    @update_system  # Если декоратор нужен и для питомцев, оставляем его здесь
    def patch(self, request, message_id, id):
        """
        Метод для активации флага saved=True и обновления food_percentage питомца.
        """
        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )

        # Ищем запись калорий конкретного питомца
        cal_record = get_object_or_404(PetCalories, id=id, pet=pet)

        # Вызываем ту же самую функцию оценки (передаем туда описание еды питомца)
        food_type = evaluate_food_healthiness(cal_record.detail,is_pet=True)
        #print(food_type)

        # Меняем проценты, отталкиваясь от текущего здоровья ПИТОМЦА (макс 100%)
        if food_type == "good":
            pet.food_percentage = min(pet.food_percentage + 10, 100)
        else:
            pet.food_percentage = max(pet.food_percentage - 10, 0)

        # Переключаем флаг сохранения у записи калорий
        cal_record.saved = True
        cal_record.save(update_fields=['saved'])

        # Сохраняем обновленный процент в модель питомца
        pet.save(update_fields=['food_percentage'])

        return Response({'message': 'Calories saved successfully'}, status=status.HTTP_200_OK)
class PetCaroiesListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class=CaloriesListSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesListSer(many=True)}
    )
    @translate_api_response(fields=['foods.meals.detail.еда'])
    def get(self, request,message_id):

        profile = request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        query=PetCalories.objects.filter(pet_id=message_id).exclude(detail=[]).order_by('-id')

        dic = defaultdict(lambda: {
            'meals': [],
            'total_daily': {
                "вес": 0,
                "ккал": 0,
                "белок": 0,
                "жир": 0,
                "углеводы": 0,
                "клетчатка": 0,
                "витамны":0,
                "минералы":0
            }
        })

        for item in query:
            dic[item.created_at]['meals'].append({
                'detail': item.detail,
                'total': item.total
            })

            dic[item.created_at]['total_daily']['вес']+=item.total.get('вес',0)
            dic[item.created_at]['total_daily']['ккал'] += item.total.get('ккал', 0)
            dic[item.created_at]['total_daily']['белок'] += item.total.get('белок', 0)
            dic[item.created_at]['total_daily']['жир'] += item.total.get('жир', 0)
            dic[item.created_at]['total_daily']['углеводы'] += item.total.get('углеводы', 0)
            dic[item.created_at]['total_daily']['клетчатка'] += item.total.get('клетчатка', 0)
            dic[item.created_at]['total_daily']['витамны'] += item.total.get('витамны', 0)
            dic[item.created_at]['total_daily']['минералы'] += item.total.get('минералы', 0)


        result=[]
        for key,item in dic.items():
            result.append({
                'created_at':key,
                'foods':item

            })







        serializer = self.serializer_class(result,many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


class PetCaloriesChatView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CaloriesChatSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CaloriesChatSer(many=True)}
    )
    @translate_api_response(fields=['detail.еда'])
    def get(self, request,message_id):
        #today = localtime(now()).date()
        #three_days_ago = today - timedelta(days=2)
        profile=request.user.profile
        shared_pet_ids = PetShare.objects.filter(profile=profile).values_list('pet_id', flat=True)

        pet = get_object_or_404(
            Pet.objects.filter(Q(profile=profile) | Q(id__in=shared_pet_ids)),
            id=message_id
        )
        query = PetCalories.objects.filter(
            pet_id=message_id
        ).order_by('created_at')
        serializer = CaloriesChatSer(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)
class PublicNotifcationView(APIView):

    serializer_class = PublicNotifcationSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PublicNotifcationSer(many=True)}
    )
    def get(self, request):
        query=Habit.objects.filter(profile__who_is=None).select_related('profile').values('profile__username__username','profile__place_of_residence').distinct()

        serializer = PublicNotifcationSer(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)




class PublicNotificationDrugView(APIView):

    serializer_class = PublicNotificationDrugSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PublicNotificationDrugSer(many=True)}
    )
    def get(self, request):
        query=Drugs.objects.filter(profile__who_is=None).select_related('profile','profile__username').prefetch_related('notifications_drugs')

        serializer = PublicNotificationDrugSer(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


class PublicNotificationPetDrugView(APIView):

    serializer_class = PublicNotificationPetDrugSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: PublicNotificationPetDrugSer(many=True)}
    )
    def get(self, request):
        query=Pet_Drugs.objects.filter(pet__profile__who_is=None).select_related('pet','pet__profile','pet__profile__username')

        serializer = PublicNotificationPetDrugSer(query, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

class CriticalAnalsisView(APIView):
    serializer_class = CriticalAnalsisSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CriticalAnalsisSer(many=True)}
    )
    @translate_api_response(fields=['title', 'description'])
    def get(self,request):
        query = Critical_analysis.objects.all()
        ser=self.serializer_class(query,many=True)
        return Response(ser.data, status=status.HTTP_200_OK)


class MaleSystemView(APIView):
    serializer_class = MaleSystemSer
    permission_classes = [IsAuthenticated]


    @swagger_auto_schema(responses={status.HTTP_200_OK: MaleSystemSer()})
    @translate_api_response(fields=['hormone_profile', 'hormone_function','hormone_prostate'])
    def get(self, request):
        profile = request.user.profile
        today = timezone.now().date()


        men_health = MenHealthProfile.objects.filter(profile=profile).first()


        if not men_health or men_health.created_at < today:

            user_data = build_user_data_payload(request.user.profile,models_list=None,records=3)




            men_health = get_full_men_health_analysis(user_data)
            men_health_obj, created = MenHealthProfile.objects.update_or_create(
                profile=profile,
                defaults={
                    "hormone_profile": men_health.get("hormone_profile"),
                    "hormone_function": men_health.get("hormone_function"),  # Ключ от ИИ — "functionality"
                    "hormone_prostate": men_health.get("hormone_prostate"),  # Ключ от ИИ — "prostate"
                },
            )
        ser = self.serializer_class(men_health)
        return Response(ser.data, status=status.HTTP_200_OK)




class CriticalTestDetailAPIView(APIView):
    serializer_class = CriticalAnalysisDetailSerializer
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CriticalAnalysisDetailSerializer()}
    )
    @translate_api_response(fields=['question.text', 'question.choices.text'])
    def get(self, request, pk):

        test = get_object_or_404(
            Critical_analysis.objects.prefetch_related(
                'questions',
                'questions__choices'
            ),
            pk=pk
        )


        serializer = self.serializer_class(test)
        return Response(serializer.data)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: AIInputSer()}
    )
    @update_system
    @translate_api_response(fields=['summary'])
    def post(self, request, pk):
        test = get_object_or_404(Critical_analysis, pk=pk)

        # Валидируем JSON с ответами от фронта
        input_serializer = AIInputSer(data=request.data)

        if input_serializer.is_valid():
            # Формируем контекст для ИИ
            full_context_for_ai = {
                "metadata": {
                    "title": test.title,
                    "description": test.description,
                    "system": test.get_system_display(),
                },
                "instructions": {
                    "expert_rule": test.example_answer
                },
                "user_data": {
                    "answers": input_serializer.validated_data['answers']
                }
            }

            test_ai = critical_analysis_ai(full_context_for_ai)

            # Сохраняем результат только в профиль пользователя
            Tests.objects.create(
                profile=request.user.profile,
                name=test.title,
                message=test_ai['summary']
            )

            return Response(test_ai, status=status.HTTP_200_OK)

        return Response(input_serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CyclePeriodListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CyclePeriodSer()}
    )
    def get(self, request):
        """Получить все периоды пользователя"""
        periods = CyclePeriod.objects.filter(profile=request.user.profile)
        serializer = CyclePeriodSer(periods, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: CyclePeriodSer()}
    )
    def post(self, request):
        """Создать период вручную"""
        serializer = CyclePeriodSer(data=request.data)
        if serializer.is_valid():
            serializer.save(profile=request.user.profile)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, id):
        period = get_object_or_404(CyclePeriod, id=id, profile=request.user.profile)
        serializer = CyclePeriodSer(period, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CalendarMonthAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        year = int(
            request.query_params.get(
                "year",
                date.today().year
            )
        )

        month = int(
            request.query_params.get(
                "month",
                date.today().month
            )
        )

        profile = request.user.profile

        # ==========================================
        # 1. РЕЖИМ БЕРЕМЕННОСТИ
        # ==========================================

        if profile.is_pregnant:
            return Response(
                {
                    "year": year,
                    "month": month,
                    "pregnancy": True,
                    "pregnancy_start_date": (
                        str(profile.pregnancy_start_date)
                        if profile.pregnancy_start_date
                        else None
                    ),
                    "status_text": "Беременность отмечена",
                    "red_days": [],
                    "green_days": [],
                },
                status=status.HTTP_200_OK,
            )

        # ==========================================
        # 2. ПОЛУЧАЕМ ЦИКЛЫ
        # ==========================================

        periods = list(
            CyclePeriod.objects
            .filter(profile=profile)
            .order_by("start_date")
        )

        red_days = set()
        green_days = set()

        # ==========================================
        # 3. ФАКТИЧЕСКИЕ КРАСНЫЕ ДНИ
        #
        # Только реально введённые пользователем
        # start_date -> end_date.
        # ==========================================

        for period in periods:

            if not period.end_date:
                continue

            curr = period.start_date

            while curr <= period.end_date:

                if (
                    curr.year == year
                    and curr.month == month
                ):
                    red_days.add(
                        curr.strftime("%Y-%m-%d")
                    )

                curr += timedelta(days=1)

        # ==========================================
        # 4. ЕСЛИ НЕТ ДАННЫХ О ЦИКЛАХ
        # ==========================================

        if not periods:
            return Response(
                {
                    "year": year,
                    "month": month,
                    "pregnancy": False,
                    "pregnancy_start_date": None,
                    "status_text": None,
                    "red_days": [],
                    "green_days": [],
                },
                status=status.HTTP_200_OK,
            )

        # ==========================================
        # 5. СРЕДНЯЯ ДЛИНА ЦИКЛА
        #
        # Длина цикла =
        # начало текущего цикла -
        # начало предыдущего цикла
        #
        # Если данных нет → 28 дней.
        # ==========================================

        cycle_lengths = []

        for i in range(1, len(periods)):

            cycle_length = (
                periods[i].start_date
                - periods[i - 1].start_date
            ).days

            if cycle_length > 0:
                cycle_lengths.append(cycle_length)

        if cycle_lengths:
            average_cycle_length = round(
                sum(cycle_lengths)
                / len(cycle_lengths)
            )
        else:
            average_cycle_length = 28

        # ==========================================
        # 6. ПОСЛЕДНЯЯ МЕНСТРУАЦИЯ
        # ==========================================

        last_period = periods[-1]

        # ==========================================
        # 7. ДЛИТЕЛЬНОСТЬ ПОСЛЕДНЕЙ МЕНСТРУАЦИИ
        #
        # Используем её для прогнозируемой
        # продолжительности следующей менструации.
        #
        # Если end_date ещё нет → 5 дней.
        # ==========================================

        if last_period.end_date:

            period_duration = (
                last_period.end_date
                - last_period.start_date
            ).days + 1

        else:
            period_duration = 5

        # ==========================================
        # 8. ГРАНИЦЫ ЗАПРОШЕННОГО МЕСЯЦА
        # ==========================================

        month_start = date(
            year,
            month,
            1
        )

        if month == 12:

            month_end = (
                date(year + 1, 1, 1)
                - timedelta(days=1)
            )

        else:

            month_end = (
                date(year, month + 1, 1)
                - timedelta(days=1)
            )

        # ==========================================
        # 9. ПРОГНОЗ ВСЕХ БУДУЩИХ ЦИКЛОВ
        #
        # Важно:
        #
        # Фертильное окно начинается за 19 дней
        # до предполагаемой менструации:
        #
        # 5 дней до овуляции
        # + день овуляции
        # + 1 день после
        #
        # Овуляция = менструация - 14 дней
        #
        # Значит самое раннее начало фертильного
        # окна = менструация - 19 дней.
        #
        # Поэтому прогнозируем циклы ещё на 19 дней
        # после конца выбранного месяца.
        # ==========================================

        prediction_limit = (
            month_end
            + timedelta(days=19)
        )

        # ==========================================
        # 10. ПЕРВАЯ ПРОГНОЗИРУЕМАЯ МЕНСТРУАЦИЯ
        # ==========================================

        predicted_period_start = (
            last_period.start_date
            + timedelta(days=average_cycle_length)
        )

        # ==========================================
        # 11. ЦИКЛЫ ВПЕРЁД
        # ==========================================

        while predicted_period_start <= prediction_limit:

            # ==========================================
            # 12. ПРОГНОЗ МЕНСТРУАЦИИ
            # ==========================================

            predicted_period_end = (
                predicted_period_start
                + timedelta(days=period_duration - 1)
            )

            curr = predicted_period_start

            while curr <= predicted_period_end:

                if (
                    month_start <= curr <= month_end
                ):
                    red_days.add(
                        curr.strftime("%Y-%m-%d")
                    )

                curr += timedelta(days=1)

            # ==========================================
            # 13. ОВУЛЯЦИЯ
            #
            # Следующая менструация - 14 дней
            # ==========================================

            ovulation_day = (
                predicted_period_start
                - timedelta(days=14)
            )

            # ==========================================
            # 14. ФЕРТИЛЬНОЕ ОКНО
            #
            # 5 дней до овуляции
            # + день овуляции
            # + 1 день после
            # ==========================================

            fertility_start = (
                ovulation_day
                - timedelta(days=5)
            )

            fertility_end = (
                ovulation_day
                + timedelta(days=1)
            )

            curr = fertility_start

            while curr <= fertility_end:

                if (
                    month_start <= curr <= month_end
                ):
                    day = curr.strftime("%Y-%m-%d")

                    # Если день уже является
                    # менструацией, зелёным его
                    # не показываем.
                    if day not in red_days:
                        green_days.add(day)

                curr += timedelta(days=1)

            # ==========================================
            # 15. ПЕРЕХОД К СЛЕДУЮЩЕМУ ЦИКЛУ
            # ==========================================

            predicted_period_start += timedelta(
                days=average_cycle_length
            )

        # ==========================================
        # 16. ОТВЕТ
        # ==========================================

        return Response(
            {
                "year": year,
                "month": month,
                "pregnancy": False,
                "pregnancy_start_date": None,
                "status_text": None,
                "red_days": sorted(red_days),
                "green_days": sorted(green_days),
            },
            status=status.HTTP_200_OK,
        )

class DailyLogView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DailyLogSer

    @swagger_auto_schema(
        responses={status.HTTP_200_OK: DailyLogSer(many=True)}
    )
    # @translate_api_response(fields=['question.text', 'question.choices.text'])
    def get(self, request):
        profile = request.user.profile
        daily = DailyLog.objects.filter(profile=profile)
        serializer = self.serializer_class(daily, many=True)
        return Response(serializer.data)

    @swagger_auto_schema(
        request_body=DailyLogCreateSer,
        responses={status.HTTP_201_CREATED: DailyLogCreateSer}
    )
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Берем строго ту дату, которую прислал фронтенд из календаря
        target_date = serializer.validated_data["created_at"]
        note_text = serializer.validated_data.get("note", "")

        # Обновляем или создаем запись строго за эту дату
        daily_log, _ = DailyLog.objects.update_or_create(
            profile=request.user.profile,
            created_at=target_date,
            defaults={"note": note_text},
        )

        return Response(DailyLogSer(daily_log).data, status=status.HTTP_200_OK)








def save_daily_survey(profile, json_field_name: str, validated_data: dict):
    """Извлекает created_at, находит или создает запись DailyLog

    и перезаписывает соответствующий опросник.
    """
    data = validated_data.copy()
    target_date = data.pop("created_at")

    # Ищем за эту дату или создаем новую
    daily_log, _ = DailyLog.objects.get_or_create(
        profile=profile, created_at=target_date
    )

    # Записываем чистые данные опросника
    setattr(daily_log, json_field_name, data)
    daily_log.save()

    return daily_log


# 1. ОПРОСНИК НАСТРОЕНИЯ
class DailyMoodView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MoodFemaleSer

    @swagger_auto_schema(
        request_body=MoodFemaleSer, responses={200: MoodFemaleSer}
    )
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)

        save_daily_survey(
            profile=request.user.profile,
            json_field_name="mood",
            validated_data=serializer.validated_data,
        )

        return Response(serializer.data, status=status.HTTP_200_OK)


# 2. ОПРОСНИК БОЛИ
class DailyPainView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PainFemaleSer

    @swagger_auto_schema(
        request_body=PainFemaleSer, responses={200: PainFemaleSer}
    )
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)

        save_daily_survey(
            profile=request.user.profile,
            json_field_name="pain",
            validated_data=serializer.validated_data,
        )

        return Response(serializer.data, status=status.HTTP_200_OK)


# 3. ОПРОСНИК АКТИВНОСТИ И ВЕСА
class DailyActivityView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ActivityFemaleSer

    @swagger_auto_schema(
        request_body=ActivityFemaleSer, responses={200: ActivityFemaleSer}
    )
    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        weight = serializer.validated_data.get("weight")
        profile=request.user.profile
        # Если пользователь передал вес, обновляем его в профиле
        if weight:
            profile.weight = weight
            profile.save(update_fields=["weight"])

        save_daily_survey(
            profile=profile,
            json_field_name="activities",
            validated_data=serializer.validated_data,
        )

        return Response(serializer.data, status=status.HTTP_200_OK)


# 4. ОПРОСНИК БЕРЕМЕННОСТИ
class DailyPregnancyView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PergenancyFemaleSer

    @swagger_auto_schema(
        request_body=PergenancyFemaleSer, responses={200: PergenancyFemaleSer}
    )

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = request.user.profile
        data = serializer.validated_data.copy()
        json_field_name = "pregnancy"
        created_at = data.pop('created_at')

        # 1. Ищем или создаем DailyLog за указанную дату
        daily_log, _ = DailyLog.objects.get_or_create(
            profile=profile,
            created_at=created_at
        )

        # 2. Сохраняем данные опросника в JSON-поле
        setattr(daily_log, json_field_name, data)
        daily_log.save()

        # 3. Обновляем глобальные поля в Profile
        start_pregnancy_answer = data.get('start_pergenangcy', '')

        if start_pregnancy_answer.lower() == 'да':
            profile.is_pregnant = True
            profile.pregnancy_start_date = created_at
            profile.save(update_fields=['is_pregnant', 'pregnancy_start_date'])

        return Response(serializer.data, status=status.HTTP_200_OK)

def build_female_data_payload(profile, days_history: int = 30) -> dict:
    """Собирает payload из DailyLog и CyclePeriod строго за текущий месяц."""
    today = timezone.now().date()

    # 1. DailyLog за последние N дней (по умолчанию 30)
    daily_logs_qs = DailyLog.objects.filter(
        profile=profile
    ).order_by("-created_at")[:days_history]

    daily_logs_list = []
    for log in daily_logs_qs:
        daily_logs_list.append(
            {
                "date": str(log.created_at),
                "note": log.note,
                "pain": log.pain,
                "mood": log.mood,
                "activities": log.activities,
                "pregnancy": log.pregnancy,
            }
        )

    # 2. CyclePeriod строго за текущий месяц
    cycles_qs = CyclePeriod.objects.filter(
        profile=profile,
        start_date__year=today.year,
        start_date__month=today.month,
    ).order_by("-start_date")

    # Если в этом месяце менструация ещё не начиналась,
    # берём 1 самый последний цикл для контекста
    if not cycles_qs.exists():
        cycles_qs = CyclePeriod.objects.filter(profile=profile).order_by(
            "-start_date"
        )[:1]

    cycles_list = []
    for cycle in cycles_qs:
        duration_days = None
        if cycle.end_date:
            duration_days = (cycle.end_date - cycle.start_date).days + 1

        cycles_list.append(
            {
                "start_date": str(cycle.start_date),
                "end_date": str(cycle.end_date) if cycle.end_date else None,
                "duration_days": duration_days,
            }
        )

    return {
        "daily_logs": daily_logs_list,
        "cycle_history": cycles_list,
    }


class FemaleSystemView(APIView):
    """Эндпоинт для получения ИИ-анализа женского здоровья.

    - Кэширует результат в базу на 1 день.
    - Если аналитики за сегодня нет или она устарела, собирает данные
      DailyLog + CyclePeriod за текущий месяц и генерирует новый отчет через
      OpenAI.
    """

    serializer_class = FemaleSystemSer
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(responses={status.HTTP_200_OK: FemaleSystemSer()})
    @translate_api_response(fields=['report', 'recommendation'])
    def get(self, request):
        profile = request.user.profile
        today = timezone.now().date()

        female_health = FemaleHealthProfile.objects.filter(
            profile=profile
        ).first()

        # Проверяем: если записи в базе нет или дата записи меньше сегодняшней
        if not female_health or female_health.created_at < today:

            # 1. Собираем точечный payload (только DailyLog и CyclePeriod)
            user_data = build_female_data_payload(profile, days_history=30)

            # 2. Генерируем 2 блока анализа через OpenAI
            ai_analysis = get_female_health_analysis(user_data)

            # 3. Создаем или обновляем запись в БД
            female_health, created = FemaleHealthProfile.objects.update_or_create(
                profile=profile,
                defaults={
                    "report": ai_analysis.get("status_report"),
                    "recommendation": ai_analysis.get(
                        "stats_and_recommendations"
                    ),
                },
            )

        # Отдаем через сериализатор
        ser = self.serializer_class(female_health)
        return Response(ser.data, status=status.HTTP_200_OK)



from datetime import timedelta
from django.utils import timezone
from .models import CyclePeriod, NotificationFemale


def get_female_reminders(profile) -> dict:
    today = timezone.now().date()

    # ==========================================
    # 1. РЕЖИМ БЕРЕМЕННОСТИ
    # ==========================================

    if profile.is_pregnant:
        period_data = {
            "title": "Дни менструации",
            "days_left": None,
            "status_text": "Беременность отмечена",
            "next_date": None,
        }

        fertility_data = {
            "title": "Дни фертильности",
            "days_left": None,
            "status_text": "Беременность отмечена",
            "next_date": None,
        }

    else:

        # ==========================================
        # 2. ПОЛУЧАЕМ ЦИКЛЫ
        # ==========================================

        periods = list(
            CyclePeriod.objects
            .filter(profile=profile)
            .order_by("start_date")
        )

        # ==========================================
        # 3. НЕТ ДАННЫХ О ЦИКЛАХ
        # ==========================================

        if not periods:

            period_data = {
                "title": "Дни менструации",
                "days_left": None,
                "status_text": "Нет данных о циклах",
                "next_date": None,
            }

            fertility_data = {
                "title": "Дни фертильности",
                "days_left": None,
                "status_text": "Нет данных о циклах",
                "next_date": None,
            }

        else:

            # ==========================================
            # 4. СРЕДНЯЯ ДЛИНА ЦИКЛА
            #
            # Длина цикла =
            # начало текущей менструации -
            # начало предыдущей
            #
            # Если данных недостаточно → 28 дней
            # ==========================================

            cycle_lengths = []

            for i in range(1, len(periods)):

                cycle_length = (
                    periods[i].start_date
                    - periods[i - 1].start_date
                ).days

                if cycle_length > 0:
                    cycle_lengths.append(cycle_length)

            if cycle_lengths:
                average_cycle_length = round(
                    sum(cycle_lengths)
                    / len(cycle_lengths)
                )
            else:
                average_cycle_length = 28

            # ==========================================
            # 5. ПОСЛЕДНЯЯ МЕНСТРУАЦИЯ
            # ==========================================

            last_period = periods[-1]

            # ==========================================
            # 6. СЛЕДУЮЩАЯ МЕНСТРУАЦИЯ
            # ==========================================

            next_period_date = (
                last_period.start_date
                + timedelta(days=average_cycle_length)
            )

            days_to_period = (
                next_period_date - today
            ).days

            # ==========================================
            # 7. НАПОМИНАНИЕ О МЕНСТРУАЦИИ
            # ==========================================

            if days_to_period > 0:

                period_days = days_to_period

                period_text = (
                    f"До начала менструации осталось: "
                    f"{days_to_period} д"
                )

            elif days_to_period == 0:

                period_days = 0

                period_text = (
                    "Сегодня предполагаемый день менструации"
                )

            else:

                period_days = 0

                period_text = (
                    f"Задержка {abs(days_to_period)} д"
                )

            period_data = {
                "title": "Дни менструации",
                "days_left": period_days,
                "status_text": period_text,
                "next_date": str(next_period_date),
            }

            # ==========================================
            # 8. ДЛИТЕЛЬНОСТЬ МЕНСТРУАЦИИ
            #
            # Используем последнюю фактическую
            # длительность.
            #
            # Если end_date нет → 5 дней.
            # ==========================================

            if last_period.end_date:

                period_duration = (
                    last_period.end_date
                    - last_period.start_date
                ).days + 1

            else:

                period_duration = 5

            # ==========================================
            # 9. ПОИСК БЛИЖАЙШЕГО ФЕРТИЛЬНОГО ОКНА
            #
            # Не ограничиваемся только одним циклом.
            #
            # Для каждого будущего цикла:
            #
            # Менструация
            #       ↓
            # Овуляция = менструация - 14 дней
            #       ↓
            # Фертильность =
            # овуляция - 5 дней
            # до
            # овуляция + 1 день
            #
            # Ищем первое окно, которое:
            # - ещё не закончилось
            # ==========================================

            predicted_period_start = next_period_date

            nearest_fertile_start = None
            nearest_fertile_end = None

            # Защита от бесконечного цикла.
            # Теоретически достаточно одного ближайшего
            # будущего окна, но оставляем ограничение.
            for _ in range(100):

                # ==========================================
                # ОВУЛЯЦИЯ
                # ==========================================

                ovulation_date = (
                    predicted_period_start
                    - timedelta(days=14)
                )

                # ==========================================
                # ФЕРТИЛЬНОЕ ОКНО
                # ==========================================

                fertile_start_date = (
                    ovulation_date
                    - timedelta(days=5)
                )

                fertile_end_date = (
                    ovulation_date
                    + timedelta(days=1)
                )

                # ==========================================
                # НАШЛИ АКТУАЛЬНОЕ/БУДУЩЕЕ ОКНО
                # ==========================================

                if fertile_end_date >= today:

                    nearest_fertile_start = fertile_start_date
                    nearest_fertile_end = fertile_end_date

                    break

                # ==========================================
                # ПЕРЕХОД К СЛЕДУЮЩЕМУ ЦИКЛУ
                # ==========================================

                predicted_period_start += timedelta(
                    days=average_cycle_length
                )

            # ==========================================
            # 10. НАПОМИНАНИЕ О ФЕРТИЛЬНОСТИ
            # ==========================================

            if nearest_fertile_start is None:

                fertility_data = {
                    "title": "Дни фертильности",
                    "days_left": None,
                    "status_text": "Нет данных о фертильности",
                    "next_date": None,
                }

            elif (
                nearest_fertile_start
                <= today
                <= nearest_fertile_end
            ):

                # Сейчас фертильный период

                fertility_days = 0

                fertility_text = (
                    "Сейчас фертильный период!"
                )

                fertility_data = {
                    "title": "Дни фертильности",
                    "days_left": fertility_days,
                    "status_text": fertility_text,
                    "next_date": str(
                        nearest_fertile_start
                    ),
                }

            else:

                # ==========================================
                # Фертильное окно ещё впереди
                #
                # Здесь days_left гарантированно >= 0
                # ==========================================

                fertility_days = max(
                    0,
                    (
                        nearest_fertile_start
                        - today
                    ).days
                )

                fertility_text = (
                    f"До начала фертильности осталось: "
                    f"{fertility_days} д"
                )

                fertility_data = {
                    "title": "Дни фертильности",
                    "days_left": fertility_days,
                    "status_text": fertility_text,
                    "next_date": str(
                        nearest_fertile_start
                    ),
                }

    # ==========================================
    # 11. ПОЛЬЗОВАТЕЛЬСКИЕ НАПОМИНАНИЯ
    # ==========================================

    custom_notifications = (
        NotificationFemale.objects
        .filter(profile=profile)
    )

    custom_list = []

    for item in custom_notifications:

        custom_list.append(
            {
                "id": item.id,
                "title": item.title,
                "description": item.description,
                "created_at": str(item.created_at),
                "three_days_before": item.three_days_before,
            }
        )

    # ==========================================
    # 12. ИТОГОВЫЙ ОТВЕТ
    # ==========================================

    return {
        "auto_reminders": {
            "period": period_data,
            "fertility": fertility_data,
        },
        "custom_reminders": custom_list,
    }


class FemaleRemindersView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        operation_summary="Получить автоматические и пользовательские напоминания"
    )
    def get(self, request):
        reminders_data = get_female_reminders(request.user.profile)
        return Response(reminders_data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        operation_summary="Создать новое пользовательское напоминание",
        request_body=NotificationFemaleSer,
        responses={201: NotificationFemaleSer},
    )
    def post(self, request):
        serializer = NotificationFemaleSer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(profile=request.user.profile)

        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @swagger_auto_schema(
        operation_summary="Частично обновить пользовательское напоминание",
        request_body=NotificationFemaleSer,
        responses={200: NotificationFemaleSer},
    )
    def patch(self, request, pk=None):
        # Извлекаем ID из URL-параметра (pk) или из тела запроса
        reminder_id = pk or request.data.get("id")

        if not reminder_id:
            return Response(
                {"error": "Передайте 'id' напоминания в URL или в JSON"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Проверяем, что объект принадлежит текущему пользователю
        notification = get_object_or_404(
            NotificationFemale, id=reminder_id, profile=request.user.profile
        )

        serializer = NotificationFemaleSer(
            notification, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        operation_summary="Удалить пользовательское напоминание",
        manual_parameters=[
            openapi.Parameter(
                "id",
                openapi.IN_QUERY,
                description="ID напоминания для удаления",
                type=openapi.TYPE_INTEGER,
            )
        ],
        responses={204: "Успешно удалено"},
    )
    def delete(self, request, pk=None):
        # Извлекаем ID из URL (pk), query-параметра (?id=1) или тела запроса
        reminder_id = (
            pk or request.query_params.get("id") or request.data.get("id")
        )

        if not reminder_id:
            return Response(
                {"error": "Передайте 'id' напоминания в URL, query-параметрах или в JSON"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        notification = get_object_or_404(
            NotificationFemale, id=reminder_id, profile=request.user.profile
        )
        notification.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)



class DirectAvatarGenerateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):

        profile = request.user.profile

        # ======================================================
        # 1. Check profile photo
        # ======================================================

        if not profile.photo:
            return Response(
                {
                    "error": "Profile photo is required"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ======================================================
        # 2. Collect fresh user data
        # ======================================================

        user_data = build_user_data_payload(
            profile,
            models_list=None,
            records=3,
        )

        gender = getattr(
            profile,
            "gender",
            "female",
        )

        # ======================================================
        # 3. Generate avatar
        # ======================================================

        try:

            png_bytes = generate_direct_dalle_avatar(
                user_data_payload=user_data,
                gender=gender,
                profile_photo=profile.photo,
            )

        except Exception as exc:

            return Response(
                {
                    "error": "Avatar generation failed",
                    "details": str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # ======================================================
        # 4. Save PNG
        # ======================================================

        file_name = f"avatar_{profile.id}.png"

        profile.avatar_image.save(
            file_name,
            ContentFile(png_bytes),
            save=True,
        )

        # ======================================================
        # 5. Return URL
        # ======================================================

        return Response(
            {
                "message": "Avatar generated and saved successfully",
                "avatar_url": profile.avatar_image.url,
            },
            status=status.HTTP_200_OK,
        )


class DirectsystemAvatarGenerateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile = request.user.profile

        # ======================================================
        # 1. Check profile photo
        # ======================================================
        if not profile.photo:
            return Response(
                {
                    "error": "Profile photo is required"
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ======================================================
        # 2. Generate avatars (Синхронно для дебага)
        # ======================================================
        # Если тут будет ошибка, она сразу вывалится с трейсбеком
        avatars = generate_system_avatars(profile)

        # ==================================================
        # 3. Save generated avatars
        # ==================================================
        fields = {
            "cardiovascular": "avatar_CARDIOVASCULAR",
            "digestive": "avatar_DIGESTIVE",
            "endocrine": "avatar_ENDOCRINE",
            "musculoskeletal": "avatar_MUSCULOSKELETAL",
            "respiratory": "avatar_RESPIRATORY",
            "reproductive": "avatar_REPRODUCTIVE",
        }

        for system_name, field_name in fields.items():
            image_bytes = avatars[system_name]

            file_name = f"avatar_{system_name}_{profile.id}.png"

            getattr(profile, field_name).save(
                file_name,
                ContentFile(image_bytes),
                save=False,
            )

        profile.save(
            update_fields=[
                "avatar_CARDIOVASCULAR",
                "avatar_DIGESTIVE",
                "avatar_ENDOCRINE",
                "avatar_MUSCULOSKELETAL",
                "avatar_RESPIRATORY",
                "avatar_REPRODUCTIVE",
            ]
        )

       # print(f"System avatars generated successfully for profile {profile.id}")

        # ======================================================
        # 4. Return immediately (После завершения)
        # ======================================================
        return Response(
            {
                "message": "Avatar generation completed successfully"
            },
            status=status.HTTP_200_OK,
        )
class PregnancyStatusAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile = request.user.profile

        if profile.is_pregnant:
            # ==========================================
            # ОТМЕНА БЕРЕМЕННОСТИ
            # ==========================================

            profile.is_pregnant = False
            profile.pregnancy_start_date = None

            profile.save(
                update_fields=[
                    "is_pregnant",
                    "pregnancy_start_date",
                ]
            )

        else:
            # ==========================================
            # ОТМЕТИТЬ БЕРЕМЕННОСТЬ
            # ==========================================

            profile.is_pregnant = True
            profile.pregnancy_start_date = timezone.now().date()

            profile.save(
                update_fields=[
                    "is_pregnant",
                    "pregnancy_start_date",
                ]
            )

        return Response(
            {
                "is_pregnant": profile.is_pregnant,
                "pregnancy_start_date": (
                    str(profile.pregnancy_start_date)
                    if profile.pregnancy_start_date
                    else None
                ),
                "status_text": (
                    "Беременность отмечена"
                    if profile.is_pregnant
                    else "Беременность отменена"
                ),
            },
            status=status.HTTP_200_OK,
        )

def _run_avatar_generation(profile_id):
    """Фоновая функция для потока."""
    from .models import Profile

    try:
        profile = Profile.objects.get(id=profile_id)
        if not generate_avatars_for_profile(profile):
            logging.getLogger(__name__).warning('No avatars generated for profile %s', profile_id)
    except Exception:
        logging.getLogger(__name__).exception('Failed to generate avatars for profile %s', profile_id)
    finally:
        # Обязательно закрываем соединения с БД в фоновом потоке
        db.connections.close_all()
class AvatarGenerationAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Возвращает разделенный список сгенерированных и системных аватаров текущего пользователя."""
        profile = request.user.profile

        generated_avatars = profile.generated_avatars or []
        system_avatars = profile.system_avatars or []

        return Response(
            {
                "total_count": len(generated_avatars) + len(system_avatars),
                "generated_avatars_count": len(generated_avatars),
                "system_avatars_count": len(system_avatars),
                "generated_avatars": generated_avatars,
                "system_avatars": system_avatars,
            },
            status=status.HTTP_200_OK
        )

    def post(self, request):
        """Запускает генерацию аватаров в отдельном потоке."""
        profile = request.user.profile

        # Проверка 1: Загружено ли фото профиля
        if not profile.photo:
            return Response(
                {"error": "У профиля отсутствует фотография (profile.photo)"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not avatar_gender(profile.gender):
            return Response(
                {
                    "error": "Укажите мужской или женский пол в профиле."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Запускаем фоновый поток
        
        profile.generated_avatars = []
        profile.system_avatars = []
        profile.save(update_fields=["generated_avatars", "system_avatars"])
        thread = Thread(
            target=_run_avatar_generation,
            args=(profile.id,),
            daemon=True,
        )
        thread.start()

        # Мгновенно возвращаем ответ клиенту
        return Response(
            {
                "message": (
                    "Процесс генерации аватаров запущен в фоновом режиме."
                ),
                "status": "processing",
            },
            status=status.HTTP_202_ACCEPTED,
        )


def select_main_avatar_by_scores(
    profile,
    previous_health_system: dict | None = None
) -> str | None:
    """
    Выбирает 1 аватар из generated_avatars на основе обновленных правил,
    порогов и иерархии приоритетов (recovery поднято на 2 место).
    """
    generated_avatars = getattr(profile, "generated_avatars", []) or []
    if not generated_avatars:
        return None

    health_data = getattr(profile, "health_system", {}) or {}

    def get_score(data: dict, key: str, default: float = 10.0) -> float:
        val = data.get(key, default)
        if isinstance(val, dict):
            val = val.get("Общий показатель", default)
        try:
            return float(val)
        except (ValueError, TypeError):
            return float(default)

    # Список ключевых систем (включая зубы и все остальные шкалы)
    system_keys = [
        "Дыхательная система", "Пищеварительная система", "Иммунная система",
        "Сердечно-сосудистая система", "Нервная система", "Психологическое состояние",
        "Общий тонус", "Зубочелюстная система", "Опорно-двигательный аппарат",
        "Эндокринная система", "Половая система", "Выделительная система",
        "Органы чувств", "Органы кроветворения"
    ]

    # Вытаскиваем показатели для таргетированных правил
    tone = get_score(health_data, "Общий тонус")
    respiratory = get_score(health_data, "Дыхательная система")
    digestive = get_score(health_data, "Пищеварительная система")
    immune = get_score(health_data, "Иммунная система")
    cardio = get_score(health_data, "Сердечно-сосудистая система")
    nervous = get_score(health_data, "Нервная система")
    psychological = get_score(health_data, "Психологическое состояние")

    # Полные списки показателей для подсчета красных зон
    all_scores = [get_score(health_data, k) for k in system_keys]
    other_scores = [
        respiratory, digestive, immune, cardio, nervous, psychological
    ]

    # --- РАСЧЕТ УСЛОВИЯ ВОССТАНОВЛЕНИЯ ---
    is_recovery_condition = False
    if previous_health_system:
        prev_scores = [get_score(previous_health_system, k) for k in system_keys]

        prev_low_4_count = sum(1 for s in prev_scores if s < 4.0)
        curr_low_4_count = sum(1 for s in all_scores if s < 4.0)

        # Проверяем рост на >= 2.0 по ВСЕМ системам (включая Зубочелюстную)
        has_score_grown_by_2 = any(
            (get_score(health_data, k) - get_score(previous_health_system, k)) >= 2.0
            for k in system_keys
            if get_score(previous_health_system, k) < 7.0
        )

        if has_score_grown_by_2 and (curr_low_4_count < prev_low_4_count):
            is_recovery_condition = True

    # --- ПРАВИЛА И ИЕРАРХИЯ ПРИОРИТЕТОВ ---

    low_4_count = sum(1 for s in all_scores if s < 4.0)
    low_1_count = sum(1 for s in all_scores if s == 1.0)
    low_5_count = sum(1 for s in all_scores if s < 5.0)

    # 1. Критическое состояние: >=2 шкал < 4 ИЛИ 1 шкала == 1 и еще >=2 шкалы < 5
    if low_4_count >= 2 or (low_1_count >= 1 and low_5_count >= 3):
        target_key = "critical"

    # 2. Процесс восстановления (высокий приоритет — срабатывает сразу после critical)
    elif is_recovery_condition:
        target_key = "recovery"

    # 3. Проблема дыхательной системы (< 7.0)
    elif respiratory < 7.0:
        target_key = "respiratory"

    # 4. Проблемы с пищеварением (< 7.0)
    elif digestive < 7.0:
        target_key = "digestive"

    # 5. Снижение иммунитета (< 7.0)
    elif immune < 7.0:
        target_key = "low-immunity"

    # 6. Стресс / повышенное давление (cardio < 7 И (nervous < 7 или psychological < 7))
    elif cardio < 7.0 and (nervous < 7.0 or psychological < 7.0):
        target_key = "stress"

    # 7. Недостаток сна (tone 4..6.9 И (nervous < 7 или psychological < 7))
    elif (4.0 <= tone <= 6.9) and (nervous < 7.0 or psychological < 7.0):
        target_key = "sleep-deprivation"

    # 8. Переутомление (tone < 4.0)
    elif tone < 4.0:
        target_key = "exhaustion"

    # 9. Небольшая усталость (tone 7..8.9 И остальные шкалы >= 7.0)
    elif (7.0 <= tone <= 8.9) and all(s >= 7.0 for s in other_scores):
        target_key = "mild-fatigue"

    # 10. Обычное состояние (tone >= 9.0 И остальные шкалы >= 7.0)
    elif tone >= 9.0 and all(s >= 7.0 for s in other_scores):
        target_key = "normal"

    # Фолбэк на normal при нетипичных комбинациях
    else:
        target_key = "normal"

    # Поиск соответствующего URL по ключевому слову
    for url in generated_avatars:
        if target_key in url.lower():
            return url

    # Фолбэк на normal или первый доступный аватар
    normal_avatar = next((url for url in generated_avatars if "normal" in url.lower()), None)
    return normal_avatar or generated_avatars[0]

class ProfileMainAvatarAPIView(APIView):
    """
    Получение одного главного аватара на основе расчета баллов здоровья (без AI).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = request.user.profile

        # Выбираем 1 аватар из 10 на основе формулы приоритетов
        main_avatar_url = select_main_avatar_by_scores(profile, previous_health_system=profile.previous_health_system)


        if not main_avatar_url:
            return Response(
                {"error": "Аватары ещё не сгенерированы"},
                status=status.HTTP_404_NOT_FOUND
            )

        return Response(
            {
                "main_avatar": main_avatar_url
            },
            status=status.HTTP_200_OK
        )

from dateutil.relativedelta import relativedelta
def calculate_next_measurement_date(birth_date: date, last_measurement_date: date) -> date:
    """
    Рассчитывает следующую дату измерения на основе ПОЛНОГО возраста ребёнка
    (с учётом числа месяца, без округления вверх) на момент последнего измерения.
    При ежемесячном шаге 31.01 автоматически переносится на 28.02 / 29.02.
    """
    if not birth_date or not last_measurement_date:
        return date.today() + relativedelta(days=7)

    # Если замер каким-то образом датирован раньше даты рождения
    if last_measurement_date < birth_date:
        return last_measurement_date + relativedelta(days=7)

    # Точный полный возраст с учётом дня рождения (без округления вверх!)
    # Пример: birth_date = 06.08.2026, last_measurement_date = 05.11.2026
    # rd.years = 0, rd.months = 2, rd.days = 30 -> full_months = 2 (< 3, шаг 7 дней -> 12.11.2026)
    rd = relativedelta(last_measurement_date, birth_date)
    full_months = rd.years * 12 + rd.months
    full_years = rd.years

    # 0–3 месяца (до наступления полных 3 месяцев) — каждые 7 дней
    if full_months < 3:
        return last_measurement_date + relativedelta(days=7)

    # 3–12 месяцев (от полных 3 месяцев до наступления полного 1 года) — каждые 14 дней
    elif full_years < 1:
        return last_measurement_date + relativedelta(days=14) #asd

    # 1–3 года (от 1 года до наступления полных 3 лет) — 1 раз в месяц
    # relativedelta(months=1) для 31.01.2027 сам вернёт 28.02.2027 (а в 2028 — 29.02.2028)
    elif full_years < 3:
        return last_measurement_date + relativedelta(months=1)

    # 3–7 лет (от 3 лет до наступления полных 7 лет) — 1 раз в 3 месяца
    elif full_years < 7:
        return last_measurement_date + relativedelta(months=3)

    # 7–14 лет (от 7 лет до наступления полных 14 лет) — 1 раз в 6 месяцев
    elif full_years < 14:
        return last_measurement_date + relativedelta(months=6)

    # 14–18 лет (от полных 14 лет и старше) — 1 раз в год
    else:
        return last_measurement_date + relativedelta(years=1)

class ChildMeasurementMainAPIView(APIView):
    """
    Главный GET-эндпоинт: возвращает текущий замер и историю зафиксированных дат
    для авторизованного пользователя.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        child_profile = request.user.profile
        today = date.today()

        # 0. Переводим все просроченные записи из pending в missed перед выборкой
        ChildMeasurement.objects.filter(
            child=child_profile,
            status='pending',
            scheduled_date__lt=today
        ).update(status='missed')

        # 1. Ищем текущую открытую запись (ожидает заполнения или просрочена)
        active_measurement = (
            ChildMeasurement.objects.filter(
                child=child_profile,
                status__in=['pending', 'missed']
            )
            .order_by('scheduled_date')
            .first()
        )

        # 2. Если открытой записи нет — создаем новую с помощью get_or_create
        if not active_measurement:
            last_completed = (
                ChildMeasurement.objects.filter(
                    child=child_profile,
                    status='completed'
                )
                .order_by('-scheduled_date')
                .first()
            )

            if last_completed:
                target_date = calculate_next_measurement_date(
                    birth_date=getattr(child_profile, 'date_birth', None),
                    last_measurement_date=last_completed.scheduled_date,
                )
            else:
                target_date = today

            active_measurement, _ = ChildMeasurement.objects.get_or_create(
                child=child_profile,
                scheduled_date=target_date,
                defaults={
                    'status': 'pending',
                    'physical_development': {},
                    'vital_signs': {},
                    'regime_and_behavior': {},
                },
            )

        # 3. Рассчитываем динамические даты для активного замера
        raw_display_date = active_measurement.actual_date or active_measurement.scheduled_date
        next_date = calculate_next_measurement_date(
            birth_date=getattr(child_profile, 'date_birth', None),
            last_measurement_date=active_measurement.scheduled_date or today,
        )

        active_data = ChildMeasurementListSerializer(active_measurement).data
        active_data['display_date'] = raw_display_date.strftime('%d.%m.%Y') if raw_display_date else None
        active_data['next_scheduled_date'] = next_date.strftime('%d.%m.%Y') if next_date else None

        # 4. Достаем историю прошлых завершенных замеров
        history_measurements = ChildMeasurement.objects.filter(
            child=child_profile,
            status='completed'
        ).order_by('-scheduled_date')

        return Response(
            {
                'active_measurement': active_data,
                'history': ChildMeasurementListSerializer(
                    history_measurements, many=True
                ).data,
            },
            status=status.HTTP_200_OK,
        )


def ensure_next_measurement_exists(profile, current_measurement):
    next_date = calculate_next_measurement_date(
        birth_date=getattr(profile, 'date_birth', None),
        last_measurement_date=current_measurement.scheduled_date or date.today(),
    )

    ChildMeasurement.objects.get_or_create(
        child=profile,
        scheduled_date=next_date,
        defaults={
            'status': 'pending',
            'physical_development': {},
            'vital_signs': {},
            'regime_and_behavior': {},
        },
    )


def update_measurement_completion(profile, measurement):
    """
    Проверяет, заполнены ли все 3 вкладки.
    Ставит status = 'completed' и создает следующий замер ТОЛЬКО когда заполнены все 3 вкладки.
    Редактирование (повторный POST) при этом не блокируется.
    """
    has_physical = bool(measurement.physical_development)
    has_vital = bool(measurement.vital_signs)
    has_regime = bool(measurement.regime_and_behavior)

    if not measurement.actual_date:
        measurement.actual_date = date.today()

    # Статус completed ставим только если есть данные во всех трех вкладках
    if has_physical and has_vital and has_regime:
        measurement.status = 'completed'
        measurement.save()
        ensure_next_measurement_exists(profile, measurement)
    else:
        measurement.save()


class PhysicalDevelopmentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk, profile):
        return get_object_or_404(ChildMeasurement, pk=pk, child=profile)

    def get(self, request, pk):
        measurement = self.get_object(pk, request.user.profile)
        data = measurement.physical_development or {}
        return Response(data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_201_CREATED: PhysicalDevelopmentDataSerializer}
    )
    def post(self, request, pk):
        profile = request.user.profile
        measurement = self.get_object(pk, profile)

        serializer = PhysicalDevelopmentDataSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        current_phys = measurement.physical_development or {}
        current_phys.update(serializer.validated_data)


        measurement.physical_development = current_phys
        update_measurement_completion(profile, measurement)

        return Response(measurement.physical_development, status=status.HTTP_200_OK)


class VitalSignsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk, profile):
        return get_object_or_404(ChildMeasurement, pk=pk, child=profile)

    def get(self, request, pk):
        measurement = self.get_object(pk, request.user.profile)
        data = measurement.vital_signs or {}
        return Response(data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_201_CREATED: VitalSignsDataSerializer}
    )
    def post(self, request, pk):
        profile = request.user.profile
        measurement = self.get_object(pk, profile)

        serializer = VitalSignsDataSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        current_vitals = measurement.vital_signs or {}
        current_vitals.update(serializer.validated_data)
        measurement.vital_signs = current_vitals

        update_measurement_completion(profile, measurement)

        return Response(measurement.vital_signs, status=status.HTTP_200_OK)


class RegimeAndBehaviorAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, pk, profile):
        return get_object_or_404(ChildMeasurement, pk=pk, child=profile)

    def get(self, request, pk):
        measurement = self.get_object(pk, request.user.profile)
        data = measurement.regime_and_behavior or {}
        return Response(data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        responses={status.HTTP_201_CREATED: RegimeAndBehaviorDataSerializer}
    )
    def post(self, request, pk):
        profile = request.user.profile
        measurement = self.get_object(pk, profile)

        serializer = RegimeAndBehaviorDataSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        current_regime = measurement.regime_and_behavior or {}
        current_regime.update(serializer.validated_data)
        measurement.regime_and_behavior = current_regime

        update_measurement_completion(profile, measurement)

        return Response(measurement.regime_and_behavior, status=status.HTTP_200_OK)

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.graphics.shapes import Drawing, Group, Line, PolyLine, String

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_REGULAR_PATH = os.path.join(BASE_DIR, 'fonts', 'DejaVuSans.ttf')
FONT_BOLD_PATH = os.path.join(BASE_DIR, 'fonts', 'DejaVuSans-Bold.ttf')

# Укажи путь к твоему файлу логотипа (PNG/JPG)
LOGO_PATH = os.path.join(BASE_DIR, 'logo','logo.png')

# Регистрируем шрифт один раз
if os.path.exists(FONT_REGULAR_PATH) and os.path.exists(FONT_BOLD_PATH):
    pdfmetrics.registerFont(TTFont('AppDejaVu', FONT_REGULAR_PATH))
    pdfmetrics.registerFont(TTFont('AppDejaVu-Bold', FONT_BOLD_PATH))
    FONT_NAME = 'AppDejaVu'
    FONT_NAME_BOLD = 'AppDejaVu-Bold'
else:
    FONT_NAME = 'Helvetica'
    FONT_NAME_BOLD = 'Helvetica-Bold'

class MedAvatarNumberedCanvas(pdf_canvas.Canvas):
    def __init__(self, *args, report_language='ru', **kwargs):
        super().__init__(*args, **kwargs)
        self._report_language = report_language
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_footer(num_pages)
            super().showPage()
        super().save()

    def draw_footer(self, page_count):
        self.saveState()
        page_w, _ = A4
        center_x = page_w / 2.0

        # 1. Рисуем логотип по центру над номером страницы (как на макете)
        if os.path.exists(LOGO_PATH):
            try:
                img = ImageReader(LOGO_PATH)
                iw, ih = img.getSize()
                logo_w = 190
                logo_h = logo_w * (ih / float(iw)) if iw else 95
                logo_x = center_x - (logo_w / 2.0)
                logo_y = 42

                self.drawImage(
                    LOGO_PATH,
                    logo_x,
                    logo_y,
                    width=logo_w,
                    height=logo_h,
                    mask='auto',
                    preserveAspectRatio=True,
                )
            except Exception as e:
               pass

        # 2. Номер страницы по центру в самом низу: "стр 2/4"
        self.setFont(FONT_NAME, 9)
        self.setFillColor(colors.HexColor('#0F172A'))
        page_label = pdf_label('стр', self._report_language)
        self.drawCentredString(center_x, 22, f'{page_label} {self._pageNumber}/{page_count}')

        self.restoreState()


# ==============================================================================
# ХЕЛПЕРЫ: ОТПРАВКА PDF В TELEGRAM-БОТ И МАСШТАБИРОВАНИЕ ИЗОБРАЖЕНИЙ ВЛОЖЕНИЙ
# ==============================================================================



def make_scaled_rl_image(img_source, max_w=480, max_h=520):
    """Масштабирует картинку с сохранением пропорций под страницу A4."""
    img_reader = ImageReader(img_source)
    iw, ih = img_reader.getSize()
    if iw <= 0 or ih <= 0:
        return None
    ratio = min(max_w / float(iw), max_h / float(ih), 1.0)
    return RLImage(img_source, width=iw * ratio, height=ih * ratio)

import math
def build_medication_chart(dates_list, percentages_list, allow_over_100=False, recorded_dates=()):
    """
    Векторный график (30 дней).
    - Подписи дат сдвинуты ниже оси X (не сливаются с линией).
    - При allow_over_100=True ось Y автоматически расширяется, если есть значения > 100%.
    """
    drawing = Drawing(515, 245)

    chart_x = 42
    chart_y = 55
    chart_w = 458
    chart_h = 170

    grid_color = colors.HexColor('#E2E8F0')
    axis_color = colors.HexColor('#0F172A')
    line_color = colors.HexColor('#3B82F6')
    missing_goal_color = colors.HexColor('#C2410C')
    text_color = colors.HexColor('#334155')

    max_pct = max((pct for pct in percentages_list if pct is not None), default=100.0)
    if allow_over_100 and max_pct > 100.0:
        max_scale = int(math.ceil(max_pct / 20.0) * 20)
        step_pct = 20 if max_scale <= 200 else 50
    else:
        max_scale = 100
        step_pct = 10

    for pct in range(0, max_scale + 1, step_pct):
        y_pos = chart_y + (pct / float(max_scale)) * chart_h

        drawing.add(Line(
            chart_x, y_pos, chart_x + chart_w, y_pos,
            strokeColor=grid_color, strokeWidth=0.6, strokeDashArray=[2, 2]
        ))
        drawing.add(String(
            chart_x - 6, y_pos - 3, f"{pct}%",
            fontName=FONT_NAME, fontSize=7, fillColor=text_color, textAnchor='end'
        ))

    num_days = len(dates_list)
    step_x = chart_w / max(num_days - 1, 1)
    segments = [[]]
    recorded_points = []

    for idx, (d, pct) in enumerate(zip(dates_list, percentages_list)):
        x_pos = chart_x + idx * step_x
        if pct is None:
            if segments[-1]:
                segments.append([])
            if d in recorded_dates:
                recorded_points.append(Circle(x_pos, chart_y + 4, 2, fillColor=None, strokeColor=missing_goal_color))
        else:
            val = pct if allow_over_100 else min(pct, 100.0)
            y_pos = chart_y + (val / float(max_scale)) * chart_h
            segments[-1].extend([x_pos, y_pos])
            if d in recorded_dates:
                recorded_points.append(Circle(x_pos, y_pos, 2, fillColor=line_color, strokeColor=None))

        drawing.add(Line(
            x_pos, chart_y, x_pos, chart_y + chart_h,
            strokeColor=grid_color, strokeWidth=0.5, strokeDashArray=[2, 2]
        ))

        date_str = d.strftime('%d.%m')
        g = Group()
        g.translate(x_pos + 2, chart_y - 6)
        g.rotate(90)
        g.add(String(0, 0, date_str, fontName=FONT_NAME, fontSize=6.5, fillColor=text_color, textAnchor='end'))
        drawing.add(g)

    drawing.add(Line(chart_x, chart_y, chart_x, chart_y + chart_h, strokeColor=axis_color, strokeWidth=1))
    drawing.add(Line(chart_x, chart_y, chart_x + chart_w, chart_y, strokeColor=axis_color, strokeWidth=1))

    for points in segments:
        if len(points) >= 4:
            drawing.add(PolyLine(points, strokeColor=line_color, strokeWidth=1.5))
        elif points:
            drawing.add(Circle(*points, r=2, fillColor=line_color, strokeColor=None))
    for point in recorded_points:
        drawing.add(point)

    return drawing
class DownloadPDFReportAPIView(APIView):
    """Export saved child measurements, including partially filled periods."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lang = _get_request_lang(request)
        child_profile = request.user.profile
        measurements = list(ChildMeasurement.objects.filter(child=child_profile).exclude(
            physical_development={}, vital_signs={}, regime_and_behavior={},
        ).order_by(Coalesce('actual_date', 'scheduled_date'), 'pk'))
        if not measurements:
            return Response(
                {"detail": pdf_label("Нет зафиксированных данных для формирования отчёта.", lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        regime_text_fields = ('sleep_quality', 'feeding_type', 'stool_frequency', 'urination_frequency', 'mood', 'activity')

        def text_value(value):
            if isinstance(value, list):
                return ', '.join(str(item).strip() for item in value if str(item).strip())
            return str(value).strip() if value is not None else ''

        t = pdf_translator(lang, (
            text_value((measurement.regime_and_behavior or {}).get(key))
            for measurement in measurements for key in regime_text_fields
        ))

        def fmt_num(val):
            return escape(str(val)) if val not in (None, "") else t("Не указано")

        def fmt_text(val):
            text = text_value(val) or "Не указано"
            return escape(t(text, fallback=text))

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=30,
            leftMargin=30,
            topMargin=30,
            bottomMargin=145
        )
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontName=FONT_NAME_BOLD,
            fontSize=16,
            leading=20,
            textColor=colors.HexColor('#1E293B'),
            spaceAfter=4,
        )

        subtitle_style = ParagraphStyle(
            'DocSubTitle',
            parent=styles['Normal'],
            fontName=FONT_NAME,
            fontSize=9,
            leading=12,
            textColor=colors.HexColor('#64748B'),
            spaceAfter=15,
        )

        section_heading = ParagraphStyle(
            'SectionHeading',
            parent=styles['Heading2'],
            fontName=FONT_NAME_BOLD,
            fontSize=11,
            leading=14,
            textColor=colors.HexColor('#0F172A'),
            spaceBefore=12,
            spaceAfter=6,
            keepWithNext=True,
        )

        cell_header_style = ParagraphStyle(
            'CellHeader',
            parent=styles['Normal'],
            fontName=FONT_NAME_BOLD,
            fontSize=7.5,
            leading=9,
            textColor=colors.HexColor('#1E293B'),
            alignment=1,
        )

        cell_body_style = ParagraphStyle(
            'CellBody',
            parent=styles['Normal'],
            fontName=FONT_NAME,
            fontSize=7.5,
            leading=9,
            textColor=colors.HexColor('#334155'),
            alignment=1,
        )

        # 1. Шапка
        elements.append(Paragraph(t("Отчёт наблюдений ребёнка"), title_style))
        elements.append(Paragraph(t("Документ содержит все зафиксированные показатели ребёнка по датам."), subtitle_style))

        # 2. Инфо о ребенке
        first_rec = measurements[0]
        last_rec = measurements[-1]

        start_dt = (first_rec.actual_date or first_rec.scheduled_date).strftime('%d.%m.%Y')
        end_dt = (last_rec.actual_date or last_rec.scheduled_date).strftime('%d.%m.%Y')

        child_full_name = ' '.join(filter(None, (child_profile.name, child_profile.lastname)))
        if lang != 'ru':
            child_full_name = transliterate_pdf_text(child_full_name)
        dob = getattr(child_profile, 'date_birth', None)
        dob_str = dob.strftime('%d.%m.%Y') if dob else t("Не указано")

        info_data = [
            [Paragraph(f"<b>{t('Имя ребёнка')}</b>", cell_header_style), Paragraph(escape(child_full_name) or t('Не указано'), cell_body_style)],
            [Paragraph(f"<b>{t('Дата рождения')}</b>", cell_header_style), Paragraph(dob_str, cell_body_style)],
            [Paragraph(f"<b>{t('Период наблюдения')}</b>", cell_header_style), Paragraph(f"{start_dt} – {end_dt}", cell_body_style)],
        ]

        info_table = Table(info_data, colWidths=[140, 390])
        info_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))

        elements.append(Paragraph(t("Информация о ребёнке"), section_heading))
        elements.append(info_table)
        elements.append(Spacer(1, 8))

        table_base_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('NOSPLIT', (0, 0), (-1, 1)),
        ])

        # 3. Физическое развитие
        phys_data = [[
            Paragraph(t("Дата"), cell_header_style),
            Paragraph(t("Рост (см)"), cell_header_style),
            Paragraph(t("Вес (кг)"), cell_header_style),
            Paragraph(t("Окружность головы (см)"), cell_header_style),
            Paragraph(t("Окружность груди (см)"), cell_header_style),
            Paragraph(t("ИМТ"), cell_header_style),
        ]]

        for m in measurements:
            d_str = (m.actual_date or m.scheduled_date).strftime('%d.%m.%Y')
            p = m.physical_development or {}
            phys_data.append([
                Paragraph(d_str, cell_body_style),
                Paragraph(fmt_num(p.get('height_cm')), cell_body_style),
                Paragraph(fmt_num(p.get('weight_kg')), cell_body_style),
                Paragraph(fmt_num(p.get('head_circ_cm')), cell_body_style),
                Paragraph(fmt_num(p.get('chest_circ_cm')), cell_body_style),
                Paragraph(fmt_num(p.get('bmi')), cell_body_style),
            ])

        phys_table = Table(phys_data, colWidths=[70, 90, 80, 115, 115, 60], repeatRows=1)
        phys_table.setStyle(table_base_style)
        elements.append(Paragraph(t("Физическое развитие (по датам)"), section_heading))
        elements.append(phys_table)
        elements.append(Spacer(1, 8))

        # 4. Витальные показатели
        vitals_data = [[
            Paragraph(t("Дата"), cell_header_style),
            Paragraph(t("Температура тела (°C)"), cell_header_style),
            Paragraph(t("Частота пульса (уд/мин)"), cell_header_style),
            Paragraph(t("Частота дыхания (в мин)"), cell_header_style),
        ]]

        for m in measurements:
            d_str = (m.actual_date or m.scheduled_date).strftime('%d.%m.%Y')
            v = m.vital_signs or {}
            vitals_data.append([
                Paragraph(d_str, cell_body_style),
                Paragraph(fmt_num(v.get('body_temperature')), cell_body_style),
                Paragraph(fmt_num(v.get('pulse_rate')), cell_body_style),
                Paragraph(fmt_num(v.get('respiratory_rate')), cell_body_style),
            ])

        vitals_table = Table(vitals_data, colWidths=[90, 140, 150, 150], repeatRows=1)
        vitals_table.setStyle(table_base_style)
        elements.append(Paragraph(t("Витальные показатели (по датам)"), section_heading))
        elements.append(vitals_table)
        elements.append(Spacer(1, 8))

        # 5. Режим и поведение
        regime_data = [[
            Paragraph(t("Дата"), cell_header_style),
            Paragraph(t("Сон (качество)"), cell_header_style),
            Paragraph(t("Часы сна"), cell_header_style),
            Paragraph(t("Питание"), cell_header_style),
            Paragraph(t("Стул"), cell_header_style),
            Paragraph(t("Мочеиспускание"), cell_header_style),
            Paragraph(t("Настроение"), cell_header_style),
            Paragraph(t("Активность"), cell_header_style),
        ]]

        for m in measurements:
            d_str = (m.actual_date or m.scheduled_date).strftime('%d.%m.%Y')
            r = m.regime_and_behavior or {}
            regime_data.append([
                Paragraph(d_str, cell_body_style),
                Paragraph(fmt_text(r.get('sleep_quality')), cell_body_style),
                Paragraph(fmt_num(r.get('sleep_hours')), cell_body_style),
                Paragraph(fmt_text(r.get('feeding_type')), cell_body_style),
                Paragraph(fmt_text(r.get('stool_frequency')), cell_body_style),
                Paragraph(fmt_text(r.get('urination_frequency')), cell_body_style),
                Paragraph(fmt_text(r.get('mood')), cell_body_style),
                Paragraph(fmt_text(r.get('activity')), cell_body_style),
            ])

        regime_table = Table(regime_data, colWidths=[55, 65, 55, 70, 70, 80, 65, 70], repeatRows=1)
        regime_table.setStyle(table_base_style)
        elements.append(Paragraph(t("Режим и поведение (по датам)"), section_heading))
        elements.append(regime_table)

        doc.build(elements, canvasmaker=partial(MedAvatarNumberedCanvas, report_language=lang))
        pdf_bytes = buffer.getvalue()
        buffer.seek(0)

        filename = f"report_child_{child_profile.id}_{date.today().strftime('%Y%m%d')}.pdf"
        send_pdf_to_messengers_async(child_profile, pdf_bytes, filename, caption=t("📊 Отчёт наблюдений ребёнка (по замерам)"))

        return FileResponse(
            buffer,
            as_attachment=True,
            filename=filename,
            content_type='application/pdf',
            headers={'Content-Language': lang, 'Vary': 'Accept-Language'},
        )

class ChildIllnessSurveyCreateAPIView(APIView):
    """
    GET: Возвращает список всех жалоб (историю 'Прошлые жалобы') или конкретную запись по ?id=...
    POST: Сохраняет заполненную форму 'Ребёнку нездоровится'.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    #@translate_api_response(fields=['title', 'description', 'system_display'])
    def get(self, request):
        profile = request.user.profile
        survey_id = request.query_params.get('id')

        # Если фронтенд просит открыть конкретную прошлую жалобу по ?id=...
        if survey_id:
            survey = get_object_or_404(ChildIllnessReport, pk=survey_id, profile=profile)
            serializer = ChildIllnessSurveySerializer(survey, context={'request': request})
            return Response(
                {
                    "message": "Запись успешно получена.",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        # Берём ВСЕ записи по дате создания (от новых к старым) для блока «Прошлые жалобы»
        surveys = ChildIllnessReport.objects.filter(profile=profile).order_by('-created_at')

        if not surveys.exists():
            return Response(
                {
                    "message": "Записи о самочувствии ребёнка пока не найдены.",
                    "data": [],
                    "history": []
                },
                status=status.HTTP_200_OK
            )

        serializer = ChildIllnessSurveySerializer(surveys, many=True, context={'request': request})

        return Response(
            {
                "message": "История жалоб успешно получена.",
                "data": serializer.data,          # Теперь тут список всех жалоб (включая старый «Кашель» и новые)
                "latest": serializer.data[0],     # На случай, если фронту отдельно нужна самая последняя
            },
            status=status.HTTP_200_OK
        )

    @swagger_auto_schema(
        responses={status.HTTP_201_CREATED: ChildIllnessSurveySerializer}
    )
    def post(self, request):
        serializer = ChildIllnessSurveySerializer(
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            # 1. Сохраняем новую жалобу в историю (старые НЕ удаляются)
            report = serializer.save(profile=request.user.profile)

            # 2. Берем последние 6 записей жалоб (включая только что созданную) для промпта
            recent_reports = ChildIllnessReport.objects.filter(
                profile=request.user.profile
            ).order_by('-created_at')[:6]

            user_data = []
            for r in recent_reports:
                actions_raw = (r.actions_taken or "").strip()
                user_data.append({
                    "main_complaints": r.main_complaints,
                    "started_at": r.started_at,
                    "intensity": r.intensity,
                    "actions_taken": actions_raw if actions_raw else "Предпринятые действия не указаны (не упоминай в ответе, что родители ничего не предпринимали)",
                    "created_at": r.created_at.strftime('%Y-%m-%d %H:%M')
                })

            # 3. Генерируем текст анализа через ИИ
            try:
                analysis_text = get_child_health_analysis(
                    user_data,
                    birth_date=request.user.profile.date_birth
                )
            except Exception as e:
                analysis_text = "Не удалось сгенерировать автоматический анализ."

            # 4. Сохраняем/обновляем в OneToOneField модель анализа для экрана
            ChildHealthAnalysisProfile.objects.update_or_create(
                profile=request.user.profile,
                defaults={
                    'anaylis_chilld': analysis_text
                }
            )

            # Возвращаем и только что созданную запись, и весь обновленный список прошлых жалоб
            all_surveys = ChildIllnessReport.objects.filter(profile=request.user.profile).order_by('-created_at')
            history_serializer = ChildIllnessSurveySerializer(all_surveys, many=True, context={'request': request})

            return Response(
                {
                    "message": "Жалоба зафиксирована, анализ обновлен.",
                    "data": serializer.data,
                    "history": history_serializer.data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )


class DownloadIllnessReportPDFAPIView(APIView):
    """
    GET: Выгрузка PDF-отчёта по истории симптомов и жалоб ребёнка (Отчёт для педиатра):
    - Поддержка языка через Accept-Language / ?lang= (pdf_t)
    - Локальное время записи
    - Выравнивание блока «Информация о ребёнке» по левому краю вровень с заголовком
    - В конце отчёта раздел 'Приложения': каждая страница прикреплённого PDF выводится крупно на отдельной странице
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lang = _get_request_lang(request)

        def t(s):
            return pdf_t(s, lang)

        try:
            import fitz  # PyMuPDF
        except ImportError:
            fitz = None

        child_profile = request.user.profile
        surveys = ChildIllnessReport.objects.filter(profile=child_profile).order_by('-created_at')

        if not surveys.exists():
            return Response(
                {"detail": t("Нет зафиксированных данных для формирования отчёта.")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=30,
            leftMargin=30,
            topMargin=30,
            bottomMargin=145
        )
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontName=FONT_NAME_BOLD,
            fontSize=15,
            leading=18,
            textColor=colors.HexColor('#0F172A'),
            alignment=1,
            spaceAfter=8,
        )

        subtitle_style = ParagraphStyle(
            'DocSubTitle',
            parent=styles['Normal'],
            fontName=FONT_NAME,
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor('#334155'),
            alignment=1,
            spaceAfter=15,
        )

        section_heading = ParagraphStyle(
            'SectionHeading',
            parent=styles['Heading2'],
            fontName=FONT_NAME_BOLD,
            fontSize=10.5,
            leading=14,
            textColor=colors.HexColor('#1D4ED8'),
            spaceBefore=6,
            spaceAfter=6,
            keepWithNext=True,
        )

        cell_header_style = ParagraphStyle(
            'CellHeader',
            parent=styles['Normal'],
            fontName=FONT_NAME_BOLD,
            fontSize=7.5,
            leading=9.5,
            textColor=colors.HexColor('#0F172A'),
            alignment=1,
        )

        cell_body_style = ParagraphStyle(
            'CellBody',
            parent=styles['Normal'],
            fontName=FONT_NAME,
            fontSize=7.5,
            leading=9.5,
            textColor=colors.HexColor('#334155'),
            alignment=1,
        )

        info_cell_style = ParagraphStyle(
            'InfoCell',
            parent=cell_body_style,
            alignment=0,
        )

        # 1. Шапка документа
        elements.append(Paragraph(t("Отчёт наблюдений за состоянием ребёнка"), title_style))
        elements.append(Paragraph(
            t("Данный отчёт формируется на основе всех симптомов и жалоб, введённых пользователем в приложении. "
              "Отчёт может быть передан педиатру для анализа состояния ребёнка."),
            subtitle_style
        ))

        # 2. Блок «Информация о ребёнке» (ровно по левому краю на одном уровне с заголовком)
        elements.append(Paragraph(t("Информация о ребёнке"), section_heading))

        child_name = f"{getattr(child_profile, 'name', '')} {getattr(child_profile, 'lastname', '')}".strip() or t("Не указано")
        child_dob = child_profile.date_birth.strftime('%d.%m.%Y') if (
            child_profile and child_profile.date_birth
        ) else t("Не указано")

        info_data = [
            [Paragraph(f"<b>{t('Имя ребёнка:')}</b>", info_cell_style), Paragraph(child_name, info_cell_style)],
            [Paragraph(f"<b>{t('Дата рождения:')}</b>", info_cell_style), Paragraph(child_dob, info_cell_style)],
        ]
        info_table = Table(info_data, colWidths=[110, 425])
        info_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (0, -1), 0),
            ('LEFTPADDING', (1, 0), (1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 10))

        # 3. Блок «История симптомов и жалоб»
        elements.append(Paragraph(t("История симптомов и жалоб"), section_heading))

        table_data = [[
            Paragraph(t("Дата записи"), cell_header_style),
            Paragraph(t("Основная жалоба"), cell_header_style),
            Paragraph(t("Интенсивность"), cell_header_style),
            Paragraph(t("Когда началось"), cell_header_style),
            Paragraph(t("Что предпринял"), cell_header_style),
            Paragraph(t("Фото / файл"), cell_header_style),
        ]]

        attachments_to_render = []
        app_counter = 1

        for s in surveys:
            local_dt = timezone.localtime(s.created_at) if timezone.is_aware(s.created_at) else s.created_at
            date_str = local_dt.strftime('%d.%m.%Y %H:%M') if local_dt else '-'

            complaints_str = ", ".join(s.main_complaints) if isinstance(s.main_complaints, list) else str(
                s.main_complaints or '-')
            intensity_str = ", ".join(s.intensity) if isinstance(s.intensity, list) else str(s.intensity or '-')
            started_str = str(s.started_at or '-')
            actions_str = str(s.actions_taken or '-')

            if s.file_attachment and getattr(s.file_attachment, 'name', None):
                raw_filename = os.path.basename(s.file_attachment.name)
                ext = os.path.splitext(raw_filename)[1].lower()
                if ext in ['.jpg', '.jpeg', '.png', '.webp', '.bmp']:
                    file_str = t(f"Фото (приложение {app_counter})")
                else:
                    file_str = f"{raw_filename} ({t(f'приложение {app_counter}')})"

                attachments_to_render.append({
                    'num': app_counter,
                    'file_field': s.file_attachment,
                    'raw_filename': raw_filename,
                    'ext': ext,
                    'date_str': date_str,
                    'complaints_str': complaints_str,
                })
                app_counter += 1
            else:
                file_str = t("Не прикреплено")

            table_data.append([
                Paragraph(date_str, cell_body_style),
                Paragraph(t(complaints_str) if complaints_str != '-' else '-', cell_body_style),
                Paragraph(t(intensity_str) if intensity_str != '-' else '-', cell_body_style),
                Paragraph(t(started_str) if started_str != '-' else '-', cell_body_style),
                Paragraph(t(actions_str) if actions_str != '-' else '-', cell_body_style),
                Paragraph(file_str, cell_body_style),
            ])

        history_table = Table(table_data, colWidths=[72, 93, 92, 75, 113, 90], repeatRows=1)
        history_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F1F5F9')),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ]))
        elements.append(history_table)

        # 4. Раздел «Приложения» — каждая страница PDF и каждое фото крупно на отдельной странице
        if attachments_to_render:
            for idx_att, att in enumerate(attachments_to_render):
                elements.append(PageBreak())
                if idx_att == 0:
                    elements.append(Paragraph(t("Приложения"), title_style))

                try:
                    file_path = att['file_field'].path
                    ext = att['ext']

                    if ext in ['.jpg', '.jpeg', '.png', '.webp', '.bmp']:
                        header_text = (
                            f"{t('Приложение')} {att['num']}: {att['raw_filename']} "
                            f"({t('запись от')} {att['date_str']} — {t(att['complaints_str'])})"
                        )
                        elements.append(Paragraph(header_text, section_heading))
                        max_h = 565 if idx_att == 0 else 600
                        rl_img = make_scaled_rl_image(file_path, max_w=530, max_h=max_h)
                        if rl_img:
                            elements.append(rl_img)

                    elif ext == '.pdf' and fitz is not None:
                        with fitz.open(file_path) as pdf_doc:
                            total_pages = len(pdf_doc)
                            for page_idx, page in enumerate(pdf_doc, start=1):
                                if page_idx > 1:
                                    elements.append(PageBreak())

                                page_header = (
                                    f"{t('Приложение')} {att['num']}: {att['raw_filename']} — "
                                    f"{t('стр.')} {page_idx} {t('из')} {total_pages} "
                                    f"({t('запись от')} {att['date_str']})"
                                )
                                elements.append(Paragraph(page_header, section_heading))

                                pix = page.get_pixmap(dpi=180)
                                img_bytes = io.BytesIO(pix.tobytes("png"))
                                img_bytes.seek(0)

                                max_h = 565 if (idx_att == 0 and page_idx == 1) else 600
                                rl_img = make_scaled_rl_image(img_bytes, max_w=530, max_h=max_h)
                                if rl_img:
                                    elements.append(rl_img)
                    else:
                        elements.append(Paragraph(
                            f"{t('Приложение')} {att['num']}: {att['raw_filename']}", section_heading
                        ))
                        elements.append(Paragraph(f"{t('Файл вложения')}: {att['raw_filename']}", cell_body_style))
                except Exception:
                    elements.append(Paragraph(
                        f"{t('Не удалось отобразить вложение')} ({att['raw_filename']}).", cell_body_style
                    ))

        doc.build(elements, canvasmaker=partial(MedAvatarNumberedCanvas, report_language=lang))
        pdf_bytes = buffer.getvalue()
        buffer.seek(0)

        filename = f"illness_report_{child_profile.id}_{date.today().strftime('%Y%m%d')}.pdf"
        send_pdf_to_messengers_async(
            child_profile,
            pdf_bytes,
            filename,
            caption=t("🩺 Отчёт наблюдений за состоянием ребёнка (жалобы)")
        )

        return FileResponse(
            buffer,
            as_attachment=True,
            filename=filename,
            content_type='application/pdf'
        )


class ChildHealthAnalysisRetrieveAPIView(APIView):
    """
    GET: Возвращает готовый блок 'Анализ и рекомендации' для главного экрана.
    """
    permission_classes = [IsAuthenticated]

    @translate_api_response(fields=['anaylis_chilld'])
    def get(self, request):
        profile = request.user.profile

        try:
            analysis_obj = ChildHealthAnalysisProfile.objects.get(profile=profile)
        except ChildHealthAnalysisProfile.DoesNotExist:
            return Response(
                {"detail": "Анализ пока не сформирован. Заполните форму 'Ребёнку нездоровится'."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ChildHealthAnalysisProfileSerializer(analysis_obj)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )



class ChildCalendarAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Здоровье ребёнка: Календарь событий"],
        operation_summary="Получить события календаря (сетка месяца, конкретный день или вкладки)",
        operation_description=(
                "Единый эндпоинт для работы с календарём прививок и осмотров.\n\n"
                "- Без параметров: вернёт все события.\n"
                "- `?month=2026-11`: события за конкретный месяц для расстановки цветных точек в календаре.\n"
                "- `?date=2026-11-15`: события на конкретный выбранный день.\n"
                "- `?tab=vaccines`: вкладка предстоящих прививок.\n"
                "- `?tab=checkups`: вкладка предстоящих осмотров.\n"
                "- `?tab=completed`: вкладка пройденных прививок и осмотров.\n"
                "- `?tab=reactions`: вкладка реакций (список пройденных прививок)."
        ),
        manual_parameters=[
            openapi.Parameter(
                'month',
                openapi.IN_QUERY,
                description="Фильтр по месяцу в формате YYYY-MM (например: 2026-11)",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'date',
                openapi.IN_QUERY,
                description="Фильтр по конкретной дате в формате YYYY-MM-DD (например: 2026-11-15)",
                type=openapi.TYPE_STRING,
                required=False,
            ),
            openapi.Parameter(
                'tab',
                openapi.IN_QUERY,
                description="Фильтр по верхним вкладкам: vaccines, checkups, completed, reactions",
                type=openapi.TYPE_STRING,
                enum=['vaccines', 'checkups', 'completed', 'reactions'],
                required=False,
            ),
        ],
        responses={status.HTTP_200_OK: ChildCalendarEventSerializer(many=True)}
    )
    def get(self, request):
        profile = request.user.profile

        birth_date = getattr(profile, 'date_birth', None) or getattr(
            getattr(profile, 'child_profile', None), 'date_birth', None
        )
        if birth_date:
            generate_child_calendar_events(profile, birth_date)

        queryset = ChildCalendarEvent.objects.filter(profile=profile)

        tab = request.query_params.get('tab')
        if tab == 'vaccines':
            queryset = queryset.filter(event_type='vaccine', is_completed=False)
        elif tab == 'checkups':
            queryset = queryset.filter(event_type='checkup', is_completed=False)
        elif tab == 'completed':
            queryset = queryset.filter(is_completed=True)
        elif tab == 'reactions':
            queryset = queryset.filter(event_type='vaccine', is_completed=True)

        selected_date = request.query_params.get('date')
        if selected_date:
            queryset = queryset.filter(scheduled_date=selected_date)

        month_param = request.query_params.get('month')
        if month_param:
            try:
                year, month = map(int, month_param.split('-'))
                queryset = queryset.filter(scheduled_date__year=year, scheduled_date__month=month)
            except ValueError:
                pass

        serializer = ChildCalendarEventSerializer(queryset, many=True, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

class CompleteCalendarEventAPIView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        tags=["Здоровье ребёнка: Календарь событий"],
        operation_summary="Отметить 'Прививка пройдена' или 'Осмотр пройден'",
        operation_description=(
            "Переводит событие в статус пройденного (`is_completed=True`)[cite: 9, 13]. "
            "Для прививки тело запроса можно оставить пустым. "
            "Для осмотра можно передать `parent_comment` и прикрепить файл `file_attachment` (`multipart/form-data`)[cite: 13]."
        ),
        request_body=CompleteCheckupSerializer,
        responses={status.HTTP_200_OK: ChildCalendarEventSerializer()}
    )
    def post(self, request, event_id):
        profile = request.user.profile
        event = get_object_or_404(ChildCalendarEvent, id=event_id, profile=profile)

        if event.event_type == 'checkup':
            serializer = CompleteCheckupSerializer(data=request.data)
            if serializer.is_valid():
                if 'parent_comment' in serializer.validated_data:
                    event.parent_comment = serializer.validated_data['parent_comment']
                if 'file_attachment' in serializer.validated_data:
                    event.file_attachment = serializer.validated_data['file_attachment']
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        event.is_completed = True
        event.completed_at = date.today()
        event.save()

        return Response(
            {
                "message": "Событие успешно отмечено как пройденное.",
                "data": ChildCalendarEventSerializer(event, context={'request': request}).data
            },
            status=status.HTTP_200_OK
        )


class AddVaccineReactionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Здоровье ребёнка: Календарь событий"],
        operation_summary="Зафиксировать реакцию на пройденную прививку",
        operation_description=(
            "Добавляет описание реакции к пройденной прививке[cite: 13]. "
            "После этого цвет индикатора события меняется на `dark_green` (тёмно-зелёный)[cite: 9, 10]."
        ),
        request_body=AddVaccineReactionSerializer,
        responses={status.HTTP_200_OK: ChildCalendarEventSerializer()}
    )
    def post(self, request, event_id):
        profile = request.user.profile
        event = get_object_or_404(
            ChildCalendarEvent,
            id=event_id,
            profile=profile,
            event_type='vaccine',
            is_completed=True
        )

        serializer = AddVaccineReactionSerializer(data=request.data)
        if serializer.is_valid():
            event.reaction_text = serializer.validated_data['reaction_text']
            event.reaction_date = date.today()
            event.save()

            return Response(
                {
                    "message": "Реакция на прививку успешно зафиксирована.",
                    "data": ChildCalendarEventSerializer(event, context={'request': request}).data
                },
                status=status.HTTP_200_OK
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

def pdf_t(text: str, lang: str = "ru") -> str:
    return pdf_translator(lang, [text])(text, fallback=text)


def generate_combined_user_health_pdf_response(profile, lang: str = "ru"):
    """Build the four-section report in Russian, English or Uzbek."""
    lang = normalize_pdf_language(lang)
    report_at = now()
    collected_data = collect_all_user_health_data(profile, report_at=report_at)
    p_table = collected_data['personal_table']
    analyses = collected_data['analyses']
    report_scales_obj = get_or_update_scales_summary_report(profile, collected_data=collected_data)
    events = collected_data['chat_events']
    brief, dynamics = summary_with_chat(report_scales_obj, events)
    stats = calculate_monthly_nutrition_stats(profile, report_at)
    nutrition_report = update_nutrition_ai_report_for_profile(profile, stats) if stats else None
    diet_text = nutrition_report.diet_report if nutrition_report else None
    rec_text = nutrition_report.general_recommendations if nutrition_report else None
    medication_stats = calculate_monthly_medication_stats(profile, report_at)

    t = pdf_translator(lang, [
        *(p_table[key] for key in (
            'gender', 'age', 'height_weight', 'bmi', 'smoking', 'chronic_diseases', 'drugs', 'place_of_residence',
        )),
        *(item[key] for item in analyses for key in ('title', 'result')),
        brief, dynamics, *(row['сообщение'] for row in events),
        report_scales_obj.norms_comparison, report_scales_obj.personal_recommendations,
        diet_text, rec_text,
    ])
    full_name = p_table['full_name']
    residence = p_table['place_of_residence']
    if lang != 'ru':
        full_name = pdf_label(full_name, lang) if full_name == 'Данные не указаны' else transliterate_pdf_text(full_name)
        residence = transliterate_pdf_text(t(residence, fallback=residence))

    def paragraph(text, style):
        return Paragraph(escape(str(text)), style)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=35,
        bottomMargin=145
    )
    elements = []
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'NutrTitle', parent=styles['Heading1'], fontName=FONT_NAME_BOLD,
        fontSize=16, leading=20, textColor=colors.HexColor('#1E3A8A'), spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        'NutrSubTitle', parent=styles['Normal'], fontName=FONT_NAME,
        fontSize=8.5, leading=12, textColor=colors.HexColor('#334155'), spaceAfter=14,
    )
    section_style = ParagraphStyle(
        'NutrSection', parent=styles['Heading2'], fontName=FONT_NAME_BOLD,
        fontSize=10, leading=14, textColor=colors.HexColor('#1E3A8A'),
        spaceBefore=8, spaceAfter=4, keepWithNext=True,
    )
    cell_style = ParagraphStyle(
        'NutrCell', parent=styles['Normal'], fontName=FONT_NAME,
        fontSize=8.5, leading=11, textColor=colors.HexColor('#0F172A'),
    )
    cell_center_bold = ParagraphStyle(
        'NutrCellCenterBold', parent=cell_style, fontName=FONT_NAME_BOLD, alignment=1,
    )
    cell_right = ParagraphStyle(
        'NutrCellRight', parent=cell_style, alignment=2,
    )
    body_text_style = ParagraphStyle(
        'NutrBodyText', parent=styles['Normal'], fontName=FONT_NAME,
        fontSize=8.5, leading=11.5, textColor=colors.HexColor('#1E293B'), spaceAfter=4,
    )
    empty_style = ParagraphStyle(
        'NutrEmpty', parent=styles['Normal'], fontName=FONT_NAME_BOLD,
        fontSize=11, leading=15, textColor=colors.HexColor('#64748B'), spaceBefore=20,
    )

    subtitle_text = t("Общая сводка по здоровью пациента на основе мониторинга в приложении MEDAVATAR")

    # --------------------------------------------------------------------------
    # РАЗДЕЛ 1: ОБЩЕЕ СОСТОЯНИЕ ЗДОРОВЬЯ
    # --------------------------------------------------------------------------
    elements.append(paragraph(t("Общее состояние здоровья"), title_style))
    elements.append(paragraph(subtitle_text, subtitle_style))
    elements.append(paragraph(t("Персональные данные"), section_style))

    table1_data = [
        [paragraph(t("Имя Фамилия Отчество"), cell_style), paragraph(full_name, cell_style)],
        [paragraph(t("Пол"), cell_style), paragraph(t(p_table["gender"]), cell_style)],
        [paragraph(t("Возраст"), cell_style), paragraph(t(p_table['age'], fallback=p_table['age'].split()[0]), cell_style)],
        [paragraph(t("Рост / Вес"), cell_style), paragraph(t(p_table['height_weight'], fallback=p_table['height_weight'].replace(' см', ' cm').replace(' кг', ' kg')), cell_style)],
    ]
    t1 = Table(table1_data, colWidths=[240, 275])
    t1.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#94A3B8')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    elements.append(t1)
    elements.append(Spacer(1, 10))

    table2_data = [
        [paragraph(t("ИМТ"), cell_style), paragraph(t(p_table['bmi'], fallback=p_table['bmi'].partition(' — ')[0]), cell_style)],
        [paragraph(t("Индекс курения"), cell_style), paragraph(t(p_table["smoking"]), cell_style)],
        [paragraph(t("Хронические неинфекционные заболевания"), cell_style), paragraph(t(p_table["chronic_diseases"]), cell_style)],
        [paragraph(t("Приём лекарств"), cell_style), paragraph(t(p_table["drugs"]), cell_style)],
        [paragraph(t("Группа крови и резус-фактор"), cell_style), paragraph(t(p_table['blood_group'], fallback=p_table['blood_group']), cell_style)],
        [paragraph(t("Место проживания"), cell_style), paragraph(residence, cell_style)],
    ]
    t2 = Table(table2_data, colWidths=[240, 275])
    t2.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#94A3B8')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    elements.append(t2)
    elements.append(Spacer(1, 12))

    elements.append(paragraph(t("Пройденные анализы"), section_style))
    analyses_rows = [
        [paragraph(t(item["title"]), cell_style), paragraph(t(item["result"]), cell_style)]
        for item in analyses
    ]
    if not analyses_rows:
        analyses_rows.append([
            paragraph(t("Анализы не добавлены"), cell_style),
            paragraph(t("В разделе «Анализы» отсутствуют загруженные данные"), cell_style)
        ])

    t3 = Table(analyses_rows, colWidths=[180, 335], splitByRow=1)
    t3.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#94A3B8')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    elements.append(t3)

    # --------------------------------------------------------------------------
    # РАЗДЕЛ 2: СВОДКА СОСТОЯНИЯ ЗДОРОВЬЯ НА ОСНОВЕ ВСЕХ ШКАЛ
    # --------------------------------------------------------------------------
    elements.append(PageBreak())
    elements.append(paragraph(t("Сводка состояния здоровья на основе всех шкал"), title_style))
    elements.append(paragraph(subtitle_text, subtitle_style))

    elements.append(paragraph(t("Краткий отчет по здоровью"), section_style))
    elements.append(paragraph(t(brief or "Данные не указаны"), body_text_style))

    elements.append(paragraph(t("Анализ динамики здоровья"), section_style))
    if dynamics or not events:
        elements.append(paragraph(t(dynamics or "Данные не указаны"), body_text_style))
    if events:
        elements.append(paragraph(t('По сообщениям пользователя за последние 30 дней'), section_style))
        for event in events:
            text = event['сообщение']
            line = f"{t('Сообщение')} {event['дата_сообщения']} — «{t(text, fallback=text)}»"
            if event['начало_симптомов']:
                onset, _, part = event['начало_симптомов'].partition(' ')
                when = f'{onset} {t(part)}'.strip()
                separator = ' ' if text.endswith(('?', '!')) else '. '
                line += f"{separator}{t('Начало симптомов со слов пользователя')} — {when}."
            elements.append(paragraph(line, body_text_style))

    elements.append(paragraph(t("Сравнение с нормами по возрасту и полу"), section_style))
    elements.append(paragraph(t(report_scales_obj.norms_comparison or "Данные не указаны"), body_text_style))

    elements.append(paragraph(t("Краткие персональные рекомендации"), section_style))
    elements.append(paragraph(t(report_scales_obj.personal_recommendations or "Данные не указаны"), body_text_style))

    # --------------------------------------------------------------------------
    # РАЗДЕЛ 3: РЕЖИМ ПИТАНИЯ (Правки 2, 4, 5, 7, 8)
    # --------------------------------------------------------------------------
    elements.append(PageBreak())
    elements.append(paragraph(t("Режим питания (последний месяц)"), title_style))
    elements.append(paragraph(subtitle_text, subtitle_style))

    if not stats:
        elements.append(paragraph(t("Данные о питании за выбранный период отсутствуют"), empty_style))
    else:
        dates = stats['dates_list']
        percentages = stats['percentages_list']
        daily_calories = stats['daily_calories']
        elements.append(paragraph(t("График выполнения нормы питания"), section_style))
        elements.append(build_medication_chart(dates, percentages, allow_over_100=True, recorded_dates=daily_calories))
        entries = []
        missing_goal = False
        for day, percentage in zip(dates, percentages):
            if day not in daily_calories:
                continue
            kcal = f"{daily_calories[day]:g}"
            if lang != 'en':
                kcal = kcal.replace('.', ',')
            entry = f"{day:%d.%m} — {t('{value} ккал', value=kcal)}"
            if percentage is None:
                missing_goal = True
            else:
                pct = f'{percentage:.1f}'.removesuffix('.0')
                entry += f" ({pct if lang == 'en' else pct.replace('.', ',')}%)"
            entries.append(entry)
        elements.append(paragraph(' · '.join(entries), body_text_style))
        if missing_goal:
            elements.append(paragraph(t('Оранжевые отметки — записи без сохранённой цели на эту дату'), body_text_style))
        elements.append(paragraph(t("Статистика"), section_style))
        avg = stats["averages"]
        meal_value = str(avg['meals_per_day'])
        if lang != 'en':
            meal_value = meal_value.replace('.', ',')
        meals_str = t('{value} раза в день', value=meal_value)
        water_str = f"{avg['water_liters']:.2f}".replace('.', ',' if lang in ('ru', 'uz') else '.')
        water_str += ' л' if lang == 'ru' else ' L'

        table_data = [
            [paragraph(t("Частота приёмов пищи"), cell_style), "", paragraph(meals_str, cell_style), ""],
            [paragraph(t("Средняя пищевая ценность в день"), cell_center_bold), "", "", ""],
            [
                paragraph(t("Калории"), cell_style), paragraph(t('{value} ккал', value=avg['calories']), cell_right),
                paragraph(t("Потребление воды"), cell_style), paragraph(water_str, cell_right),
            ],
            [
                paragraph(t("Углеводы"), cell_style), paragraph(t('{value} г', value=avg['carbs']), cell_right),
                paragraph(t("Белки"), cell_style), paragraph(t('{value} г', value=avg['proteins']), cell_right),
            ],
            [
                paragraph(t("Клетчатка"), cell_style), paragraph(t('{value} г', value=avg['fiber']), cell_right),
                paragraph(t("Жиры"), cell_style), paragraph(t('{value} г', value=avg['fats']), cell_right),
            ],
        ]

        stats_table = Table(table_data, colWidths=[140, 117.5, 140, 117.5])
        stats_table.setStyle(TableStyle([
            ('SPAN', (0, 0), (1, 0)), ('SPAN', (2, 0), (3, 0)), ('SPAN', (0, 1), (3, 1)),
            ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#94A3B8')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ]))
        elements.append(stats_table)
        diet_fallback = t(
            'За выбранный период средняя калорийность рациона составила {value} ккал в день.',
            value=avg['calories'],
        )
        rec_fallback = t(
            'Сохранять регулярный режим питания, равномерно распределять приёмы пищи в течение дня и контролировать количество воды.'
        )

        elements.append(paragraph(t("Отчёт о вредности/полезности рациона"), section_style))
        water_summary = f"{t('Среднее потребление воды за день')} — {water_str}."
        diet_summary = t(diet_text, fallback=diet_fallback) if diet_text else diet_fallback
        elements.append(paragraph(f'{diet_summary} {water_summary}', body_text_style))

        elements.append(paragraph(t("Общие рекомендации"), section_style))
        elements.append(paragraph(t(rec_text, fallback=rec_fallback) if rec_text else rec_fallback, body_text_style))

    # --------------------------------------------------------------------------
    # РАЗДЕЛ 4: РЕЖИМ ПРИЁМА ЛЕКАРСТВ (Правки 1 и 7)
    # --------------------------------------------------------------------------
    elements.append(PageBreak())
    elements.append(paragraph(t("Режим приёма лекарств (последний месяц)"), title_style))
    elements.append(paragraph(subtitle_text, subtitle_style))

    if medication_stats is None:
        elements.append(paragraph(t("Данные о приёме лекарств отсутствуют"), empty_style))
    else:
        dates_list = medication_stats['dates_list']
        percentages_list = medication_stats['percentages_list']
        total_planned = medication_stats['total_planned']
        total_taken = medication_stats['total_taken']
        missed_days_count = medication_stats['missed_days_count']

        missed_intakes = max(total_planned - total_taken, 0)
        if total_planned > 0:
            regularity_pct = round((total_taken / total_planned) * 100, 1)
            if regularity_pct == int(regularity_pct):
                regularity_pct = int(regularity_pct)
            score_10 = round(regularity_pct / 10)
            score_label = (
                "высокая регулярность" if score_10 >= 8
                else ("средняя регулярность" if score_10 >= 5 else "низкая регулярность")
            )
            regularity_value = str(regularity_pct)
            if lang != 'en':
                regularity_value = regularity_value.replace('.', ',')
            regularity_str = f'{regularity_value}%'
            score_str = t('{value} из 10 — {label}', value=score_10, label=t(score_label))
        else:
            regularity_str = "—"
            score_str = t("Нет приёмов, время которых уже наступило")

        misses_str = t(
            '{missed} из {total} запланированных приёмов ({days} дн.)',
            missed=missed_intakes, total=total_planned, days=missed_days_count,
        )

        elements.append(paragraph(t("График приема лекарств"), section_style))
        elements.append(build_medication_chart(dates_list, percentages_list, allow_over_100=False))
        elements.append(Spacer(1, 15))

        elements.append(paragraph(t("Статистика"), section_style))
        stats_data = [
            [paragraph(t("Пропуски"), cell_style), paragraph(misses_str, cell_style)],
            [paragraph(t("Регулярность"), cell_style), paragraph(regularity_str, cell_style)],
            [paragraph(t("Оценка соблюдения режима"), cell_style), paragraph(score_str, cell_style)],
        ]
        stats_table = Table(stats_data, colWidths=[260, 255])
        stats_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.7, colors.HexColor('#94A3B8')),
            ('TOPPADDING', (0, 0), (-1, -1), 7), ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ('LEFTPADDING', (0, 0), (-1, -1), 8), ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ]))
        elements.append(stats_table)

    doc.build(elements, canvasmaker=partial(MedAvatarNumberedCanvas, report_language=lang))
    pdf_bytes = buffer.getvalue()
    buffer.seek(0)

    filename = f"medavatar_report_{profile.id}_{date.today().strftime('%Y%m%d')}.pdf"
    send_pdf_to_messengers_async(profile, pdf_bytes, filename, caption=t("📄 Ваш общий PDF-отчёт MED AVATAR"))

    return FileResponse(
        buffer, as_attachment=True, filename=filename, content_type='application/pdf',
        headers={'Content-Language': lang, 'Vary': 'Accept-Language'},
    )
# ПРАВКА 8: Все вьюшки взрослого отчёта теперь отдают единый 4-раздельный PDF-файл


def _get_request_lang(request) -> str:
    return normalize_pdf_language(request.query_params.get('lang') or request.headers.get('Accept-Language'))


class DownloadMedicationRegimePDFAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        return generate_combined_user_health_pdf_response(request.user.profile, lang=_get_request_lang(request))


class DownloadNutritionRegimePDFAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        return generate_combined_user_health_pdf_response(request.user.profile, lang=_get_request_lang(request))


class DownloadGeneralHealthPersonalPDFAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        return generate_combined_user_health_pdf_response(request.user.profile, lang=_get_request_lang(request))


class DownloadHealthScalesSummaryPDFAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        return generate_combined_user_health_pdf_response(request.user.profile, lang=_get_request_lang(request))
from .models import DoctorProfile, Consultation, ConsultationMessage,DoctorWithdrawal
from .serializers import (
    DoctorCabinetSerializer,
    DoctorProfileUpdateSerializer,
    DoctorOnlineToggleSerializer,
    DoctorConsultationQueueSerializer,
    ConsultationMessageSerializer,
    CompleteConsultationSerializer,
    DoctorWithdrawCreateSerializer,
    DoctorWithdrawalListSerializer,
    DoctorWithdrawalDetailSerializer,
    ClientCreateConsultationSerializer,
    ClientConsultationPaymentResponseSerializer,
    ClientCallResponseSerializer,
    ClientReviewConsultationSerializer,
    ConsultationMessageSerializer,
    DoctorReviewItemSerializer
)
from .doctor_search import match_online_doctor_with_ai
# Обязательный параметр telegram_id для Swagger
DOCTOR_SWAGGER_PARAMS = [
    openapi.Parameter(
        'telegram_id',
        openapi.IN_QUERY,
        type=openapi.TYPE_INTEGER,
        required=True,
        description="Telegram ID врача (обязательно)"
    ),
]


def get_current_doctor(request) -> DoctorProfile:
    """
    Находит активного врача строго по telegram_id (из query_params, заголовка X-Doctor-Telegram-Id или body).
    """
    tg_id = (
        request.query_params.get('telegram_id')
        or request.headers.get('X-Doctor-Telegram-Id')
        or request.data.get('telegram_id')
    )
    if not tg_id:
        return None

    try:
        return DoctorProfile.objects.filter(telegram_id=tg_id, is_active=True).first()
    except (ValueError, TypeError):
        return None


# ==============================================================================
# 1. КАБИНЕТ ВРАЧА (ПРОФИЛЬ + ИЗМЕНЕНИЕ ОПИСАНИЯ И ЦЕНЫ)
# ==============================================================================

class DoctorCabinetAPIView(APIView):
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Получить профиль врача ('Мой кабинет')",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: DoctorCabinetSerializer()}
    )
    def get(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = DoctorCabinetSerializer(doctor, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Изменить описание 'Коротко о себе' и цену консультации",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        request_body=DoctorProfileUpdateSerializer,
        responses={status.HTTP_200_OK: DoctorCabinetSerializer()}
    )
    def patch(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = DoctorProfileUpdateSerializer(doctor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        return Response(
            DoctorCabinetSerializer(doctor, context={'request': request}).data,
            status=status.HTTP_200_OK
        )





# ==============================================================================
# 3. ПЕРЕКЛЮЧАТЕЛЬ ONLINE / OFFLINE И СПИСОК ЗАЯВОК ВРАЧА
# ==============================================================================

class DoctorShiftToggleAPIView(APIView):
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Переключить статус врача Online / Offline",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        request_body=DoctorOnlineToggleSerializer,
        responses={
            status.HTTP_200_OK: "Статус успешно изменен",
            status.HTTP_400_BAD_REQUEST: "Не заполнены обязательные данные профиля для выхода в Online"
        }
    )
    def post(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = DoctorOnlineToggleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        want_online = serializer.validated_data['is_online']

        # Не даём включить Online, пока не заполнены обязательные поля профиля
        if want_online and not doctor.is_cabinet_ready:
            missing_fields = []
            if not (doctor.short_description and doctor.short_description.strip()):
                missing_fields.append("«Коротко о себе»")
            if not doctor.consultation_price or doctor.consultation_price <= 0:
                missing_fields.append("«Стоимость консультации» (должна быть больше 0)")

            return Response(
                {
                    "error": f"Чтобы выйти в Online, заполните: {', '.join(missing_fields)}.",
                    "missing_fields": missing_fields,
                    "is_online": False,
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        doctor.is_online = want_online
        doctor.save(update_fields=['is_online'])

        status_label = "Online" if doctor.is_online else "Offline"
        return Response({
            "is_online": doctor.is_online,
            "status_label": status_label,
            "message": (
                "Начало работы. Ожидайте, как только к вам обратится клиент, мы вам сообщим!"
                if doctor.is_online
                else "Вы перешли в режим Offline. Новые заявки не назначаются."
            )
        }, status=status.HTTP_200_OK)


class DoctorConsultationsListAPIView(APIView):
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Получить список заявок врача (активные и завершенные)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: "Списки заявок"}
    )
    def get(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        qs = Consultation.objects.filter(doctor=doctor).select_related('client').prefetch_related('messages')
        active_qs = qs.filter(status='active')
        completed_qs = qs.filter(status='completed')

        return Response({
            "is_online": doctor.is_online,
            "active_consultations": DoctorConsultationQueueSerializer(
                active_qs, many=True, context={'request': request}
            ).data,
            "completed_consultations": DoctorConsultationQueueSerializer(
                completed_qs, many=True, context={'request': request}
            ).data,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 4. ЧАТ КОНСУЛЬТАЦИИ, ПРЕДЛОЖЕНИЕ ЗВОНКА И ЗАВЕРШЕНИЕ СЕССИИ
# ==============================================================================

class DoctorConsultationChatAPIView(APIView):
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Открыть чат консультации (получить сообщения и таймер)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: "Данные чата, таймер 30 минут и список сообщений"}
    )
    def get(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        consultation = get_object_or_404(Consultation, id=consultation_id, doctor=doctor)
        if consultation.status in ('waiting_payment', 'payment_processing') or (
            consultation.status == 'active' and not consultation.is_paid
        ):
            return Response({'code': 'payment_required'}, status=status.HTTP_409_CONFLICT)
        consultation.messages.filter(sender_role='client', is_read=False).update(is_read=True)

        client_parts = [p for p in (consultation.client.lastname, consultation.client.name, consultation.client.middle_name) if p]
        client_name = " ".join(client_parts) if client_parts else f"Пациент #{consultation.client.id}"

        initial_file_url = (
            request.build_absolute_uri(consultation.initial_file.url)
            if consultation.initial_file else None
        )

        return Response({
            "consultation_id": consultation.id,
            "status": consultation.status,
            "is_chat_active": consultation.status == 'active',
            # Таймер консультации (запускается после первого действия врача)
            "timer_started": consultation.timer_started_at is not None,
            "timer_started_at": consultation.timer_started_at,
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
            # Статус звонка и комната LiveKit
            "call_offered": consultation.call_offered,
            "call_status": consultation.call_status,
            "room_name": consultation.room_name,
            # Данные участников и первичной жалобы клиента
            "doctor_specialization": doctor.specialization,
            "doctor_full_name": doctor.full_name,
            "client_full_name": client_name,
            "initial_complaint": consultation.initial_complaint,
            "initial_file": initial_file_url,
            "messages": ConsultationMessageSerializer(
                consultation.messages.all(), many=True, context={'request': request}
            ).data
        }, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Отправить сообщение в чат пациенту (запускает таймер при первом ответе)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS + [
            openapi.Parameter('text', openapi.IN_FORM, type=openapi.TYPE_STRING, required=False, description="Текст сообщения"),
            openapi.Parameter('file_attachment', openapi.IN_FORM, type=openapi.TYPE_FILE, required=False, description="Прикрепленный файл"),
        ],
        responses={status.HTTP_201_CREATED: ConsultationMessageSerializer()}
    )
    def post(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        consultation = get_object_or_404(Consultation, id=consultation_id, doctor=doctor)

        if consultation.status != 'active':
            return Response(
                {"error": "Сессия завершена или еще не оплачена. Отправка сообщений заблокирована."},
                status=status.HTTP_400_BAD_REQUEST
            )

        text = (request.data.get('text') or '').strip()
        file_obj = request.FILES.get('file_attachment')

        if not text and not file_obj:
            return Response(
                {"error": "Введите текст сообщения или прикрепите файл."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # По ТЗ: Таймер 30 минут запускается сразу после первого действия/ответа со стороны врача!
        consultation.start_timer_if_needed()

        msg = ConsultationMessage.objects.create(
            consultation=consultation,
            sender_role='doctor',
            text=text,
            file_attachment=file_obj
        )

        return Response({
            "message_data": ConsultationMessageSerializer(msg, context={'request': request}).data,
            "timer_started_at": consultation.timer_started_at,
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
        }, status=status.HTTP_201_CREATED)


class DoctorOfferCallAPIView(APIView):
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Нажать кнопку 'Предложить звонок' (возвращает LiveKit токен врача)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: "Предложение звонка отправлено + токен LiveKit"}
    )
    def post(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        consultation = get_object_or_404(Consultation, id=consultation_id, doctor=doctor)
        if consultation.status != 'active':
            return Response(
                {"error": "Консультация не активна."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Запускаем 30-минутный таймер при первом действии врача
        consultation.start_timer_if_needed()

        consultation.call_offered = True
        consultation.call_status = 'offered'
        consultation.save(update_fields=['call_offered', 'call_status'])

        ConsultationMessage.objects.create(
            consultation=consultation,
            sender_role='system',
            text=f"{doctor.full_name} предлагает вам: Аудио звонок"
        )

        # Генерируем LiveKit токен для врача
        lk_token = generate_livekit_token(
            room_name=consultation.room_name,
            identity=f"doctor_{doctor.id}",
            participant_name=doctor.full_name
        )

        return Response({
            "message": "Предложение перейти на аудиозвонок отправлено пациенту.",
            "room_name": consultation.room_name,
            "livekit_ws_url":LIVEKIT_URL,
            "livekit_token": lk_token,
            "call_offered": True,
            "call_status": consultation.call_status,
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
        }, status=status.HTTP_200_OK)

class DoctorCompleteConsultationAPIView(APIView):
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Завершить сессию и отправить заключение пациенту",
        manual_parameters=DOCTOR_SWAGGER_PARAMS + [
            openapi.Parameter(
                'doctor_conclusion', openapi.IN_FORM, type=openapi.TYPE_STRING, required=False,
                description="Заключение врача"
            ),
            openapi.Parameter(
                'conclusion_file', openapi.IN_FORM, type=openapi.TYPE_FILE, required=False,
                description="Файл с заключением (при необходимости)"
            ),
            openapi.Parameter(
                'needs_in_person_visit', openapi.IN_FORM, type=openapi.TYPE_BOOLEAN, required=False,
                description="Требуется ли очная встреча с врачом? (true / false)"
            ),
        ],
        responses={status.HTTP_200_OK: "Сессия успешно завершена"}
    )
    def post(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        consultation = get_object_or_404(Consultation, id=consultation_id, doctor=doctor)

        if consultation.status == 'completed':
            return Response(
                {"error": "Эта консультация уже была завершена ранее."},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = CompleteConsultationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v_data = serializer.validated_data

        final_conclusion = (v_data.get('doctor_conclusion') or '').strip()
        file_obj = request.FILES.get('conclusion_file')

        if not final_conclusion and not file_obj:
            return Response(
                {"error": "Заполните заключение врача или прикрепите файл с заключением."},
                status=status.HTTP_400_BAD_REQUEST
            )

        consultation.doctor_conclusion = final_conclusion
        if file_obj:
            consultation.conclusion_file = file_obj
        consultation.needs_in_person_visit = v_data.get('needs_in_person_visit', False)
        consultation.status = 'completed'
        consultation.completed_at = timezone.now()
        consultation.save()

        earning = consultation.doctor_earning or doctor.doctor_payout
        doctor.balance += earning
        doctor.total_earned += earning
        doctor.save(update_fields=['balance', 'total_earned'])

        return Response({
            "message": "Сессия успешно завершена, результат отправлен пациенту.",
            "consultation_id": consultation.id,
            "status": consultation.status,
            "doctor_conclusion": consultation.doctor_conclusion,
            "needs_in_person_visit": consultation.needs_in_person_visit,
            "earned_from_consultation": earning,
            "new_doctor_balance": doctor.balance,
        }, status=status.HTTP_200_OK)



class DoctorWithdrawalAPIView(APIView):
    """
    GET: Получить доступный баланс врача и список 'История вывода средств'.
    POST: Оформить вывод средств (Сумма вывода, Номер карты, ФИО держателя карты).
    """
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Вывод средств"],
        operation_summary="Получить доступный баланс и историю вывода средств",
        operation_description=(
            "Возвращает `available_balance` врача (для плашки 'Доступный баланс') "
            "и список всех операций по выводу средств (`withdrawals`: маска карты **** 4242, сумма, дата)."
        ),
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: DoctorWithdrawalListSerializer(many=True)}
    )
    def get(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        withdrawals = doctor.withdrawals.all()
        return Response({
            "available_balance": doctor.balance,
            "withdrawals": DoctorWithdrawalListSerializer(withdrawals, many=True).data
        }, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        tags=["Врач: Вывод средств"],
        operation_summary="Вывести средства на банковскую карту (тестовый режим)",
        operation_description=(
            "Принимает `amount` (Сумма вывода), `card_number` (Номер карты) и `cardholder_name` (ФИО держателя карты). "
            "Проверяет достаточность средств на балансе, списывает сумму и создаёт транзакцию в истории со статусом 'Одобрено'."
        ),
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        request_body=DoctorWithdrawCreateSerializer,
        responses={status.HTTP_201_CREATED: DoctorWithdrawalDetailSerializer()}
    )
    def post(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = DoctorWithdrawCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        amount = serializer.validated_data['amount']
        card_number = serializer.validated_data['card_number']
        cardholder_name = serializer.validated_data['cardholder_name'].strip()

        if doctor.balance <= 0 or amount > doctor.balance:
            return Response(
                {"error": f"Недостаточно средств на балансе. Доступный баланс: {doctor.balance} ₽"},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            doctor.balance -= amount
            doctor.save(update_fields=['balance'])

            withdrawal = DoctorWithdrawal.objects.create(
                doctor=doctor,
                amount=amount,
                card_number=card_number,
                cardholder_name=cardholder_name,
                status='approved'
            )

        return Response({
            "message": "Средства успешно выведены.",
            "available_balance": doctor.balance,
            "transaction": DoctorWithdrawalDetailSerializer(withdrawal).data
        }, status=status.HTTP_201_CREATED)


class DoctorWithdrawalDetailAPIView(APIView):
    """
    GET: Экран 'Детали транзакции' (подробная информация о конкретной операции вывода средств).
    """
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Вывод средств"],
        operation_summary="Получить детали конкретной транзакции вывода средств",
        operation_description=(
            "Возвращает подробную информацию об операции: Получатель (`cardholder_name`), "
            "Номер банковской карты (`full_masked_card`), Сумма вывода (`amount_display`), "
            "Статус операции (`status_display`: Одобрено / В обработке / Отклонено) и Дата операции (`date_display`)."
        ),
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: DoctorWithdrawalDetailSerializer()}
    )
    def get(self, request, withdrawal_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        withdrawal = get_object_or_404(DoctorWithdrawal, id=withdrawal_id, doctor=doctor)
        return Response(
            DoctorWithdrawalDetailSerializer(withdrawal).data,
            status=status.HTTP_200_OK
        )

#CLIENT
class ClientCreateAndMatchConsultationAPIView(APIView):
    """
    POST: Клиент описывает проблему и прикрепляет файл (фото/документ/анализ).
    ИИ ищет подходящего врача со статусом Online.
    - Если врач найден: создаёт заявку в статусе 'waiting_payment' и возвращает данные для экрана оплаты.
    - Если врач не найден: возвращает экран 'Врач не найден'.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Описать проблему и подобрать врача через ИИ",
        operation_description=(
            "Принимает описание проблемы (`complaint`) и необязательный файл (`file_attachment`). "
            "ИИ анализирует жалобу, профиль клиента и подбирает подходящего врача среди врачей со статусом Online.\n\n"
            "- Если врач найден, сохраните `consultation_id` и откройте экран оплаты (next_action=pay). "
            "При нажатии «Оплатить» вызовите POST /api/client/consultations/{consultation_id}/pay.\n"
            "- Если подходящего врача онлайн нет: возвращает `doctor_found: false` и текст для экрана 'Врач не найден'."
        ),
        manual_parameters=[
            openapi.Parameter(
                'complaint', openapi.IN_FORM, type=openapi.TYPE_STRING, required=True,
                description="Кратко опишите свою проблему (Что вас беспокоит?)"
            ),
            openapi.Parameter(
                'file_attachment', openapi.IN_FORM, type=openapi.TYPE_FILE, required=False,
                description="Прикрепить файл (фотография, документ, результат анализа)"
            ),
        ],
        responses={
            status.HTTP_201_CREATED: "Врач успешно подобран (переход к оплате)",
            status.HTTP_200_OK: "Врач не найден (экран 'Подходящий врач сейчас не найден')",
            status.HTTP_503_SERVICE_UNAVAILABLE: "Сервис подбора врача временно недоступен",
        }
    )
    @translate_api_response(fields=['doctor.full_name','doctor.specialization'])
    def post(self, request):
        profile = request.user.profile
        serializer = ClientCreateConsultationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        complaint = serializer.validated_data['complaint'].strip()
        file_obj = request.FILES.get('file_attachment')
        filename = file_obj.name if file_obj else None

        # ИИ подбирает подходящего врача среди тех, кто сейчас Online
        matched_doctor = match_online_doctor_with_ai(
            profile=profile,
            complaint_text=complaint,
            filename=filename,
            file_obj=file_obj
        )


        # Экран "Врач не найден" (по ТЗ со скрина 3)
        if not matched_doctor:
            return Response({
                "doctor_found": False,
                "title": "Подходящий врач сейчас не найден",
                "message": "Среди врачей, находящихся онлайн, сейчас нет подходящего специалиста."
            }, status=status.HTTP_200_OK)

        # Создаем консультацию в ожидании оплаты
        consultation = Consultation.objects.create(
            client=profile,
            doctor=matched_doctor,
            status='waiting_payment',
            initial_complaint=complaint,
            initial_file=file_obj,
            price_for_client=matched_doctor.consultation_price,
            commission_percent=matched_doctor.service_commission_percent,
            doctor_earning=matched_doctor.doctor_payout,
            is_paid=False,
        )

        doctor_photo_url = (
            request.build_absolute_uri(matched_doctor.photo.url)
            if matched_doctor.photo else None
        )
        reviews_count = Consultation.objects.filter(
            doctor=matched_doctor,
            rating__isnull=False
        ).count()

        # Данные для Экрана 4 ("Оплата консультации")
        return Response({
            "doctor_found": True,
            "consultation_id": consultation.id,
            "status": consultation.status,
            "is_paid": False,
            "next_action": "pay",
            "duration_minutes": consultation.duration_minutes,
            "duration_display": f"{consultation.duration_minutes} мин",
            "price": consultation.price_for_client,
            "price_display": f"{consultation.price_for_client:,}".replace(",", " ") + " ₽",
            "payment_Screen_notice": "Врач найден. После успешной оплаты откроется чат со специалистом.",
            "doctor": {
                "id": matched_doctor.id,
                "full_name": matched_doctor.full_name,
                "specialization": matched_doctor.specialization,
                "photo": doctor_photo_url,
                "rating": matched_doctor.rating,
                "reviews_count": reviews_count,
                "experience_display": matched_doctor.experience_display,
            }
        }, status=status.HTTP_201_CREATED)

class ClientDoctorReviewsAPIView(APIView):
    """
    GET: Список отзывов конкретного врача для ссылки «Читать отзывы» на экране «Врач найден» (до оплаты).
    Отдаёт только оценку, дату и комментарий, без деталей консультации.
    """
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Получить рейтинг и отзывы врача (ссылка «Читать отзывы»)",
        responses={status.HTTP_200_OK: DoctorReviewItemSerializer(many=True)}
    )
    def get(self, request, doctor_id):
        doctor = get_object_or_404(DoctorProfile, id=doctor_id, is_active=True)

        reviews_qs = Consultation.objects.filter(
            doctor=doctor,
            rating__isnull=False
        ).order_by('-completed_at', '-id')

        return Response({
            "doctor_id": doctor.id,
            "full_name": doctor.full_name,
            "specialization": doctor.specialization,
            "rating": doctor.rating,
            "reviews_count": reviews_qs.count(),
            "reviews": DoctorReviewItemSerializer(reviews_qs, many=True).data,
        }, status=status.HTTP_200_OK)


class DoctorOwnReviewsAPIView(APIView):
    """
    GET: Просмотр собственного рейтинга и отзывов в личном кабинете врача.
    """
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Получить свой рейтинг и список отзывов (Кабинет врача)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: DoctorReviewItemSerializer(many=True)}
    )
    def get(self, request):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        reviews_qs = Consultation.objects.filter(
            doctor=doctor,
            rating__isnull=False
        ).order_by('-completed_at', '-id')

        return Response({
            "rating": doctor.rating,
            "reviews_count": reviews_qs.count(),
            "reviews": DoctorReviewItemSerializer(reviews_qs, many=True).data,
        }, status=status.HTTP_200_OK)
# ==============================================================================
# 2. ЭКРАН 4: ОПЛАТА КОНСУЛЬТАЦИИ
# ==============================================================================

CONSULTATION_ID_SWAGGER_PARAM = openapi.Parameter(
    'consultation_id', openapi.IN_PATH, type=openapi.TYPE_INTEGER, required=True,
    description='ID консультации из ответа `POST /api/client/consultations/create`.',
)


def consultation_payment_data(consultation, payment):
    state = payment.status if payment else None
    link = payment.confirmation_url if state == 'pending' else ''
    if consultation.is_paid and consultation.status == 'active':
        action, message = 'open_chat', 'Оплата прошла успешно. Чат со специалистом открыт.'
    elif consultation.status in ('completed', 'cancelled') or state == 'refunded':
        action, message = 'new_consultation', 'Консультация закрыта. Можно создать новую заявку.'
    elif consultation.status == 'payment_processing' or (state == 'pending' and not link):
        action, message = 'check_payment', 'Проверяем оплату.'
    elif link:
        action, message = 'open_payment', 'Откройте ЮKassa для оплаты консультации.'
    else:
        action = 'pay'
        message = 'Оплата отменена. Можно повторить.' if state == 'canceled' else 'Ожидается оплата.'
    return {
        'message': message, 'next_action': action, 'is_chat_active': action == 'open_chat',
        'consultation_id': consultation.pk, 'status': consultation.status, 'is_paid': consultation.is_paid,
        'doctor': {'id': consultation.doctor_id, 'full_name': consultation.doctor.full_name,
                   'specialization': consultation.doctor.specialization},
        'room_name': consultation.room_name if action == 'open_chat' else None,
        'payment_id': str(payment.pk) if payment else None, 'payment_status': state,
        'confirmation_url': link if action == 'open_payment' else '',
        'price': int(payment.amount) if payment else consultation.price_for_client,
        'test_mode': payment.test_mode if payment else None,
    }


class ClientPayConsultationAPIView(APIView):
    """Create a YooKassa checkout and return the verified consultation payment status."""

    permission_classes = [IsAuthenticated]

    def _consultation(self, request, consultation_id):
        return get_object_or_404(Consultation.objects.select_related('doctor'), pk=consultation_id, client__username=request.user)

    def _response(self, consultation, payment=None, *, created=False):
        return Response(consultation_payment_data(consultation, payment), status=201 if created else 200)

    def _replace_doctor(self, request, consultation):
        replacement = match_online_doctor_with_ai(
            profile=consultation.client, complaint_text=consultation.initial_complaint,
            filename=consultation.initial_file.name if consultation.initial_file else None,
            file_obj=consultation.initial_file or None, exclude_doctor_ids=[consultation.doctor_id],
        )
        with transaction.atomic():
            current = Consultation.objects.select_for_update().get(pk=consultation.pk)
            if current.status != 'waiting_payment' or current.payments.filter(status__in=OPEN_STATUSES).exists():
                return None
            if current.doctor_id != consultation.doctor_id:
                replacement = current.doctor
            elif replacement:
                current.doctor = replacement
                current.price_for_client = replacement.consultation_price
                current.commission_percent = replacement.service_commission_percent
                current.doctor_earning = replacement.doctor_payout
                current.save(update_fields=['doctor', 'price_for_client', 'commission_percent', 'doctor_earning'])
            else:
                current.status = 'cancelled'
                current.save(update_fields=['status'])
                return Response({
                    'doctor_found': False, 'doctor_replaced': False,
                    'next_action': 'new_consultation',
                    'title': 'Подходящий врач сейчас не найден',
                    'message': 'Выбранный врач недоступен, а других подходящих специалистов онлайн сейчас нет.',
                }, status=status.HTTP_409_CONFLICT)
        return Response({
            'doctor_found': True, 'doctor_replaced': True,
            'next_action': 'pay', 'is_paid': False,
            'title': 'Выбранный врач недоступен',
            'message': 'Мы подобрали для вас другого свободного специалиста. Подтвердите оплату.',
            'consultation_id': current.pk, 'status': current.status, 'price': current.price_for_client,
            'price_display': f'{current.price_for_client:,}'.replace(',', ' ') + ' ₽',
            'doctor': {
                'id': replacement.pk, 'full_name': replacement.full_name,
                'specialization': replacement.specialization,
                'photo': request.build_absolute_uri(replacement.photo.url) if replacement.photo else None,
                'rating': replacement.rating,
                'reviews_count': replacement.doctor_consultations.filter(rating__isnull=False).count(),
            },
        }, status=status.HTTP_409_CONFLICT)

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary='Создать счёт ЮKassa за консультацию',
        operation_description=(
            'После подбора врача передайте токен клиента и {"platform":"max"} или {"platform":"telegram"}. '
            'В MAX прочитайте start_param формата consultation_<consultation_id>_<payment_id>. '
            'HTTP 201 означает создание счёта. При next_action=open_payment откройте confirmation_url, '
            'при check_payment проверьте счёт через GET. Только open_chat при is_paid=true и status=active '
            'разрешает перейти в чат.\n\n'
            'После оплаты ЮKassa вернёт пользователя на страницу фронта с `consultation_id` и `payment_id`. '
            'Для проверки используйте `GET /api/client/consultations/{consultation_id}/pay`. '
            'В тестовом и боевом режимах подходит токен аккаунта, полученный при входе через браузер, Telegram или MAX.'
        ),
        manual_parameters=[CONSULTATION_ID_SWAGGER_PARAM],
        request_body=PaymentPlatformSerializer,
        responses={
            200: openapi.Response('Текущее состояние ранее созданного счёта.', ClientConsultationPaymentResponseSerializer),
            201: openapi.Response('Создан счёт ЮKassa.', ClientConsultationPaymentResponseSerializer),
            401: 'Требуется действующий токен клиента.',
            404: 'Консультация отсутствует или принадлежит другому аккаунту.',
            409: (
                'payment_platform_conflict — открытый счёт привязан к другой платформе. '
                '`consultation_unavailable` — консультация недоступна для оплаты. '
                'При `doctor_replaced: true` покажите нового врача и обновлённую `price`, затем повторите POST '
                'после согласия клиента. При `doctor_found: false` подходящего врача сейчас нет.'
            ),
            502: '`payment_provider_error` — ошибка запроса или проверки ответа ЮKassa.',
            503: '`payment_unavailable` — оплата недоступна с текущими настройками.',
        },
    )
    def post(self, request, consultation_id):
        consultation = self._consultation(request, consultation_id)
        serializer = PaymentPlatformSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if consultation.is_paid and consultation.status == 'active':
            return self._response(consultation, consultation.payments.order_by('-created_at').first())
        if consultation.status not in ('waiting_payment', 'payment_processing'):
            return Response({
                'code': 'consultation_unavailable', 'next_action': 'new_consultation',
                'message': 'Эта консультация уже закрыта. Создайте новую заявку.',
            }, status=status.HTTP_409_CONFLICT)
        if (
            consultation.status == 'waiting_payment'
            and not consultation.payments.filter(status__in=OPEN_STATUSES).exists()
            and not doctor_can_take_consultation(consultation.doctor, consultation)
        ):
            replacement = self._replace_doctor(request, consultation)
            if replacement is not None:
                return replacement
        try:
            payment, created = checkout_consultation(consultation, **serializer.validated_data)
        except ConsultationPaymentConflict:
            consultation.refresh_from_db()
            if consultation.is_paid and consultation.status == 'active':
                return self._response(consultation, consultation.payments.order_by('-created_at').first())
            return Response({
                'code': 'consultation_unavailable',
                'message': 'Статус консультации изменился. Обновите данные перед оплатой.',
            }, status=status.HTTP_409_CONFLICT)
        except (CheckoutUnavailable, PaymentPlatformConflict, PaymentVerificationError, RequestException, ValueError) as error:
            return payment_error(error)
        consultation.refresh_from_db()
        return self._response(consultation, payment, created=created)

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary='Проверить оплату консультации',
        operation_description=(
            'После возврата из ЮKassa передайте `consultation_id` в пути и токен клиента, создавшего консультацию. '
            'Подходит токен этого аккаунта из браузера, Telegram или MAX. Бэкенд сверит открытый счёт с ЮKassa. '
            'Если средства зарезервированы и врач ещё доступен, '
            'бэкенд подтвердит списание и откроет чат. Если врач стал недоступен, бэкенд отменит резерв.\n\n'
            '- При `is_paid: true` и `status: active` откройте чат через '
            '`GET /api/client/consultations/{consultation_id}/chat`.\n'
            '- При open_payment предложите вернуться по confirmation_url, при check_payment повторите GET.\n'
            '- При pay предложите повторить POST, при new_consultation сбросьте сохранённый ID заявки.\n\n'
            'Сверка работает и без вебхука.'
        ),
        manual_parameters=[CONSULTATION_ID_SWAGGER_PARAM],
        responses={
            200: ClientConsultationPaymentResponseSerializer,
            401: 'Требуется действующий токен клиента.',
            404: 'Консультация отсутствует или принадлежит другому аккаунту.',
            502: '`payment_provider_error` — ошибка запроса или проверки ответа ЮKassa.',
            503: '`payment_unavailable` — сверка недоступна с текущими настройками.',
        },
    )
    def get(self, request, consultation_id):
        consultation = self._consultation(request, consultation_id)
        payment = consultation.payments.order_by('-created_at').first()
        if payment and payment.provider_payment_id and payment.status in OPEN_STATUSES:
            try:
                payment = refresh_consultation_payment(payment)
            except (CheckoutUnavailable, PaymentVerificationError, RequestException, ValueError) as error:
                return payment_error(error)
            consultation.refresh_from_db()
        return self._response(consultation, payment)


# ==============================================================================
# 3. ЭКРАН 5: ЧАТ КЛИЕНТА С ВРАЧОМ (СООБЩЕНИЯ, ФАЙЛЫ, ТАЙМЕР, УВЕДОМЛЕНИЕ О ЗВОНКЕ)
# ==============================================================================

class ClientConsultationChatAPIView(APIView):
    """
    GET: Получить данные экрана чата (фото, ФИО и специализация врача, таймер 30 минут,
         уведомление о входящем звонке и список сообщений). Поддерживает ?after_id= для лёгкого пуллинга.
    POST: Отправить текстовое сообщение и/или прикрепить файл в чат врачу.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Открыть чат с врачом (получить сообщения, таймер и статус звонка)",
        manual_parameters=[
            openapi.Parameter(
                'after_id', openapi.IN_QUERY, type=openapi.TYPE_INTEGER, required=False,
                description="Если передать ID последнего полученного сообщения, вернет только новые сообщения после него"
            )
        ],
        responses={200: "Данные чата для клиента",
                   409: openapi.Response("Чат закрыт. Обработайте next_action как в GET /pay.",
                                         ClientConsultationPaymentResponseSerializer)}
    )
    def get(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(
            Consultation.objects.select_related('doctor'),
            id=consultation_id,
            client=profile
        )
        if consultation.status in ('waiting_payment', 'payment_processing', 'cancelled') or (
            consultation.status == 'active' and not consultation.is_paid
        ):
            data = consultation_payment_data(consultation, consultation.payments.order_by('-created_at').first())
            data['code'] = 'consultation_unavailable' if consultation.status == 'cancelled' else 'payment_required'
            return Response(data, status=status.HTTP_409_CONFLICT)

        # Помечаем сообщения от врача и системы как прочитанные клиентом
        consultation.messages.filter(sender_role__in=['doctor', 'system'], is_read=False).update(is_read=True)

        messages_qs = consultation.messages.all()
        after_id = request.query_params.get('after_id')
        if after_id and str(after_id).isdigit():
            messages_qs = messages_qs.filter(id__gt=int(after_id))

        doctor = consultation.doctor
        doctor_photo_url = (
            request.build_absolute_uri(doctor.photo.url)
            if doctor.photo else None
        )

        # Плашка входящего звонка (Экран 6: "Иванов Иван предлагает вам: Аудио звонок [Принять] [Отклонить]")
        incoming_call_banner = None
        if consultation.status == 'active' and consultation.call_status == 'offered':
            incoming_call_banner = {
                "show_banner": True,
                "play_ringtone": True,
                "text": f"{doctor.full_name} предлагает вам: Аудио звонок",
                "doctor_full_name": doctor.full_name,
                "doctor_photo": doctor_photo_url,
            }

        return Response({
            "consultation_id": consultation.id,
            "status": consultation.status,
            "is_chat_active": consultation.status == 'active',
            # Шапка чата: Фото, специализация и ФИО врача + оставшееся время
            "doctor": {
                "id": doctor.id,
                "full_name": doctor.full_name,
                "specialization": doctor.specialization,
                "photo": doctor_photo_url,
            },
            # Таймер (запускается сразу после первого действия со стороны врача)
            "timer_started": consultation.timer_started_at is not None,
            "timer_started_at": consultation.timer_started_at,
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
            # Аудиозвонок
            "call_offered": consultation.call_offered,
            "call_status": consultation.call_status,
            "incoming_call_banner": incoming_call_banner,
            "room_name": consultation.room_name,
            # Сообщения
            "messages": ConsultationMessageSerializer(
                messages_qs, many=True, context={'request': request}
            ).data
        }, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Отправить сообщение или файл врачу в чате",
        manual_parameters=[
            openapi.Parameter('text', openapi.IN_FORM, type=openapi.TYPE_STRING, required=False, description="Текст сообщения"),
            openapi.Parameter('file_attachment', openapi.IN_FORM, type=openapi.TYPE_FILE, required=False, description="Прикрепленный файл"),
        ],
        responses={status.HTTP_201_CREATED: ConsultationMessageSerializer()}
    )
    def post(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(Consultation, id=consultation_id, client=profile)

        if consultation.status != 'active' or not consultation.is_paid:
            return Response(
                {"error": "Консультация завершена или еще не оплачена. Отправка сообщений недоступна."},
                status=status.HTTP_400_BAD_REQUEST
            )

        text = (request.data.get('text') or '').strip()
        file_obj = request.FILES.get('file_attachment')

        if not text and not file_obj:
            return Response(
                {"error": "Введите текст сообщения или прикрепите файл."},
                status=status.HTTP_400_BAD_REQUEST
            )

        msg = ConsultationMessage.objects.create(
            consultation=consultation,
            sender_role='client',
            text=text,
            file_attachment=file_obj
        )

        return Response(
            ConsultationMessageSerializer(msg, context={'request': request}).data,
            status=status.HTTP_201_CREATED
        )


# ==============================================================================
# 4. ЭКРАНЫ 6-7: ПРИНЯТЬ / ОТКЛОНИТЬ / ЗАВЕРШИТЬ АУДИОЗВОНОК
# ==============================================================================

class ClientCallActionAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Принять, отклонить или завершить аудиозвонок (возвращает LiveKit токен при принятии)",
        request_body=ClientCallResponseSerializer,
        responses={status.HTTP_200_OK: "Статус звонка обновлен"}
    )
    def post(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(
            Consultation.objects.select_related('doctor'),
            id=consultation_id,
            client=profile
        )

        if consultation.status != 'active':
            return Response({"error": "Консультация уже завершена."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ClientCallResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data['action']

        doctor = consultation.doctor
        doctor_photo_url = (
            request.build_absolute_uri(doctor.photo.url)
            if doctor.photo else None
        )

        if action == 'accept':
            consultation.call_status = 'accepted'
            consultation.call_offered = False
            consultation.save(update_fields=['call_status', 'call_offered'])

            client_parts = [p for p in (profile.lastname, profile.name) if p]
            client_name = " ".join(client_parts) if client_parts else f"Пациент #{profile.id}"

            # Генерируем LiveKit токен для клиента
            lk_token = generate_livekit_token(
                room_name=consultation.room_name,
                identity=f"client_{profile.id}",
                participant_name=client_name
            )

            return Response({
                "message": "Вызов принят. Открывается экран аудиозвонка.",
                "call_status": consultation.call_status,
                "room_name": consultation.room_name,
                "livekit_ws_url": LIVEKIT_URL,
                "livekit_token": lk_token,
                "doctor": {
                    "full_name": doctor.full_name,
                    "specialization": doctor.specialization,
                    "photo": doctor_photo_url,
                },
                "remaining_seconds": consultation.remaining_seconds,
                "remaining_time_display": consultation.remaining_time_display,
            }, status=status.HTTP_200_OK)

        elif action == 'decline':
            consultation.call_status = 'declined'
            consultation.call_offered = False
            consultation.save(update_fields=['call_status', 'call_offered'])

            ConsultationMessage.objects.create(
                consultation=consultation,
                sender_role='system',
                text="Пациент отклонил аудиозвонок."
            )

            return Response({
                "message": "Аудиозвонок отклонен. Вы остаетесь в чате.",
                "call_status": consultation.call_status,
            }, status=status.HTTP_200_OK)

        elif action == 'end':
            consultation.call_status = 'ended'
            consultation.call_offered = False
            consultation.save(update_fields=['call_status', 'call_offered'])

            return Response({
                "message": "Аудиозвонок завершен. Возврат в чат консультации.",
                "call_status": consultation.call_status,
            }, status=status.HTTP_200_OK)


# ==============================================================================
# 5. ЭКРАН 8: «КОНСУЛЬТАЦИЯ ЗАВЕРШЕНА» (ЗАКЛЮЧЕНИЕ ВРАЧА + ФАЙЛ + ОЧНЫЙ ОСМОТР)
# ==============================================================================

class ClientConsultationResultAPIView(APIView):
    """
    GET: Экран 'Консультация завершена'.
    Возвращает:
    - Текст 'Заключение врача'
    - Флаг `has_conclusion_file` и ссылку `conclusion_file_url` (если файл не загружен — кнопка скачивания отсутствует)
    - Флаг `show_in_person_button` ('Записаться на очный осмотр', если врач отметил галочку)
    """
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Получить экран 'Консультация завершена' (Заключение врача)",
        responses={status.HTTP_200_OK: "Данные заключения врача"}
    )
    def get(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(
            Consultation.objects.select_related('doctor'),
            id=consultation_id,
            client=profile
        )

        has_file = bool(consultation.conclusion_file)
        file_url = (
            request.build_absolute_uri(consultation.conclusion_file.url)
            if has_file else None
        )

        return Response({
            "consultation_id": consultation.id,
            "status": consultation.status,
            "title": "Консультация завершена",
            "doctor_conclusion": consultation.doctor_conclusion or "",
            "has_conclusion_file": has_file,
            "conclusion_file": file_url,  # <-- добавили для фронта
            "conclusion_file_url": file_url,
            "needs_in_person_visit": consultation.needs_in_person_visit,
            "show_in_person_button": consultation.needs_in_person_visit,
            "in_person_button_text": "Записаться на очный осмотр" if consultation.needs_in_person_visit else None,
            "is_reviewed": consultation.rating is not None,
            "rating": consultation.rating,
            "review_comment": consultation.review_comment,
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 6. ЭКРАН 9: «ОЦЕНИТЕ КОНСУЛЬТАЦИЮ С ВРАЧОМ» (1-5 ЗВЕЗД + КОММЕНТАРИЙ)
# ==============================================================================

class ClientReviewConsultationAPIView(APIView):
    """
    POST: Экран 'Оцените консультацию с врачом'.
    Сохраняет оценку (1-5 звезд) и комментарий, после чего автоматически пересчитывает средний рейтинг врача.
    """
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Оценить консультацию с врачом (1-5 звезд и комментарий)",
        request_body=ClientReviewConsultationSerializer,
        responses={status.HTTP_200_OK: "Отзыв успешно сохранен"}
    )
    def post(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(
            Consultation.objects.select_related('doctor'),
            id=consultation_id,
            client=profile
        )

        if consultation.status != 'completed':
            return Response(
                {"error": "Оценить консультацию можно только после её завершения."},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = ClientReviewConsultationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        consultation.rating = serializer.validated_data['rating']
        consultation.review_comment = serializer.validated_data.get('comment', '').strip()
        consultation.save(update_fields=['rating', 'review_comment'])

        # Автоматически пересчитываем средний рейтинг врача по всем его оценкам
        doctor = consultation.doctor
        avg_rating = Consultation.objects.filter(
            doctor=doctor,
            rating__isnull=False
        ).aggregate(avg=Avg('rating'))['avg']

        if avg_rating is not None:
            doctor.rating = round(float(avg_rating), 1)
            doctor.save(update_fields=['rating'])

        return Response({
            "message": "Спасибо! Ваша оценка сохранена.",
            "consultation_id": consultation.id,
            "rating": consultation.rating,
            "comment": consultation.review_comment,
            "doctor_new_rating": doctor.rating,
        }, status=status.HTTP_200_OK)




class DoctorLiveKitTokenAPIView(APIView):
    """
    GET: Получить LiveKit токен врачу для подключения/переподключения к аудиозвонку
    и завершить звонок со стороны врача (POST).
    """
    permission_classes = [AllowAny]

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Получить токен LiveKit для аудиозвонка (Врач)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: "LiveKit токен и URL комнаты"}
    )
    def get(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response(
                {"error": "Врач с таким telegram_id не найден или профиль отключен."},
                status=status.HTTP_403_FORBIDDEN
            )

        consultation = get_object_or_404(
            Consultation.objects.select_related('client'),
            id=consultation_id,
            doctor=doctor
        )
        if consultation.status != 'active':
            return Response({"error": "Консультация уже завершена."}, status=status.HTTP_400_BAD_REQUEST)

        lk_token = generate_livekit_token(
            room_name=consultation.room_name,
            identity=f"doctor_{doctor.id}",
            participant_name=doctor.full_name
        )

        client = consultation.client
        client_parts = [p for p in (client.lastname, client.name) if p]
        client_name = " ".join(client_parts) if client_parts else f"Пациент #{client.id}"
        client_photo_url = request.build_absolute_uri(client.photo.url) if client.photo else None

        return Response({
            "consultation_id": consultation.id,
            "room_name": consultation.room_name,
            "livekit_ws_url": LIVEKIT_URL,
            "livekit_token": lk_token,
            "call_status": consultation.call_status,
            "client": {
                "full_name": client_name,
                "photo": client_photo_url,
            },
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
        }, status=status.HTTP_200_OK)

    @swagger_auto_schema(
        tags=["Врач: Отдельная панель"],
        operation_summary="Завершить текущий аудиозвонок и вернуться в чат (Врач)",
        manual_parameters=DOCTOR_SWAGGER_PARAMS,
        responses={status.HTTP_200_OK: "Звонок завершен"}
    )
    def post(self, request, consultation_id):
        doctor = get_current_doctor(request)
        if not doctor:
            return Response({"error": "Врач не найден."}, status=status.HTTP_403_FORBIDDEN)

        consultation = get_object_or_404(Consultation, id=consultation_id, doctor=doctor)
        consultation.call_status = 'ended'
        consultation.call_offered = False
        consultation.save(update_fields=['call_status', 'call_offered'])

        return Response({
            "message": "Аудиозвонок завершен. Возврат в чат консультации.",
            "call_status": consultation.call_status,
        }, status=status.HTTP_200_OK)


class ClientLiveKitTokenAPIView(APIView):
    """
    GET: Получить LiveKit токен клиенту для подключения/переподключения к аудиозвонку.
    """
    permission_classes = [IsAuthenticated]

    @swagger_auto_schema(
        tags=["Клиент: Онлайн-консультации"],
        operation_summary="Получить токен LiveKit для аудиозвонка (Клиент)",
        responses={status.HTTP_200_OK: "LiveKit токен и URL комнаты"}
    )
    def get(self, request, consultation_id):
        profile = request.user.profile
        consultation = get_object_or_404(
            Consultation.objects.select_related('doctor'),
            id=consultation_id,
            client=profile
        )
        if consultation.status != 'active':
            return Response({"error": "Консультация уже завершена."}, status=status.HTTP_400_BAD_REQUEST)

        client_parts = [p for p in (profile.lastname, profile.name) if p]
        client_name = " ".join(client_parts) if client_parts else f"Пациент #{profile.id}"

        lk_token = generate_livekit_token(
            room_name=consultation.room_name,
            identity=f"client_{profile.id}",
            participant_name=client_name
        )

        doctor = consultation.doctor
        doctor_photo_url = request.build_absolute_uri(doctor.photo.url) if doctor.photo else None

        return Response({
            "consultation_id": consultation.id,
            "room_name": consultation.room_name,
            "livekit_ws_url": LIVEKIT_URL,
            "livekit_token": lk_token,
            "call_status": consultation.call_status,
            "doctor": {
                "full_name": doctor.full_name,
                "specialization": doctor.specialization,
                "photo": doctor_photo_url,
            },
            "remaining_seconds": consultation.remaining_seconds,
            "remaining_time_display": consultation.remaining_time_display,
        }, status=status.HTTP_200_OK)




#asd
