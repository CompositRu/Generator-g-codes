'''
Визуализация паттерна пробивки.

Использует Plotly для построения интерактивного графика точек пробивки.
'''

import logging
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from tkinter import messagebox
from core import get_nx_ny, get_result_offset_list
from utils.crossplatform_utils import get_writable_path

logger = logging.getLogger(__name__)

try:
    import plotly.express as px
except Exception as e:
    px = None  # покажем понятную ошибку при попытке построения
    logger.error("Не удалось импортировать plotly: %s", e)


class VisualizationConfig:
    """Конфигурация для визуализации паттерна пробивки"""
    INCLUDE_PLOTLYJS = True  # True - полный Plotly.js внутри файла (~4.7 МБ), работает без интернета
                             # 'cdn' - файл меньше (~40 КБ), но БЕЗ интернета страница будет пустой,
                             #         а корпоративный прокси ломает проверку integrity у <script>
    OUTPUT_DIR = 'visualization'  # TODO: пока не применяется, файл сохраняется рядом со скриптом/exe
    OUTPUT_FILENAME = 'visualization_pattern.html'
    SECTOR_ORDER_FILENAME = 'visualization_sector_order.html'


def expand_with_neighbors(points, cell_size_x, cell_size_y):
    """Для каждой точки добавляет 8 соседей (3×3 без центра). Возвращает список новых точек."""
    if not points:
        return []
    dxs = (-cell_size_x, 0.0, cell_size_x)
    dys = (-cell_size_y, 0.0, cell_size_y)
    others = []
    for x, y in points:
        for dx in dxs:
            for dy in dys:
                if dx == 0.0 and dy == 0.0:
                    continue  # пропускаем исходную точку
                others.append([x + dx, y + dy])
    return others


def log_windows_associations():
    """
    Пишет в лог, какие обработчики зарегистрированы в Windows.

    Ключевой момент: webbrowser.open() отдаёт URL вида file:///... в ShellExecute,
    а протокол file: в Windows регистрируют не все браузеры. Firefox регистрирует,
    Edge - обычно нет, и тогда ShellExecute отвечает "нет приложения для этой
    операции", webbrowser.open() молча возвращает False и ничего не открывается.
    """
    if not sys.platform.startswith('win'):
        return
    try:
        import winreg
    except Exception:
        return

    def read_default(root, path):
        try:
            with winreg.OpenKey(root, path) as key:
                return winreg.QueryValueEx(key, "")[0]
        except Exception as e:
            return f"<не найдено: {type(e).__name__}>"

    def read_value(root, path, name):
        try:
            with winreg.OpenKey(root, path) as key:
                return winreg.QueryValueEx(key, name)[0]
        except Exception as e:
            return f"<не найдено: {type(e).__name__}>"

    logger.info("Обработчик протокола file: %s",
                read_default(winreg.HKEY_CLASSES_ROOT, r"file\shell\open\command"))
    logger.info("Браузер по умолчанию (http): %s",
                read_value(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
                           "ProgId"))
    logger.info("Приложение для .html: %s",
                read_value(winreg.HKEY_CURRENT_USER,
                           r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.html\UserChoice",
                           "ProgId"))


def open_in_browser(path) -> bool:
    """
    Открывает файл в браузере. Возвращает True, если удалось.

    Пробуем несколько способов по очереди: на Windows с Edge по умолчанию
    webbrowser.open() молча возвращает False, потому что протокол file:
    не зарегистрирован - нужен запасной путь через ассоциацию для .html.
    """
    abs_path = os.path.abspath(path)
    uri = Path(abs_path).as_uri()  # корректно кодирует пробелы и кириллицу в пути

    log_windows_associations()

    # 1. Штатный способ - через протокол file:
    try:
        if webbrowser.open(uri):
            logger.info("Браузер открыт через webbrowser.open: %s", uri)
            return True
        logger.warning("webbrowser.open вернул False (протокол file: не зарегистрирован?): %s", uri)
    except Exception:
        logger.exception("Ошибка webbrowser.open для %s", uri)

    # 2. Windows: ассоциация для расширения .html (обычный путь, не URL)
    if hasattr(os, 'startfile'):
        try:
            os.startfile(abs_path)
            logger.info("Браузер открыт через os.startfile: %s", abs_path)
            return True
        except Exception:
            logger.exception("Ошибка os.startfile для %s", abs_path)

    # 3. Windows: последняя попытка - команда start оболочки
    if sys.platform.startswith('win'):
        try:
            subprocess.Popen(
                ['cmd', '/c', 'start', '', abs_path],
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            )
            logger.info("Браузер открыт через cmd start: %s", abs_path)
            return True
        except Exception:
            logger.exception("Ошибка cmd start для %s", abs_path)

    logger.error("Не удалось открыть браузер ни одним из способов: %s", abs_path)
    return False


def save_and_open(fig, filename: str) -> None:
    """
    Сохраняет фигуру в HTML и открывает в браузере.

    Общая для всех визуализаций: plotly.js встраивается в файл, чтобы
    страница работала без интернета, а браузер открывается с проверкой
    результата (см. open_in_browser).
    """
    html_path = get_writable_path(filename)
    logger.info("Сохранение визуализации: %s (include_plotlyjs=%r)",
                html_path, VisualizationConfig.INCLUDE_PLOTLYJS)
    try:
        # auto_open=False: открываем сами, чтобы поймать и залогировать ошибку
        fig.write_html(
            html_path,
            include_plotlyjs=VisualizationConfig.INCLUDE_PLOTLYJS,
            auto_open=False
        )
    except Exception as e:
        logger.exception("Не удалось сохранить файл визуализации: %s", html_path)
        # Встроенный plotly.min.js может отсутствовать в exe-сборке - тогда
        # пробуем вариант с CDN: он требует интернет, но лучше, чем ничего
        if VisualizationConfig.INCLUDE_PLOTLYJS != 'cdn':
            try:
                logger.warning("Повторная попытка с include_plotlyjs='cdn'")
                fig.write_html(html_path, include_plotlyjs='cdn', auto_open=False)
            except Exception as e2:
                logger.exception("Повторная попытка тоже не удалась")
                messagebox.showerror(
                    "Не удалось сохранить файл визуализации",
                    f"Путь: {html_path}\n\n{type(e2).__name__}: {e2}"
                )
                return
        else:
            messagebox.showerror(
                "Не удалось сохранить файл визуализации",
                f"Путь: {html_path}\n\n{type(e).__name__}: {e}"
            )
            return

    size_mb = os.path.getsize(html_path) / (1024 * 1024)
    logger.info("Файл визуализации сохранён: %s (%.1f МБ)", html_path, size_mb)

    if not open_in_browser(html_path):
        messagebox.showwarning(
            "Не удалось открыть браузер",
            "Файл визуализации создан, но браузер не открылся автоматически.\n\n"
            f"Откройте файл вручную:\n{html_path}"
        )


def _plot_offsets(points, num_pitch, cell_size_x, cell_size_y, title="Паттерн"):
    """Рисует точки, окрашивая точки пробитые на одном слое (каждые num_pitch последовательных точек) в один цвет."""

    if px is None:
        messagebox.showerror(
            "Plotly не установлен",
            "Для визуализации необходимо установить пакет plotly (и, возможно, pandas):\n\npip install plotly\npip install pandas",
        )
        return
    if not points:
        messagebox.showerror("Пусто", "Список точек пуст.")
        return

    # Для каждой точки определим номер группы, таким образом чтобы в группах было по num_pitch точек.
    group_idx = [i // num_pitch for i in range(len(points))]
    # Подпишем группы диапазонами индексов
    labels = []
    for gi in group_idx:
        start = gi * num_pitch + 1
        end = min((gi + 1) * num_pitch, len(points))
        labels.append(f"{gi} ({start}–{end} удары)")

    # Формируем список из имён групп без повторений. Т.к. set теряет порядок элементов, то используем его как вспомогательный контейнер
    # Строгий порядок гарантирует, что при перезапуске алгоритма цвета для слоёв будут теже самые
    seen = set() # вспомогательно множество для
    groups = [x for x in labels if not (x in seen or seen.add(x))]

    palette = [
        "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
        "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
        "#aec7e8", "#ffbb78", "#98df8a", "#ff9896", "#c5b0d5",
    ]
    color_map = {g: palette[i % len(palette)] for i, g in enumerate(groups)}

    # --- соседи (8 на каждую исходную точку) ---
    others = expand_with_neighbors(points, cell_size_x, cell_size_y)
    xs_others = [p[0] for p in others]
    ys_others = [p[1] for p in others]
    labels_others = ["Соседние"] * len(others)

    # --- исходные точки и их групповые ярлыки ---
    xs_base = [p[0] for p in points]
    ys_base = [p[1] for p in points]

    # --- общий набор данных ---
    xs_all = xs_base + xs_others
    ys_all = ys_base + ys_others
    labels_all = labels + labels_others

    # --- цвета:
    # Для точек на каждом пробитом слое выбираем один цвет из палитры,
    # Все соседние точки (пробитые сеседними иглами) окрашиваем в светло-серый
    color_map = {g: palette[i % len(palette)] for i, g in enumerate(groups)}
    color_map["Соседние"] = "#d3d3d3"  # lightgray

    # хотим порядок легенды: все группы по порядку, затем "Соседние"
    groups = groups + ["Соседние"]

    fig = px.scatter(
        x=xs_all, y=ys_all, color=labels_all,
        color_discrete_map=color_map,
        category_orders={"color": groups},
        labels={"x": "X", "y": "Y", "color": f"Слои (по {num_pitch} ударов)"},
        title=title,
    )

    fig.update_traces(mode="markers", marker=dict(size=12))
    fig.update_yaxes(scaleanchor="x", scaleratio=1) # одинаковый масштаб по X и Y

    save_and_open(fig, VisualizationConfig.OUTPUT_FILENAME)


def get_true_form_for_word_sloy(n):
    """Возвращает правильную форму слова 'слой' для числа n."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} слой"
    elif 2 <= n % 10 <= 4 and (n % 100 < 10 or n % 100 >= 20):
        return f"{n} слоя"
    else:
        return f"{n} слоёв"


def show_visualization(cell_size_x, cell_size_y, num_pitch, generate_nx_ny, nx, ny,
                       is_random_offsets, coefficient_random_offsets, is_random_order):
    """
    Отображает визуализацию паттерна пробивки.

    Args:
        cell_size_x: Расстояние между иглами по X
        cell_size_y: Расстояние между иглами по Y
        num_pitch: Количество ударов
        generate_nx_ny: Автоматическое определение формы паттерна
        nx: Размер паттерна по X
        ny: Размер паттерна по Y
        is_random_offsets: Случайные смещения
        coefficient_random_offsets: Коэффициент случайных смещений
        is_random_order: Случайный порядок ударов
    """
    # Вычисляем параметры паттерна, если необходимо
    if generate_nx_ny:
        nx, ny = get_nx_ny(num_pitch)

    # функция берётся из core (уже импортирован)
    points = get_result_offset_list(nx, ny, cell_size_x, cell_size_y,
                                    is_random_offsets, coefficient_random_offsets, is_random_order)

    layers = nx * ny // num_pitch
    title = f"<b>Паттерн {nx}/{ny}/{num_pitch}</b>"
    title += f"<br>- Ячейка между иглами полностью забивается за {get_true_form_for_word_sloy(layers)}"
    if is_random_order:
        title += "<br>- Случайный порядок ударов формируется один раз и повторяется при создании всего каркаса"
    if is_random_offsets:
        title += "<br>- Случайные смещения для каждого удара вычисляются заного и не повторяются на каждом слое"

    _plot_offsets(points, num_pitch, cell_size_x, cell_size_y, title)


def _sector_fill_color(fraction: float) -> str:
    """
    Цвет заливки сектора по его месту в очереди (0.0 - первый, 1.0 - последний).

    Градиент держим светлым: чёрный номер читается на любой ячейке,
    а тёмная рамка остаётся видна и на последних секторах.
    """
    # от почти белого (#eff6ff) к среднему синему (#60a5fa)
    start = (239, 246, 255)
    end = (96, 165, 250)
    rgb = tuple(round(s + (e - s) * fraction) for s, e in zip(start, end))
    return f'rgb({rgb[0]},{rgb[1]},{rgb[2]})'


def show_sector_order(data_dict: dict) -> None:
    """
    Отображает визуализацию порядка обхода секторов.

    Каждый сектор - прямоугольник размером с голову (расстояние между иглами
    умноженное на количество игл). Сетка покрывает весь каркас, его контур
    расположен по центру сетки. Внутри прямоугольников — очередь пробивки.

    Порядок берётся из того же метода, которым пользуется генератор G-кода,
    поэтому картинка не может разойтись с реальной программой.

    Args:
        data_dict: Полный словарь параметров генерации
    """
    if px is None:
        messagebox.showerror(
            "Plotly не установлен",
            "Для визуализации необходимо установить пакет plotly:\n\npip install plotly",
        )
        return

    import plotly.graph_objects as go
    from core.command_generator import CommandGenerator

    generator = CommandGenerator(data_dict)

    width = generator.head_width_x
    height = generator.head_width_y
    grid_width = generator.num_step_x * width
    grid_height = generator.num_row_y * height
    if generator.selected_type_frame_size == 'По габаритам':
        frame_width = generator.frame_length_x
        frame_height = generator.frame_length_y
    else:
        frame_width, frame_height = grid_width, grid_height
    frame_x0 = (grid_width - frame_width) / 2
    frame_y0 = (grid_height - frame_height) / 2
    is_reversed = generator.is_layer_reversed(0)
    sectors = generator.get_sector_order(is_reversed)

    logger.info("Визуализация порядка секторов: сетка %dx%d (%d секторов), %s, %s",
                generator.num_step_x, generator.num_row_y, len(sectors),
                generator.row_direction, generator.order)

    if not sectors:
        messagebox.showerror("Пусто", "Нет ни одного сектора для отображения.")
        return

    last = max(len(sectors) - 1, 1)
    fig = go.Figure()

    # Прямоугольники секторов и номера в их центрах
    centers_x, centers_y, hover_texts = [], [], []
    sector_numbers = [[""] * generator.num_step_x for _ in range(generator.num_row_y)]
    for position, (index_x, index_y) in enumerate(sectors):
        sector_numbers[index_y][index_x] = str(position + 1)
        fraction = position / last
        x0, y0 = index_x * width, index_y * height
        center_x, center_y = x0 + width / 2, y0 + height / 2

        fig.add_shape(
            type="rect",
            x0=x0, y0=y0, x1=x0 + width, y1=y0 + height,
            line=dict(color="#1e293b", width=1.5),
            fillcolor=_sector_fill_color(fraction),
            layer="below",
        )
        fig.add_annotation(
            x=center_x, y=center_y,
            text=f"<b>{position + 1}</b>",
            showarrow=False,
            font=dict(size=14, color="#111827"),
        )

        centers_x.append(center_x)
        centers_y.append(center_y)
        hover_texts.append(
            f"Очередь: {position + 1} из {len(sectors)}<br>"
            f"Сектор по X: {index_x + 1} из {generator.num_step_x}<br>"
            f"Сектор по Y: {index_y + 1} из {generator.num_row_y}<br>"
            f"Угол сектора: X={x0:.1f}, Y={y0:.1f} мм"
        )

    # На графике Y растёт вверх, поэтому выводим ряды от большего Y к меньшему.
    number_width = len(str(len(sectors)))
    print("Порядок секторов в HTML (сверху вниз):")
    for row in reversed(sector_numbers):
        print(" ".join(number.rjust(number_width) for number in row))

    # После заливки секторов, чтобы контур был виден поверх неё.
    fig.add_shape(
        type="rect",
        x0=frame_x0, y0=frame_y0,
        x1=frame_x0 + frame_width, y1=frame_y0 + frame_height,
        line=dict(color="#dc2626", width=3, dash="dash"),
        fillcolor="rgba(0,0,0,0)",
        layer="below",
    )

    # Прозрачные точки в центрах - только ради подсказок при наведении
    fig.add_trace(go.Scatter(
        x=centers_x, y=centers_y,
        mode="markers",
        marker=dict(size=max(width, height) / 4 or 10, opacity=0),
        hoverinfo="text",
        hovertext=hover_texts,
        showlegend=False,
    ))

    title = f"<b>Порядок обхода секторов: {generator.num_step_x}×{generator.num_row_y}"
    title += f" = {len(sectors)} секторов</b>"
    title += f"<br>- Направление рядов: {generator.row_direction}"
    title += f"<br>- Порядок прохождения рядов: {generator.order}"
    title += f"<br>- Размер сектора (голова {generator.needles_x}×{generator.needles_y} игл):"
    title += f" {width:.1f} × {height:.1f} мм"
    title += f"<br>- Размер каркаса: {frame_width:.1f} × {frame_height:.1f} мм (красный пунктир)"
    if generator.is_rotation_direction:
        title += "<br>- Показан слой 1; чередование направлений включено,"
        title += " на слое 2 обход внутри ряда идёт в обратную сторону"

    fig.update_layout(
        title=dict(text=title, y=0.97, yanchor="top"),
        xaxis_title="X, мм",
        yaxis_title="Y, мм",
        plot_bgcolor="white",
        showlegend=False,
        # Заголовок из 5-6 строк, иначе наезжает на область графика
        margin=dict(t=200, b=60, l=70, r=40),
    )
    fig.update_xaxes(range=[-width * 0.1, grid_width + width * 0.1],
                     showgrid=False, zeroline=False, constrain="domain")
    fig.update_yaxes(range=[-height * 0.1, grid_height + height * 0.1],
                     showgrid=False, zeroline=False,
                     scaleanchor="x", scaleratio=1, constrain="domain")

    save_and_open(fig, VisualizationConfig.SECTOR_ORDER_FILENAME)
