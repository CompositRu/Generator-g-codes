"""Проверки траектории полос по реальным командам пробивки."""

from copy import deepcopy
from io import StringIO
from itertools import product
import unittest

from core.command_generator import CommandGenerator
from core.commands import MoveCommand
from core.formatter import GCodeFormatter
from core.geometry import ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y
from core.validator import check_dict_keys
from core.traversal import (
    DIRECTION_AUTO,
    DIRECTION_X,
    DIRECTION_Y,
    NEW_KEYS,
    ORDER_CENTER,
    ORDER_SEQUENTIAL,
    TraversalSettings,
)


def make_config(head=(33, 4), frame=(700, 150), steps=None):
    """Детерминированная конфигурация: один удар в начале каждого сектора."""
    return {
        "Количество слоёв": 3,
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
            "nx": 1,
            "ny": 1,
            "Кол-во ударов": 1,
        },
        "Позиция при ручной укладки слоя": {
            "X": 0,
            "Y": -400,
            "Z": 100,
            "Пауза в конце слоя (сек)": 0,
            "Звуковой сигнал (сек)": 0,
            "Режим звукового сигнала": "Непрерывный",
            "Рост Z с каждым слоем": False,
        },
        "Количество шагов головы": {"X": (steps or (3, 5))[0], "Y": (steps or (3, 5))[1]},
        "Габариты каркаса": {"X": frame[0], "Y": frame[1]},
        "Случайный порядок ударов": False,
        "Случайные смещения": False,
        "Коэффициент случайных смещений": 0,
        "Чередование направлений прохода слоя": False,
        "Порядок прохождения рядов": "По очереди",
        "Направление рядов": ROW_DIRECTION_ALONG_X,
        "Задание размеров каркаса": "По шагам головы" if steps else "По габаритам",
        "Игольницы (ИП головы)": {
            "Г1": {
                "X": head[0],
                "Y": head[1],
                "needle_spacing_x": 8,
                "needle_spacing_y": 8,
                "path": "unused.png",
            },
        },
        "Выбранная игольница (ИП игольница)": "Г1",
        "Направление полос": DIRECTION_AUTO,
        "Обход внутри полосы": ORDER_CENTER,
        "Порядок полос": ORDER_SEQUENTIAL,
        "Создание файла на рабочем столе": False,
        "Автоматическая генерация имени файла": False,
        "Имя файла": "unused.tap",
    }


def punch_points(generator, layer_index=0):
    """Извлекает XY-команды пробивки, исключая два выезда на укладку."""
    commands = generator.generate_layers()[layer_index].commands
    xy = [(command.x, command.y) for command in commands
          if isinstance(command, MoveCommand)
          and command.x is not None and command.y is not None]
    return xy[1:-1]


class TestTraversalSettings(unittest.TestCase):
    """Настройки сохраняют режим и смысл траектории при сериализации."""

    def test_modern_string_and_enum_settings_round_trip(self):
        for enum_values in (False, True):
            with self.subTest(enum_values=enum_values):
                data = make_config()
                if enum_values:
                    for key in NEW_KEYS:
                        data[key] = {"value": data[key], "options": [data[key]]}
                settings = TraversalSettings.from_data(data)
                self.assertFalse(settings.legacy)
                self.assertEqual(settings.direction, DIRECTION_AUTO)
                self.assertEqual(settings.within_order, ORDER_CENTER)
                self.assertEqual(settings.between_order, ORDER_SEQUENTIAL)
                saved = settings.to_data()
                self.assertEqual(set(saved), set(NEW_KEYS))
                self.assertEqual(TraversalSettings.from_data(saved), settings)

    def test_legacy_round_trip_preserves_actual_commands_and_alternation(self):
        for direction, order, alternate in product(
            (ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y),
            ("По очереди", "Из центра", "Сначала чётные", "Сначала нечётные", "В центр"),
            (False, True),
        ):
            with self.subTest(direction=direction, order=order, alternate=alternate):
                original = make_config(head=(1, 1), steps=(3, 4))
                for key in NEW_KEYS:
                    original.pop(key)
                original["Направление рядов"] = {"value": direction, "options": [direction]}
                original["Порядок прохождения рядов"] = {"value": order, "options": [order]}
                original["Чередование направлений прохода слоя"] = alternate
                settings = TraversalSettings.from_data(original)
                self.assertTrue(settings.legacy)
                restored = deepcopy(original)
                for key in ("Направление рядов", "Порядок прохождения рядов",
                            "Чередование направлений прохода слоя"):
                    restored.pop(key)
                restored.update(settings.to_data())
                self.assertFalse(set(NEW_KEYS) & set(restored))
                self.assertEqual(TraversalSettings.from_data(restored), settings)
                before, after = CommandGenerator(original), CommandGenerator(restored)
                for layer_index in range(3):
                    self.assertEqual(punch_points(before, layer_index), punch_points(after, layer_index))
                    self.assertEqual(after.is_layer_reversed(layer_index), alternate and layer_index == 1)

    def test_legacy_config_without_direction_keeps_x_passes(self):
        config = make_config()
        for key in NEW_KEYS:
            config.pop(key)
        config.pop("Направление рядов")
        settings = TraversalSettings.from_data(config)
        self.assertTrue(settings.legacy)
        self.assertEqual(settings.direction, DIRECTION_X)

    def test_modern_config_generates_without_legacy_keys_and_describes_roles_in_header(self):
        config = make_config()
        for key in ("Направление рядов", "Порядок прохождения рядов",
                    "Чередование направлений прохода слоя"):
            config.pop(key)
        self.assertEqual(check_dict_keys(config), "")
        generator = CommandGenerator(config)
        self.assertEqual(punch_points(generator)[:5],
                         [(0, 64), (0, 32), (0, 0), (0, 96), (0, 128)])
        output = StringIO()
        GCodeFormatter(output, 3).write_prehead(generator.get_prehead_params())
        header = output.getvalue()
        for label in NEW_KEYS:
            self.assertIn(label, header)
        self.assertIn(DIRECTION_Y, header)
        self.assertIn(ORDER_CENTER, header)


class TestStripTraversal(unittest.TestCase):
    """Современный обход даёт заданные позиции в требуемой очереди."""

    EXPECTED_G1_POINTS = [
        (0, 64), (0, 32), (0, 0), (0, 96), (0, 128),
        (264, 64), (264, 32), (264, 0), (264, 96), (264, 128),
        (528, 64), (528, 32), (528, 0), (528, 96), (528, 128),
    ]

    def test_auto_g1_reproduces_requested_order_from_middle_of_each_strip(self):
        generator = CommandGenerator(make_config())
        self.assertEqual(generator.pass_direction, DIRECTION_Y)
        self.assertEqual((generator.num_passes, generator.sectors_per_pass), (3, 5))
        for layer_index in range(3):
            with self.subTest(layer_index=layer_index):
                self.assertEqual(punch_points(generator, layer_index), self.EXPECTED_G1_POINTS)

    def test_joint_rotation_preserves_roles_and_number_of_positions(self):
        generator = CommandGenerator(make_config(head=(4, 33), frame=(150, 700)))
        self.assertEqual(generator.pass_direction, DIRECTION_X)
        self.assertEqual((generator.num_step_x, generator.num_row_y), (5, 3))
        self.assertEqual((generator.num_passes, generator.sectors_per_pass), (3, 5))
        self.assertEqual(punch_points(generator), [(y, x) for x, y in self.EXPECTED_G1_POINTS])

    def test_head_rotation_alone_uses_the_nontrivial_axis_for_center_passes(self):
        generator = CommandGenerator(make_config(head=(4, 33)))
        points = punch_points(generator)
        self.assertEqual(generator.pass_direction, DIRECTION_X)
        self.assertEqual((generator.num_passes, generator.sectors_per_pass), (1, 22))
        self.assertEqual(points[:3], [(320, 0), (288, 0), (256, 0)])
        self.assertEqual(points[-1], (672, 0))
        self.assertEqual(set(points), {(x * 32, 0) for x in range(22)})

    def test_manual_direction_overrides_auto_without_changing_role_orders(self):
        config = make_config()
        config["Направление полос"] = DIRECTION_X
        generator = CommandGenerator(config)
        self.assertEqual(generator.pass_direction, DIRECTION_X)
        self.assertEqual((generator.num_passes, generator.sectors_per_pass), (5, 3))
        self.assertEqual(punch_points(generator)[:6],
                         [(264, 0), (0, 0), (528, 0), (264, 32), (0, 32), (528, 32)])

    def test_between_and_within_center_orders_are_independent(self):
        config = make_config()
        config["Направление полос"] = DIRECTION_Y
        config["Порядок полос"] = ORDER_CENTER
        generator = CommandGenerator(config)
        self.assertEqual(punch_points(generator), [
            (264, 64), (264, 32), (264, 0), (264, 96), (264, 128),
            (0, 64), (0, 32), (0, 0), (0, 96), (0, 128),
            (528, 64), (528, 32), (528, 0), (528, 96), (528, 128),
        ])

    def test_sequential_passes_alternate_automatically_between_layers(self):
        config = make_config(head=(1, 1), steps=(3, 2))
        config["Направление полос"] = DIRECTION_X
        config["Обход внутри полосы"] = ORDER_SEQUENTIAL
        # A stale legacy checkbox must not disable the modern automatic policy.
        self.assertFalse(config["Чередование направлений прохода слоя"])
        generator = CommandGenerator(config)
        forward = [(0, 0), (8, 0), (16, 0), (0, 8), (8, 8), (16, 8)]
        backward = [(16, 0), (8, 0), (0, 0), (16, 8), (8, 8), (0, 8)]
        self.assertEqual(punch_points(generator, 0), forward)
        self.assertEqual(punch_points(generator, 1), backward)
        self.assertEqual(punch_points(generator, 2), forward)

    def test_micro_offsets_follow_explicit_sequential_or_center_policy(self):
        for within in (ORDER_SEQUENTIAL, ORDER_CENTER):
            with self.subTest(within=within):
                config = make_config(head=(1, 1), steps=(1, 1))
                config["Направление полос"] = DIRECTION_X
                config["Обход внутри полосы"] = within
                config["Параметры паттерна"].update({"nx": 1, "ny": 2, "Кол-во ударов": 2})
                generator = CommandGenerator(config)
                self.assertEqual(punch_points(generator, 0), [(0, 0), (0, 4)])
                expected_second = [(0, 4), (0, 0)] if within == ORDER_SEQUENTIAL else [(0, 0), (0, 4)]
                self.assertEqual(punch_points(generator, 1), expected_second)
                self.assertEqual(punch_points(generator, 2), [(0, 0), (0, 4)])

    def test_all_sectors_are_visited_once_for_boundary_shapes_and_both_orders(self):
        for steps, direction, within, between in product(
            ((1, 1), (1, 4), (4, 1), (4, 2), (4, 4)),
            (DIRECTION_AUTO, DIRECTION_X, DIRECTION_Y),
            (ORDER_SEQUENTIAL, ORDER_CENTER),
            (ORDER_SEQUENTIAL, ORDER_CENTER),
        ):
            with self.subTest(steps=steps, direction=direction, within=within, between=between):
                config = make_config(head=(1, 1), steps=steps)
                config.update({"Направление полос": direction,
                               "Обход внутри полосы": within, "Порядок полос": between})
                generator = CommandGenerator(config)
                expected = {(x * 8, y * 8) for x in range(steps[0]) for y in range(steps[1])}
                for layer_index in (0, 1):
                    points = punch_points(generator, layer_index)
                    self.assertEqual(len(points), len(expected))
                    self.assertEqual(set(points), expected)

    def test_legacy_inward_order_never_drops_one_or_two_strips(self):
        for direction, steps in product(
            (ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y), ((1, 1), (2, 1), (1, 2), (2, 2)),
        ):
            with self.subTest(direction=direction, steps=steps):
                config = make_config(head=(1, 1), steps=steps)
                for key in NEW_KEYS:
                    config.pop(key)
                config["Направление рядов"] = direction
                config["Порядок прохождения рядов"] = "В центр"
                points = punch_points(CommandGenerator(config))
                self.assertEqual(len(points), steps[0] * steps[1])
                self.assertEqual(set(points), {(x * 8, y * 8) for x in range(steps[0]) for y in range(steps[1])})


if __name__ == "__main__":
    unittest.main()
