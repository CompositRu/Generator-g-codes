"""Настройки обхода по ролям: внутри полосы и между полосами."""

from dataclasses import dataclass
from math import fsum, hypot, isclose
from typing import Any, Mapping


DIRECTION_AUTO = 'Авто'
DIRECTION_X = 'Вдоль X'
DIRECTION_Y = 'Вдоль Y'
DIRECTION_OPTIONS = [DIRECTION_AUTO, DIRECTION_X, DIRECTION_Y]

ORDER_SEQUENTIAL = 'По очереди'
ORDER_CENTER = 'Из середины к краям'
ORDER_OPTIONS = [ORDER_SEQUENTIAL, ORDER_CENTER]

NEW_KEYS = ('Направление полос', 'Обход внутри полосы', 'Порядок полос')

_LEGACY_DIRECTION_X = 'Сектора вдоль X'
_LEGACY_DIRECTION_Y = 'Сектора вдоль Y'
_LEGACY_CENTER = 'Из центра'
_LEGACY_ORDER_OPTIONS = [
    ORDER_SEQUENTIAL, 'Сначала чётные', 'Сначала нечётные', _LEGACY_CENTER, 'В центр',
]


def _value(value: Any) -> Any:
    return value['value'] if isinstance(value, dict) else value


def _normalize_order(order: str) -> str:
    return ORDER_CENTER if order == _LEGACY_CENTER else order


@dataclass(frozen=True)
class TraversalSettings:
    direction: str = DIRECTION_AUTO
    within_order: str = ORDER_SEQUENTIAL
    between_order: str = ORDER_SEQUENTIAL
    legacy: bool = False
    legacy_alternation: bool = False

    def __post_init__(self) -> None:
        directions = {
            _LEGACY_DIRECTION_X: DIRECTION_X,
            _LEGACY_DIRECTION_Y: DIRECTION_Y,
        }
        object.__setattr__(self, 'direction', directions.get(self.direction, self.direction))
        object.__setattr__(self, 'within_order', _normalize_order(self.within_order))
        object.__setattr__(self, 'between_order', _normalize_order(self.between_order))
        if self.direction not in DIRECTION_OPTIONS:
            raise ValueError(f'Неизвестное направление полос: {self.direction}')
        if self.within_order not in ORDER_OPTIONS:
            raise ValueError(f'Неизвестный обход внутри полосы: {self.within_order}')
        # При изменении соседнего поля старый внешний порядок не теряется.
        allowed_between = ORDER_OPTIONS + ['Сначала чётные', 'Сначала нечётные', 'В центр']
        if self.between_order not in allowed_between:
            raise ValueError(f'Неизвестный порядок полос: {self.between_order}')

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> 'TraversalSettings':
        """Читает новую модель либо сохраняет семантику старой конфигурации."""
        if any(key in data for key in NEW_KEYS):
            return cls(
                direction=_value(data.get(NEW_KEYS[0], DIRECTION_AUTO)),
                within_order=_value(data.get(NEW_KEYS[1], ORDER_SEQUENTIAL)),
                between_order=_value(data.get(NEW_KEYS[2], ORDER_SEQUENTIAL)),
            )
        return cls(
            direction=_value(data.get('Направление рядов', _LEGACY_DIRECTION_X)),
            within_order=ORDER_SEQUENTIAL,
            between_order=_value(data.get('Порядок прохождения рядов', ORDER_SEQUENTIAL)),
            legacy=True,
            legacy_alternation=bool(data.get('Чередование направлений прохода слоя', False)),
        )

    def to_data(self) -> dict:
        """Возвращает только ключи соответствующего формата, не меняя исходные данные."""
        if self.legacy:
            direction = (_LEGACY_DIRECTION_Y if self.direction == DIRECTION_Y
                         else _LEGACY_DIRECTION_X)
            order = _LEGACY_CENTER if self.between_order == ORDER_CENTER else self.between_order
            return {
                'Направление рядов': {
                    'value': direction,
                    'options': [_LEGACY_DIRECTION_X, _LEGACY_DIRECTION_Y],
                },
                'Порядок прохождения рядов': {
                    'value': order,
                    'options': list(_LEGACY_ORDER_OPTIONS),
                },
                'Чередование направлений прохода слоя': self.legacy_alternation,
            }
        between_options = list(ORDER_OPTIONS)
        if self.between_order not in between_options:
            between_options.append(self.between_order)
        return {
            NEW_KEYS[0]: {'value': self.direction, 'options': list(DIRECTION_OPTIONS)},
            NEW_KEYS[1]: {'value': self.within_order, 'options': list(ORDER_OPTIONS)},
            NEW_KEYS[2]: {'value': self.between_order, 'options': between_options},
        }


def resolve_direction(settings: TraversalSettings, num_step_x: int, num_row_y: int,
                      head_width_x: float, head_width_y: float) -> str:
    """Выбирает направление по длине переходов первого слоя в физических мм."""
    if settings.direction != DIRECTION_AUTO:
        return settings.direction
    if num_step_x < 1 or num_row_y < 1 or head_width_x <= 0 or head_width_y <= 0:
        raise ValueError('Для выбора направления нужна положительная геометрия сетки')

    # Полоса из одного сектора лишает внутренний порядок смысла.
    if num_step_x == 1 and num_row_y > 1:
        return DIRECTION_Y
    if num_row_y == 1 and num_step_x > 1:
        return DIRECTION_X

    from .geometry import get_sector_indices

    candidates = []
    for direction in (DIRECTION_X, DIRECTION_Y):
        sectors = get_sector_indices(
            num_step_x, num_row_y, settings.between_order, direction,
            within_order=settings.within_order,
        )
        distance = fsum(
            hypot((x1 - x0) * head_width_x, (y1 - y0) * head_width_y)
            for (x0, y0), (x1, y1) in zip(sectors, sectors[1:])
        )
        num_passes = num_row_y if direction == DIRECTION_X else num_step_x
        step = head_width_x if direction == DIRECTION_X else head_width_y
        candidates.append((distance, num_passes, step, direction))

    along_x, along_y = candidates
    if isclose(along_x[0], along_y[0], rel_tol=1e-12, abs_tol=1e-9):
        # При равной длине: меньше полос, короче шаг, затем стабильная ось X.
        return min(candidates, key=lambda item: (item[1], item[2], item[3]))[3]
    return min(candidates, key=lambda item: item[0])[3]
