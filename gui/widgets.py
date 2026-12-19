'''
Создание виджетов UI.

Содержит функции для построения левой и правой панелей приложения.
'''

import logging
from tkinter import (Frame, Label, Entry, Checkbutton, Radiobutton, Button,
                      Canvas, IntVar, BooleanVar, N, S, W, E, messagebox)
from tkinter.ttk import Combobox
from core.traversal import DIRECTION_OPTIONS, ORDER_OPTIONS, NEW_KEYS
from core.validator import HEADS_KEY, SELECTED_KEY, head_error
from gui.ui_helpers import set_text, show_image, open_log_file
from gui.tooltips import add_tooltip_by_name

logger = logging.getLogger(__name__)


def display_parameters_recursion(frame, data_dict, i_row):
    """
    Рекурсивно создаёт виджеты для параметров.

    Args:
        frame: Родительский фрейм
        data_dict: Словарь с данными для отображения
        i_row: Начальная строка для размещения

    Returns:
        (widget_dict, labels_dict, next_row) - словари виджетов и лейблов, следующая строка
    """
    widget_dict = {}
    labels_dict = {}
    i = i_row
    for section, item in data_dict.items():
        # Проверяем, является ли dict enum параметром (имеет ключи 'value' и 'options')
        if isinstance(item, dict) and 'value' in item and 'options' in item:
            # Это enum параметр - создаем комбобокс
            lab = Label(frame, text=section)
            lab.grid(column=0, row=i, sticky=N)
            add_tooltip_by_name(lab, section)
            combo = Combobox(frame, width=15, values=item['options'], state='readonly')
            try:
                combo.current(item['options'].index(item['value']))
            except (ValueError, IndexError):
                combo.current(0)
            combo.grid(column=1, row=i, sticky=N)
            add_tooltip_by_name(combo, section)
            widget_dict[section] = combo
            labels_dict[section] = lab
            i += 1
        elif isinstance(item, dict):
            # Обычный вложенный словарь - создаем секцию
            l = Label(frame, text='\n'+section, font=("Arial Bold", 10, 'bold'))
            l.grid(columnspan=2, row=i, sticky=N)
            add_tooltip_by_name(l, section)  # Добавляем tooltip к заголовку секции
            i += 1
            labels_dict[section + ' label'] = l
            widget_dict[section], labels_dict[section], i = display_parameters_recursion(frame, item, i)
        elif isinstance(item, bool):
            var = BooleanVar(value=item)
            cb = Checkbutton(frame, text=section, variable=var)
            cb.grid(columnspan=2, row=i, sticky=W)
            add_tooltip_by_name(cb, section)  # Добавляем tooltip к чекбоксу
            widget_dict[section] = var
            # сохраним сам чекбокс в labels_dict — у него тоже есть grid()/grid_remove()
            labels_dict[section] = cb
            i += 1
        elif isinstance(item, list):
            lab = Label(frame, text=section)
            lab.grid(column=0, row=i, sticky=N)
            add_tooltip_by_name(lab, section)  # Добавляем tooltip к лейблу
            combo = Combobox(frame, width=15, values=item, state='readonly')
            combo.current(0)
            combo.grid(column=1, row=i, sticky=N)
            add_tooltip_by_name(combo, section)  # Добавляем tooltip к combobox
            widget_dict[section] = combo
            labels_dict[section] = lab
            i += 1
        else:
            lab = Label(frame, text=section)
            lab.grid(column=0, row=i, sticky=N)
            add_tooltip_by_name(lab, section)  # Добавляем tooltip к лейблу
            text_field = Entry(frame, width=8, justify='center')
            text_field.grid(column=1, row=i, sticky=N)
            set_text(text_field, item)
            add_tooltip_by_name(text_field, section)  # Добавляем tooltip к полю ввода
            widget_dict[section] = text_field
            labels_dict[section] = lab
            i += 1
    return widget_dict, labels_dict, i


def create_left_panel(frame, data_dict, type_frame_size_list, selected_type_frame_size,
                      on_frame_size_change_callback):
    """
    Создаёт левую панель с параметрами.

    Args:
        frame: Родительский фрейм
        data_dict: Данные для виджетов
        type_frame_size_list: Список вариантов задания размеров каркаса
        selected_type_frame_size: Выбранный вариант
        on_frame_size_change_callback: Callback для изменения типа размера каркаса

    Returns:
        (widget_dict, labels_dict) - словари виджетов и их лейблов
    """
    part_data_dict = {}
    part_data_dict['Количество шагов головы'] = data_dict.pop('Количество шагов головы')
    part_data_dict['Габариты каркаса'] = data_dict.pop('Габариты каркаса')

    widget_dict, labels_dict, i = display_parameters_recursion(frame, data_dict, 0)

    label_empty = Label(frame)
    label_empty.grid(columnspan=2, row=i, sticky=N+S)
    frame.rowconfigure(i, weight=1)  # Эта строка нужна, чтобы виджет мог растягиваться
    i += 1

    l = Label(frame, text="\nТип задания размеров каркаса:", font=("Arial Bold", 10, 'bold'))
    l.grid(columnspan=2, row=i)
    i += 1
    var = IntVar()
    var.set(type_frame_size_list.index(selected_type_frame_size))
    for j, order in enumerate(type_frame_size_list):
        r = Radiobutton(frame, text=order, value=j, variable=var, command=on_frame_size_change_callback)
        r.grid(columnspan=2, row=i, padx=50, sticky=W)
        i += 1
    widget_dict['Номер радиокнопки типа задания размера каркаса'] = var

    wd, wl, i = display_parameters_recursion(frame, part_data_dict, i)
    widget_dict = {**widget_dict, **wd}
    labels_dict = {**labels_dict, **wl}
    return widget_dict, labels_dict


def _available_heads(heads):
    """Ограничивает выбор исправными записями, оставляя остальные для редактора."""
    names = {}
    available = []
    errors = []
    for name, head in heads[HEADS_KEY].items():
        key = name.strip().casefold()
        if key in names:
            raise RuntimeError(
                f'В heads.json повторяются имена игольниц «{names[key]}» и «{name}». '
                'Исправьте имена в файле. Регистр не учитывается.'
            )
        names[key] = name
        error = head_error(name, head)
        if error:
            errors.append(f'«{name}» — {error}')
        else:
            available.append(name)

    if not available:
        raise RuntimeError('В heads.json нет игольниц, пригодных для работы. '
                           'Проверьте конфигурацию.\n' + '\n'.join(errors))

    previous = heads.get(SELECTED_KEY)
    selected = names.get(previous.strip().casefold()) if isinstance(previous, str) else None
    warnings = []
    if selected not in available:
        selected = available[0]
        reason = (f'Выбранная игольница «{previous}» недоступна.'
                  if previous else 'Игольница не выбрана.')
        warnings.append(f'{reason}\nВыбрана первая исправная игольница «{selected}».')
    if errors:
        warnings.append('Следующие игольницы можно исправить в окне «Настроить».\n'
                        + '\n'.join(errors))
    heads[SELECTED_KEY] = selected
    if warnings:
        message = '\n\n'.join(warnings)
        logger.warning('%s', message)
        messagebox.showwarning('Проверьте настройки игольниц', message)
    return available


def create_right_panel_top(frame, heads):
    """
    Создаёт верхнюю часть правой панели (выбор головы).

    Args:
        frame: Родительский фрейм
        heads: Словарь с данными игольниц

    Returns:
        dict с виджетами ("Полотно", "Комбобокс выбор головы", "Лейблы с количеством игл")
    """
    val = _available_heads(heads)

    canvas = Canvas(frame, width=200, height=200)
    canvas.grid(columnspan=2, row=0)

    lab = Label(frame, text="ИП голова:", padx=20, font=("Arial Bold", 10))
    lab.grid(column=0, row=1)

    combo = Combobox(frame, width=10, values=val, state='readonly')
    combo.set(heads[SELECTED_KEY])
    combo.grid(column=1, row=1)
    add_tooltip_by_name(lab, "ИП голова")  # Добавляем tooltip к лейблу
    add_tooltip_by_name(combo, "ИП голова")  # Добавляем tooltip к комбобоксу

    head_name = combo.get()
    filename = heads['Игольницы (ИП головы)'][head_name]['path']
    show_image(canvas, filename)

    needles_frame = Frame(frame)
    needles_frame.grid(columnspan=2, row=2)
    lab = Label(needles_frame, text='Иглы в игольнице:', font=("Arial Bold", 10, 'bold'))
    lab.grid(column=0, row=0)
    add_tooltip_by_name(lab, "Иглы в игольнице")

    X_needles = heads['Игольницы (ИП головы)'][head_name]['X']
    lab_x = Label(needles_frame, text=f'X {X_needles}')
    lab_x.grid(column=1, row=0, padx=(8, 0))

    Y_needles = heads['Игольницы (ИП головы)'][head_name]['Y']
    lab_y = Label(needles_frame, text=f'Y {Y_needles}')
    lab_y.grid(column=2, row=0, padx=(8, 0))

    widget_dict = {}
    widget_dict["Полотно"] = canvas
    widget_dict["Комбобокс выбор головы"] = combo
    widget_dict["Лейблы с количеством игл"] = (lab_x, lab_y)

    # Примечание: обработчик change_pic будет привязан позже в event_handlers

    return widget_dict


def create_traversal_controls(frame, settings, on_change, on_rotate):
    """Создаёт настройки двух ролей обхода и кнопку совместного поворота."""
    widgets = {}
    selected = (settings.direction, settings.within_order, settings.between_order)
    for index, (key, value) in enumerate(zip(NEW_KEYS, selected)):
        row = 5 + index * 2
        label = Label(frame, text=f"{key}:", font=("Arial Bold", 10, "bold"))
        label.grid(columnspan=2, row=row, pady=(8, 0))
        add_tooltip_by_name(label, key)
        values = list(DIRECTION_OPTIONS if index == 0 else ORDER_OPTIONS)
        if value not in values:
            values.append(value)
        combo = Combobox(frame, width=28, values=values, state="readonly")
        combo.set(value)
        combo.grid(columnspan=2, row=row + 1, padx=10, sticky=E+W)
        combo.bind('<<ComboboxSelected>>', on_change)
        add_tooltip_by_name(combo, key)
        widgets[key] = combo

    rotate_label = 'Повернуть игольницу, каркас и направление полос'
    rotate = Button(frame, text='Повернуть', width=15, command=on_rotate)
    rotate.grid(column=1, row=24, padx=3, pady=(12, 3), sticky=E)
    add_tooltip_by_name(rotate, rotate_label)
    widgets[rotate_label] = rotate
    return widgets


def create_right_panel_bottom(frame, second_dict, filename,
                               on_save_callback, on_setup_callback,
                               on_show_offsets_callback, on_generate_callback,
                               on_filename_change_callback,
                               on_show_sector_order_callback=None):
    """
    Создаёт нижнюю часть правой панели (опции и кнопки).

    Args:
        frame: Родительский фрейм
        second_dict: Словарь с данными чекбоксов
        filename: Имя файла по умолчанию
        on_save_callback: Callback для кнопки Сохранить
        on_setup_callback: Callback для кнопки Настроить
        on_show_offsets_callback: Callback для кнопки Показать точки
        on_generate_callback: Callback для кнопки Генерировать
        on_filename_change_callback: Callback для изменения автогенерации имени
        on_show_sector_order_callback: Callback для кнопки Порядок секторов

    Returns:
        dict с виджетами
    """
    widget_dict = {}

    def create_check_box(section, row, func=None):
        v = BooleanVar()
        v.set(second_dict[section])
        widget_dict[section] = v
        checkbox = Checkbutton(frame, text=section, variable=v, font=("Arial Bold", 10, 'bold'), command=func)
        checkbox.grid(columnspan=2, row=row, sticky=W)
        add_tooltip_by_name(checkbox, section)  # Добавляем tooltip к чекбоксу
        return checkbox

    create_check_box("Случайный порядок ударов", 14)
    create_check_box("Случайные смещения", 15)

    lab = Label(frame, text="Коэффициент")
    lab.grid(column=0, row=16)
    add_tooltip_by_name(lab, "Коэффициент случайных смещений")

    text_field1 = Entry(frame, width=8, justify='center')
    text_field1.grid(column=1, row=16)
    set_text(text_field1, second_dict["Коэффициент случайных смещений"])
    add_tooltip_by_name(text_field1, "Коэффициент случайных смещений")
    widget_dict["Коэффициент случайных смещений"] = text_field1

    create_check_box("Создание файла на рабочем столе", 17)
    create_check_box("Автоматическая генерация имени файла", 18, on_filename_change_callback)

    bt_save = Button(frame, text='Сохранить', width=15, bg='ivory4', command=on_save_callback)
    bt_save.grid(column=0, row=19, padx=3, pady=3, sticky=W+E)

    bt_setup = Button(frame, text='Настроить', width=15, bg='ivory4', command=on_setup_callback)
    bt_setup.grid(column=1, row=19, padx=3, pady=3, sticky=W+E)

    lab = Label(frame, text="Имя файла")
    lab.grid(column=0, row=20)
    add_tooltip_by_name(lab, "Имя файла")

    text_field2 = Entry(frame, width=8, justify='center')
    text_field2.grid(column=1, row=20, sticky=W+E)
    set_text(text_field2, filename)
    add_tooltip_by_name(text_field2, "Имя файла")
    widget_dict["Имя файла"] = text_field2

    bt_show = Button(frame, text="Показать точки", bg="deep sky blue", command=on_show_offsets_callback)
    bt_show.grid(columnspan=2, row=21, padx=3, pady=3, sticky=W+E)

    if on_show_sector_order_callback is not None:
        bt_sectors = Button(frame, text="Показать порядок секторов", bg="deep sky blue",
                            command=on_show_sector_order_callback)
        bt_sectors.grid(columnspan=2, row=22, padx=3, pady=3, sticky=W+E)
        add_tooltip_by_name(bt_sectors, "Показать порядок секторов")

    bt_generate = Button(frame, text='Генерировать g-code файл', bg='lime green', command=on_generate_callback)
    bt_generate.grid(columnspan=2, row=23, padx=3, pady=3, sticky=W+E)

    # Лог нужен для разбора проблем у пользователей скомпилированной версии:
    # консоли у exe нет, и это единственный способ достать подробности ошибки
    bt_log = Button(frame, text='Показать лог', width=15, command=open_log_file)
    bt_log.grid(column=0, row=24, padx=3, pady=(12, 3), sticky=W)

    return widget_dict
