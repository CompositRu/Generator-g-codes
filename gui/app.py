'''
Главный класс приложения.

Содержит GeneratorApp для управления жизненным циклом приложения.
'''

import logging
from tkinter import Tk, BooleanVar, N, S, W, E

from core.traversal import NEW_KEYS, TraversalSettings
from gui.state import AppState
from gui.data_manager import load_data_json, load_heads_json, migrate_heads_data
from gui.widgets import (create_left_panel, create_right_panel_top,
                         create_right_panel_bottom, create_traversal_controls)
from gui.event_handlers import EventHandlers
from gui.ui_helpers import centered_win, create_scrollable_frame, show_error

logger = logging.getLogger(__name__)


class GeneratorApp:
    """Главный класс приложения генератора G-кодов."""

    def __init__(self, master: Tk):
        """
        Инициализирует приложение.

        Args:
            master: Главное окно Tkinter
        """
        self.window = master
        self.state = AppState()
        self.handlers = None
        self._left_panel_data = {}

        try:
            self._load_config()
            self._build_ui()
        except Exception as e:
            logger.exception("Ошибка инициализации приложения")
            show_error('Ошибка инициализации', exc=e)
            raise

    def _load_config(self):
        """Загружает конфигурацию из JSON файлов."""
        # Загружаем данные
        data = load_data_json()
        self.state.heads = load_heads_json()

        # Миграция данных игольниц (добавляем needle_spacing если отсутствует)
        self.state.heads = migrate_heads_data(self.state.heads, data)

        # Извлекаем имя файла
        self.state.filename = data.pop("Имя файла")

        # Извлекаем данные для правой панели
        try:
            self.state.second_dict["Случайный порядок ударов"] = data.pop("Случайный порядок ударов")
            self.state.second_dict["Случайные смещения"] = data.pop("Случайные смещения")
            self.state.second_dict["Коэффициент случайных смещений"] = data.pop("Коэффициент случайных смещений")
            self.state.second_dict["Автоматическая генерация имени файла"] = data.pop("Автоматическая генерация имени файла")
            self.state.second_dict["Создание файла на рабочем столе"] = data.pop("Создание файла на рабочем столе")

            self.state.traversal_settings = TraversalSettings.from_data(data)
            for key in (*NEW_KEYS, 'Порядок прохождения рядов', 'Направление рядов',
                        'Чередование направлений прохода слоя'):
                data.pop(key, None)

            frame_size_param = data.pop("Задание размеров каркаса")
            self.state.type_frame_size_list = frame_size_param["options"]
            self.state.selected_type_frame_size = frame_size_param["value"]
        except KeyError as ke:
            raise KeyError(f'В data.json файле не хватает параметра {ke}')

        # Всё, что не разобрали выше, уходит на левую панель. Остаток держим здесь:
        # иначе _build_ui пришлось бы перечитывать json и повторять этот же список
        # исключений - так «Направление рядов» и попало сразу в обе панели.
        self._left_panel_data = data

    def _build_ui(self):
        """Строит пользовательский интерфейс."""
        # Настройка grid layout
        self.window.columnconfigure(0, weight=1)
        self.window.columnconfigure(1, weight=1)
        self.window.rowconfigure(0, weight=1)

        # Создаём левую панель с прокруткой
        left_container = create_scrollable_frame(self.window, width=530, height=600)
        left_container.grid(column=0, row=0, sticky=N+S+W+E, padx=5, pady=5)
        left_desk = left_container.scrollable_frame

        # Обе панели прокручиваются независимо на небольшом экране.
        right_container = create_scrollable_frame(self.window, width=370, height=600)
        right_container.grid(column=1, row=0, sticky=N+S+W+E, padx=5, pady=5)
        right_desk = right_container.scrollable_frame
        right_desk.configure(padx=5, pady=5)

        # Создаём обработчики событий
        self.handlers = EventHandlers(self.state)
        callbacks = self.handlers.get_callbacks()

        # Данные для левой панели - то, что осталось после разбора в _load_config
        data = self._left_panel_data

        # Создаём левую панель
        self.state.wd_left, self.state.wd_labels = create_left_panel(
            left_desk, data, self.state.type_frame_size_list,
            self.state.selected_type_frame_size, callbacks['frame_size_visibility']
        )

        # Применяем начальную видимость
        callbacks['frame_size_visibility']()

        # Создаём правую панель (верх)
        self.state.wd_right = create_right_panel_top(right_desk, self.state.heads)

        # Привязываем обработчик смены головы
        combo = self.state.wd_right["Комбобокс выбор головы"]
        combo.bind('<<ComboboxSelected>>', callbacks['head_change'])

        self.state.wd_right.update(create_traversal_controls(
            right_desk, self.state.traversal_settings,
            callbacks['traversal_change'], callbacks['rotate_head_and_frame'],
        ))

        # Создаём правую панель (низ)
        # Обновляем parent для компонентов, которым нужен доступ к window
        from gui.head_config import HeadConfigDialog
        from gui.generation import GenerationController

        # Патчим parent в handlers
        self.handlers.state = self.state

        wd_right_bottom = create_right_panel_bottom(
            right_desk, self.state.second_dict, self.state.filename,
            callbacks['save'], callbacks['setup'], callbacks['show_offsets'],
            callbacks['generate'], callbacks['filename_visibility'],
            callbacks['show_sector_order']
        )

        self.state.wd_left = {**self.state.wd_left, **wd_right_bottom}
        callbacks['filename_visibility']()

        for group in ('Габариты каркаса', 'Количество шагов головы'):
            for entry in self.state.wd_left[group].values():
                entry.bind('<KeyRelease>', callbacks['traversal_geometry_change'], add='+')
                entry.bind('<FocusOut>', callbacks['traversal_geometry_change'], add='+')
        swap_axes = self.state.wd_left.get('Смена осей X↔Y')
        if isinstance(swap_axes, BooleanVar):
            swap_axes.trace_add('write', lambda *args: callbacks['traversal_geometry_change']())
        callbacks['traversal_geometry_change']()

        # Настраиваем trace callbacks для автоматической смены видимости
        try:
            auto_var = self.state.wd_left["Параметры паттерна"]["Автоматическое определение формы паттерна"]
            if isinstance(auto_var, BooleanVar):
                auto_var.trace_add("write", lambda *args: callbacks['pattern_visibility']())
            callbacks['pattern_visibility']()
        except KeyError as e:
            logger.debug("Нет параметра для pattern_visibility: %s", e)

        try:
            probivka_var = self.state.wd_left["Пробивка"]["Пробивка с нарастанием глубины"]
            if isinstance(probivka_var, BooleanVar):
                probivka_var.trace_add("write", lambda *args: callbacks['probivka_visibility']())
            callbacks['probivka_visibility']()
        except KeyError as e:
            logger.debug("Нет параметра для probivka_visibility: %s", e)

        # Центрируем окно
        centered_win(self.window)

        # Разрешаем изменять размер окна
        self.window.resizable(True, True)

        # Устанавливаем минимальный размер окна
        self.window.minsize(600, 400)

        # Обновляем ссылки на window в компонентах
        HeadConfigDialog.parent = self.window
        GenerationController.parent = self.window

    def run(self):
        """Запускает главный цикл приложения."""
        self.window.mainloop()
