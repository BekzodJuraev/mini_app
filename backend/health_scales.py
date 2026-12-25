"""Read saved profile scores without recalculating them or filling gaps with zero."""
import json
import math
import re


def _number(value):
    if isinstance(value, str):
        try:
            value = float(value.strip().replace(',', '.'))
        except ValueError:
            return None
    if type(value) in (float, int) and 0 <= value <= 10 and math.isfinite(value):
        return value
    return None


def read_scales(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if isinstance(raw, list):
        raw = {row['name']: row.get('value') for row in raw
               if isinstance(row, dict) and isinstance(row.get('name'), str)}
    if not isinstance(raw, dict):
        return {}
    result = {}
    for name, value in raw.items():
        if not name.strip():
            continue
        if isinstance(value, dict):
            parts = {key.strip(): score for key, part in value.items()
                     if (score := _number(part)) is not None}
            if 'Общий показатель' not in parts:
                for alias in ('Общей показатель', 'Общее состояние'):
                    if alias in parts:
                        parts['Общий показатель'] = parts.pop(alias)
                        break
            if parts:
                result[name.strip()] = parts
        elif (score := _number(value)) is not None:
            result[name.strip()] = score
    return result


def scale_rows(profile):
    return [{'name': name, 'value': value} for name, value in read_scales(profile.health_system).items()]


def scale_summary(profile):
    """Match the 0–10 score, percentage and color displayed by the app."""
    result = {}
    for name, value in read_scales(profile.health_system).items():
        score = value.get('Общий показатель') if isinstance(value, dict) else value
        if score is not None:
            result[name] = {
                'score': score, 'percent': round(score * 10, 2),
                'color': 'red' if score < 4 else 'yellow' if score < 8 else 'blue',
            }
    return result


SCALE_QUERY = re.compile(
    r'\b(?:шкал\w*|показател\w* здоровья|статистик\w* здоровья|общ\w+ тонус\w*|'
    r'health (?:stats|statistics|indicators?|scores?|bars?)|scales?|shkala\w*|salomatlik ko.rsatkich\w*)\b',
    re.IGNORECASE,
)
