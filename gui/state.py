'''
Состояние приложения.

Содержит AppState для централизованного хранения состояния.
'''

from dataclasses import dataclass, field
from core.traversal import NEW_KEYS, TraversalSettings
from core.validator import HEADS_KEY


def swap_head_axes(head: dict) -> dict:
    """Возвращает копию игольницы с переставленными осями."""
    return {
        **head,
        'X': head['Y'], 'Y': head['X'],
        'needle_spacing_x': head.get('needle_spacing_y', 8.0),
        'needle_spacing_y': head.get('needle_spacing_x', 8.0),
    }


@dataclass
class AppState:
    """Централизованное хранилище состояния приложения."""

    # Словари виджетов
    wd_left: dict = field(default_factory=dict)
    wd_labels: dict = field(default_factory=dict)
    wd_right: dict = field(default_factory=dict)

    # Данные конфигурации
    heads: dict = field(default_factory=dict)
    traversal_settings: TraversalSettings = field(default_factory=TraversalSettings)
    type_frame_size_list: list = field(default_factory=list)
    second_dict: dict = field(default_factory=dict)
    filename: str = ""

    # Выбранные значения
    selected_type_frame_size: str = ""
    # Головы, у которых оси поменялись относительно последнего сохранения с каркасом.
    rotated_heads: set = field(default_factory=set)

    def rotate_head(self, name: str):
        """Два поворота одной головы возвращают её в сохранённую ориентацию."""
        heads = self.heads[HEADS_KEY]
        # Уже начатая генерация продолжает использовать прежнюю геометрию.
        self.heads[HEADS_KEY] = {**heads, name: swap_head_axes(heads[name])}
        self.rotated_heads ^= {name}

    def read_traversal_settings(self) -> TraversalSettings:
        """Читает роли полос, сохраняя прежнюю схему до фактического изменения."""
        if all(key in self.wd_right for key in NEW_KEYS):
            direction, within_order, between_order = (
                self.wd_right[key].get() for key in NEW_KEYS
            )
            current = self.traversal_settings
            if (direction, within_order, between_order) != (
                current.direction, current.within_order, current.between_order
            ):
                self.traversal_settings = TraversalSettings(
                    direction=direction,
                    within_order=within_order,
                    between_order=between_order,
                )
        return self.traversal_settings

    def traversal_data(self) -> dict:
        """Единая сериализация правил для сохранения, генерации и схемы."""
        return self.read_traversal_settings().to_data()

    def __repr__(self):
        """Упрощённое представление для отладки."""
        return (f"AppState(wd_left_keys={list(self.wd_left.keys())}, "
                f"wd_right_keys={list(self.wd_right.keys())}, "
                f"filename='{self.filename}')")
