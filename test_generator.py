"""
Модуль тестирования для генератора G-кодов.

Содержит:
- Интеграционный тест сравнения с reference.tap
- Unit-тесты для функций алгоритма
"""

import unittest
import os
import json
import warnings
from typing import List, Tuple
from core import (
    check_dict_keys,
    generate_G_codes_file,
    generate_offset_list,
    get_nx_ny,
    get_ordered_list_of_rows,
    check_nums_x_y_from_dict as check_nums_x_y,
    get_result_offset_list,
    ROW_DIRECTION_ALONG_X,
    ROW_DIRECTION_ALONG_Y,
    get_sector_indices,
)
from core.command_generator import CommandGenerator
from core.version import APP_VERSION


def parse_gcode_line(line: str) -> Tuple[str, str]:
    """
    Парсит строку G-code, разделяя команду и комментарий.

    Args:
        line: Строка G-code

    Returns:
        Кортеж (команда, комментарий)
    """
    line = line.strip()

    # Проверяем, есть ли точка с запятой
    if ';' in line:
        parts = line.split(';', 1)
        command = parts[0].strip()
        comment = parts[1].strip() if len(parts) > 1 else ''
        return command, comment
    else:
        return line, ''


def extract_commands_from_file(filepath: str) -> List[str]:
    """
    Извлекает список команд из G-code файла, игнорируя комментарии.

    Args:
        filepath: Путь к .tap файлу

    Returns:
        Список команд (строки без комментариев)
    """
    commands = []

    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            command, _ = parse_gcode_line(line)

            # Игнорируем пустые строки и строки только с комментариями
            if command:
                commands.append(command)

    return commands


def compare_gcode_files(file1: str, file2: str, show_warnings: bool = True) -> Tuple[bool, List[str]]:
    """
    Сравнивает два G-code файла по последовательности команд, игнорируя комментарии и позицию строк.

    Args:
        file1: Путь к первому файлу (reference)
        file2: Путь ко второму файлу (generated)
        show_warnings: Не используется, оставлен для обратной совместимости

    Returns:
        Кортеж (файлы_идентичны, список_предупреждений)
    """
    warnings_list = []

    # Извлекаем команды из обоих файлов (без комментариев)
    commands1 = extract_commands_from_file(file1)
    commands2 = extract_commands_from_file(file2)

    # Сравниваем количество команд
    if len(commands1) != len(commands2):
        return False, [f"Разное количество команд: {len(commands1)} vs {len(commands2)}"]

    # Сравниваем команды по порядку (игнорируя их позицию в файле)
    files_identical = True
    command_errors = []  # Список индексов команд, которые различаются

    for cmd_idx in range(len(commands1)):
        if commands1[cmd_idx] != commands2[cmd_idx]:
            files_identical = False
            command_errors.append(cmd_idx)

    # Если есть ошибки, формируем детальный вывод с контекстом
    if command_errors:
        # Читаем файлы для получения контекста
        with open(file1, 'r', encoding='utf-8') as f1:
            lines1 = f1.readlines()
        with open(file2, 'r', encoding='utf-8') as f2:
            lines2 = f2.readlines()

        # Находим первую ошибку
        first_error_cmd_idx = command_errors[0]

        # Функция для поиска строки с командой по индексу
        def find_command_line_number(lines):
            """Находит номер строки, где находится команда с индексом first_error_cmd_idx."""
            cmd_count = 0
            for line_idx, line in enumerate(lines):
                cmd, _ = parse_gcode_line(line.strip())
                if cmd:  # Если есть команда
                    if cmd_count == first_error_cmd_idx:
                        return line_idx
                    cmd_count += 1
            return -1

        # Находим позицию ошибочной команды в обоих файлах
        error_line1 = find_command_line_number(lines1)
        error_line2 = find_command_line_number(lines2)

        # Формируем вывод с контекстом
        error_msg = f"\n{'='*70}\n"
        error_msg += f"ПЕРВАЯ ОШИБКА: КОМАНДА #{first_error_cmd_idx + 1} РАЗЛИЧАЕТСЯ:\n"
        error_msg += f"{'='*70}\n\n"
        error_msg += f"  Файл 1 (reference):  '{commands1[first_error_cmd_idx]}'\n"
        error_msg += f"  Файл 2 (generated):  '{commands2[first_error_cmd_idx]}'\n\n"

        # Показываем контекст из файла 1
        if error_line1 != -1:
            context_start = max(0, error_line1 - 3)
            context_end = min(len(lines1), error_line1 + 4)

            error_msg += "КОНТЕКСТ ИЗ ФАЙЛА 1 (reference.tap):\n"
            error_msg += "-" * 50 + "\n"
            for idx in range(context_start, context_end):
                marker = ">>> " if idx == error_line1 else "    "
                error_msg += f"{marker}Строка {idx+1}: {lines1[idx].rstrip()}\n"
            error_msg += "\n"

        # Показываем контекст из файла 2
        if error_line2 != -1:
            context_start = max(0, error_line2 - 3)
            context_end = min(len(lines2), error_line2 + 4)

            error_msg += "КОНТЕКСТ ИЗ ФАЙЛА 2 (test_generated.tap):\n"
            error_msg += "-" * 50 + "\n"
            for idx in range(context_start, context_end):
                marker = ">>> " if idx == error_line2 else "    "
                error_msg += f"{marker}Строка {idx+1}: {lines2[idx].rstrip()}\n"

        error_msg += "\n" + "=" * 70
        error_msg += f"\n\nВсего найдено {len(command_errors)} различий в командах."

        # Показываем еще несколько примеров
        if len(command_errors) > 1:
            error_msg += f"\n\nСледующие несколько различий:"
            for err_idx in command_errors[1:min(6, len(command_errors))]:
                error_msg += f"\n  Команда #{err_idx+1}: '{commands1[err_idx]}' vs '{commands2[err_idx]}'"

            if len(command_errors) > 6:
                error_msg += f"\n  ... и ещё {len(command_errors) - 6} различий"

        warnings_list.append(error_msg)

    return files_identical, warnings_list


class TestGCodeComparison(unittest.TestCase):
    """Тесты для сравнения G-code файлов."""

    def test_parse_gcode_line(self):
        """Тест парсинга строк G-code."""
        # Строка только с комментарием
        cmd, cmt = parse_gcode_line('; Комментарий 1')
        self.assertEqual(cmd, '')
        self.assertEqual(cmt, 'Комментарий 1')

        # Строка с командой и комментарием
        cmd, cmt = parse_gcode_line('G1 X100.0 Y200.0 ; Движение')
        self.assertEqual(cmd, 'G1 X100.0 Y200.0')
        self.assertEqual(cmt, 'Движение')

        # Строка только с командой
        cmd, cmt = parse_gcode_line('G1 Z50.0')
        self.assertEqual(cmd, 'G1 Z50.0')
        self.assertEqual(cmt, '')

        # Пустая строка
        cmd, cmt = parse_gcode_line('')
        self.assertEqual(cmd, '')
        self.assertEqual(cmt, '')

    def test_files_with_different_comments_are_identical(self):
        """Тест: файлы с разными комментариями должны считаться идентичными."""
        # Создаем временные тестовые файлы
        test_file1 = 'test_temp1.tap'
        test_file2 = 'test_temp2.tap'

        try:
            with open(test_file1, 'w', encoding='utf-8') as f:
                f.write('; Комментарий 1\n')
                f.write('; Комментарий 2\n')
                f.write('G1 X100.0 ; Комментарий 3\n')
                f.write('G1 Y200.0 ; Комментарий 4\n')

            with open(test_file2, 'w', encoding='utf-8') as f:
                f.write('; Другой комментарий 1\n')
                f.write('; Другой комментарий 2\n')
                f.write('G1 X100.0 ; Другой комментарий 3\n')
                f.write('G1 Y200.0 ; Другой комментарий 4\n')

            identical, warnings_list = compare_gcode_files(test_file1, test_file2, show_warnings=True)

            # Файлы должны быть идентичны по командам
            self.assertTrue(identical)
            # Комментарии игнорируются полностью, предупреждений не должно быть
            self.assertEqual(len(warnings_list), 0)

        finally:
            # Удаляем временные файлы
            if os.path.exists(test_file1):
                os.remove(test_file1)
            if os.path.exists(test_file2):
                os.remove(test_file2)

    def test_files_with_different_commands_are_not_identical(self):
        """Тест: файлы с разными командами не должны быть идентичны."""
        test_file1 = 'test_temp1.tap'
        test_file2 = 'test_temp2.tap'

        try:
            with open(test_file1, 'w', encoding='utf-8') as f:
                f.write('G1 X100.0\n')
                f.write('G1 Y200.0\n')

            with open(test_file2, 'w', encoding='utf-8') as f:
                f.write('G1 X100.0\n')
                f.write('G1 Y300.0\n')  # Другая команда

            identical, warnings_list = compare_gcode_files(test_file1, test_file2)

            # Файлы не должны быть идентичны
            self.assertFalse(identical)
            self.assertGreater(len(warnings_list), 0)

        finally:
            if os.path.exists(test_file1):
                os.remove(test_file1)
            if os.path.exists(test_file2):
                os.remove(test_file2)


class TestGeneratorAlgorithm(unittest.TestCase):
    """Unit-тесты для функций алгоритма генератора."""

    def test_generate_offset_list(self):
        """Тест генерации списка смещений."""
        nx, ny = 2, 2
        cell_size_x, cell_size_y = 8.0, 8.0

        offset_list = generate_offset_list(nx, ny, cell_size_x, cell_size_y)

        # Проверяем количество элементов
        self.assertEqual(len(offset_list), nx * ny)

        # Проверяем, что все элементы - это списки с двумя числами
        for offset in offset_list:
            self.assertEqual(len(offset), 2)
            self.assertIsInstance(offset[0], (int, float))
            self.assertIsInstance(offset[1], (int, float))

    def test_get_nx_ny(self):
        """Тест автоматического определения nx и ny."""
        # Для num_pitch = 10
        nx, ny = get_nx_ny(10)

        # Проверяем, что произведение nx * ny кратно num_pitch
        self.assertEqual((nx * ny) % 10, 0)

        # Проверяем, что nx > ny (для правильного паттерна)
        self.assertGreater(nx, ny)

        # Для num_pitch = 20
        nx, ny = get_nx_ny(20)
        self.assertEqual((nx * ny) % 20, 0)
        self.assertGreater(nx, ny)

    def test_get_ordered_list_of_rows(self):
        """Тест разных порядков прохождения рядов."""
        num_rows = 5

        # Тест "По очереди"
        rows = get_ordered_list_of_rows(num_rows, 'По очереди')
        self.assertEqual(rows, [0, 1, 2, 3, 4])

        # Тест "Сначала чётные"
        rows = get_ordered_list_of_rows(num_rows, 'Сначала чётные')
        self.assertEqual(rows, [1, 3, 0, 2, 4])

        # Тест "Сначала нечётные"
        rows = get_ordered_list_of_rows(num_rows, 'Сначала нечётные')
        self.assertEqual(rows, [0, 2, 4, 1, 3])

        # Тест неизвестного порядка
        with self.assertRaises(KeyError):
            get_ordered_list_of_rows(num_rows, 'Несуществующий порядок')

    def test_check_nums_x_y(self):
        """Тест проверки кратности nx * ny и num_pitch."""
        # Кратные значения
        data_dict = {
            'Параметры паттерна': {
                'nx': 10,
                'ny': 10,
                'Кол-во ударов': 20
            }
        }
        self.assertFalse(check_nums_x_y(data_dict))

        # Некратные значения
        data_dict['Параметры паттерна']['Кол-во ударов'] = 30
        self.assertTrue(check_nums_x_y(data_dict))

    def test_get_result_offset_list_random_order(self):
        """Тест генерации смещений со случайным порядком."""
        nx, ny = 3, 3
        cell_size_x, cell_size_y = 8.0, 8.0

        # Без случайного порядка
        offset_list1 = get_result_offset_list(nx, ny, cell_size_x, cell_size_y, False, 0.15, False)
        offset_list2 = get_result_offset_list(nx, ny, cell_size_x, cell_size_y, False, 0.15, False)

        # Списки должны быть одинаковыми
        self.assertEqual(offset_list1, offset_list2)

        # Со случайным порядком (может быть одинаковым, но маловероятно для больших списков)
        offset_list3 = get_result_offset_list(nx, ny, cell_size_x, cell_size_y, False, 0.15, True)

        # Проверяем количество элементов
        self.assertEqual(len(offset_list3), nx * ny)


class TestEdgeCases(unittest.TestCase):
    """Тесты граничных случаев и валидации."""

    def get_minimal_config(self):
        """Возвращает минимальную рабочую конфигурацию."""
        return {
            "Количество слоёв": 1,
            "Количество пустых слоёв": 0,
            "Толщина слоя (мм)": 0.82,
            "Расстояние от каркаса до головы перед ударом (мм)": 30,
            "Скорость (мм/мин)": {
                "Движение осей X и Y": 3000,
                "Внедрение игл по Z": 3000,
                "Извлечение игл по Z": 3000
            },
            "Ускорение осей станка (мм/с²)": 300,
            "Пробивка": {
                "Пробивка с нарастанием глубины": False,
                "Начальная глубина удара (мм)": 8,
                "Глубина удара (мм)": 18
            },
            "Параметры паттерна": {
                "Автоматическое определение формы паттерна": True,
                "nx": 12,
                "ny": 10,
                "Кол-во ударов": 10
            },
            "Позиция при ручной укладки слоя": {
                "X": 0,
                "Y": -400,
                "Z": 100,
                "Пауза в конце слоя (сек)": 0,
                "Звуковой сигнал (сек)": 0,
                "Режим звукового сигнала": {
                    "value": "Непрерывный",
                    "options": ["Непрерывный", "Прерывистый", "Частый прерывистый"]
                },
                "Рост Z с каждым слоем": True
            },
            "Расстояние между иглами (мм)": {
                "X": 8.0,
                "Y": 8.0
            },
            "Количество шагов головы": {
                "X": 2,
                "Y": 2
            },
            "Габариты каркаса": {
                "X": 100,
                "Y": 100
            },
            "Случайный порядок ударов": False,
            "Случайные смещения": False,
            "Коэффициент случайных смещений": 0.15,
            "Чередование направлений прохода слоя": False,
            "Смена осей X↔Y": False,
            "Создание файла на рабочем столе": False,
            "Автоматическая генерация имени файла": False,
            "Имя файла": "test_edge_case.tap",
            "Порядок прохождения рядов": {
                "value": "По очереди",
                "options": ["По очереди", "Сначала чётные", "Сначала нечётные", "Из центра", "В центр"]
            },
            "Задание размеров каркаса": {
                "value": "По шагам головы",
                "options": ["По шагам головы", "По габаритам"]
            },
            "Игольницы (ИП головы)": {
                "Тестовая_игольница": {
                    "X": 4,
                    "Y": 4,
                    "path": "test.png"
                }
            },
            "Выбранная игольница (ИП игольница)": "Тестовая_игольница"
        }

    def test_invalid_geometry_is_rejected_before_generating_commands(self):
        config = self.get_minimal_config()
        head = config["Игольницы (ИП головы)"]["Тестовая_игольница"]
        head.update(needle_spacing_x=8.125, needle_spacing_y=0.25)
        self.assertEqual(check_dict_keys(config), '')
        for field, value in (('X', 0), ('Y', True), ('Y', 1.25),
                             ('needle_spacing_x', float('nan')),
                             ('needle_spacing_y', float('inf')),
                             ('needle_spacing_y', -1), ('needle_spacing_x', 1e308)):
            with self.subTest(field=field, value=value):
                original = head[field]
                head[field] = value
                self.assertIn('Тестовая_игольница', check_dict_keys(config))
                with self.assertRaises(ValueError):
                    CommandGenerator(config)
                head[field] = original

    def test_legacy_nonfinite_spacing_is_rejected(self):
        config = self.get_minimal_config()
        config['Расстояние между иглами (мм)']['Y'] = float('-inf')
        with self.assertRaisesRegex(ValueError, 'Шаг игл по Y'):
            CommandGenerator(config)

    def test_single_layer_generation(self):
        """Тест: генерация файла с одним слоем."""
        config = self.get_minimal_config()
        config["Количество слоёв"] = 1
        head_name = config["Выбранная игольница (ИП игольница)"]
        output_file = os.path.join(head_name, config["Имя файла"])

        try:
            generate_G_codes_file(config, lambda x: None)

            # Проверяем, что файл создан
            self.assertTrue(os.path.exists(output_file))

            # Проверяем, что есть хотя бы одна команда
            commands = extract_commands_from_file(output_file)
            self.assertGreater(len(commands), 0)

            # Проверяем, что в файле ровно один слой
            with open(output_file, 'r', encoding='utf-8') as f:
                content = f.read()
                layer_count = content.count('layer')
                self.assertEqual(layer_count, 1)

        finally:
            if os.path.exists(output_file):
                os.remove(output_file)
            if os.path.exists(head_name) and not os.listdir(head_name):
                os.rmdir(head_name)

    def test_multiple_virtual_layers(self):
        """Тест: генерация с пустыми слоями (holostoy)."""
        config = self.get_minimal_config()
        config["Количество слоёв"] = 2
        config["Количество пустых слоёв"] = 3
        head_name = config["Выбранная игольница (ИП игольница)"]
        output_file = os.path.join(head_name, config["Имя файла"])

        try:
            generate_G_codes_file(config, lambda x: None)

            with open(output_file, 'r', encoding='utf-8') as f:
                content = f.read()

                # Проверяем количество обычных слоев
                normal_layers = content.count('] layer >>')
                self.assertEqual(normal_layers, 2)

                # Проверяем количество пустых слоев
                virtual_layers = content.count('(holostoy)')
                self.assertEqual(virtual_layers, 3)

        finally:
            if os.path.exists(output_file):
                os.remove(output_file)
            if os.path.exists(head_name) and not os.listdir(head_name):
                os.rmdir(head_name)

    def test_progressive_depth_punching(self):
        """Тест: пробивка с нарастанием глубины."""
        config = self.get_minimal_config()
        config["Количество слоёв"] = 5
        config["Пробивка"]["Пробивка с нарастанием глубины"] = True
        config["Пробивка"]["Начальная глубина удара (мм)"] = 5
        config["Пробивка"]["Глубина удара (мм)"] = 20
        head_name = config["Выбранная игольница (ИП игольница)"]
        output_file = os.path.join(head_name, config["Имя файла"])

        try:
            generate_G_codes_file(config, lambda x: None)

            commands = extract_commands_from_file(output_file)

            # Находим все команды опускания (отрицательные Z)
            z_down_commands = [cmd for cmd in commands if cmd.startswith('G1 Z-')]

            # Проверяем, что есть команды опускания
            self.assertGreater(len(z_down_commands), 0)

            # Извлекаем глубины
            depths = []
            for cmd in z_down_commands[:10]:  # Берем первые 10 для проверки
                z_value = float(cmd.split('Z')[1].split()[0])
                depths.append(abs(z_value))

            # Проверяем, что начальная глубина не меньше минимальной
            self.assertGreaterEqual(min(depths), config["Пробивка"]["Начальная глубина удара (мм)"])

        finally:
            if os.path.exists(output_file):
                os.remove(output_file)
            if os.path.exists(head_name) and not os.listdir(head_name):
                os.rmdir(head_name)

    def test_different_row_orders(self):
        """Тест: разные порядки прохождения рядов."""
        config = self.get_minimal_config()
        config["Количество шагов головы"]["Y"] = 5
        head_name = config["Выбранная игольница (ИП игольница)"]

        orders = [
            "По очереди",
            "Сначала чётные",
            "Сначала нечётные",
            "Из центра",
            "В центр"
        ]

        for order in orders:
            config["Порядок прохождения рядов"]["value"] = order
            config["Имя файла"] = f"test_order_{order.replace(' ', '_')}.tap"
            output_file = os.path.join(head_name, config["Имя файла"])

            try:
                # Генерация не должна вызывать ошибок
                generate_G_codes_file(config, lambda x: None)
                self.assertTrue(os.path.exists(output_file))

            finally:
                if os.path.exists(output_file):
                    os.remove(output_file)

        # Очистка папки
        if os.path.exists(head_name) and not os.listdir(head_name):
            os.rmdir(head_name)

    def test_gcode_file_structure(self):
        """Тест: проверка структуры G-code файла."""
        config = self.get_minimal_config()
        head_name = config["Выбранная игольница (ИП игольница)"]
        output_file = os.path.join(head_name, config["Имя файла"])

        try:
            generate_G_codes_file(config, lambda x: None)

            with open(output_file, encoding='utf-8') as f:
                content = f.read()
            versions = [line.partition(':')[2].strip() for line in content.splitlines()
                        if line.startswith('; Версия программы')]
            self.assertEqual(versions, [APP_VERSION])
            self.assertLess(content.index('Версия программы'), content.index('] layer'))

            commands = extract_commands_from_file(output_file)

            # Проверяем наличие команд движения
            g1_commands = [cmd for cmd in commands if cmd.startswith('G1 ')]
            self.assertGreater(len(g1_commands), 0)

            # Проверяем наличие скорости F в командах движения
            f_commands = [cmd for cmd in g1_commands if 'F' in cmd]
            self.assertGreater(len(f_commands), 0)

            # Проверяем наличие команд паузы
            g4_commands = [cmd for cmd in commands if cmd.startswith('G4 P')]
            self.assertGreater(len(g4_commands), 0)

            # Проверяем, что все команды G1 имеют координаты
            for cmd in g1_commands[:10]:  # Проверяем первые 10
                self.assertTrue('X' in cmd or 'Y' in cmd or 'Z' in cmd,
                               f"Команда G1 без координат: {cmd}")

        finally:
            if os.path.exists(output_file):
                os.remove(output_file)
            if os.path.exists(head_name) and not os.listdir(head_name):
                os.rmdir(head_name)


class TestRowDirection(unittest.TestCase):
    """Тесты направления рядов: вдоль X (прежнее поведение) или вдоль Y."""

    def setUp(self):
        """Конфигурация с сеткой 3 сектора по X и 2 по Y, без рандомизации."""
        self.data = {
            "Количество слоёв": 1,
            "Количество пустых слоёв": 0,
            "Толщина слоя (мм)": 1,
            "Расстояние от каркаса до головы перед ударом (мм)": 10,
            "Скорость (мм/мин)": {
                "Движение осей X и Y": 1000,
                "Внедрение игл по Z": 1000,
                "Извлечение игл по Z": 1000,
            },
            "Ускорение осей станка (мм/с²)": 300,
            "Смена осей X↔Y": False,
            "Пробивка": {
                "Пробивка с нарастанием глубины": False,
                "Начальная глубина удара (мм)": 5,
                "Глубина удара (мм)": 10,
            },
            "Параметры паттерна": {
                "Автоматическое определение формы паттерна": False,
                "nx": 1, "ny": 1, "Кол-во ударов": 1,
            },
            "Позиция при ручной укладки слоя": {
                "X": 0, "Y": -400, "Z": 100,
                "Пауза в конце слоя (сек)": 0,
                "Звуковой сигнал (сек)": 0,
                "Режим звукового сигнала": "Непрерывный",
                "Рост Z с каждым слоем": False,
            },
            "Количество шагов головы": {"X": 3, "Y": 2},
            "Габариты каркаса": {"X": 100, "Y": 100},
            "Случайный порядок ударов": False,
            "Случайные смещения": False,
            "Коэффициент случайных смещений": 0,
            "Чередование направлений прохода слоя": False,
            "Порядок прохождения рядов": "По очереди",
            "Задание размеров каркаса": "По шагам головы",
            "Игольницы (ИП головы)": {
                "Тестовая": {"X": 1, "Y": 1, "needle_spacing_x": 10, "needle_spacing_y": 20},
            },
            "Выбранная игольница (ИП игольница)": "Тестовая",
        }
        self.home = (self.data["Позиция при ручной укладки слоя"]["X"],
                     self.data["Позиция при ручной укладки слоя"]["Y"])

    def _visited_points(self, data, layer_idx=0):
        """Возвращает точки пробивки выбранного слоя в порядке обхода."""
        points = []
        for cmd in CommandGenerator(data).generate_layers()[layer_idx].commands:
            x, y = getattr(cmd, 'x', None), getattr(cmd, 'y', None)
            if x is not None and y is not None and (x, y) != self.home:
                points.append((round(x), round(y)))
        return points

    def test_along_x_is_default_when_key_missing(self):
        """Конфигурация без параметра ведёт себя как до появления настройки."""
        without_key = self._visited_points(self.data)

        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_X
        with_key = self._visited_points(self.data)

        self.assertEqual(without_key, with_key)

    def test_along_x_sweeps_x_then_changes_row(self):
        """Вдоль X: голова проходит все позиции X, потом переходит на следующий ряд по Y."""
        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_X
        self.assertEqual(
            self._visited_points(self.data),
            [(0, 0), (10, 0), (20, 0),
             (0, 20), (10, 20), (20, 20)]
        )

    def test_along_y_sweeps_y_then_changes_row(self):
        """Вдоль Y: голова проходит все позиции Y, потом переходит на следующий ряд по X."""
        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_Y
        self.assertEqual(
            self._visited_points(self.data),
            [(0, 0), (0, 20),
             (10, 0), (10, 20),
             (20, 0), (20, 20)]
        )

    def test_both_directions_visit_same_points(self):
        """Оба режима бьют в один набор точек, отличается только порядок."""
        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_X
        along_x = self._visited_points(self.data)
        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_Y
        along_y = self._visited_points(self.data)

        self.assertNotEqual(along_x, along_y)
        self.assertEqual(sorted(along_x), sorted(along_y))

    def test_layer_traversal_starts_forward_and_alternates_when_enabled(self):
        """Первый слой идёт от нуля; чередование разворачивает только второй."""
        self.data["Количество слоёв"] = 3
        traversals = {
            ROW_DIRECTION_ALONG_X: (
                [(0, 0), (10, 0), (20, 0), (0, 20), (10, 20), (20, 20)],
                [(20, 0), (10, 0), (0, 0), (20, 20), (10, 20), (0, 20)],
            ),
            ROW_DIRECTION_ALONG_Y: (
                [(0, 0), (0, 20), (10, 0), (10, 20), (20, 0), (20, 20)],
                [(0, 20), (0, 0), (10, 20), (10, 0), (20, 20), (20, 0)],
            ),
        }
        for direction, (forward, backward) in traversals.items():
            self.data["Направление рядов"] = direction
            for alternating in (False, True):
                self.data["Чередование направлений прохода слоя"] = alternating
                expected_layers = (forward, backward if alternating else forward, forward)
                for layer_idx, expected in enumerate(expected_layers):
                    with self.subTest(direction=direction, alternating=alternating,
                                      layer_number=layer_idx + 1):
                        self.assertEqual(self._visited_points(self.data, layer_idx), expected)

    def test_pattern_offsets_reverse_only_on_second_layer(self):
        """Внутри сектора порядок ударов тоже меняется со второго слоя."""
        self.data["Количество слоёв"] = 3
        self.data["Количество шагов головы"] = {"X": 1, "Y": 1}
        self.data["Параметры паттерна"].update({"nx": 1, "ny": 2, "Кол-во ударов": 2})
        self.data["Чередование направлений прохода слоя"] = True
        expected_layers = (
            [(0, 0), (0, 10)],
            [(0, 10), (0, 0)],
            [(0, 0), (0, 10)],
        )
        for layer_idx, expected in enumerate(expected_layers):
            with self.subTest(layer_number=layer_idx + 1):
                self.assertEqual(self._visited_points(self.data, layer_idx), expected)

    def test_enum_dict_format_supported(self):
        """Параметр принимается и в формате {value, options}, как в data.json."""
        self.data["Направление рядов"] = {
            "value": ROW_DIRECTION_ALONG_Y,
            "options": [ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y],
        }
        generator = CommandGenerator(self.data)
        self.assertTrue(generator.is_rows_along_y)
        self.assertEqual(generator.num_rows, 3)   # рядов столько, сколько позиций по X
        self.assertEqual(generator.num_steps, 2)  # внутри ряда шагаем по Y

    def test_row_order_applies_to_new_row_axis(self):
        """Порядок прохождения рядов применяется к рядам выбранного направления."""
        self.data["Направление рядов"] = ROW_DIRECTION_ALONG_Y
        self.data["Порядок прохождения рядов"] = "Сначала нечётные"
        # 3 ряда по X -> порядок рядов 0, 2, 1
        self.assertEqual(
            self._visited_points(self.data),
            [(0, 0), (0, 20),
             (20, 0), (20, 20),
             (10, 0), (10, 20)]
        )


class TestSectorIndices(unittest.TestCase):
    """Тесты порядка обхода секторов - общего для генератора и визуализации."""

    def test_along_x_is_row_major(self):
        """Вдоль X: сначала все позиции X первого ряда, потом следующий ряд."""
        self.assertEqual(
            get_sector_indices(3, 2, 'По очереди', ROW_DIRECTION_ALONG_X),
            [(0, 0), (1, 0), (2, 0),
             (0, 1), (1, 1), (2, 1)]
        )

    def test_along_y_is_column_major(self):
        """Вдоль Y: сначала все позиции Y первого ряда, потом следующий ряд."""
        self.assertEqual(
            get_sector_indices(3, 2, 'По очереди', ROW_DIRECTION_ALONG_Y),
            [(0, 0), (0, 1),
             (1, 0), (1, 1),
             (2, 0), (2, 1)]
        )

    def test_reverse_steps_flips_inside_row_only(self):
        """Чередование разворачивает обход внутри ряда, но не порядок рядов."""
        self.assertEqual(
            get_sector_indices(3, 2, 'По очереди', ROW_DIRECTION_ALONG_X, reverse_steps=True),
            [(2, 0), (1, 0), (0, 0),
             (2, 1), (1, 1), (0, 1)]
        )

    def test_row_order_is_applied(self):
        """Порядок прохождения рядов меняет очередь рядов."""
        self.assertEqual(
            get_sector_indices(2, 3, 'Сначала нечётные', ROW_DIRECTION_ALONG_X),
            [(0, 0), (1, 0),
             (0, 2), (1, 2),
             (0, 1), (1, 1)]
        )

    def test_covers_every_sector_once(self):
        """Каждый сектор сетки встречается ровно один раз в любом режиме."""
        for direction in (ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y):
            for order in ('По очереди', 'Сначала чётные', 'Из центра', 'В центр'):
                sectors = get_sector_indices(4, 3, order, direction)
                self.assertEqual(len(sectors), 12, f"{direction} / {order}")
                self.assertEqual(len(set(sectors)), 12, f"{direction} / {order}")

    def test_matches_generator_traversal(self):
        """Порядок совпадает с тем, что реально обходит генератор G-кода."""
        data = TestRowDirection('test_along_x_sweeps_x_then_changes_row')
        data.setUp()
        config = data.data
        config['Направление рядов'] = ROW_DIRECTION_ALONG_Y
        generator = CommandGenerator(config)

        expected = get_sector_indices(
            config['Количество шагов головы']['X'],
            config['Количество шагов головы']['Y'],
            config['Порядок прохождения рядов'],
            ROW_DIRECTION_ALONG_Y,
        )
        self.assertEqual(generator.get_sector_order(), expected)


class TestSectorOrderVisualization(unittest.TestCase):
    """Тесты размеров и положения каркаса на схеме обхода секторов."""

    def setUp(self):
        self.fixture = TestRowDirection('test_along_x_sweeps_x_then_changes_row')
        self.fixture.setUp()
        self.data = self.fixture.data

    def _figure(self):
        from unittest.mock import patch
        from gui.visualization import show_sector_order

        with patch('gui.visualization.save_and_open') as save, \
                patch('gui.visualization.messagebox') as messages:
            show_sector_order(self.data)
        self.assertFalse(messages.mock_calls)
        save.assert_called_once()
        return save.call_args.args[0]

    def test_exact_frame_dimensions_are_centered_within_sector_grid(self):
        """Каркас 25×35 расположен по центру покрывающей его сетки 30×40."""
        self.data['Задание размеров каркаса'] = 'По габаритам'
        self.data['Габариты каркаса'] = {'X': 25, 'Y': 35}
        figure = self._figure()

        sectors, frame = figure.layout.shapes[:-1], figure.layout.shapes[-1]
        self.assertEqual(len(sectors), 6)
        self.assertEqual((frame.x0, frame.y0, frame.x1, frame.y1),
                         (2.5, 2.5, 27.5, 37.5))
        self.assertEqual(((frame.x0 + frame.x1) / 2, (frame.y0 + frame.y1) / 2),
                         (max(sector.x1 for sector in sectors) / 2,
                          max(sector.y1 for sector in sectors) / 2))
        self.assertEqual(frame.fillcolor, 'rgba(0,0,0,0)')
        self.assertNotEqual(frame.line.color, sectors[0].line.color)
        self.assertEqual(frame.line.dash, 'dash')
        self.assertEqual(frame.layer, 'below')
        self.assertIn('Размер каркаса: 25.0 × 35.0 мм', figure.layout.title.text)

    def test_step_dimensions_and_sector_order_match_first_generated_layer(self):
        """Размер берётся из шагов, а первый слой при чередовании начинается у нуля."""
        self.data['Чередование направлений прохода слоя'] = True
        for direction in (ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y):
            self.data['Направление рядов'] = direction
            with self.subTest(direction=direction):
                figure = self._figure()
                sectors, frame = figure.layout.shapes[:-1], figure.layout.shapes[-1]
                self.assertEqual((frame.x0, frame.y0, frame.x1, frame.y1), (0, 0, 30, 40))
                self.assertIn('Размер каркаса: 30.0 × 40.0 мм', figure.layout.title.text)
                self.assertEqual([(sector.x0, sector.y0) for sector in sectors],
                                 self.fixture._visited_points(self.data))
                self.assertEqual((sectors[0].x0, sectors[0].y0), (0, 0))
                self.assertEqual([annotation.text for annotation in figure.layout.annotations
                                  if not annotation.showarrow],
                                 [f'<b>{number}</b>' for number in range(1, 7)])
                self.assertIn('показан слой 1', figure.layout.title.text.lower())
                self.assertIn('чередование направлений включено', figure.layout.title.text.lower())
                self.assertIn('на слое 2 обход внутри ряда идёт в обратную сторону',
                              figure.layout.title.text)

    def test_layer_selector_matches_generated_commands_in_both_modes(self):
        """Стрелки и переключение слоёв показывают фактический обход генератора."""
        self.data['Количество слоёв'] = 2
        self.data['Количество шагов головы'] = {'X': 3, 'Y': 5}
        self.data['Направление полос'] = 'Вдоль Y'
        self.data['Порядок полос'] = 'По очереди'
        for order in ('По очереди', 'Из середины к краям'):
            self.data['Обход внутри полосы'] = order
            with self.subTest(order=order):
                figure = self._figure()
                buttons = figure.layout.updatemenus[0].buttons
                self.assertEqual([button.label for button in buttons], ['Слой 1', 'Слой 2'])
                first_points = None
                for layer_idx, button in enumerate(buttons):
                    trace_update, layout_update = button.args
                    sectors = layout_update['shapes'][:-1]
                    points = [(sector['x0'], sector['y0']) for sector in sectors]
                    self.assertEqual(points, self.fixture._visited_points(self.data, layer_idx))
                    centers = list(zip(trace_update['x'][0], trace_update['y'][0]))
                    self.assertEqual(centers, [(x + 5, y + 10) for x, y in points])
                    arrows = [a for a in layout_update['annotations'] if a['showarrow']]
                    self.assertEqual(len(arrows), len(points) - 1)
                    self.assertIn(f'Показан слой {layer_idx + 1}', layout_update['title']['text'])
                    if first_points is None:
                        first_points = points
                    elif order == 'Из середины к краям':
                        self.assertEqual(points, first_points)
                    else:
                        self.assertNotEqual(points, first_points)


class TestIntegrationWithReference(unittest.TestCase):
    """Интеграционный тест сравнения с reference.tap."""

    @classmethod
    def setUpClass(cls):
        """Подготовка к тестам: загружаем данные для reference.tap."""
        cls.reference_file = 'reference.tap'

        # Проверяем существование reference.tap
        if not os.path.exists(cls.reference_file):
            raise FileNotFoundError(f"Файл {cls.reference_file} не найден!")

        # Загружаем конфигурацию для генерации reference файла
        # Эти параметры должны соответствовать тем, с которыми был создан reference.tap
        cls.reference_data = {
            "Количество слоёв": 10,
            "Количество пустых слоёв": 10,
            "Толщина слоя (мм)": 0.82,
            "Расстояние от каркаса до головы перед ударом (мм)": 30,
            "Скорость (мм/мин)": {
                "Движение осей X и Y": 3000,
                "Внедрение игл по Z": 3000,
                "Извлечение игл по Z": 3000
            },
            "Ускорение осей станка (мм/с²)": 300,
            "Пробивка": {
                "Пробивка с нарастанием глубины": False,
                "Начальная глубина удара (мм)": 8,
                "Глубина удара (мм)": 18
            },
            "Параметры паттерна": {
                "Автоматическое определение формы паттерна": True,
                "nx": 12,
                "ny": 10,
                "Кол-во ударов": 10
            },
            "Позиция при ручной укладки слоя": {
                "X": 0,
                "Y": -400,
                "Z": 100,
                "Пауза в конце слоя (сек)": 10,
                "Звуковой сигнал (сек)": 0,
                "Режим звукового сигнала": {
                    "value": "Непрерывный",
                    "options": ["Непрерывный", "Прерывистый", "Частый прерывистый"]
                },
                "Рост Z с каждым слоем": True
            },
            "Расстояние между иглами (мм)": {
                "X": 8.0,
                "Y": 8.0
            },
            "Количество шагов головы": {
                "X": 39,
                "Y": 1
            },
            "Габариты каркаса": {
                "X": 500,
                "Y": 500
            },
            "Случайный порядок ударов": False,  # Важно! Для детерминированного сравнения
            "Случайные смещения": False,  # Важно! Для детерминированного сравнения
            "Коэффициент случайных смещений": 0.15,
            "Чередование направлений прохода слоя": True,
            "Смена осей X↔Y": False,
            "Создание файла на рабочем столе": False,
            "Автоматическая генерация имени файла": False,
            "Имя файла": "test_generated.tap",
            "Порядок прохождения рядов": {
                "value": "По очереди",
                "options": ["По очереди", "Сначала чётные", "Сначала нечётные", "Из центра", "В центр"]
            },
            "Задание размеров каркаса": {
                "value": "По габаритам",
                "options": ["По шагам головы", "По габаритам"]
            },
            "Игольницы (ИП головы)": {
                "Игольница_интеграционный_тест": {
                    "X": 4,
                    "Y": 33,
                    "path": "data/g1.png"
                }
            },
            "Выбранная игольница (ИП игольница)": "Игольница_интеграционный_тест"
        }

    def test_compare_with_reference(self):
        """
        Интеграционный тест: сравнение сгенерированного файла с reference.tap.

        Внимание: Этот тест может не пройти, если reference.tap был создан
        с другими параметрами. В таком случае нужно обновить self.reference_data
        в setUpClass.
        """
        # Файл создается в подкаталоге с именем головы
        head_name = self.reference_data["Выбранная игольница (ИП игольница)"]
        generated_file = os.path.join(head_name, 'test_generated.tap')

        try:
            # Генерируем файл
            generate_G_codes_file(self.reference_data, lambda x: None)

            # Проверяем, что файл создан
            self.assertTrue(
                os.path.exists(generated_file),
                f"Файл {generated_file} не был создан"
            )

            # Сравниваем с reference
            identical, warnings_list = compare_gcode_files(
                self.reference_file,
                generated_file,
                show_warnings=True
            )

            # Выводим предупреждения о различиях в комментариях
            if warnings_list:
                print("\n" + "="*70)
                print("ПРЕДУПРЕЖДЕНИЯ О РАЗЛИЧИЯХ:")
                print("="*70)

                # Группируем предупреждения
                comment_warnings = [w for w in warnings_list if 'комментари' in w.lower()]
                command_warnings = [w for w in warnings_list if 'команд' in w.lower()]

                if comment_warnings:
                    print(f"\nОбнаружено {len(comment_warnings)} различий в комментариях:")
                    # Показываем первые 5 примеров
                    for w in comment_warnings[:5]:
                        print(f"\n{w}")
                    if len(comment_warnings) > 5:
                        print(f"\n... и ещё {len(comment_warnings) - 5} различий в комментариях")

                if command_warnings:
                    print(f"\nОБНАРУЖЕНО {len(command_warnings)} РАЗЛИЧИЙ В КОМАНДАХ:")
                    for w in command_warnings:
                        print(f"\n{w}")

                print("\n" + "="*70)

            # Проверяем идентичность команд
            self.assertTrue(
                identical,
                "Файлы имеют различия в командах! См. предупреждения выше."
            )

            print(f"\n✓ Тест пройден: Сгенерированный файл идентичен {self.reference_file} (по командам)")
            if warnings_list and not any('команд' in w.lower() for w in warnings_list):
                print(f"  Найдено {len(warnings_list)} различий только в комментариях (это нормально)")

        finally:
            # Удаляем сгенерированный файл и папку
            if os.path.exists(generated_file):
                os.remove(generated_file)
            # Удаляем папку, если она пустая
            if os.path.exists(head_name) and not os.listdir(head_name):
                os.rmdir(head_name)


def run_tests(verbosity=2):
    """
    Запускает все тесты.

    Args:
        verbosity: Уровень детализации вывода (0, 1, 2)
    """
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Добавляем все тестовые классы
    suite.addTests(loader.loadTestsFromTestCase(TestGCodeComparison))
    suite.addTests(loader.loadTestsFromTestCase(TestGeneratorAlgorithm))
    suite.addTests(loader.loadTestsFromTestCase(TestEdgeCases))
    suite.addTests(loader.loadTestsFromTestCase(TestRowDirection))
    suite.addTests(loader.loadTestsFromTestCase(TestSectorIndices))
    suite.addTests(loader.loadTestsFromTestCase(TestSectorOrderVisualization))
    suite.addTests(loader.loadTestsFromTestCase(TestIntegrationWithReference))
    # Новые правила и их сохранение проверяются и при запуске скрипта в CI.
    suite.addTests(loader.loadTestsFromName('test_traversal'))
    suite.addTests(loader.loadTestsFromName('test_traversal_ui'))
    suite.addTests(loader.loadTestsFromName('test_visualization'))
    suite.addTests(loader.loadTestsFromName('test_head_config'))
    suite.addTests(loader.loadTestsFromName('test_data_manager'))

    # Запускаем тесты
    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)

    return result


if __name__ == '__main__':
    print("="*70)
    print("МОДУЛЬ ТЕСТИРОВАНИЯ ГЕНЕРАТОРА G-КОДОВ")
    print("="*70)
    print()

    # Запускаем тесты
    result = run_tests(verbosity=2)

    # Выводим итоговую статистику
    print("\n" + "="*70)
    print("ИТОГИ ТЕСТИРОВАНИЯ:")
    print("="*70)
    print(f"Запущено тестов: {result.testsRun}")
    print(f"Успешно: {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"Провалено: {len(result.failures)}")
    print(f"Ошибок: {len(result.errors)}")
    print("="*70)

    # Возвращаем код выхода
    exit(0 if result.wasSuccessful() else 1)
