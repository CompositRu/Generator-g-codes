'''
Управление данными приложения.

Содержит функции для загрузки и сохранения конфигурации из/в JSON файлы.
'''

import json
import logging
from tkinter import BooleanVar, messagebox
from tkinter.ttk import Combobox
from os import rename as rename_file
from os.path import exists as is_existed
from utils.crossplatform_utils import get_resource_path

logger = logging.getLogger(__name__)


def _load_json_config(relative_path: str):
    """
    Загружает JSON-конфиг с понятным сообщением об ошибке.

    Частый случай у пользователей exe: папку data/ не распаковали рядом с exe
    или json побит правкой вручную. Без внятного текста это выглядит как
    непонятный сбой при запуске.
    """
    path = get_resource_path(relative_path)
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            return json.load(f)
    except FileNotFoundError:
        logger.error("Не найден файл конфигурации: %s", path)
        raise RuntimeError(
            f"Не найден файл конфигурации:\n{path}\n\n"
            f"Папка data/ должна лежать рядом с программой."
        ) from None
    except json.JSONDecodeError as e:
        logger.error("Повреждён файл конфигурации %s: %s", path, e)
        raise RuntimeError(
            f"Повреждён файл конфигурации:\n{path}\n\n"
            f"Строка {e.lineno}, позиция {e.colno}: {e.msg}"
        ) from None
    except OSError as e:
        logger.exception("Не удалось прочитать файл конфигурации %s", path)
        raise RuntimeError(f"Не удалось прочитать файл:\n{path}\n\n{e}") from None


def is_opened_file(filename):
    """
    Проверяет, открыт ли файл в другой программе.

    Returns:
        True если файл заблокирован, False если свободен или не существует
    """
    if is_existed(filename):
        try:
            rename_file(filename, 'test.test')
            rename_file('test.test', filename)
            return False
        except OSError:
            return True
    return False


def recursion_saver(widget_dict):
    """
    Рекурсивно извлекает данные из словаря виджетов.

    Args:
        widget_dict: Словарь с виджетами (может быть вложенным)

    Returns:
        Словарь с данными из виджетов

    Raises:
        ValueError: Если значение не является числом там, где ожидается число
    """
    data_dict = {}
    for section, item in widget_dict.items():
        if isinstance(item, dict):
            data_dict[section] = recursion_saver(item)
        elif isinstance(item, BooleanVar):
            data_dict[section] = bool(item.get())
        elif isinstance(item, Combobox):
            selected = item.get()
            values = list(item['values'])
            # Сохраняем в новом формате enum параметров
            data_dict[section] = {
                "value": selected,
                "options": values
            }
        else:
            if section != "Имя файла":
                # Код ниже работает одновременно и для Entry, и для IntVar
                try:
                    data_dict[section] = int(item.get())
                except ValueError:
                    try:
                        data_dict[section] = float(item.get())
                    except ValueError:
                        print(section, item)
                        messagebox.showerror('Смотри, что пишешь!',  f'Значение {item.get()} параметра {section}  не является числом')
                        raise ValueError
            else:
                data_dict[section] = item.get()
    return data_dict


def write_to_json_file(file_name, data_dict):
    """
    Записывает данные в JSON файл.

    Args:
        file_name: Путь к файлу
        data_dict: Словарь с данными для записи
    """
    if is_opened_file(file_name):
        return
    with open(file_name, 'w', encoding='utf-8-sig') as f:
        f.write(json.dumps(data_dict,
                            ensure_ascii=False,
                            indent=4))


def load_data_json():
    """
    Загружает данные из data.json.

    Returns:
        Словарь с данными конфигурации
    """
    return _load_json_config('data/data.json')


def load_heads_json():
    """
    Загружает данные из heads.json.

    Returns:
        Словарь с конфигурацией игольниц
    """
    return _load_json_config('data/heads.json')


def migrate_heads_data(heads_dict: dict, data_dict: dict) -> dict:
    """
    Мигрирует данные игольниц, добавляя needle_spacing из data.json если отсутствует.

    Обеспечивает обратную совместимость со старыми конфигурациями.

    Args:
        heads_dict: Словарь с игольницами из heads.json
        data_dict: Словарь с параметрами из data.json

    Returns:
        Обновлённый словарь heads_dict с полями needle_spacing
    """
    # Получаем глобальное расстояние (может отсутствовать в новых конфигах)
    global_spacing = data_dict.get("Расстояние между иглами (мм)", {})
    default_x = global_spacing.get("X", 8.0)
    default_y = global_spacing.get("Y", 8.0)

    # Мигрируем каждую игольницу
    for head_name, head_data in heads_dict["Игольницы (ИП головы)"].items():
        if "needle_spacing_x" not in head_data:
            head_data["needle_spacing_x"] = default_x
        if "needle_spacing_y" not in head_data:
            head_data["needle_spacing_y"] = default_y

    return heads_dict
