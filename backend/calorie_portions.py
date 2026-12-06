from collections import defaultdict, deque
from math import isfinite


TOTAL_FIELDS = ('вес', 'ккал', 'белок', 'жир', 'углеводы', 'клетчатка')
EXTRA_NUTRIENTS = ('витамин', 'минерал')
PLAIN_WATER_NAMES = {
    'вода', 'чистая вода', 'питьевая вода', 'обычная вода', 'вода питьевая',
    'негазированная вода', 'вода без газа', 'газированная вода', 'минеральная вода',
    'water', 'plain water', 'drinking water', 'mineral water', 'still water', 'sparkling water',
    'suv', 'ichimlik suvi', 'toza suv',
}


def food_name(item):
    return ' '.join(item['еда'].casefold().replace('ё', 'е').split())


def portion_totals(detail):
    return {key: round(sum(float(item.get(key) or 0) for item in detail), 2) for key in TOTAL_FIELDS}


def edit_food_portions(original, submitted, water_intake):
    """Apply structured weight edits and removals to the stored portions."""
    original_by_name = defaultdict(deque)
    for item in original:
        if not isinstance(item, dict) or not isinstance(item.get('еда'), str):
            return None
        original_by_name[food_name(item)].append(item)

    requested_by_name = defaultdict(list)
    for item in submitted:
        requested_by_name[food_name(item)].append(item)

    # Some clients send both versions of the edited card in a confirmation.
    replaced = set()
    for name, items in requested_by_name.items():
        originals = original_by_name[name]
        if len(originals) == 1 and len(items) > 1:
            old_weight = float(originals[0].get('вес') or 0)
            changed_items = [item for item in items if item['вес'] != old_weight]
            if len(changed_items) == 1:
                replaced.update(id(item) for item in items if item is not changed_items[0])

    detail = []
    for item in submitted:
        if id(item) in replaced:
            continue
        name = food_name(item)
        if not original_by_name[name]:
            return None

        old_item = original_by_name[name].popleft()
        old_weight = float(old_item.get('вес') or 0)
        new_weight = item['вес']
        if not isfinite(old_weight) or old_weight <= 0 or new_weight <= 0:
            return None

        if new_weight == old_weight:
            detail.append(old_item)
            continue

        updated = {**old_item, 'вес': new_weight}
        ratio = new_weight / old_weight
        for field in TOTAL_FIELDS[1:]:
            updated[field] = 0 if name in PLAIN_WATER_NAMES else round(float(old_item.get(field) or 0) * ratio, 2)
        for field in EXTRA_NUTRIENTS:
            if field in old_item:
                updated[field] = round(float(old_item[field] or 0) * ratio, 2)
        if name in PLAIN_WATER_NAMES:
            updated['вода'] = round(new_weight / 1000, 4)
        elif 'вода' in old_item:
            updated['вода'] = round(float(old_item['вода'] or 0) * ratio, 4)
        detail.append(updated)

    def listed_water(items):
        return sum(float(item.get('вес') or 0) for item in items if food_name(item) in PLAIN_WATER_NAMES) / 1000

    unlisted_water = max(float(water_intake or 0) - listed_water(original), 0)
    return {
        'message': 'Изменения сохранены',
        'detail': detail,
        'total': portion_totals(detail),
        'water_intake': round(unlisted_water + listed_water(detail), 4),
    }
