'''
Диалог настройки игольниц (ИП головы).

Содержит класс HeadConfigDialog для управления конфигурацией игольниц.
'''

import logging
from math import inf
from tkinter import Toplevel, Frame, Entry, Canvas, Button, Label, W, E, messagebox
from core.validator import HEADS_KEY, SELECTED_KEY, prepare_heads_for_save
from gui.state import AppState, swap_head_axes
from gui.ui_helpers import set_text, show_image, centered_win
from gui.data_manager import write_to_json_file
from gui.tooltips import add_tooltip_by_name
from utils.crossplatform_utils import get_resource_path

logger = logging.getLogger(__name__)


def _needle_count(text):
    """Нули и отрицательные значения допустимы и в записи с точкой."""
    if -inf < float(text) <= 0:
        return 1
    return int(text)


class HeadConfigDialog:
    """Диалоговое окно для настройки игольниц."""

    def __init__(self, parent, state: AppState):
        """
        Инициализирует диалог.

        Args:
            parent: Родительское окно (Tk)
            state: Состояние приложения
        """
        self.parent = parent
        self.state = state
        self.win = None
        self.widgets = {}
        self.head_data = {}  # Словарь с данными игольниц {имя: {X, Y, path}}
        # Удаление повёрнутой головы остаётся в диалоге до сохранения.
        self.rotated_heads = state.rotated_heads.copy()

    def _rebuild_layout(self):
        """Переставляет колонки, сохраняя поля с ещё не законченным вводом."""
        for name in self.widgets.keys() - self.head_data.keys():
            self.widgets.pop(name)['frame'].destroy()

        for column, name in enumerate(sorted(self.head_data)):
            if name not in self.widgets:
                self.widgets[name] = self._create_widgets_for_head(name, self.head_data[name])
            self.widgets[name]['frame'].grid(row=0, column=column)

        columns = max(1, len(self.head_data))
        self.add_button.grid(column=0, columnspan=columns, row=1, sticky=W+E, padx=10)
        self.save_button.grid(column=0, columnspan=columns, row=2, sticky=W+E, padx=10, pady=10)

    def _create_widgets_for_head(self, name, item):
        """Все поля одной игольницы перемещаются и удаляются вместе с её рамкой."""
        frame = Frame(self.win)
        name_entry = Entry(frame, justify='center')
        set_text(name_entry, name)
        name_entry.grid(columnspan=2, column=0, row=0)

        canvas = Canvas(frame, width=200, height=200)
        canvas.grid(columnspan=2, column=0, row=1)
        image_path = item.get('path')
        if not isinstance(image_path, str):
            image_path = 'введите имя'
        show_image(canvas, image_path)

        widgets = {'frame': frame, 'head_name': name_entry, 'canvas': canvas}
        fields = (
            ('X', 'X', item.get('X', ''), 'Количество игл X'),
            ('Y', 'Y', item.get('Y', ''), 'Количество игл Y'),
            ('path', 'Файл', image_path, None),
            ('needle_spacing_x', 'Расст. X (мм)', item.get('needle_spacing_x', 8.0), 'Расст. X (мм)'),
            ('needle_spacing_y', 'Расст. Y (мм)', item.get('needle_spacing_y', 8.0), 'Расст. Y (мм)'),
        )
        for row, (key, title, value, tooltip) in enumerate(fields, start=2):
            label = Label(frame, text=title)
            label.grid(column=0, row=row)
            entry = Entry(frame)
            set_text(entry, str(value))
            entry.grid(column=1, row=row)
            if tooltip:
                add_tooltip_by_name(label, tooltip)
                add_tooltip_by_name(entry, tooltip)
            widgets[key] = entry

        delete = Button(frame, text='Удалить', command=self._make_delete_func(name))
        delete.grid(columnspan=2, column=0, row=7, sticky=W+E, padx=10, pady=10)
        widgets['delete_button'] = delete
        return widgets

    def _make_delete_func(self, head):
        """Создаёт функцию удаления для кнопки."""
        def f():
            if head not in self.head_data:
                messagebox.showerror("Ошибка", f"Игольница {head} не найдена")
                return

            self.head_data.pop(head)
            self.rotated_heads.discard(head)
            self._rebuild_layout()
        return f

    def _add_widget(self):
        """Добавляет новую голову."""
        # Ключи до сохранения могут отличаться от имён, уже введённых оператором.
        existing_names = {name.strip().casefold() for name in self.head_data}
        existing_names.update(widget['head_name'].get().strip().casefold()
                              for widget in self.widgets.values())
        idx = 1
        while f'г{idx}' in existing_names:
            idx += 1

        name = f"Г{idx}"

        # Добавляем в данные
        self.head_data[name] = {
            "X": idx,
            "Y": idx,
            "needle_spacing_x": 8.0,
            "needle_spacing_y": 8.0,
            "path": "введите имя"
        }

        self._rebuild_layout()

    def _save_data_heads(self):
        """Сохраняет данные игольниц."""

        combo = self.state.wd_right["Комбобокс выбор головы"]
        current_head = combo.get()
        rows = []
        renamed_heads = {}

        # Сначала проверяем весь набор, не меняя сохранённые данные.
        for head_name, head in self.head_data.items():
            widget = self.widgets[head_name]
            new_name = widget['head_name'].get().strip()
            try:
                rows.append((new_name, {
                    **head,
                    'X': _needle_count(widget['X'].get()),
                    'Y': _needle_count(widget['Y'].get()),
                    'needle_spacing_x': float(widget['needle_spacing_x'].get()),
                    'needle_spacing_y': float(widget['needle_spacing_y'].get()),
                    'path': widget['path'].get(),
                }))
            except ValueError:
                messagebox.showerror('Ошибка валидации',
                                     f'Игольница «{new_name}». Укажите целое количество игл '
                                     'и числовой шаг по каждой оси.')
                return
            renamed_heads[head_name] = new_name

        try:
            updated_heads = prepare_heads_for_save(rows)
        except ValueError as exc:
            messagebox.showerror('Ошибка валидации', str(exc))
            return

        selected_head = renamed_heads.get(current_head, current_head)
        if selected_head not in updated_heads:
            messagebox.showerror(
                'Ошибка валидации',
                f'Выбранная игольница {current_head} удалена. '
                'Сначала выберите другую игольницу в основном окне.'
            )
            return

        # В редакторе меняем каталог. Сам поворот записывается вместе с каркасом
        # из главного окна, поэтому на диске правки пока остаются в прежних осях.
        rotated = {new for old, new in renamed_heads.items() if old in self.rotated_heads}
        disk_heads = {name: swap_head_axes(head) if name in rotated else head
                      for name, head in updated_heads.items()}
        config = {**self.state.heads, HEADS_KEY: disk_heads, SELECTED_KEY: selected_head}
        try:
            write_to_json_file(get_resource_path('data/heads.json'), config)
        except OSError as exc:
            logger.exception('Ошибка сохранения игольниц')
            messagebox.showerror('Игольницы не сохранены', str(exc), parent=self.win)
            return

        self.state.heads[HEADS_KEY] = updated_heads
        self.state.heads[SELECTED_KEY] = selected_head
        self.state.rotated_heads = rotated
        self.rotated_heads = rotated.copy()
        self.head_data = {name: dict(head) for name, head in updated_heads.items()}
        self.widgets = {new: self.widgets[old] for old, new in renamed_heads.items()}
        for old, name in renamed_heads.items():
            widget = self.widgets[name]
            if old != name:
                widget['delete_button'].config(command=self._make_delete_func(name))
            set_text(widget['head_name'], name)
            for key in ('X', 'Y', 'needle_spacing_x', 'needle_spacing_y'):
                set_text(widget[key], updated_heads[name][key])

        # Сохраняем явный выбор, а не позицию в изменившемся списке.
        combo['values'] = list(self.head_data.keys())
        combo.set(selected_head)

        # Обновляем главное окно - вызываем on_head_change
        from gui.event_handlers import EventHandlers
        handlers = EventHandlers(self.state)
        handlers.on_head_change(None)

    def show(self):
        """Отображает диалоговое окно."""

        self.win = Toplevel(self.parent)
        self.win.title("Игольницы (ИП головы)")
        try:
            # На linux системах tkinter не отображает иконку в title bar окна
            self.win.iconbitmap(get_resource_path('symbol.ico'))
        except Exception as e:
            logger.debug("Иконка диалога игольниц не загружена: %s", e)

        self.win.grab_set()  # Блокирует другие окна Tkinter
        self.win.attributes('-topmost', 1)  # Окно поверх других

        # Копируем данные из state в head_data
        self.head_data = {}
        for section, item in self.state.heads[HEADS_KEY].items():
            self.head_data[section] = dict(item) if isinstance(item, dict) else {}

        # Создаём кнопки (они будут использоваться в _rebuild_layout)
        self.add_button = Button(self.win,
                                  text='Добавить голову',
                                  command=self._add_widget)

        self.save_button = Button(self.win,
                                   text='Сохранить',
                                   bg='ivory4',
                                   command=self._save_data_heads)
        add_tooltip_by_name(self.save_button, 'Сохранить игольницы')

        # Создаём виджеты
        self._rebuild_layout()

        centered_win(self.win)
        self.win.resizable(False, False)
