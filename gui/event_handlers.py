'''
Обработчики событий UI.

Содержит класс EventHandlers со всеми callback-функциями для UI событий.
'''

import logging
from dataclasses import replace
from math import ceil, isfinite
from tkinter import BooleanVar, TclError, messagebox
from core.traversal import (DIRECTION_AUTO, DIRECTION_X, DIRECTION_Y, ORDER_OPTIONS,
                            resolve_direction)
from core.validator import HEADS_KEY, SELECTED_KEY, prepare_heads_for_save
from gui.state import AppState
from gui.data_manager import recursion_saver, write_to_json_file
from gui.ui_helpers import show_image, show_error
from utils.crossplatform_utils import get_resource_path

logger = logging.getLogger(__name__)


class EventHandlers:
    """Класс с обработчиками событий UI."""

    def __init__(self, state: AppState):
        """
        Инициализирует обработчики с доступом к состоянию.

        Args:
            state: Состояние приложения
        """
        self.state = state

    def get_callbacks(self):
        """
        Возвращает словарь callbacks для регистрации в виджетах.

        Returns:
            dict с названиями callback и методами
        """
        return {
            'pattern_visibility': self.on_pattern_parameters_change,
            'probivka_visibility': self.on_probivka_change,
            'frame_size_visibility': self.on_frame_size_change,
            'filename_visibility': self.on_filename_change,
            'head_change': self.on_head_change,
            'traversal_change': self.on_traversal_change,
            'traversal_geometry_change': self.on_traversal_geometry_change,
            'rotate_head_and_frame': self.on_rotate_head_and_frame,
            'save': self.on_save,
            'setup': self.on_setup,
            'show_offsets': self.on_show_offsets,
            'show_sector_order': self.on_show_sector_order,
            'generate': self.on_generate,
        }

    def on_pattern_parameters_change(self):
        """Изменяет видимость параметров паттерна (nx/ny) в зависимости от чекбокса."""
        try:
            auto_var = self.state.wd_left["Параметры паттерна"]["Автоматическое определение формы паттерна"]
            nx_entry = self.state.wd_left["Параметры паттерна"]["nx"]
            ny_entry = self.state.wd_left["Параметры паттерна"]["ny"]
            nx_label = self.state.wd_labels["Параметры паттерна"]["nx"]
            ny_label = self.state.wd_labels["Параметры паттерна"]["ny"]
        except KeyError:
            return  # какая-то из позиций отсутствует — тихо выходим

        widgets = (nx_entry, ny_entry, nx_label, ny_label)

        def hide():
            for w in widgets:
                w.grid_remove()

        def show():
            for w in widgets:
                w.grid()

        if isinstance(auto_var, BooleanVar) and auto_var.get():
            hide()
        else:
            show()

    def on_probivka_change(self):
        """Изменяет видимость поля 'Начальная глубина удара'."""
        try:
            probivka_var = self.state.wd_left["Пробивка"]["Пробивка с нарастанием глубины"]
            depth_entry = self.state.wd_left["Пробивка"]["Начальная глубина удара (мм)"]
            depth_label = self.state.wd_labels["Пробивка"]["Начальная глубина удара (мм)"]
        except KeyError:
            return

        widgets = (depth_entry, depth_label)

        if isinstance(probivka_var, BooleanVar) and probivka_var.get():
            for w in widgets:
                w.grid()
        else:
            for w in widgets:
                w.grid_remove()

    def on_frame_size_change(self):
        """Переключает видимость между 'Количество шагов головы' и 'Габариты каркаса'."""
        group_1 = [self.state.wd_left['Количество шагов головы']['X'],
                   self.state.wd_left['Количество шагов головы']['Y'],
                   self.state.wd_labels['Количество шагов головы']['X'],
                   self.state.wd_labels['Количество шагов головы']['Y'],
                   self.state.wd_labels['Количество шагов головы label']]
        group_2 = [self.state.wd_left['Габариты каркаса']['X'],
                   self.state.wd_left['Габариты каркаса']['Y'],
                   self.state.wd_labels['Габариты каркаса']['X'],
                   self.state.wd_labels['Габариты каркаса']['Y'],
                   self.state.wd_labels['Габариты каркаса label']]

        def group_grid_remove(group):
            for item in group:
                item.grid_remove()

        def group_grid(group):
            for item in group:
                item.grid()

        n = self.state.wd_left['Номер радиокнопки типа задания размера каркаса'].get()
        if self.state.type_frame_size_list[n] == 'По габаритам':
            group_grid_remove(group_1)
            group_grid(group_2)
        else:
            group_grid_remove(group_2)
            group_grid(group_1)
        self.on_traversal_geometry_change()

    def on_filename_change(self):
        """Переключает доступность поля имени файла."""
        n = self.state.wd_left['Автоматическая генерация имени файла'].get()
        state = 'normal' if n == 0 else 'disabled'
        self.state.wd_left['Имя файла'].config(state=state)

    def on_head_change(self, event=None):
        """Обрабатывает изменение выбранной головы."""
        canvas = self.state.wd_right["Полотно"]
        combo = self.state.wd_right["Комбобокс выбор головы"]
        label_x_needle = self.state.wd_right["Лейблы с количеством игл"][0]
        label_y_needle = self.state.wd_right["Лейблы с количеством игл"][1]

        canvas.delete("all")
        head_name = combo.get()
        self.state.heads['Выбранная игольница (ИП игольница)'] = head_name
        new_x_needle = self.state.heads['Игольницы (ИП головы)'][head_name]['X']
        new_y_needle = self.state.heads['Игольницы (ИП головы)'][head_name]['Y']
        label_x_needle.config(text=f'X {new_x_needle}')
        label_y_needle.config(text=f'Y {new_y_needle}')
        filename = self.state.heads['Игольницы (ИП головы)'][head_name]['path']
        show_image(canvas, filename)
        self.on_traversal_geometry_change()

    def on_traversal_change(self, event=None):
        """Применяет изменение роли полос, не подменяя её правилом по оси."""
        settings = self.state.read_traversal_settings()
        for key, value in (('Обход внутри полосы', settings.within_order),
                           ('Порядок полос', settings.between_order)):
            values = list(ORDER_OPTIONS)
            if value not in values:
                values.append(value)
            self.state.wd_right[key].config(values=values)
        self.on_traversal_geometry_change()

    def on_traversal_geometry_change(self, event=None):
        """Обновляет доступность порядков по текущей геометрии полос."""
        try:
            settings = self.state.read_traversal_settings()
            head_name = self.state.wd_right['Комбобокс выбор головы'].get()
            head = self.state.heads['Игольницы (ИП головы)'][head_name]
            width = float(head['X']) * float(head.get('needle_spacing_x', 8.0))
            height = float(head['Y']) * float(head.get('needle_spacing_y', 8.0))
            if not all(isfinite(value) and value > 0 for value in (width, height)):
                raise ValueError('Размер игольницы должен быть положительным')
            size_index = self.state.wd_left['Номер радиокнопки типа задания размера каркаса'].get()
            if self.state.type_frame_size_list[size_index] == 'По габаритам':
                frame = self.state.wd_left['Габариты каркаса']
                frame_x, frame_y = (float(frame[axis].get()) for axis in ('X', 'Y'))
                if not all(isfinite(value) and value > 0 for value in (frame_x, frame_y)):
                    raise ValueError('Габариты должны быть положительными')
                count_x, count_y = ceil(frame_x / width), ceil(frame_y / height)
            else:
                steps = self.state.wd_left['Количество шагов головы']
                count_x, count_y = (int(steps[axis].get()) for axis in ('X', 'Y'))
                if count_x <= 0 or count_y <= 0:
                    raise ValueError('Количество шагов должно быть положительным')
            direction = resolve_direction(settings, count_x, count_y, width, height)
            along_x = direction == DIRECTION_X
            passes = count_y if along_x else count_x
            sectors = count_x if along_x else count_y
            self.state.wd_right['Обход внутри полосы'].config(
                state='disabled' if sectors == 1 else 'readonly')
            self.state.wd_right['Порядок полос'].config(
                state='disabled' if passes == 1 else 'readonly')
        except (KeyError, ValueError, TypeError, IndexError, OverflowError, TclError):
            # Поля могут быть временно пустыми, пока пользователь вводит число.
            return

    def on_rotate_head_and_frame(self):
        """Поворачивает геометрию и явное направление, сохраняя правила ролей."""
        settings = self.state.read_traversal_settings()
        head_name = self.state.wd_right['Комбобокс выбор головы'].get()
        head = self.state.heads['Игольницы (ИП головы)'][head_name]
        head['X'], head['Y'] = head['Y'], head['X']
        head['needle_spacing_x'], head['needle_spacing_y'] = (
            head.get('needle_spacing_y', 8.0), head.get('needle_spacing_x', 8.0)
        )
        for group in ('Габариты каркаса', 'Количество шагов головы'):
            entries = self.state.wd_left[group]
            old_x, old_y = entries['X'].get(), entries['Y'].get()
            entries['X'].delete(0, 'end')
            entries['X'].insert(0, old_y)
            entries['Y'].delete(0, 'end')
            entries['Y'].insert(0, old_x)
        if settings.direction != DIRECTION_AUTO:
            direction = DIRECTION_Y if settings.direction == DIRECTION_X else DIRECTION_X
            self.state.traversal_settings = replace(settings, direction=direction)
            self.state.wd_right['Направление полос'].set(direction)
        self.on_head_change()

    def on_save(self):
        """Сохраняет данные в JSON файлы."""
        data_to_json = recursion_saver(self.state.wd_left)

        data_to_json.update(self.state.traversal_data())

        frame_size_index = data_to_json.pop("Номер радиокнопки типа задания размера каркаса")
        data_to_json["Задание размеров каркаса"] = {
            "value": self.state.type_frame_size_list[frame_size_index],
            "options": self.state.type_frame_size_list
        }

        combo = self.state.wd_right["Комбобокс выбор головы"]
        try:
            heads = prepare_heads_for_save(self.state.heads[HEADS_KEY].items())
        except ValueError as exc:
            messagebox.showerror('Настройки не сохранены',
                                 f'{exc}\nИсправьте игольницу в окне «Настроить».')
            return
        selected = combo.get()
        if selected not in heads:
            messagebox.showerror('Настройки не сохранены', 'Выберите игольницу.')
            return
        config = {**self.state.heads, HEADS_KEY: heads, SELECTED_KEY: selected}
        try:
            write_to_json_file(get_resource_path('data/data.json'), data_to_json)
        except OSError as exc:
            logger.exception('Ошибка сохранения параметров задания')
            show_error('Настройки не сохранены', exc=exc)
            return
        try:
            write_to_json_file(get_resource_path('data/heads.json'), config)
        except OSError as exc:
            logger.exception('Ошибка сохранения игольниц')
            show_error('Игольницы не сохранены', 'Параметры задания уже записаны в data.json.', exc=exc)
            return

        self.state.heads.update(config)
        combo['values'] = list(heads)
        self.on_traversal_geometry_change()

    def on_setup(self):
        """Открывает диалог настройки игольниц."""
        # Импорт здесь для избежания циркулярных зависимостей
        from gui.head_config import HeadConfigDialog

        dialog = HeadConfigDialog(None, self.state)  # window будет установлен позже
        dialog.show()

    def on_show_offsets(self):
        """Показывает визуализацию паттерна пробивки."""
        from gui.visualization import show_visualization

        try:
            # Получаем spacing из выбранной головы
            combo = self.state.wd_right["Комбобокс выбор головы"]
            head_name = combo.get()
            head_data = self.state.heads["Игольницы (ИП головы)"][head_name]
            cell_size_x = float(head_data.get('needle_spacing_x', 8.0))
            cell_size_y = float(head_data.get('needle_spacing_y', 8.0))

            num_pitch = int(self.state.wd_left["Параметры паттерна"]["Кол-во ударов"].get())
            generate_nx_ny = bool(self.state.wd_left['Параметры паттерна']['Автоматическое определение формы паттерна'].get())
            nx = int(self.state.wd_left['Параметры паттерна']['nx'].get())
            ny = int(self.state.wd_left['Параметры паттерна']['ny'].get())
            is_random_offsets = bool(self.state.wd_left['Случайные смещения'].get())
            coefficient_random_offsets = float(self.state.wd_left['Коэффициент случайных смещений'].get())
            is_random_order = bool(self.state.wd_left['Случайный порядок ударов'].get())
        except Exception as e:
            logger.exception("Не удалось прочитать параметры для визуализации")
            show_error("Не удалось прочитать числовые параметры.", exc=e)
            return

        show_visualization(cell_size_x, cell_size_y, num_pitch, generate_nx_ny, nx, ny,
                           is_random_offsets, coefficient_random_offsets, is_random_order)

    def on_show_sector_order(self):
        """Показывает визуализацию порядка обхода секторов."""
        from gui.generation import GenerationController
        from gui.visualization import show_sector_order

        # Берём тот же словарь параметров, что уходит в генератор, чтобы
        # картинка считалась ровно по тем же данным
        controller = GenerationController(None, self.state)
        try:
            data_dict = controller._get_data_for_generating()
        except Exception as e:
            logger.exception("Не удалось собрать параметры для визуализации секторов")
            show_error("Не удалось прочитать параметры", exc=e)
            return

        try:
            show_sector_order(data_dict)
        except Exception as e:
            logger.exception("Не удалось построить визуализацию порядка секторов")
            show_error("Не удалось построить визуализацию", exc=e)

    def on_generate(self):
        """Запускает генерацию G-кодов."""
        # Импорт здесь для избежания циркулярных зависимостей
        from gui.generation import GenerationController

        controller = GenerationController(None, self.state)  # window будет установлен позже
        controller.start_generation()
