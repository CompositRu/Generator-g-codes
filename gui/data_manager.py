'''
Управление данными приложения.

Содержит функции для загрузки и сохранения конфигурации из/в JSON файлы.
'''

import json
import logging
import os
import shutil
import tempfile
from contextlib import contextmanager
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


def _remove_temp(path):
    if path is None:
        return
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass  # os.replace уже перенёс файл.
    except OSError:
        logger.exception("Не удалось удалить временный файл %s", path)


@contextmanager
def _prepared_json(file_name, data_dict):
    """Готовит JSON рядом с целевым файлом и убирает его при отказе замены."""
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
        yield temp_path
    finally:
        _remove_temp(temp_path)


def write_to_json_file(file_name, data_dict):
    """Атомарно заменяет JSON. При отказе записи сообщает путь через OSError."""
    try:
        with _prepared_json(file_name, data_dict) as prepared:
            os.replace(prepared, file_name)
    except (OSError, TypeError, ValueError) as e:
        raise OSError(f"Не удалось сохранить файл конфигурации:\n{file_name}\n\n{e}") from e


def write_configs(data, heads):
    """Сохраняет задание и игольницы вместе, откатывая первую замену при сбое второй."""
    data_path = get_resource_path('data/data.json')
    heads_path = get_resource_path('data/heads.json')
    backup = None
    try:
        # Обе записи, включая сброс на диск, завершаются до первой замены.
        with _prepared_json(data_path, data) as new_data, \
                _prepared_json(heads_path, heads) as new_heads:
            # Копируем исходник как есть, включая ручное форматирование и права.
            backup = new_data + '.bak'
            try:
                shutil.copy2(data_path, backup)
            except FileNotFoundError as e:
                if e.filename != os.fspath(data_path):
                    raise
                backup = None
            os.replace(new_data, data_path)
            try:
                os.replace(new_heads, heads_path)
            except OSError as write_error:
                try:
                    if backup is None:
                        os.unlink(data_path)
                    else:
                        os.replace(backup, data_path)
                except OSError as rollback_error:
                    recovery = f"\nКопия исходного data.json находится в {backup}" if backup else ""
                    backup = None  # При неудачном откате оставить копию для восстановления.
                    raise OSError(
                        f"Ошибка замены heads.json: {write_error}\n"
                        f"Не удалось восстановить data.json: {rollback_error}\n"
                        f"Настройки игольницы и каркаса могут быть несогласованы.{recovery}"
                    ) from rollback_error
                raise
    except (OSError, TypeError, ValueError) as e:
        raise OSError(f"Не удалось сохранить настройки:\n{data_path}\n{heads_path}\n\n{e}") from e
    finally:
        _remove_temp(backup)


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
