from rest_framework import serializers
import config
from .max_bot import verified_max_id
from .doctor_photos import doctor_photo_url
from .health_scales import read_scales, scale_rows
from .notification_text import localized_title, notification_labels
from .models import ConsultationPayment
from .models import Profile,Categories_Quest,Quest,Tests,Chat,Tracking_Habit,Habit,Drugs,Rentgen,Pet,Calories,PetChat,Pet_Drugs,Pet_Check_Drugs,Notification_drugs,NutritionGoal,Test,Question,Notification,NutritionGoalPet,PetCalories,Notification_Pet_drugs,Tests_Pet,Critical_analysis,CyclePeriod,DailyLog,MenHealthProfile,FemaleHealthProfile,NotificationFemale,ChildMeasurement,ChildIllnessReport,ChildHealthAnalysisProfile,ChildCalendarEvent,DoctorProfile, Consultation, ConsultationMessage,DoctorWithdrawal
    #,DigestiveSystem,DentalJawSystem,EndocrineSystem,CardiovascularSystem,MentalHealthSystem,ImmuneSystem,RespiratorySystem,HematopoieticMetabolicSystem,SkeletalMuscleSystem,SensorySystem,ExcretorySystem
from django.contrib.auth.models import User
from django.db import transaction
import openai
from django.utils.timezone import localtime, now
from concurrent.futures import ThreadPoolExecutor
from django.utils import timezone
import json
import time
from threading import Thread
from .prompt import get_health_scale,get_health_scale_baby
import uuid

from rest_framework.authtoken.models import Token

class AIInputSer(serializers.Serializer):
    answers = serializers.JSONField()
class AdminTestByIDSer(serializers.ModelSerializer):
    # Твои поля
    question = serializers.SerializerMethodField()





    class Meta:
        model = Test
        fields = ['id', 'title','question']

    def get_question(self, obj):
        # Получаем вопросы, которые уже подгружены через prefetch_related
        return [
            {
                "text": q.text,
                "type": q.question_type,
                "type_display": q.get_question_type_display(),
                # Вкладываем choices прямо сюда
                "choices": [
                    {
                        "text": c.text,
                    } for c in q.choices.all() # choices подгружены заранее, запроса в БД не будет
                ]
            } for q in obj.questions.all()
        ]


class CriticalAnalysisDetailSerializer(serializers.ModelSerializer):
    question = serializers.SerializerMethodField()

    class Meta:
        model = Critical_analysis
        fields = [
            'id',
            'system',
            'title',
            'description',
            'example_answer',
            'question'
        ]

    def get_question(self, obj):
        # Вопросы и их варианты ответов берутся из заранее подгруженных связей (prefetch_related)
        return [
            {
                "id": q.id,
                "text": q.text,
                "type": q.question_type,
                "type_display": q.get_question_type_display(),
                "choices": [
                    {
                        "id": c.id,
                        "text": c.text,
                    } for c in q.choices.all()  # Без дополнительных запросов к БД при prefetch_related
                ]
            } for q in obj.questions.all()
        ]
class AdminTestsSer(serializers.ModelSerializer):

    role_display = serializers.ReadOnlyField(source='get_role_display')
    system_display = serializers.ReadOnlyField(source='get_system_display')
    subsection_display = serializers.ReadOnlyField(source='get_subsection_display')

    class Meta:
        model = Test
        fields = [
            'id',
            'role', 'role_display',
            'system', 'system_display',
            'subsection', 'subsection_display',
            'title', 'description'
        ]


class NotificationFemaleSer(serializers.ModelSerializer):
    class Meta:
        model = NotificationFemale
        fields = ['title', 'description', 'created_at', 'three_days_before']

class CriticalAnalsisSer(serializers.ModelSerializer):
    class Meta:
        model=Critical_analysis
        fields = ['id','title','description','system','sub_section']
class MaleSystemSer(serializers.ModelSerializer):
    class Meta:
        model = MenHealthProfile
        fields = [
            'hormone_profile',
            'hormone_function',
            'hormone_prostate'
        ]

class FemaleSystemSer(serializers.ModelSerializer):
    class Meta:
        model = FemaleHealthProfile
        fields = [
            'report',
            'recommendation'
        ]

class MoodFemaleSer(serializers.Serializer):
    created_at = serializers.DateField()
    mood_today = serializers.CharField()


class PainFemaleSer(serializers.Serializer):
    created_at = serializers.DateField()
    today_pain = serializers.CharField()
    pain_level = serializers.CharField()


class ActivityFemaleSer(serializers.Serializer):
    created_at = serializers.DateField()
    today_activity = serializers.CharField()
    change_weight = serializers.CharField()
    weight = serializers.CharField(required=False, allow_blank=True)


class PergenancyFemaleSer(serializers.Serializer):
    created_at = serializers.DateField()
    start_pergenangcy = serializers.CharField()
    want_pergenancy = serializers.CharField()

class PublicNotificationPetDrugSer(serializers.ModelSerializer):
    telegram_id = serializers.CharField(source='pet.profile.username.username')
    city = serializers.CharField(source='pet.profile.place_of_residence')
    class Meta:
        model=Pet_Drugs
        fields=['telegram_id','catigories','name','time_day','day','intake','city']
class PublicNotificationDrugSer(serializers.ModelSerializer):
    telegram_id = serializers.CharField(source='profile.username.username')
    city = serializers.CharField(source='profile.place_of_residence')
    notification=serializers.SerializerMethodField()

    class Meta:
        model=Drugs
        fields=['telegram_id','catigories','name','time_day','day','intake','city','notification']

    def get_notification(self, obj):
        # Достаем все уведомления, которые мы получили через prefetch_related
        # Используем .all(), чтобы Django не шел снова в базу
        notifications = obj.notifications_drugs.all()

        return [
            {

                "time": n.time
            }
            for n in notifications
        ]


class PublicNotifcationSer(serializers.ModelSerializer):
    telegram_id=serializers.CharField(source='profile__username__username')
    city=serializers.CharField(source='profile__place_of_residence')
    class Meta:
        model=Habit
        fields=['telegram_id','city']
class CaloriesChatSer(serializers.ModelSerializer):
    created_at = serializers.DateTimeField(format="%Y-%m-%d %H:%M:%S")

    class Meta:
        model=Calories
        fields=['id','images','detail','total','created_at','saved']

class SetResetPasswordSer(serializers.Serializer):
    password = serializers.CharField(write_only=True, required=True)
    password2 = serializers.CharField(write_only=True, required=True)
    def validate_password(self, value):
        if len(value) < 6:
            raise serializers.ValidationError("Пароль должен содержать не менее 6 символов.")
        return value

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError("Пароли не совпадают.")
        return data



class LocalizedNotificationSerializer(serializers.ModelSerializer):
    button_text = serializers.CharField(read_only=True, allow_null=True, help_text="Текст кнопки для обновления данных.")
    title_field = "name"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data[self.title_field], data["button_text"] = localized_title(
            data[self.title_field], self.context.get("language", "ru")
        )
        return data


class NotificatonSer(LocalizedNotificationSerializer):
    title_field = "notification_name"

    class Meta:
        model=Notification
        fields=['notification_name','check_is','button_text']

class RegistrationMaxDataField(serializers.CharField):
    def __init__(self):
        super().__init__(
            source='max_id', write_only=True, required=False, max_length=16384, trim_whitespace=False,
            help_text='Строка window.WebApp.initData из MAX. Достаточно передать на одном этапе регистрации.',
        )

    def run_validation(self, data=serializers.empty):
        value = super().run_validation(data)
        if not config.MAX_BOT:
            raise serializers.ValidationError('Привязка MAX временно недоступна.')
        try:
            return verified_max_id(value, config.MAX_BOT)
        except (ValueError, KeyError):
            raise serializers.ValidationError('Откройте мини-приложение в MAX заново и повторите регистрацию.')


class RegistrationFirstSer(serializers.ModelSerializer):
    init_data = RegistrationMaxDataField()
    login = serializers.CharField(source='username', required=True)
    password2 = serializers.CharField(write_only=True,required=True)
    email = serializers.EmailField(required=True)


    def validate_email(self, value):
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError(
                "Этот адрес электронной почты уже зарегистрирован. Пожалуйста, используйте другой."
            )
        return value

    def validate_login(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError(
                "Это имя пользователя уже занято. Пожалуйста, выберите другое."
            )
        return value

    def validate_password(self, value):
        if len(value) < 6:
            raise serializers.ValidationError("Пароль должен быть не менее 6 символов в длину.")
        return value

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError("Пароли не совпадают.")
        return data

    class Meta:
        model = User
        fields = ['login','email', 'password', 'password2', 'init_data']

    def create(self, validated_data):

        validated_data.pop('password2')

        max_id = validated_data.pop('max_id', None)
        with transaction.atomic():
            user = User.objects.create_user(**validated_data)
            if max_id is not None:
                # A partial profile doesn't have health data to analyse yet.
                Profile.objects.bulk_create([Profile(username=user, max_id=max_id)])
        return user

class UpdateAdultCredentialsSer(serializers.Serializer):
    login = serializers.CharField(required=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=True)
    password2 = serializers.CharField(write_only=True, required=True)
    telegram_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_login(self, value):
        user = self.context['request'].user
        if User.objects.filter(username=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError(
                "Это имя пользователя уже занято. Пожалуйста, выберите другое."
            )
        return value

    def validate_email(self, value):
        if not value:
            return value
        user = self.context['request'].user
        if User.objects.filter(email=value).exclude(pk=user.pk).exists():
            raise serializers.ValidationError(
                "Этот адрес электронной почты уже зарегистрирован. Пожалуйста, используйте другой."
            )
        return value

    def validate_password(self, value):
        if len(value) < 6:
            raise serializers.ValidationError("Пароль должен быть не менее 6 символов в длину.")
        return value

    def validate(self, data):
        if data['password'] != data['password2']:
            raise serializers.ValidationError("Пароли не совпадают.")
        return data
class RegistrationSerializer(serializers.ModelSerializer):
    init_data = RegistrationMaxDataField()
    name = serializers.CharField()
    lastname = serializers.CharField()
    middle_name = serializers.CharField()
    gender = serializers.CharField()
    place_of_residence = serializers.CharField()
    date_birth = serializers.DateField()
    photo = serializers.ImageField(required=False)
    height = serializers.IntegerField()
    weight = serializers.IntegerField()

    # Эти поля мы упакуем в JSON medical_history, но оставим для расчетов
    recent_smoke = serializers.CharField()
    now_smoke = serializers.CharField()
    exp_smoke = serializers.IntegerField(required=False, default=0)
    smoke_what = serializers.CharField(required=False, allow_blank=True, default="")
    smoke_day = serializers.IntegerField(required=False, default=0)

    ref = serializers.UUIDField(required=False)
    ref_family = serializers.UUIDField(required=False)
    telegram_id = serializers.IntegerField(required=False)

    class Meta:
        model = Profile
        fields = [
            'telegram_id', 'init_data', 'name', 'lastname', 'middle_name', 'gender',
            'place_of_residence', 'date_birth', 'photo', 'recent_smoke',
            'now_smoke', 'exp_smoke', 'height', 'weight', 'smoke_what',
            'smoke_day', 'ref', 'ref_family'
        ]

    def create(self, validated_data):
        user = validated_data.pop('user')

        # 1. Извлекаем (pop) данные о курении, чтобы они не ушли в обычные поля модели Profile
        recent_smoke = validated_data.pop('recent_smoke','no')
        now_smoke = validated_data.pop('now_smoke','no')
        exp_smoke = validated_data.pop('exp_smoke', 0)
        smoke_what = validated_data.pop('smoke_what', "")
        smoke_day = validated_data.pop('smoke_day', 0)

        height = validated_data.get('height')
        weight = validated_data.get('weight')
        place_of_residence = validated_data.get('place_of_residence')
        gender = validated_data.get('gender')
        date_birth = validated_data.get('date_birth')

        ref = validated_data.pop('ref', None)
        ref_family = validated_data.pop('ref_family', None)

        # Расчет целей и индексов
        water_goal = (weight * 30) / 1000
        ik = 0
        if now_smoke and exp_smoke and smoke_day:
            ik = (smoke_day * exp_smoke / 20)

        # 2. Формируем медицинский JSON-анамнез для ИИ (английские ключи, русские значения)
        medical_history_dict = {
            "recent_smoke": recent_smoke,
            "now_smoke": now_smoke,
            "exp_smoke_years": exp_smoke,
            "smoke_product_type": smoke_what,
            "smoke_per_day_count": smoke_day
        }

        def fetch_and_save_health(user_obj):
            health_system = get_health_scale(
                height, weight, smoking_now=now_smoke, smoking_past=recent_smoke,
                location=place_of_residence, gender=gender, date_birth=date_birth,
                exp_smoke=exp_smoke, smoke_what=smoke_what, smoke_day=smoke_day
            )
            if isinstance(health_system, str):
                try:
                    health_system = json.loads(health_system)
                except json.JSONDecodeError:
                    raise ValueError("Invalid JSON format returned from OpenAI API")

            user_obj.profile.health_system = health_system
            user_obj.profile.save(update_fields=['health_system'])

        profile_data = dict(medical_history=medical_history_dict, IK=ik, water_goal=water_goal, **validated_data)
        if ref:
            profile_data['recommended_by_partner'] = Profile.objects.filter(ref=ref).first()
        elif ref_family:
            family = Profile.objects.filter(family_ref=ref_family).first()
            profile_data.update(recommended_by_family=family, family=family)

        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            profile, created = Profile.objects.select_for_update().get_or_create(
                username=user, defaults=profile_data,
            )
            if not created:
                if profile.date_birth is not None:
                    raise serializers.ValidationError('Профиль уже заполнен.')
                for field, value in profile_data.items():
                    setattr(profile, field, value)
                profile.save(update_fields=tuple(profile_data))

        # Запускаем поток для OpenAI
        Thread(target=fetch_and_save_health, args=(user,)).start()

        return user

    def update(self, instance, validated_data):

        recent_smoke = validated_data.pop('recent_smoke', 'no')
        now_smoke = validated_data.pop('now_smoke', 'no')
        exp_smoke = validated_data.pop('exp_smoke', 0)
        smoke_what = validated_data.pop('smoke_what', "")
        smoke_day = validated_data.pop('smoke_day', 0)

        validated_data.pop('user', None)
        validated_data.pop('ref', None)
        validated_data.pop('ref_family', None)

        # Полностью обновляем поля профиля новыми данными из запроса
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        weight = instance.weight
        height = instance.height
        place_of_residence = instance.place_of_residence
        gender = instance.gender
        date_birth = instance.date_birth

        instance.water_goal = (weight * 30) / 1000

        ik = 0
        if now_smoke == 'yes' and exp_smoke and smoke_day:
            ik = (smoke_day * exp_smoke / 20)
        instance.IK = ik

        medical_history_dict = {
            "recent_smoke": recent_smoke,
            "now_smoke": now_smoke,
            "exp_smoke_years": exp_smoke,
            "smoke_product_type": smoke_what,
            "smoke_per_day_count": smoke_day
        }
        instance.medical_history = medical_history_dict
        instance.save()

        def fetch_and_update_health(profile_obj):
            health_system = get_health_scale(
                height, weight, smoking_now=now_smoke, smoking_past=recent_smoke,
                location=place_of_residence, gender=gender, date_birth=date_birth,
                exp_smoke=exp_smoke, smoke_what=smoke_what, smoke_day=smoke_day
            )
            if isinstance(health_system, str):
                try:
                    health_system = json.loads(health_system)
                except json.JSONDecodeError:
                    raise ValueError("Invalid JSON format returned from OpenAI API")

            profile_obj.health_system = health_system
            profile_obj.save(update_fields=['health_system'])

        Thread(target=fetch_and_update_health, args=(instance,)).start()

        return instance

class RelationshipSer(serializers.ModelSerializer):
    who_is = serializers.CharField()
    name = serializers.CharField()
    lastname = serializers.CharField()
    middle_name = serializers.CharField()
    gender = serializers.CharField()
    place_of_residence = serializers.CharField()
    date_birth = serializers.DateField()
    photo = serializers.ImageField(required=False)
    height = serializers.IntegerField()
    weight = serializers.IntegerField()

    # Эти поля курения упаковываем в JSON medical_history
    recent_smoke = serializers.CharField()
    now_smoke = serializers.CharField()
    exp_smoke = serializers.IntegerField(required=False, default=0)
    smoke_what = serializers.CharField(required=False, allow_blank=True, default="")
    smoke_day = serializers.IntegerField(required=False, default=0)

    ref_family = serializers.UUIDField(required=True)

    class Meta:
        model = Profile
        fields = [
            'who_is', 'name', 'lastname', 'middle_name', 'gender',
            'place_of_residence', 'date_birth', 'photo', 'recent_smoke',
            'now_smoke', 'exp_smoke', 'height', 'weight', 'smoke_what',
            'smoke_day', 'ref_family'
        ]

    def create(self, validated_data):
        user = self.context['request'].user

        # 1. Извлекаем (pop) данные о курении, чтобы они не ушли в обычные поля модели Profile
        recent_smoke = validated_data.pop('recent_smoke', 'no')
        now_smoke = validated_data.pop('now_smoke', 'no')
        exp_smoke = validated_data.pop('exp_smoke', 0)
        smoke_what = validated_data.pop('smoke_what', "")
        smoke_day = validated_data.pop('smoke_day', 0)

        height = validated_data.get('height')
        weight = validated_data.get('weight')
        place_of_residence = validated_data.get('place_of_residence')
        gender = validated_data.get('gender')
        date_birth = validated_data.get('date_birth')
        ref_family = validated_data.pop('ref_family', None)
        water_goal = (weight * 30) / 1000
        # Расчет индекса курильщика (IK)
        ik = 0
        if now_smoke and exp_smoke and smoke_day:
            ik = (smoke_day * exp_smoke / 20)

        # 2. Формируем медицинский JSON-анамнез для ИИ
        medical_history_dict = {
            "recent_smoke": recent_smoke,
            "now_smoke": now_smoke,
            "exp_smoke_years": exp_smoke,
            "smoke_product_type": smoke_what,
            "smoke_per_day_count": smoke_day
        }

        # Исправлено: передаем profile_obj вместо user, чтобы обновлять здоровье родственника, а не создателя
        def fetch_and_save_health(profile_obj):
            health_system = get_health_scale(
                height, weight, smoking_now=now_smoke, smoking_past=recent_smoke,
                location=place_of_residence, gender=gender, date_birth=date_birth,
                exp_smoke=exp_smoke, smoke_what=smoke_what, smoke_day=smoke_day
            )
            if isinstance(health_system, str):
                try:
                    health_system = json.loads(health_system)
                except json.JSONDecodeError:
                    raise ValueError("Invalid JSON format returned from OpenAI API")

            profile_obj.health_system = health_system
            profile_obj.save(update_fields=['health_system'])

        # 3. Ищем семью и привязываем
        family = Profile.objects.filter(family_ref=ref_family).first()

        profile = Profile.objects.create(
            username=user,
            family=family,
            medical_history=medical_history_dict,
            IK=ik,
            water_goal=water_goal,
            **validated_data
        )

        # Запускаем поток для расчета шкал здоровья конкретного члена семьи
        Thread(target=fetch_and_save_health, args=(profile,)).start()

        return user
class RelationshipBabySer(serializers.ModelSerializer):
    who_is = serializers.CharField()
    name = serializers.CharField()
    lastname = serializers.CharField()
    middle_name = serializers.CharField()
    gender = serializers.CharField()

    date_birth = serializers.DateField()

    # Медицинские поля для упаковки в JSON medical_history
    blood_group = serializers.CharField(required=False, allow_blank=True, default="")
    rh_factor = serializers.CharField(required=False, allow_blank=True, default="")
    weight = serializers.FloatField()  # Вес при рождении
    height = serializers.IntegerField()  # Рост при рождении
    gestation_period = serializers.IntegerField()  # Срок гестации (недели)
    birth_features = serializers.CharField(required=False, allow_blank=True, default="")
    chronic_diseases = serializers.CharField(required=False, allow_blank=True, default="")
    allergies = serializers.CharField(required=False, allow_blank=True, default="")
    operations = serializers.CharField(required=False, allow_blank=True, default="")
    hereditary_diseases = serializers.CharField(required=False, allow_blank=True, default="")

    photo = serializers.ImageField(required=False)


    class Meta:
        model = Profile
        # Явно перечисляем ВСЕ поля, чтобы Django REST Framework их пропустил
        fields = [
            'who_is', 'name', 'lastname', 'middle_name', 'gender',
            'date_birth', 'photo', 'height', 'weight', 'blood_group', 'rh_factor',
            'gestation_period', 'birth_features', 'chronic_diseases', 'allergies',
            'operations', 'hereditary_diseases'
        ]

    def create(self, validated_data):
        parent_profile = self.context['request'].user.profile

        # 1. Извлекаем (pop) ВСЕ медицинские данные для JSON-карты
        gestation_period = validated_data.pop('gestation_period')
        birth_features = validated_data.pop('birth_features', "")
        chronic_diseases = validated_data.pop('chronic_diseases', "")
        allergies = validated_data.pop('allergies', "")
        operations = validated_data.pop('operations', "")
        hereditary_diseases = validated_data.pop('hereditary_diseases', "")
        blood_group = validated_data.pop('blood_group', "")
        rh_factor = validated_data.pop('rh_factor', "")

        # Метрики оставляем для создания записи, но копируем их для отправки в ИИ
        height = validated_data.get('height')
        weight = validated_data.get('weight')
        gender = validated_data.get('gender')
        date_birth = validated_data.get('date_birth')
        water_goal = (weight * 30) / 1000

        # 2. Формируем единый медицинский JSON-анамнез ребенка
        medical_history_dict = {
            "blood_group": blood_group,
            "rh_factor": rh_factor,
            "gestation_period_weeks": gestation_period,
            "birth_features": birth_features,
            "chronic_diseases": chronic_diseases,
            "allergies": allergies,
            "operations": operations,
            "hereditary_diseases": hereditary_diseases
        }

        # Функция для фонового обращения к ИИ
        def fetch_and_save_health(baby_profile):
            health_system = get_health_scale_baby(
                height_birth=height,
                weight_birth=weight,
                gender=gender,
                date_birth=date_birth,
                gestation_period=gestation_period,
                birth_features=birth_features,
                chronic_diseases=chronic_diseases,
                allergies=allergies,
                operations=operations,
                hereditary_diseases=hereditary_diseases,
                blood_group=blood_group,
                rh_factor=rh_factor
            )

            if isinstance(health_system, str):
                try:
                    health_system = json.loads(health_system)
                except json.JSONDecodeError:
                    raise ValueError("Invalid JSON format returned from OpenAI API")

            baby_profile.health_system = health_system
            baby_profile.save(update_fields=['health_system'])

        # 3. Создаем пользователя и профиль ребенка
        new_user = User.objects.create_user(username=str(uuid.uuid4()))

        baby_profile = Profile.objects.create(
            username=new_user,
            family=parent_profile,
            place_of_residence=parent_profile.place_of_residence,
            medical_history=medical_history_dict,
            water_goal=water_goal,
            **validated_data
        )

        Thread(target=fetch_and_save_health, args=(baby_profile,)).start()

        return new_user



class MaxLoginSerializer(serializers.Serializer):
    init_data = serializers.CharField(
        max_length=16384, trim_whitespace=False, write_only=True,
        help_text='Свежая подписанная строка window.WebApp.initData из MAX без дополнительного декодирования.',
    )


class LoginSer(serializers.Serializer):
    telegram_id = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=2**63 - 1, write_only=True)
    init_data = serializers.CharField(
        required=False, max_length=16384, trim_whitespace=False, write_only=True,
        help_text='Подписанная строка window.WebApp.initData для привязки бота MAX.',
    )
    login=serializers.CharField(required=True)
    password=serializers.CharField(required=True)

class ResetPasswordRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
class VerifyCodeSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(max_length=6, min_length=6)
class SubscriptionFields(serializers.Serializer):
    subscription_until = serializers.DateTimeField(format='iso-8601', read_only=True, allow_null=True)
    has_subscription = serializers.BooleanField(read_only=True)
    trial_available = serializers.BooleanField(read_only=True, help_text='Показать «Первые 3 месяца бесплатно».')


class ProfileSer(SubscriptionFields, serializers.ModelSerializer):
    profile_id = serializers.IntegerField(source='pk', read_only=True)
    age=serializers.IntegerField()
    notification_labels = serializers.SerializerMethodField(
        help_text="Подписи для локальных уведомлений и кнопки в колокольчике на языке приложения."
    )

    def get_notification_labels(self, obj) -> dict:
        return notification_labels(self.context.get("language", obj.notification_language))

    class Meta:
        model=Profile
        fields=['profile_id','name','lastname','middle_name','gender','age','photo','life_expectancy','balance','IK','place_of_residence','date_birth','pressure_test','life_expectancy_json','health_recommendations','risk_test','pressure_plus','diary_plus','analysis_risk','has_subscription','subscription_until','trial_available','notification_labels']



class ProfileUpdateSer(SubscriptionFields, serializers.ModelSerializer):
    profile_id = serializers.IntegerField(source='pk', read_only=True)
    email=serializers.EmailField(source="username.email")
    login=serializers.CharField(source="username.username")

    class Meta:
        model=Profile
        fields=['profile_id','login','name','lastname','middle_name','gender','date_birth','photo','place_of_residence','email','nickname','timezone','notification_language','notification_drugs','notification_health','notification_calories','notification_habit','notification_female','medical_history','height','weight','has_subscription','subscription_until','trial_available']

    def update(self, instance, validated_data):

        # A language switch alone should not start the profile's health analysis jobs.
        if validated_data.keys() == {"notification_language"}:
            instance.notification_language = validated_data["notification_language"]
            Profile.objects.filter(pk=instance.pk).update(notification_language=instance.notification_language)
            return instance

        # 1. Handle the nested user data
        # Use .pop() to separate user data from profile data
        user_data = validated_data.pop('username', None)

        if user_data:
            user_instance = instance.username  # This is the User object

            # Use getattr/setattr or dict.get() to avoid KeyErrors
            email = user_data.get('email', user_instance.email)
            login = user_data.get('username', user_instance.username)

            user_instance.email = email
            user_instance.username = login

            # If your business logic dictates that email must match username:
            # user_instance.username = email

            user_instance.save()

        # 2. Update the Profile instance with the remaining data
        # validated_data now only contains Profile fields (e.g., bio, avatar)
        return super().update(instance, validated_data)



class ProfileMainSystemSer(serializers.ModelSerializer):
    profile_id = serializers.IntegerField(source='pk', read_only=True)
    health_system = serializers.SerializerMethodField()

    class Meta:
        model = Profile
        fields = ['profile_id', 'name', 'health_system']

    def get_health_system(self, obj):
        return scale_rows(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data['health_system']:
            data['message'] = 'waiting data'
        return data


class NutritionGoalSerializer(serializers.ModelSerializer):
    class Meta:
        model = NutritionGoal

        fields = ['calories', 'proteins', 'fats', 'carbs', 'fiber']

class NutritionGoalPetSerializer(serializers.ModelSerializer):
    class Meta:
        model = NutritionGoalPet

        fields = ['calories', 'proteins', 'fats', 'carbs', 'fiber','vitamin','mineral']

class ChatSer(serializers.Serializer):
    message=serializers.CharField()

class EditCaloriesSer(serializers.ModelSerializer):
    # Текстовая правка от пользователя (например: "добавь хлеб")
    message = serializers.CharField(required=False, allow_blank=True)
    # Текущий список блюд после ручных правок (удаление/изменение граммовки)
    current_details = serializers.ListField(child=serializers.DictField(), required=False)
    detail = serializers.ListField(child=serializers.DictField(), required=False)

    def validate(self, attrs):
        # Both spellings have the same payload shape as the photo report's detail response.
        items = attrs.get('current_details', attrs.get('detail'))
        if items is not None:
            for item in items:
                item['еда'] = serializers.CharField().run_validation(item.get('еда'))
                weight = serializers.DecimalField(
                    max_digits=12, decimal_places=4, min_value=0,
                ).run_validation(item.get('вес'))
                item['вес'] = float(weight)
            attrs['current_details'] = items
        return attrs

    class Meta:
        model = Calories
        fields = ['id', 'detail', 'message', 'current_details']

class EditCaloriesPetSer(serializers.ModelSerializer):
    # Текстовая правка от пользователя (например: "добавь хлеб")
    message = serializers.CharField(required=False, allow_blank=True)
    # Текущий список блюд после ручных правок (удаление/изменение граммовки)
    current_details = serializers.ListField(child=serializers.JSONField(), required=False)

    class Meta:
        model = PetCalories
        # Оставляем только те поля, которые мы реально принимаем и отдаем
        fields = ['detail',  'message', 'current_details']
        read_only_fields = ['detail'] # Эти
class CrashTestSer(serializers.Serializer):
    smoke_day=serializers.IntegerField()
    exp_smoke=serializers.IntegerField()
    drop_smoke=serializers.CharField()
    alcohol_week=serializers.IntegerField()
    alcohol_litr=serializers.FloatField()
    drug_day=serializers.IntegerField()
    day_sleep=serializers.IntegerField()
    work=serializers.CharField()
    level_stress=serializers.CharField()
    habit=serializers.CharField()
    sex=serializers.CharField()
    environment=serializers.ListField(
        child=serializers.CharField()
    )
    food=serializers.CharField()
    ik=serializers.FloatField(required=False)

class SymptomsTestSer(serializers.Serializer):
    symptoms=serializers.ListField(
        child=serializers.CharField()
    )
    temp=serializers.IntegerField()
    covid=serializers.CharField()
    breath=serializers.IntegerField()
    cough=serializers.IntegerField()
    congestion=serializers.IntegerField()
    muscle=serializers.IntegerField()
    chest=serializers.IntegerField()
    headache=serializers.IntegerField()
    vomit=serializers.IntegerField()

class LifeStyleTestSer(serializers.Serializer):
    sleep=serializers.IntegerField()
    food=serializers.IntegerField()
    training=serializers.IntegerField()
    couple=serializers.CharField()
class HeartLestTestSer(serializers.Serializer):
    pulse=serializers.IntegerField()


class HeartBreathTestSer(serializers.Serializer):
    breathing=serializers.IntegerField()
    breathing_time=serializers.CharField()
class HeartGenchiTestSer(serializers.Serializer):
    breathing_time = serializers.CharField()
    sportsmen=serializers.CharField()


class HeartRufeTestSer(serializers.Serializer):
    pulse_main=serializers.IntegerField()
    pulse_first=serializers.IntegerField()
    pulse_second=serializers.IntegerField()


class HearthTestSer(serializers.Serializer):
    pressure_top = serializers.IntegerField()
    pressure_bottom = serializers.IntegerField()

class HeartKotovaTestSer(serializers.Serializer):
    pulse_main=serializers.IntegerField()
    pressure_top=serializers.CharField()
    pressure_bottom=serializers.CharField()
    pulse_first = serializers.IntegerField()
    pulse_second = serializers.IntegerField()


class HeartMartineTestSer(serializers.Serializer):
    pulse_main=serializers.IntegerField()
    pressure_top = serializers.CharField()
    pressure_bottom = serializers.CharField()
    pulse_first = serializers.IntegerField()
    pulse_second = serializers.IntegerField()

class HeartKuperTestSer(serializers.Serializer):
    distance=serializers.FloatField()
class NotificationSer(LocalizedNotificationSerializer):
    class Meta:
        model=Tests
        fields=['id','name','created_at','read','button_text']
class NotificationPEtSer(serializers.ModelSerializer):
    class Meta:
        model=Tests_Pet
        fields=['id','name','created_at','read',]
class QuestSer(serializers.ModelSerializer):
    status=serializers.BooleanField(default=0)

    class Meta:
        model=Categories_Quest
        fields=['name','status']

class ChatGETSer(serializers.ModelSerializer):
    class Meta:
        model=Chat
        fields=['answer','created_at']

class ChatGETSerQuestion(serializers.ModelSerializer):
    class Meta:
        model=Chat
        fields=['question','created_at']


class HabitSer(serializers.ModelSerializer):
    lenght=serializers.CharField(required=False)
    class Meta:
        model=Habit
        fields=['name_habit','lenght','type']

class TrackingSer(serializers.Serializer):
    habit=serializers.CharField()
    check_is=serializers.BooleanField()
    date = serializers.DateField()


class GetHabitSer(serializers.ModelSerializer):
    habit=serializers.CharField(source='habit.name_habit')
    type=serializers.CharField(source='habit.type')



    class Meta:
        model=Tracking_Habit
        fields=['habit','check_is','created_at','type']
class CountHabitSer(serializers.Serializer):
    habit=serializers.CharField(source='name_habit')
    day=serializers.IntegerField()
    id=serializers.IntegerField()
    lenght=serializers.CharField()
    type=serializers.CharField()


class GetRelationship(serializers.ModelSerializer):
    profile_id = serializers.IntegerField(source='pk', read_only=True)
    health_system = serializers.SerializerMethodField()

    def get_health_system(self, obj):
        return read_scales(obj.health_system)

    token=serializers.SerializerMethodField()
    percentage_food = serializers.IntegerField(source='food_percentage')
    tests_count=serializers.IntegerField()
    class Meta:
        model=Profile
        fields=['profile_id','name','token','who_is','health_system','lastname','middle_name','photo','date_birth','percentage_food','tests_count','pressure_test','life_expectancy_json','health_recommendations','risk_test','pressure_plus','diary_plus']


    # def get_tests_count(self,obj):
    #     return obj.tests.count()
    def get_token(self, obj):
        token, _ = Token.objects.get_or_create(user=obj.username)
        return token.key





class DrugsSer(serializers.ModelSerializer):


    class Meta:
        model = Drugs
        fields = ['id', 'catigories', 'name', 'time_day', 'day', 'intake']


class Notification_drugs_Ser(serializers.ModelSerializer):
    class Meta:
        model=Notification_drugs
        fields=['time']

class Notification_drugs_pet_Ser(serializers.ModelSerializer):
    class Meta:
        model=Notification_Pet_drugs
        fields=['time']

class PetDrugSer(serializers.ModelSerializer):
    class Meta:
        model=Pet_Drugs
        fields=['catigories','name','time_day','day','intake']


class GetPetDrugSer(serializers.ModelSerializer):
    #end_day=serializers.DateField()
    #status=serializers.BooleanField()
    notification = serializers.SerializerMethodField()
    class Meta:
        model=Pet_Drugs
        fields=['id','name','time_day','day','intake','created_at','notification']

    def get_notification(self, obj):
        # Достаем все уведомления, которые мы получили через prefetch_related
        # Используем .all(), чтобы Django не шел снова в базу
        notifications = obj.notifications_pet_drugs.all()

        return [
            {
                "id": n.id,
                "time": n.time,
                # Проверяем, есть ли чек на сегодня (он уже в памяти благодаря Prefetch)
                "is_taken": n.checks.exists()
            }
            for n in notifications
        ]
class GetDrugSer(serializers.ModelSerializer):
    #end_day=serializers.DateField()
    #status=serializers.BooleanField()
    notification=serializers.SerializerMethodField()
    class Meta:
        model=Drugs
        fields=['id','name','time_day','day','intake','created_at','notification']



    def get_notification(self, obj):
        # Достаем все уведомления, которые мы получили через prefetch_related
        # Используем .all(), чтобы Django не шел снова в базу
        notifications = obj.notifications_drugs.all()

        return [
            {
                "id": n.id,
                "time": n.time,
                # Проверяем, есть ли чек на сегодня (он уже в памяти благодаря Prefetch)
                "is_taken": any(check.is_taken for check in n.checks.all())
            }
            for n in notifications
        ]


class DrugUpdateSer(serializers.ModelSerializer):
    class Meta:
        model = Drugs
        # Перечисляем поля, которые можно менять
        fields = ['catigories', 'name', 'time_day', 'day', 'intake']

class DrugUpdatePetSer(serializers.ModelSerializer):
    class Meta:
        model = Pet_Drugs
        # Перечисляем поля, которые можно менять
        fields = ['catigories', 'name', 'time_day', 'day', 'intake']

class DrugById(serializers.Serializer):
    id=serializers.IntegerField()

class RefGet(serializers.Serializer):
    total=serializers.IntegerField()
    ref = serializers.UUIDField()
    family_ref = serializers.UUIDField()


class Add_familyrefPetSer(serializers.Serializer):
    family_ref = serializers.UUIDField()
    pet_family_ref=serializers.UUIDField()
class Add_familyrefSer(serializers.Serializer):
    family_ref = serializers.UUIDField()
class DailyCheckSer(serializers.Serializer):
    feel_today=serializers.CharField()
    mood=serializers.CharField()
    appetite=serializers.CharField()
    physical=serializers.CharField()
    sleep=serializers.CharField()

class RentgenSer(serializers.Serializer):
    file=serializers.ListField(
        child=serializers.FileField(),
        required=False,
        default=[]
    )
    message=serializers.CharField(default="")


class RentgenSerGet(serializers.ModelSerializer):
    photo = serializers.SerializerMethodField()



    class Meta:
        model=Rentgen
        fields=['message','answer','created_at','photo']

    def get_photo(self, obj):
        return [img.images.url for img in obj.rentgen_image.all()]
class PetSerCreate(serializers.Serializer):
    klichka=serializers.CharField()
    pet=serializers.CharField()
    poroda=serializers.CharField()
    age=serializers.DateField()
    disease=serializers.CharField()
    body=serializers.CharField()
    gender=serializers.CharField()
    photo = serializers.ImageField(required=False)

class PetSerGet(serializers.ModelSerializer):
    health = serializers.SerializerMethodField()
    percentage=serializers.IntegerField(source='food_percentage')
    tests_count = serializers.IntegerField()

    class Meta:
        model=Pet
        fields=['id','klichka','pet','gender','age','health','photo','percentage','risk_test','tests_count','analysis_risk','pet_family_ref']

    def get_health(self, obj):
        return [obj.health_system]



class PetstyleSer(serializers.Serializer):
    dog_street=serializers.CharField()
    walk=serializers.CharField()
    time_walk=serializers.CharField()
    play_home=serializers.CharField()
    new_pet=serializers.CharField()
    jump=serializers.CharField()
    commands=serializers.CharField()
    fat=serializers.CharField()
    injury=serializers.CharField()
    l=serializers.CharField()


class PetEmotionSer(serializers.Serializer):
    avoid=serializers.CharField()
    run=serializers.CharField()
    cat_one=serializers.CharField()
    change=serializers.CharField()
    agressive=serializers.CharField()
    tremor=serializers.CharField()
    place=serializers.CharField()
    sleep=serializers.CharField()
    contact=serializers.CharField()
    fear=serializers.CharField()

class PetHabitSer(serializers.Serializer):
    apetit = serializers.CharField()
    vomit = serializers.CharField()
    change=serializers.CharField()
    smell = serializers.CharField()
    mochi = serializers.CharField()
    pee_problem = serializers.CharField()
    metorizm = serializers.CharField()
    predmet = serializers.CharField()
    vitamin = serializers.CharField()
    eat = serializers.CharField()

class PetCatEmotSer(serializers.Serializer):
    avoid = serializers.CharField()
    agressive = serializers.CharField()
    change = serializers.CharField()
    apatiya = serializers.CharField()
    sound = serializers.CharField()
    behaviour = serializers.CharField()
    place = serializers.CharField()
    fear = serializers.CharField()
    contact = serializers.CharField()
    adaption = serializers.CharField()
class PetCatSleepSer(serializers.Serializer):
    sleep_place = serializers.CharField()
    time_sleep = serializers.CharField()
    run = serializers.CharField()
    change_place = serializers.CharField()
    panic = serializers.CharField()
    tired = serializers.CharField()
    wake_up = serializers.CharField()
    dish = serializers.CharField()
    alone = serializers.CharField()
    behaviour = serializers.CharField()

class PetCatApetitSer(serializers.Serializer):
    apetit = serializers.CharField()
    vomit = serializers.CharField()
    color = serializers.CharField()
    allergy = serializers.CharField()
    dish = serializers.CharField()
    metorizm = serializers.CharField()
    ration = serializers.CharField()
    smell = serializers.CharField()
    interest = serializers.CharField()
    active = serializers.CharField()

class PetGrizunSer(serializers.Serializer):
    one = serializers.CharField()
    two = serializers.CharField()
    three = serializers.CharField()
    four = serializers.CharField()
    five = serializers.CharField()
    six = serializers.CharField()
    seven = serializers.CharField()
    eight = serializers.CharField()
    nine = serializers.CharField()
    ten = serializers.CharField()

class CaloriesSer(serializers.Serializer):
    photo=serializers.ImageField()
class GetCaloriesSer(serializers.Serializer):
    calories=serializers.IntegerField()
    belok=serializers.IntegerField()
    jir=serializers.IntegerField()
    uglevod=serializers.IntegerField()
    klechatka=serializers.IntegerField()

class PetGetCaloriesSer(serializers.Serializer):
    calories=serializers.IntegerField()
    belok=serializers.IntegerField()
    jir=serializers.IntegerField()
    uglevod=serializers.IntegerField()
    klechatka=serializers.IntegerField()
    vitamin = serializers.IntegerField()
    mineral = serializers.IntegerField()

class CaloriesListSer(serializers.ModelSerializer):

    #total = serializers.SerializerMethodField()
    foods=serializers.JSONField()

    class Meta:
        model=Calories
        fields=['created_at','foods']


    # def get_total(self, obj):
    #     return [obj.total]




class PetChatGet(serializers.ModelSerializer):

    class Meta:
        model=PetChat
        fields=['question','answer','created_at']



class CyclePeriodSer(serializers.ModelSerializer):

    end_date = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = CyclePeriod
        fields = ['id', 'start_date', 'end_date']

class DailyLogSer(serializers.ModelSerializer):

    class Meta:
        model = DailyLog
        fields = ['note','created_at','pain','mood','activities','pregnancy']

class DailyLogCreateSer(serializers.ModelSerializer):

    class Meta:
        model = DailyLog
        fields = ['note','created_at']



class ChildMeasurementListSerializer(serializers.ModelSerializer):
    """
    Компактный сериализатор для списка дат замера.
    """
    class Meta:
        model = ChildMeasurement
        fields = [
            'id',
            'scheduled_date',
            'actual_date',
            'status',
            'created_at',
        ]
class PhysicalDevelopmentDataSerializer(serializers.Serializer):
    """Физическое развитие (все 5 полей необязательные, принимает хотя бы одно поле)"""
    height_cm = serializers.FloatField(required=False)
    weight_kg = serializers.FloatField(required=False)
    head_circ_cm = serializers.FloatField(required=False)
    chest_circ_cm = serializers.FloatField(required=False)
    bmi = serializers.FloatField(required=False)

    def validate(self, attrs):
        # Принимать, если заполнен хотя бы один показатель
        has_any_value = any(val is not None for val in attrs.values())
        if not has_any_value:
            raise serializers.ValidationError(
                "Заполните хотя бы один витальный показатель (температуру, пульс или частоту дыхания)."
            )
        return attrs


class VitalSignsDataSerializer(serializers.Serializer):
    """Витальные показатели (все 3 поля необязательные, пустые остаются None и не заменяются нулями)"""
    body_temperature = serializers.FloatField(required=False)  # Температура тела (°C)
    pulse_rate = serializers.IntegerField(required=False)      # Частота пульса (уд/мин)
    respiratory_rate = serializers.IntegerField(required=False) # Частота дыхания (кол-во в мин)

    def validate(self, attrs):
        # Принимать, если заполнен хотя бы один показатель
        has_any_value = any(val is not None for val in attrs.values())
        if not has_any_value:
            raise serializers.ValidationError(
                "Заполните хотя бы один витальный показатель (температуру, пульс или частоту дыхания)."
            )
        return attrs

class FlexibleFeedingTypeField(serializers.Field):
    """
    Принимает как список (например, ["Грудное", "Смесь"]), так и строку ("Грудное"),
    и возвращает строку через запятую ("Грудное, Смесь") для сохранения и вывода в отчёте.
    """
    def to_internal_value(self, data):
        if data is None or data == "" or data == []:
            return None
        if isinstance(data, list):
            cleaned = [str(item).strip() for item in data if str(item).strip()]
            return ", ".join(cleaned) if cleaned else None
        if isinstance(data, str):
            return data.strip() or None
        raise serializers.ValidationError("Поле feeding_type должно быть списком строк или строкой.")

    def to_representation(self, value):
        if isinstance(value, list):
            return ", ".join(str(v) for v in value if v)
        return value


class RegimeAndBehaviorDataSerializer(serializers.Serializer):
    """Режим и поведение (все 11 полей необязательные + feeding_type списком)"""
    # Сон
    sleep_quality = serializers.CharField(required=False)
    had_awakenings = serializers.BooleanField(required=False)
    sleep_hours = serializers.FloatField(required=False)

    # Питание (принимает ["Грудное", "Смесь"] или строку, сохраняет через запятую)
    feeding_type = FlexibleFeedingTypeField(required=False)
    feeding_volume = serializers.CharField(required=False)

    # Стул
    stool_frequency = serializers.CharField(required=False)
    stool_consistency = serializers.CharField(required=False)
    stool_color = serializers.CharField(required=False)

    # Мочеиспускание
    urination_frequency = serializers.CharField(required=False)

    # Настроение и Активность
    mood = serializers.CharField(required=False)
    activity = serializers.CharField(required=False)

    def validate(self, attrs):
        # Проверяем, что передано хотя бы одно непустое поле из 11
        has_any_value = any(
            val is not None and val != "" and val != []
            for val in attrs.values()
        )
        if not has_any_value:
            raise serializers.ValidationError("Заполните хотя бы один показатель режима или поведения.")
        return attrs

class ChildIllnessSurveySerializer(serializers.ModelSerializer):
    # Обязательные поля со списком (чекбоксы)
    main_complaints = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=False
    )
    intensity = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=False
    )

    class Meta:
        model = ChildIllnessReport
        fields = [
            'id',
            'main_complaints',
            'started_at',
            'intensity',
            'file_attachment',
            'actions_taken',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']

class ChildHealthAnalysisProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChildHealthAnalysisProfile
        fields= ['anaylis_chilld']


class ChildCalendarEventSerializer(serializers.ModelSerializer):
    color_code = serializers.SerializerMethodField()

    class Meta:
        model = ChildCalendarEvent
        fields = [
            'id',
            'event_type',
            'title',
            'description',
            'scheduled_date',
            'is_completed',
            'completed_at',
            'parent_comment',
            'file_attachment',
            'reaction_text',
            'reaction_date',
            'color_code',
        ]
        read_only_fields = ['id', 'event_type', 'title', 'description', 'scheduled_date']

    def get_color_code(self, obj):
        # Цветовая индикация по ТЗ: синий - прививка, зеленый - осмотр, темно-зеленый - если есть реакция
        if obj.reaction_text:
            return "dark_green"
        return "blue" if obj.event_type == 'vaccine' else "green"

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')

        lang = 'ru'
        if request:
            accept_lang = request.headers.get('Accept-Language', 'ru')
            # Берём первые 2 символа (например, из 'uz-UZ,uz;q=0.9' получится 'uz')
            lang = accept_lang.split(',')[0].strip()[:2].lower()

        if lang == 'uz':
            data['title'] = instance.title_uz or instance.title
            data['description'] = instance.description_uz or instance.description
        elif lang == 'en':
            data['title'] = instance.title_en or instance.title
            data['description'] = instance.description_en or instance.description

        return data


class CompleteCheckupSerializer(serializers.Serializer):
    """Сериализатор для подтверждения осмотра (с необязательным комментарием и файлом)"""
    parent_comment = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    file_attachment = serializers.FileField(required=False, allow_null=True)


class AddVaccineReactionSerializer(serializers.Serializer):
    """Сериализатор для добавления реакции на пройденную прививку"""
    reaction_text = serializers.CharField(required=True, allow_blank=False)



class ConsultationHistoryItemSerializer(serializers.ModelSerializer):
    """Элемент списка 'История консультаций' внизу профиля врача (Иванова Марина | + 1 100 ₽)"""
    client_full_name = serializers.SerializerMethodField()

    class Meta:
        model = Consultation
        fields = ['id', 'client_full_name', 'doctor_earning', 'completed_at']

    def get_client_full_name(self, obj):
        parts = [p for p in (obj.client.lastname, obj.client.name) if p]
        return " ".join(parts) if parts else (obj.client.nickname or f"Пациент #{obj.client.id}")


class DoctorCabinetSerializer(serializers.ModelSerializer):
    """Полные данные для главного экрана 'Мой кабинет / Профиль' врача"""
    photo = serializers.SerializerMethodField()

    def get_photo(self, obj):
        return doctor_photo_url(obj, self.context.get('request'))

    experience_years = serializers.IntegerField(read_only=True)
    experience_display = serializers.CharField(read_only=True)
    service_commission_percent = serializers.IntegerField(read_only=True)
    doctor_payout = serializers.IntegerField(read_only=True)
    consultation_history = serializers.SerializerMethodField()
    reviews_count = serializers.SerializerMethodField()
    available_balance = serializers.IntegerField(read_only=True)

    class Meta:
        model = DoctorProfile
        fields = [
            'id',
            'full_name',
            'photo',
            'specialization',
            'education',
            'qualification',
            'practice_start_date',
            'experience_years',
            'experience_display',
            'rating',
            'balance',
            'reserved_balance',
            'available_balance',
            'reviews_count',
            'total_earned',
            'short_description',
            'consultation_price',
            'doctor_payout',
            'service_commission_percent',
            'is_online',
            'consultation_history',
        ]

    def get_consultation_history(self, obj):
        completed_qs = obj.doctor_consultations.filter(status='completed').select_related('client')[:20]
        return ConsultationHistoryItemSerializer(completed_qs, many=True).data

    def get_reviews_count(self, obj):
        return Consultation.objects.filter(doctor=obj, rating__isnull=False).count()

class DoctorProfileUpdateSerializer(serializers.ModelSerializer):
    """Экран 'Изменение профиля': врач меняет 'Коротко о себе' и 'Стоимость консультации для клиента'"""
    class Meta:
        model = DoctorProfile
        fields = ['short_description', 'consultation_price']

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=list(validated_data))
        return instance


class DoctorOnlineToggleSerializer(serializers.Serializer):
    """Переключатель статуса Online / Offline"""
    is_online = serializers.BooleanField(required=True, help_text="True — Online, False — Offline")


class DoctorReviewItemSerializer(serializers.ModelSerializer):
    """Отзыв о враче: строго оценка, дата и комментарий (без деталей консультации)."""
    comment = serializers.CharField(source='review_comment', read_only=True)
    date = serializers.SerializerMethodField()

    class Meta:
        model = Consultation
        fields = ['id', 'rating', 'date', 'comment']

    def get_date(self, obj):
        dt = obj.completed_at or getattr(obj, 'created_at', None)
        if not dt:
            return None
        local_dt = timezone.localtime(dt) if timezone.is_aware(dt) else dt
        return local_dt.strftime('%d.%m.%Y')

class DoctorConsultationQueueSerializer(serializers.ModelSerializer):
    """Экран 'Заявки': список назначенных врачу активных и завершённых консультаций"""
    client_full_name = serializers.SerializerMethodField()
    client_photo = serializers.SerializerMethodField()
    last_message_text = serializers.SerializerMethodField()
    time_display = serializers.SerializerMethodField()
    unread_For_doctor = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()

    class Meta:
        model = Consultation
        fields = [
            'id',
            'status',
            'status_display',
            'client_full_name',
            'client_photo',
            'last_message_text',
            'time_display',
            'unread_For_doctor',
        ]

    def get_client_full_name(self, obj):
        parts = [p for p in (obj.client.lastname, obj.client.name, obj.client.middle_name) if p]
        return " ".join(parts) if parts else f"Пациент #{obj.client.id}"

    def get_client_photo(self, obj):
        request = self.context.get('request')
        if obj.client.photo and request:
            return request.build_absolute_uri(obj.client.photo.url)
        return None

    def get_last_message_text(self, obj):
        if obj.status == 'completed':
            return "Сессия завершена"
        last_msg = obj.messages.last()
        if last_msg and last_msg.text:
            return last_msg.text
        return obj.initial_complaint or f"Здравствуйте {obj.doctor.full_name}!"

    def get_time_display(self, obj):
        last_msg = obj.messages.last()
        dt = last_msg.created_at if last_msg else obj.created_at
        return dt.strftime('%H:%M') if dt else ""

    def get_unread_For_doctor(self, obj):
        if obj.status == 'completed':
            return False
        return obj.messages.filter(sender_role='client', is_read=False).exists()

    def get_status_display(self, obj):
        return "Сессия завершена" if obj.status == 'completed' else "Активна"


class ConsultationMessageSerializer(serializers.ModelSerializer):
    """Сериализатор одного сообщения в чате"""
    time_display = serializers.SerializerMethodField()
    created_at_iso = serializers.DateTimeField(source='created_at', format='iso-8601', read_only=True)

    class Meta:
        model = ConsultationMessage
        fields = ['id', 'sender_role', 'text', 'file_attachment', 'is_read', 'time_display', 'created_at', 'created_at_iso']
        read_only_fields = ['id', 'sender_role', 'is_read', 'time_display', 'created_at']

    def get_time_display(self, obj):
        return timezone.localtime(obj.created_at).strftime('%H:%M') if obj.created_at else ""


class CompleteConsultationSerializer(serializers.Serializer):
    """
    Экран 'Вы завершили сессию':
    Единое поле 'Заключение врача', файл заключения и чекбокс очного осмотра.
    """
    doctor_conclusion = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Заключение врача"
    )
    conclusion_file = serializers.FileField(
        required=False,
        allow_null=True,
        help_text="Прикрепленный файл с заключением (при необходимости)"
    )
    needs_in_person_visit = serializers.BooleanField(
        required=False,
        default=False,
        help_text="Требуется ли очная встреча с врачом? (True/False)"
    )
class DoctorWithdrawCreateSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=5, max_value=500000, help_text="Сумма в целых рублях")
    request_id = serializers.UUIDField(help_text="Один UUID на подтверждение. При повторе сохраните тот же UUID.")
    payout_token = serializers.CharField(
        max_length=1024, write_only=True, trim_whitespace=False,
        help_text="payout_token из success_callback виджета выплат ЮKassa. Номер карты передавать нельзя.",
    )

    def validate(self, attrs):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Передайте только amount, request_id и payout_token.")
        token = attrs['payout_token']
        if not token.isascii() or not token.isprintable() or ' ' in token or not any(c.isalpha() for c in token):
            raise serializers.ValidationError({'payout_token': 'Нужен токен виджета ЮKassa.'})
        return attrs


class DoctorWithdrawalListSerializer(serializers.ModelSerializer):
    short_masked_card = serializers.CharField(read_only=True)
    amount_display = serializers.SerializerMethodField()
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    date_display = serializers.DateTimeField(source='created_at', format='%d.%m.%Y', read_only=True)

    class Meta:
        model = DoctorWithdrawal
        fields = [
            'id', 'request_id', 'short_masked_card', 'amount', 'amount_display', 'status',
            'status_display', 'date_display', 'created_at', 'finished_at', 'failure_reason', 'test_mode',
        ]

    def get_amount_display(self, obj):
        prefix = '- ' if obj.status == 'approved' else ''
        return prefix + f'{obj.amount:,} ₽'.replace(',', ' ')


class DoctorWithdrawalDetailSerializer(DoctorWithdrawalListSerializer):
    full_masked_card = serializers.CharField(read_only=True)

    class Meta(DoctorWithdrawalListSerializer.Meta):
        fields = DoctorWithdrawalListSerializer.Meta.fields + ['full_masked_card', 'payout_id']


class DoctorWithdrawalHistorySerializer(serializers.Serializer):
    available_balance = serializers.IntegerField()
    balance = serializers.IntegerField()
    reserved_balance = serializers.IntegerField()
    account_id = serializers.CharField(allow_null=True)
    test_mode = serializers.BooleanField()
    withdrawals = DoctorWithdrawalListSerializer(many=True)


class DoctorWithdrawalResultSerializer(serializers.Serializer):
    available_balance = serializers.IntegerField()
    balance = serializers.IntegerField()
    reserved_balance = serializers.IntegerField()
    transaction = DoctorWithdrawalDetailSerializer()
    message = serializers.CharField()


class ClientCreateConsultationSerializer(serializers.Serializer):
    """
    Экран 2: 'Кратко опишите свою проблему' + 'Прикрепить файл'
    """
    complaint = serializers.CharField(
        required=True,
        help_text="Что вас беспокоит? (описание проблемы или вопрос)"
    )
    file_attachment = serializers.FileField(
        required=False,
        allow_null=True,
        help_text="Прикрепленный файл: фотография, документ или результат анализа"
    )


class ClientPayConsultationSerializer(serializers.Serializer):
    """
    Экран 4: 'Оплата консультации' (тестовый режим без реального эквайринга)
    """
    PAYMENT_CHOICES = (
        ('card', 'VISA / MASTERCARD'),
        ('sbp', 'СБП'),
        ('yookassa', 'ЮKassa'),
        ('cryptomus', 'Cryptomus'),
    )
    payment_method = serializers.ChoiceField(
        choices=PAYMENT_CHOICES,
        default='card',
        required=False,
        help_text="Выбранный способ оплаты"
    )


class ClientConsultationPaymentResponseSerializer(serializers.Serializer):
    payment_expires_at = serializers.DateTimeField(allow_null=True, help_text='Срок оплаты в ISO 8601.')
    payment_remaining_seconds = serializers.IntegerField(help_text='Остаток из 600 секунд до конца оплаты.')
    payment_expired = serializers.BooleanField(help_text='При true удалите старую ссылку и предложите новую заявку.')
    message = serializers.CharField()
    next_action = serializers.ChoiceField(choices=['pay', 'open_payment', 'check_payment', 'open_chat', 'open_result', 'new_consultation'])
    is_chat_active = serializers.BooleanField()
    doctor = serializers.DictField(help_text='id, full_name и specialization выбранного врача.')
    code = serializers.CharField(required=False)
    consultation_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=Consultation.STATUS_CHOICES, help_text='Статус консультации.')
    is_paid = serializers.BooleanField(help_text='Подтверждена ли оплата консультации.')
    room_name = serializers.CharField(allow_null=True, help_text='Имя комнаты после подтверждения оплаты.')
    payment_id = serializers.UUIDField(allow_null=True, help_text='ID созданного платежа.')
    payment_status = serializers.ChoiceField(
        choices=ConsultationPayment.Status.choices,
        allow_null=True,
        help_text='Статус платежа. `null`, если счёт ещё не создан.',
    )
    confirmation_url = serializers.URLField(allow_blank=True, help_text='Ссылка на страницу оплаты ЮKassa.')
    price = serializers.IntegerField(help_text='Стоимость консультации в рублях.')
    test_mode = serializers.BooleanField(allow_null=True, help_text='Создан ли платёж в тестовом магазине.')


class DoctorCallActionSerializer(serializers.Serializer):
    call_id = serializers.IntegerField(
        required=False, min_value=1, max_value=2**63-1,
        help_text='ID попытки звонка из чата. Обязателен для connected. Передавайте и при завершении.',
    )
    action = serializers.ChoiceField(
        choices=('connected', 'end'), default='end',
        help_text='connected после подключения звука собеседника. Пустой POST завершает звонок.',
    )

    def validate(self, attrs):
        if attrs['action'] == 'connected' and 'call_id' not in attrs:
            raise serializers.ValidationError({'call_id': 'Укажите идентификатор звонка.'})
        return attrs


class ClientCallResponseSerializer(DoctorCallActionSerializer):
    action = serializers.ChoiceField(
        choices=('accept', 'decline', 'connected', 'end'),
        help_text='accept для получения токена, connected при подключении звука, decline для отказа, end при завершении.',
    )


class ClientReviewConsultationSerializer(serializers.Serializer):
    """
    Экран 9: 'Оцените консультацию с врачом' (1-5 звезд + комментарий)
    """
    rating = serializers.IntegerField(
        min_value=1,
        max_value=5,
        required=True,
        help_text="Оценка от 1 до 5 звезд"
    )
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Комментарий (отзыв о консультации)"
    )
