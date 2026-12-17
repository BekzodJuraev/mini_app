"""Fixed app copy shared by the notification bell and scheduled reminders."""

import re


_LANGUAGES = {"ru": 0, "en": 1, "uz": 2}
_TEXT = {
    "data_update": ("Обновление данных", "Data update", "Ma’lumotlarni yangilash"),
    "enter_data": ("Ввести данные", "Enter data", "Ma’lumotlarni kiritish"),
    "medication": ("Напоминание о приёме лекарства", "Medication reminder", "Dori qabul qilish eslatmasi"),
    "food": ("Сегодня нет записей о питании", "No meals logged today", "Bugun ovqatlanish qayd etilmagan"),
    "calories": ("Превышение дневной нормы калорий", "Daily calorie limit exceeded", "Kunlik kaloriya me’yori oshib ketdi"),
    "habit": ("Подтвердите выполнение привычки", "Confirm your habit", "Odatni bajarganingizni tasdiqlang"),
    "missed_habit": ("Привычка не выполнена", "Habit not completed", "Odat bajarilmadi"),
    "missed_medication": ("Вы пропустили приём лекарства", "Missed medication", "Dori qabul qilishni o‘tkazib yubordingiz"),
    "pressure": ("Пора измерить давление", "Time to check your blood pressure", "Qon bosimingizni o‘lchash vaqti keldi"),
    "crash": ("Краш тест", "Crash test", "Kresh-test"),
    "symptoms": ("Выбор симптомов", "Symptom selection", "Alomatlarni tanlash"),
    "lifestyle": ("Оценка образа жизни", "Lifestyle assessment", "Turmush tarzini baholash"),
    "stairs": ("Тест на лестнице", "Stair test", "Zinapoya testi"),
    "rest": ("Тест в состоянии покоя", "Resting test", "Tinch holatdagi test"),
    "stange": ("Проба Штанге", "Stange test", "Shtange sinovi"),
    "genchi": ("Проба Генчи", "Genchi test", "Genchi sinovi"),
    "ruffier": ("Тест Руфье", "Ruffier test", "Rufye testi"),
    "kotov": ("Проба Котова", "Kotov test", "Kotov sinovi"),
    "martinet": ("Проба Мартинэ", "Martinet test", "Martine sinovi"),
    "cooper": ("Тест Купера", "Cooper test", "Kuper testi"),
}

_REMINDERS = {
    "food": ("📸", (
        "Добавьте фото еды, чтобы корректно рассчитать дневную норму.",
        "Add a photo of your meal to calculate your daily intake.",
        "Kunlik iste’molni hisoblash uchun taom rasmini qo‘shing.",
    )),
    "calories": ("⚠️", (
        "Сегодня вы превысили рекомендуемую норму.",
        "You’ve exceeded your recommended calorie intake today.",
        "Bugun tavsiya etilgan kaloriya me’yoridan oshdingiz.",
    )),
    "habit": ("🔔", (
        "Отметьте привычку как выполненную.",
        "Mark your habit as completed.",
        "Odatni bajarilgan deb belgilang.",
    )),
    "missed_habit": ("⚠️", (
        "Сегодня привычка не была отмечена.",
        "You haven’t marked this habit as completed today.",
        "Bugun bu odatni bajarilgan deb belgilamadingiz.",
    )),
    "missed_medication": ("⚠️", (
        "Сегодня лекарство не было отмечено как принятое.",
        "You haven’t marked this medication as taken today.",
        "Bugun bu dorini qabul qilganingizni belgilamadingiz.",
    )),
    "pressure": ("🩺", (
        "Измерьте давление и внесите данные в приложение.",
        "Measure your blood pressure and enter the reading in the app.",
        "Qon bosimingizni o‘lchang va natijani ilovaga kiriting.",
    )),
    "medication": ("💊", (
        "*Категория:* {category}\n*Название:* {name}\n*Курс (дней):* {day}\n*Приёмов в день:* {time_day}\n*Способ приёма:* {method}",
        "*Category:* {category}\n*Name:* {name}\n*Course (days):* {day}\n*Doses per day:* {time_day}\n*How to take:* {method}",
        "*Toifa:* {category}\n*Nomi:* {name}\n*Kurs (kun):* {day}\n*Kunlik qabul soni:* {time_day}\n*Qabul qilish usuli:* {method}",
    )),
}


def _normalized(value):
    return value.strip().strip("*: ").casefold().replace("ё", "е")


# Older entries can contain a translated title, optionally with an emoji or Markdown.
_KEYS = {_normalized(title): key for key, titles in _TEXT.items() for title in titles}
_DECORATED = re.compile(r"^([\s*📸🔔💊🩺⚠️]*)(.*?)([\s:*]*)$")


def notification_labels(language):
    index = _LANGUAGES.get(language, 0)
    return {key: _TEXT[key][index] for key in ("data_update", "enter_data", "medication", "food")}


def localized_title(value, language):
    match = _DECORATED.fullmatch(value)
    if not match:
        return value, None
    before, title, after = match.groups()
    key = _KEYS.get(_normalized(title))
    if not key:
        return value, None
    index = _LANGUAGES.get(language, 0)
    button = _TEXT["enter_data"][index] if key == "data_update" else None
    return before + _TEXT[key][index] + after, button


def reminder_text(key, language, **values):
    index = _LANGUAGES.get(language, 0)
    emoji, bodies = _REMINDERS[key]
    body = bodies[index].format(**values)
    return f"{emoji} *{_TEXT[key][index]}*\n\n{body}"
