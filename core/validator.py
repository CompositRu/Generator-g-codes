"""
Валидация входных данных для генератора G-кодов.

Проверяет наличие всех необходимых параметров в словаре конфигурации.
"""

from math import inf, isfinite
from typing import Dict, Any

from .traversal import NEW_KEYS

HEADS_KEY = "Игольницы (ИП головы)"
SELECTED_KEY = "Выбранная игольница (ИП игольница)"


def head_geometry_error(x, y, spacing_x, spacing_y) -> str:
    """Проверяет геометрию, в том числе при вызове генератора без GUI."""
    for axis, count, spacing in (('X', x, spacing_x), ('Y', y, spacing_y)):
        if type(count) is not int or count <= 0:
            return f'Количество игл по {axis} должно быть целым положительным числом.'
        if type(spacing) not in (int, float) or not 0 < spacing < inf:
            return f'Шаг игл по {axis} должен быть конечным положительным числом.'
        try:
            finite_size = isfinite(count * spacing)
        except OverflowError:
            finite_size = False
        if not finite_size:
            return f'Размер игольницы по {axis} слишком велик.'
    return ''


def head_error(name, head) -> str:
    """Возвращает причину, по которой запись heads.json нельзя использовать."""
    if not isinstance(name, str) or not name.strip():
        return 'Имя игольницы не должно быть пустым.'
    if not isinstance(head, dict):
        return 'Отсутствуют параметры игольницы.'
    if not isinstance(head.get('path'), str):
        return 'Не задано имя файла изображения (path).'
    return head_geometry_error(head.get('X'), head.get('Y'),
                               head.get('needle_spacing_x'), head.get('needle_spacing_y'))


def prepare_heads_for_save(items):
    """Проверяет пары (имя, параметры) до сборки словаря, сохраняя исходные данные."""
    result = {}
    seen = set()
    for name, head in items:
        key = name.strip().casefold()
        if key in seen:
            raise ValueError(f'Имя игольницы «{name}» повторяется без учёта регистра.')
        seen.add(key)
        if isinstance(head, dict):
            head = head.copy()
            for field in ('X', 'Y', 'needle_spacing_x', 'needle_spacing_y'):
                value = head.get(field)
                # Бесконечность и NaN должны дать ошибку, а положительный шаг может быть < 1.
                if type(value) in (int, float) and -inf < value <= 0:
                    head[field] = 1 if field in ('X', 'Y') else 1.0
        error = head_error(name, head)
        if error:
            raise ValueError(f'Игольница «{name}». {error}')
        result[name] = head
    return result


def check_dict_keys(data_dict: Dict[str, Any]) -> str:
    """
    Проверяет обязательные ключи и параметры выбранной игольницы.

    Args:
        data_dict: Словарь с параметрами генерации

    Returns:
        Пустая строка при успехе, иначе имя отсутствующего параметра или описание ошибки.
    """
    base_list = [
        "Количество слоёв",
        "Количество слоёв",
        "Количество пустых слоёв",
        "Толщина слоя (мм)",
        "Пробивка",
        "Расстояние от каркаса до головы перед ударом (мм)",
        "Скорость (мм/мин)",
        "Параметры паттерна",
        "Количество шагов головы",
        "Позиция при ручной укладки слоя",
        "Случайный порядок ударов",
        "Случайные смещения",
        "Коэффициент случайных смещений",
        "Автоматическая генерация имени файла"
    ]
    pattern_list = ['Кол-во ударов']
    probivka_list = ['Пробивка с нарастанием глубины', 'Начальная глубина удара (мм)', 'Глубина удара (мм)']
    xy_list = ['X', 'Y']
    position_list = ['X', 'Y', 'Z', 'Пауза в конце слоя (сек)', 'Звуковой сигнал (сек)', 'Режим звукового сигнала', 'Рост Z с каждым слоем']

    for item in base_list:
        if item not in data_dict:
            return item

    traversal_keys = (NEW_KEYS if any(key in data_dict for key in NEW_KEYS)
                      else ('Чередование направлений прохода слоя',))
    for item in traversal_keys:
        if item not in data_dict:
            return item

    for item in pattern_list:
        if item not in data_dict["Параметры паттерна"]:
            return item + ' в ' + "Параметры паттерна"

    for item in probivka_list:
        if item not in data_dict["Пробивка"]:
            return item + ' в ' + "Пробивка"

    for item in xy_list:
        if item not in data_dict["Количество шагов головы"]:
            return item + ' в ' + "Количество шагов головы"

    for item in position_list:
        if item not in data_dict["Позиция при ручной укладки слоя"]:
            return item + ' в ' + "Позиция при ручной укладки слоя"

    for item in (HEADS_KEY, SELECTED_KEY):
        if item not in data_dict:
            return item

    name = data_dict[SELECTED_KEY]
    heads = data_dict[HEADS_KEY]
    if not isinstance(heads, dict) or not isinstance(name, str) or name not in heads:
        return f'Выбранная игольница «{name}» отсутствует в heads.json.'
    error = head_error(name, heads[name])
    return f'Игольница «{name}». {error}' if error else ''
