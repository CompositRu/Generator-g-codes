'''
Утилиты для работы с UI.

Содержит вспомогательные функции для работы с Tkinter виджетами.
'''

import logging
import os
import subprocess
import sys
from tkinter import Tk, Entry, Canvas, PhotoImage, Frame, Scrollbar, NW, messagebox, VERTICAL, RIGHT, LEFT, Y, BOTH
from utils.crossplatform_utils import get_resource_path, get_log_path

logger = logging.getLogger(__name__)


def show_error(title: str, message: str = "", exc: BaseException = None):
    """
    Показывает ошибку пользователю, дописывая тип ошибки и путь к лог-файлу.

    Пользователь работает со скомпилированным exe без консоли, поэтому
    единственный способ разобрать проблему удалённо - попросить прислать лог.
    """
    parts = [message] if message else []
    if exc is not None:
        parts.append(f"{type(exc).__name__}: {exc}")

    log_path = get_log_path()
    if os.path.exists(log_path):
        parts.append(f"Подробности в лог-файле:\n{log_path}")

    messagebox.showerror(title, "\n\n".join(parts))


def open_log_file():
    """Открывает лог-файл в программе по умолчанию."""
    log_path = get_log_path()
    if not os.path.exists(log_path):
        messagebox.showinfo("Лог-файл", f"Лог-файл ещё не создан:\n{log_path}")
        return
    try:
        if hasattr(os, 'startfile'):  # Windows
            os.startfile(log_path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', log_path])
        else:
            subprocess.Popen(['xdg-open', log_path])
    except Exception as e:
        logger.exception("Не удалось открыть лог-файл %s", log_path)
        messagebox.showinfo("Лог-файл", f"Откройте файл вручную:\n{log_path}\n\n{e}")


def centered_win(win: Tk):
    """Центрирует окно на экране."""
    win.update_idletasks()
    positionRight = int(win.winfo_screenwidth() / 2 - win.winfo_reqwidth() / 2)
    positionDown = int(win.winfo_screenheight() / 2 - win.winfo_reqheight() / 2) - 30
    win.geometry(f'+{positionRight}+{positionDown}')


def set_text(text_field: Entry, text):
    """Устанавливает текст в текстовое поле."""
    text_field.delete(0, 'end')
    text_field.insert(0, text)


def show_image(canvas: Canvas, filename: str):
    """
    Отображает изображение на canvas.

    Args:
        canvas: Canvas виджет для отображения
        filename: Имя файла изображения (ищется в data/)
    """
    img = None
    try:
        img = PhotoImage(file=get_resource_path('data/' + filename))
    except Exception as e:
        logger.warning("Нет изображения головы %s: %s", filename, e)
        try:
            img = PhotoImage(file=get_resource_path('data/undefined.png'))
        except Exception as e2:
            logger.error("Нет и запасного data/undefined.png: %s", e2)
            title = "Отсутствует изображение головы"
            message = (
                "Нет файла изображения головы (200×200, .png) и файла undefined.png "
                "для голов без указанной фотографии."
            )
            messagebox.showerror(title, message)
            canvas.create_rectangle(0, 0, 200, 200, fill='white')
    if img is not None:
        canvas.image = img
        canvas.create_image(0, 0, anchor=NW, image=img)


def create_scrollable_frame(parent, width=300, height=600):
    """
    Создаёт прокручиваемый фрейм с вертикальным скроллбаром.

    Args:
        parent: Родительский виджет
        width: Начальная ширина canvas (по умолчанию 300)
        height: Начальная высота canvas (по умолчанию 600)

    Returns:
        Frame внутри canvas для размещения виджетов
    """
    # Контейнер для canvas и scrollbar
    container = Frame(parent)

    # Canvas для прокрутки (без фиксированной высоты, чтобы мог растягиваться)
    canvas = Canvas(container, width=width, height=height, highlightthickness=0)
    scrollbar = Scrollbar(container, orient=VERTICAL, command=canvas.yview)

    # Внутренний фрейм, который будет прокручиваться
    scrollable_frame = Frame(canvas)

    # Привязываем изменение размера фрейма к обновлению области прокрутки
    scrollable_frame.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )

    # Создаём окно внутри canvas
    content_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
    canvas.bind('<Configure>', lambda event: canvas.itemconfigure(content_window, width=event.width))
    canvas.configure(yscrollcommand=scrollbar.set)

    # Привязываем прокрутку колесиком мыши
    def _over_this_panel(event):
        widget = canvas.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if widget == container:
                return True
            widget = widget.master
        return False

    def _on_mousewheel(event):
        if not _over_this_panel(event) or not event.delta:
            return
        units = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        canvas.yview_scroll(units, "units")
        return "break"

    def _on_mousewheel_linux(event):
        if not _over_this_panel(event):
            return
        if event.num == 4:
            canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            canvas.yview_scroll(1, "units")
        return "break"

    # Кроссплатформенная поддержка колесика мыши
    canvas.bind_all("<MouseWheel>", _on_mousewheel, add='+')  # Windows/MacOS
    canvas.bind_all("<Button-4>", _on_mousewheel_linux, add='+')  # Linux scroll up
    canvas.bind_all("<Button-5>", _on_mousewheel_linux, add='+')  # Linux scroll down

    # Размещаем canvas и scrollbar
    canvas.pack(side=LEFT, fill=BOTH, expand=True)
    scrollbar.pack(side=RIGHT, fill=Y)

    # Возвращаем контейнер и внутренний фрейм
    container.scrollable_frame = scrollable_frame
    container.canvas = canvas
    return container
