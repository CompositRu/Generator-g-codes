#!/usr/bin/env python3
'''
Точка входа для генератора G-кодов.

Запускает GUI приложение.
'''

import sys
import os
import platform
import logging
import threading
from logging.handlers import RotatingFileHandler
from tkinter import Tk, messagebox
from gui import GeneratorApp
from utils.crossplatform_utils import get_resource_path, get_log_path

APP_VERSION = "1.14.0"
APP_TITLE = f"Генератор G кодов для ИП станка v.{APP_VERSION}"

# Путь к лог-файлу, определяется в setup_logging()
LOG_PATH = None


def setup_logging():
    """
    Настраивает логирование приложения.

    Основной способ диагностики - лог-файл: exe собирается с флагом --windowed,
    консоли у него нет, поэтому весь вывод в stderr пропадает бесследно.
    """
    global LOG_PATH

    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    # Формат логов
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Вывод в файл (с ротацией, чтобы лог не рос бесконечно)
    try:
        LOG_PATH = get_log_path()
        file_handler = RotatingFileHandler(
            LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception:
        LOG_PATH = None  # без лог-файла приложение всё равно должно запуститься

    # Вывод в консоль (в windowed-сборке stderr отсутствует)
    if sys.stderr is not None:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)


def log_environment():
    """Записывает в лог окружение - это первое, что нужно для разбора проблемы у пользователя."""
    logger = logging.getLogger(__name__)
    logger.info("=" * 70)
    logger.info("Запуск: %s", APP_TITLE)
    logger.info("Лог-файл: %s", LOG_PATH)
    logger.info("Python: %s", sys.version.replace("\n", " "))
    logger.info("Платформа: %s", platform.platform())
    logger.info("Сборка exe (frozen): %s", bool(getattr(sys, 'frozen', False)))
    logger.info("Исполняемый файл: %s", sys.executable)
    logger.info("Рабочая директория: %s", os.getcwd())
    try:
        import plotly
        logger.info("plotly: %s", plotly.__version__)
    except Exception as e:
        logger.warning("plotly недоступен: %s", e)


def setup_exception_logging(window=None):
    """
    Перехватывает необработанные ошибки и пишет их в лог.

    Без этого ошибка в обработчике кнопки уходит в stderr, которого
    в windowed-сборке нет - пользователь видит, что "ничего не произошло".
    """
    logger = logging.getLogger(__name__)

    def log_unhandled(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        logger.critical("Необработанная ошибка", exc_info=(exc_type, exc_value, exc_tb))

    sys.excepthook = log_unhandled

    # Генерация выполняется в отдельном потоке - его ошибки тоже логируем
    threading.excepthook = lambda args: log_unhandled(
        args.exc_type, args.exc_value, args.exc_traceback
    )

    if window is not None:
        def report_callback_exception(exc_type, exc_value, exc_tb):
            log_unhandled(exc_type, exc_value, exc_tb)
            message = f"{exc_type.__name__}: {exc_value}"
            if LOG_PATH:
                message += f"\n\nПодробности в лог-файле:\n{LOG_PATH}"
            messagebox.showerror("Ошибка", message)

        window.report_callback_exception = report_callback_exception


def main():
    """Главная функция приложения."""
    # Настраиваем логирование
    setup_logging()
    log_environment()

    window = Tk()
    window.title(APP_TITLE)
    setup_exception_logging(window)

    try:
        # На linux системах tkinter не отображает иконку в title bar окна
        window.iconbitmap(get_resource_path('symbol.ico'))
    except Exception as e:
        logging.getLogger(__name__).warning("Ошибка загрузки иконки: %s", e)

    try:
        app = GeneratorApp(window)
        app.run()
    except Exception as e:
        logging.getLogger(__name__).critical("Критическая ошибка", exc_info=True)
        message = str(e)
        if LOG_PATH:
            message += f"\n\nПодробности в лог-файле:\n{LOG_PATH}"
        messagebox.showerror("Критическая ошибка", message)
        sys.exit(1)


if __name__ == "__main__":
    main()
