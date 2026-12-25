"""Personal symptom reports for the chat score and the monthly report."""
import re
from copy import deepcopy
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from .health_scales import SCALE_QUERY
from .models import Chat, Profile
from .profile_time import get_profile_timezone
from .prompt import recalculate_health_math


SYSTEMS = {
    'breathing': 'Дыхательная система',
    'chest': 'Сердечно-сосудистая система',
    'digestion': 'Пищеварительная система',
    'movement': 'Опорно-двигательный аппарат',
}
OVERALL = 'Общий показатель'
FLEXIBILITY = 'Гибкость суставов'
KINDS = {'mild', 'severe', 'improved', 'resolved', 'reported'}
THIRD_PARTY = re.compile(
    r'\b(?:ребен\w*|детей|малыш\w*|сын[ау]?|доч(?:ь|к\w*|ери)|мам[аые]|пап[аые]|муж[ау]?|жен[аые]|'
    r'собак\w*|кошк\w*|кот[ау]?|питом\w*|у него|у нее|у друга|у подруги)\b'
)
HYPOTHETICAL = re.compile(
    r'^(?:что (?:такое|значит)|как (?:лечить|распознать)|может ли|если бы|какие причины|какое давление)'
    r'|\bесли (?:бы |у человека |я )?(?:не могу|будет|заболит|появится|случится)|^что делать,? если'
)
TOPICS = {
    'breathing': r'одышк|задыха|дышать|дыхани|воздуха|удушь|вдохнуть',
    'chest': r'(?:дав|бол|сжим|жжет|сдав|тяжест|жжени|стесн).{0,28}(?:груд|сердц)|(?:груд|сердц).{0,25}(?:дав|бол|сжим|жжет|сдав|тяжест)',
    'digestion': r'живот|желуд|рвот|меня рвет|тошн|вырвало|не могу.{0,20}\b(?:пить|удержать воду)|воду не получается пить',
    'movement': r'лодыж|голеностоп|колен|сустав|стоп[ауые]|опереться на ног|наступ\w* на ног|ходить|хожу|идти без помощи',
}
RESOLVED = re.compile(
    r'\b(?:прош(?:ла|ли|ло|ел)(?! (?:недел|час|день|месяц|осмотр|обследован|лечение))|исчез\w*|отпустило|'
    r'перестал\w* болеть|больше не (?:болит|задыхаюсь)|восстановил\w*|снова (?:могу |нормально )?(?:дышать|ходить|пить))\b'
)
IMPROVED = re.compile(r'полегчало|улучш\w*|стало (?:намного |гораздо )?(?:лучше|легче)|уменьшил\w*|стих\w*')
SYMPTOM = re.compile(
    r'\bбол(?:ит|ят|ь(?!ш)|ел)|давит|давлени|сдавл|опух|отек|одышк|задыха|тяжело дышать|'
    r'рвот|тошн|температур|головокруж|сыпь|кашель|кашляю|насморк|першит|заложен нос|слабость|недомоган'
)
NEGATED = re.compile(
    r'одышки нет|нет одышки|не задыхаюсь|не болит|нет боли|боли нет|нет давления в груди|'
    r'не давит|не тошнит|рвоты нет|нет рвоты'
)


def _severe(topic, text):
    if topic == 'movement':
        return re.search(r'(?:не могу|невозможно|не получается|не в силах|не удается|не может).{0,32}(?:наступ|встать|ходить|идти|опереться|опираться)|(?:ходить|идти|передвигаться) (?:могу )?только с помощ', text)
    if topic == 'breathing':
        return re.search(r'задыхаюсь|не могу.{0,24}(?:дышать|вдохнуть|договорить|сказать|произнести)|(?:одышка|дышать).{0,24}в покое|не хватает воздуха в покое', text)
    if topic == 'chest':
        return re.search(r'\bсильн|холодн\w* пот|в (?:лев\w* |прав\w* )?рук|отдает|сдавлива|сжимает', text)
    if topic == 'digestion':
        return re.search(r'(?:не могу|не удается|не получается|невозможно).{0,25}\b(?:пить|удерж|воду|жидкост)|(?:воды|водой|воды меня) рвет', text) or (
            'сильн' in text and re.search(r'рвот|рвет', text)
        )
    return False


def classify_events(message, sections=(), previous_topic=None):
    """Combine semantic tags with a local pass that also works on pre-migration chat history."""
    text = ' '.join((message or '').lower().replace('ё', 'е').split())
    if not text or THIRD_PARTY.search(text) or HYPOTHETICAL.search(text):
        return {}
    if set(sections).intersection({'user_children_health', 'user_pets', 'user_family_members'}):
        return {}
    events = {}
    for section in sections:
        prefix, _, tag = section.partition(':')
        topic, _, kind = tag.partition(':')
        if prefix == 'event' and topic in SYSTEMS and kind in KINDS:
            events[topic] = kind

    # Scope improvement and severity to the clause naming the symptom.
    for clause in re.split(r'[;!?]|\.\s+|,\s*(?:но|а)\s+|,\s*(?=сейчас |теперь )', text):
        topics = [key for key, pattern in TOPICS.items() if re.search(pattern, clause)]
        positive = re.sub(r'\bне (?:прош\w*|стало (?:лучше|легче)|улучш\w*|исчез\w*|уменьшил\w*)', '', clause)
        recovery = 'resolved' if RESOLVED.search(positive) else 'improved' if IMPROVED.search(positive) else None
        if not topics and recovery and (len(events) == 1 or previous_topic):
            topics = [next(iter(events)) if len(events) == 1 else previous_topic]
        for topic in topics:
            if recovery:
                events[topic] = recovery
            elif NEGATED.search(clause):
                events.pop(topic, None)
            elif _severe(topic, clause):
                events[topic] = 'severe'
            elif SYMPTOM.search(clause):
                if re.search(r'немного|слегка|несильно|легкая|чуть-чуть', clause):
                    events[topic] = 'mild'
                else:
                    events.setdefault(topic, 'reported')
    if not events and not NEGATED.search(text):
        # A follow-up question must not hide a symptom statement in the same message.
        has_personal_onset = ONSET.search(text) and SYMPTOM.search(text)
        if SCALE_QUERY.search(text) and not SYMPTOM.search(text):
            return {}
        if 'health_update' in sections or has_personal_onset or (not sections and SYMPTOM.search(text) and '?' not in text):
            events['general'] = 'reported'
    return events


def _last_event(profile, topic):
    previous = profile.chat.filter(health_events__has_key=topic).order_by('-id').values_list('health_events', flat=True).first()
    return previous[topic] if previous else {}


def _change_score(scores, previous, kind):
    # Product display rules on the existing 1–10 scale. Never infer pulse or blood pressure.
    current = scores.get(OVERALL)
    if type(current) not in (int, float):
        return {}
    baseline = previous.get('baseline', current) if previous.get('kind') != 'resolved' else current
    result = {'baseline': baseline}
    if kind == 'severe':
        value = min(current, 3.9)
    elif kind == 'mild':
        value = min(current, max(1, baseline - 0.2))
    elif kind in ('improved', 'resolved'):
        if previous.get('kind') == 'resolved':
            return result
        if 'baseline' not in previous:
            # Earlier messages may predate event tracking. Use a modest step, never a reset to 10.
            baseline = result['baseline'] = min(10, current + 1)
        value = max(current, baseline if kind == 'resolved' else (current + baseline) / 2)
    else:
        return result
    scores[OVERALL] = round(value, 1)
    if FLEXIBILITY in scores and isinstance(scores[FLEXIBILITY], (float, int)):
        original = previous.get('flexibility', scores[FLEXIBILITY]) if previous.get('kind') != 'resolved' else scores[FLEXIBILITY]
        result['flexibility'] = original
        if kind == 'severe':
            scores[FLEXIBILITY] = min(scores[FLEXIBILITY], 2.5)
        elif kind in ('improved', 'resolved'):
            scores[FLEXIBILITY] = original if kind == 'resolved' else round((original + scores[FLEXIBILITY]) / 2, 1)
    return result


@transaction.atomic
def save_chat(profile, question, answer, sections):
    """Store the message and its immediate score changes together, in profile order."""
    profile = Profile.objects.select_for_update().get(pk=profile.pk)
    last = profile.chat.order_by('-id').values_list('health_events', 'question', 'created_at').first()
    previous = {}
    if last and last[2] and last[2] >= timezone.now() - timedelta(days=1):
        previous = last[0] if last[0] is not None else classify_events(last[1])
    topic = next(iter(previous)) if len(previous) == 1 else None
    kinds = classify_events(question, sections, topic)
    events = {}
    state = deepcopy(profile.health_system or {})
    for key, kind in kinds.items():
        event = events[key] = {'kind': kind}
        name = SYSTEMS.get(key)
        if not name or name not in state:
            continue
        nested = isinstance(state[name], dict)
        scores = state[name] if nested else {OVERALL: state[name]}
        event.update(_change_score(scores, _last_event(profile, key), kind))
        if not nested:
            state[name] = scores[OVERALL]
    if state != (profile.health_system or {}):
        recalculate_health_math(state, preserve_overall=True)
        Profile.objects.filter(pk=profile.pk).update(previous_health_system=profile.health_system, health_system=state)
    chat = Chat.objects.create(profile=profile, question=question, answer=answer, health_events=events)
    return chat, bool(kinds) and all(kind == 'reported' for kind in kinds.values())


MONTHS = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
          'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')
ONSET = re.compile(
    r'\b(?:со?|начал(?:ись|ся|ась|ось)|появил(?:ись|ся|ась|ось))\s+'
    r'(?:(?P<relative>позавчера(?:шнего|шней)?|вчера(?:шнего|шней)?|сегодня(?:шнего|шней)?)'
    r'|(?P<day>\d{1,2})(?:\.(?P<number>\d{1,2})|\s+(?P<month>' + '|'.join(MONTHS) + r'))'
    r'(?:[. ](?P<year>\d{4}))?)\b'
    r'(?:\s+(?P<part>утра|утром|дня|днем|вечера|вечером|ночи|ночью))?\b'
)


def symptom_onset(message, sent_on):
    """Resolve explicit onset against the local message date, never the export date."""
    text = ' '.join(message.lower().replace('ё', 'е').split())
    match = ONSET.search(text)
    if not match:
        return None
    if match['relative']:
        relative = match['relative']
        days = 2 if relative.startswith('позавчера') else 1 if relative.startswith('вчера') else 0
        day = sent_on - timedelta(days=days)
    else:
        month = int(match['number']) if match['number'] else MONTHS.index(match['month']) + 1
        year = int(match['year'] or sent_on.year)
        if not match['year'] and (month, int(match['day'])) > (sent_on.month, sent_on.day):
            year -= 1
        try:
            day = sent_on.replace(year=year, month=month, day=int(match['day']))
        except ValueError:
            return None
        if day > sent_on:
            return None
    part = match['part'] or ''
    part = {'утра': 'утром', 'дня': 'днём', 'днем': 'днём', 'вечера': 'вечером', 'ночи': 'ночью'}.get(part, part)
    return f'{day:%d.%m.%Y} {part}'.strip()


def report_chat_events(profile, report_at):
    tz = get_profile_timezone(profile)
    first = timezone.localdate(report_at, tz) - timedelta(days=29)
    messages = profile.chat.filter(
        created_at__gte=datetime.combine(first, time.min, tzinfo=tz), created_at__lte=report_at,
    ).order_by('created_at', 'pk').values_list('created_at', 'question', 'health_events')
    rows = []
    previous_topic = None
    previous_at = None
    for created, question, stored in messages.iterator():
        if previous_at and created - previous_at > timedelta(days=1):
            previous_topic = None
        previous_at = created
        if stored is None or (not stored and ONSET.search((question or '').lower())):
            kinds = classify_events(question, previous_topic=previous_topic)
        else:
            kinds = {key: event['kind'] for key, event in stored.items()}
        previous_topic = next(iter(kinds)) if len(kinds) == 1 else None
        if not kinds or not question:
            continue
        sent = timezone.localtime(created, tz)
        recovery_only = all(kind in ('improved', 'resolved') for kind in kinds.values())
        rows.append({
            'дата_сообщения': sent.strftime('%d.%m.%Y %H:%M'),
            'начало_симптомов': None if recovery_only else symptom_onset(question, sent.date()),
            'сообщение': ' '.join(question.split())[:400],
            'изменения': {SYSTEMS.get(k, 'Самочувствие'): v for k, v in kinds.items()},
        })
    return rows
