'''
Управление данными приложения.

Содержит функции для загрузки и сохранения конфигурации из/в JSON файлы.
'''

import json
import logging
import os
import tempfile
from tkinter import BooleanVar, messagebox
from tkinter.ttk import Combobox
from core.validator import HEADS_KEY
from utils.crossplatform_utils import get_resource_path

logger = logging.getLogger(__name__)


def _unique_keys(pairs):
    """Не даёт json.load молча заменить первую одноимённую запись последней."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Повторяется ключ «{key}».")
        result[key] = value
    return result


def _load_json_config(relative_path: str, *, object_pairs_hook=None):
    """
    Загружает JSON-конфиг с понятным сообщением об ошибке.

    Частый случай у пользователей exe: папку data/ не распаковали рядом с exe
    или json побит правкой вручную. Без внятного текста это выглядит как
    непонятный сбой при запуске.
    """
    path = get_resource_path(relative_path)
    try:
        with open(path, 'r', encoding='utf-8-sig') as f:
            return json.load(f, object_pairs_hook=object_pairs_hook)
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
    except ValueError as e:
        raise RuntimeError(f"Повреждён файл конфигурации:\n{path}\n\n{e}") from None
    except OSError as e:
        logger.exception("Не удалось прочитать файл конфигурации %s", path)
        raise RuntimeError(f"Не удалось прочитать файл:\n{path}\n\n{e}") from None


def is_opened_file(filename):
    """Проверяет доступ к существующему файлу без создания и изменения."""
    try:
        with open(filename, 'r+b'):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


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
    """Атомарно заменяет JSON. При отказе записи сообщает путь через OSError."""
    temp_path = None
    try:
        directory = os.path.dirname(os.path.abspath(file_name))
        with tempfile.NamedTemporaryFile(
            'w', dir=directory, encoding='utf-8-sig', delete=False,
        ) as f:
            temp_path = f.name
            json.dump(data_dict, f, ensure_ascii=False, indent=4, allow_nan=False)
            f.flush()
            # У временного файла в Linux права 0600. Сохраняем доступ к общей конфигурации.
            if os.name == 'posix' and os.path.isfile(file_name):
                os.fchmod(f.fileno(), os.stat(file_name).st_mode & 0o777)
            os.fsync(f.fileno())
        # В Windows перед заменой временный файл должен быть закрыт.
        os.replace(temp_path, file_name)
        temp_path = None
    except (OSError, TypeError, ValueError) as e:
        raise OSError(f"Не удалось сохранить файл конфигурации:\n{file_name}\n\n{e}") from e
    finally:
        if temp_path is not None:
            try:
                os.unlink(temp_path)
            except OSError:
                logger.exception("Не удалось удалить временный файл %s", temp_path)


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
    return _load_json_config('data/heads.json', object_pairs_hook=_unique_keys)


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

    if not isinstance(heads_dict, dict) or not isinstance(heads_dict.get(HEADS_KEY), dict):
        raise RuntimeError(f'В heads.json ожидается раздел «{HEADS_KEY}» со списком игольниц.')
    for head_data in heads_dict[HEADS_KEY].values():
        if not isinstance(head_data, dict):
            continue  # Ошибочную запись можно будет исправить через «Настроить».
        if "needle_spacing_x" not in head_data:
            head_data["needle_spacing_x"] = default_x
        if "needle_spacing_y" not in head_data:
            head_data["needle_spacing_y"] = default_y

    return heads_dict
