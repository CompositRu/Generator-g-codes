#!/usr/bin/env python3
'''
Точка входа для генератора G-кодов.

Запускает GUI приложение.
'''

import sys
import os
import platform
import logging
import signal
import threading
from logging.handlers import RotatingFileHandler
from tkinter import Tk, messagebox
from core.version import APP_VERSION
from gui import GeneratorApp
from utils.crossplatform_utils import get_resource_path, get_log_path

APP_TITLE = f"Генератор G кодов для ИП станка v.{APP_VERSION}"

# Путь к лог-файлу, определяется в setup_logging()
LOG_PATH = None

# Период опроса флага Ctrl+C, мс. Он же регулярно будит Tcl, см. setup_interrupt_handling()
INTERRUPT_POLL_MS = 200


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
            # tkinter.CallWrapper ловит голым except всё подряд, включая
            # KeyboardInterrupt, и приводит его сюда. Показывать на Ctrl+C
            # модальное окно с ошибкой нельзя - приложение после этого не закрыть.
            if issubclass(exc_type, KeyboardInterrupt):
                logger.info("Ctrl+C во время обработчика события - завершение работы")
                window.quit()
                return
            log_unhandled(exc_type, exc_value, exc_tb)
            message = f"{exc_type.__name__}: {exc_value}"
            if LOG_PATH:
                message += f"\n\nПодробности в лог-файле:\n{LOG_PATH}"
            messagebox.showerror("Ошибка", message)

        window.report_callback_exception = report_callback_exception


def setup_interrupt_handling(window):
    """
    Делает Ctrl+C предсказуемым: без этого приложение закрывается несколько
    секунд, а иногда не закрывается вовсе.

    Две особенности Tkinter ломают штатный KeyboardInterrupt:
    1. mainloop() блокируется внутри Tcl, и Python не проверяет сигналы, пока
       в окно не придёт хоть какое-нибудь событие;
    2. tkinter.CallWrapper ловит KeyboardInterrupt голым except и передаёт его
       в report_callback_exception, поэтому прерывание внутри обработчика кнопки
       не завершает программу. Поймать его там легко: webbrowser.open() ждёт
       запуска браузера до 5 секунд, и всё это время висит обработчик кнопки.

    Поэтому SIGINT не превращаем в исключение, а ставим флаг и опрашиваем его
    таймером - таймер заодно регулярно будит Tcl.
    """
    logger = logging.getLogger(__name__)
    interrupted = threading.Event()

    try:
        signal.signal(signal.SIGINT, lambda signum, frame: interrupted.set())
    except (ValueError, OSError) as e:
        # signal.signal работает только в главном потоке
        logger.debug("Не удалось перехватить SIGINT: %s", e)
        return

    def poll_interrupt():
        if interrupted.is_set():
            logger.info("Получен Ctrl+C - завершение работы")
            window.quit()
        else:
            window.after(INTERRUPT_POLL_MS, poll_interrupt)

    window.after(INTERRUPT_POLL_MS, poll_interrupt)


def main():
    """Главная функция приложения."""
    # Настраиваем логирование
    setup_logging()
    log_environment()

    window = Tk()
    window.title(APP_TITLE)
    setup_exception_logging(window)
    setup_interrupt_handling(window)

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
