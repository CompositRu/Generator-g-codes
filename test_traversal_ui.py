"""Проверки сериализации и поворота на настоящих скрытых Tk-виджетах."""

from copy import deepcopy
from dataclasses import replace
import tkinter as tk
from tkinter.ttk import Combobox
import unittest
from unittest.mock import patch

from core.command_generator import CommandGenerator
from core.geometry import ROW_DIRECTION_ALONG_X, ROW_DIRECTION_ALONG_Y
from core.traversal import (
    DIRECTION_AUTO,
    DIRECTION_OPTIONS,
    DIRECTION_X,
    DIRECTION_Y,
    NEW_KEYS,
    ORDER_CENTER,
    ORDER_OPTIONS,
    TraversalSettings,
)
from gui.event_handlers import EventHandlers
from gui.generation import GenerationController
from gui.app import GeneratorApp
from gui.state import AppState
from test_traversal import make_config, punch_points


class TestTraversalUI(unittest.TestCase):
    """Генерация и сохранение читают одни и те же видимые настройки."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Для Tk-проверок нужен дисплей: {error}") from error

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        self.container = tk.Frame(self.root)
        self.addCleanup(self.container.destroy)

    def _entry(self, value):
        entry = tk.Entry(self.container)
        entry.insert(0, str(value))
        return entry

    def _widgets(self, values):
        """Создаёт обычные типы полей формы, которые читает recursion_saver."""
        widgets = {}
        for key, value in values.items():
            if isinstance(value, dict) and "value" in value:
                combo = Combobox(self.container, values=value.get("options", [value["value"]]), state="readonly")
                combo.set(value["value"])
                widgets[key] = combo
            elif isinstance(value, dict):
                widgets[key] = self._widgets(value)
            elif isinstance(value, bool):
                widgets[key] = tk.BooleanVar(self.container, value=value)
            elif isinstance(value, str) and key != "Имя файла":
                combo = Combobox(self.container, values=[value], state="readonly")
                combo.set(value)
                widgets[key] = combo
            else:
                widgets[key] = self._entry(value)
        return widgets

    def _state(self, config):
        state = AppState()
        state.traversal_settings = TraversalSettings.from_data(config)
        state.heads = {key: deepcopy(config[key]) for key in (
            "Игольницы (ИП головы)", "Выбранная игольница (ИП игольница)",
        )}
        state.type_frame_size_list = ["По шагам головы", "По габаритам"]
        state.selected_type_frame_size = config["Задание размеров каркаса"]
        excluded = set(NEW_KEYS) | {
            "Направление рядов", "Порядок прохождения рядов",
            "Чередование направлений прохода слоя", "Задание размеров каркаса",
            "Игольницы (ИП головы)", "Выбранная игольница (ИП игольница)",
        }
        state.wd_left = self._widgets({key: value for key, value in config.items() if key not in excluded})
        state.wd_left["Номер радиокнопки типа задания размера каркаса"] = tk.IntVar(
            self.container, value=state.type_frame_size_list.index(state.selected_type_frame_size)
        )
        values = (state.traversal_settings.direction, state.traversal_settings.within_order,
                  state.traversal_settings.between_order)
        for key, value in zip(NEW_KEYS, values):
            options = list(DIRECTION_OPTIONS if key == NEW_KEYS[0] else ORDER_OPTIONS)
            if value not in options:
                options.append(value)
            combo = Combobox(self.container, values=options, state="readonly")
            combo.set(value)
            state.wd_right[key] = combo
        head_combo = Combobox(self.container, values=list(state.heads["Игольницы (ИП головы)"]), state="readonly")
        head_combo.set(state.heads["Выбранная игольница (ИП игольница)"])
        state.wd_right["Комбобокс выбор головы"] = head_combo
        state.wd_right["Полотно"] = tk.Canvas(self.container)
        state.wd_right["Лейблы с количеством игл"] = [tk.Label(self.container), tk.Label(self.container)]
        return state

    def _app(self, config):
        """Загружает настоящую форму без чтения пользовательских файлов и изображений."""
        head_keys = ("Игольницы (ИП головы)", "Выбранная игольница (ИП игольница)")
        heads = {key: deepcopy(config[key]) for key in head_keys}
        data = {key: deepcopy(value) for key, value in config.items() if key not in head_keys}
        data["Задание размеров каркаса"] = {
            "value": config["Задание размеров каркаса"],
            "options": ["По шагам головы", "По габаритам"],
        }
        signal = data["Позиция при ручной укладки слоя"]["Режим звукового сигнала"]
        data["Позиция при ручной укладки слоя"]["Режим звукового сигнала"] = {
            "value": signal, "options": [signal],
        }
        window = tk.Toplevel(self.root)
        window.withdraw()
        self.addCleanup(window.destroy)
        with patch("gui.app.load_data_json", return_value=data), \
                patch("gui.app.load_heads_json", return_value=heads), \
                patch("gui.widgets.show_image"), patch("gui.app.centered_win"):
            app = GeneratorApp(window)
        window.update_idletasks()
        return app

    def _saved_data(self, state):
        with patch("gui.event_handlers.write_to_json_file") as write:
            EventHandlers(state).on_save()
        self.assertEqual(write.call_count, 2)
        return write.call_args_list[0].args[1]

    def test_unknown_selected_head_warns_and_uses_first_for_generation_and_save(self):
        config = make_config()
        head = deepcopy(config['Игольницы (ИП головы)']['Г1'])
        config['Игольницы (ИП головы)'] = {'Г9': head, 'Альфа': deepcopy(head)}
        config['Выбранная игольница (ИП игольница)'] = 'лаб_Г1'
        with patch('gui.widgets.messagebox.showwarning') as warning, \
                self.assertLogs('gui.widgets', level='WARNING'):
            app = self._app(config)

        warning.assert_called_once()
        self.assertIn('лаб_Г1', warning.call_args.args[1])
        self.assertIn('Г9', warning.call_args.args[1])
        state = app.state
        self.assertEqual(state.wd_right['Комбобокс выбор головы'].get(), 'Г9')
        self.assertEqual(state.heads['Выбранная игольница (ИП игольница)'], 'Г9')
        generated = GenerationController(app.window, state)._get_data_for_generating()
        self.assertEqual(generated['Выбранная игольница (ИП игольница)'], 'Г9')
        self.assertEqual(generated['Игольницы (ИП головы)']['Г9'], head)
        CommandGenerator(generated)
        with patch('gui.event_handlers.write_to_json_file') as write:
            EventHandlers(state).on_save()
        saved_heads = write.call_args_list[1].args[1]
        self.assertEqual(saved_heads['Выбранная игольница (ИП игольница)'], 'Г9')
        self.assertEqual(list(saved_heads['Игольницы (ИП головы)']), ['Г9', 'Альфа'])

    def test_valid_selected_head_is_preserved_without_warning(self):
        config = make_config()
        with patch('gui.widgets.messagebox.showwarning') as warning:
            app = self._app(config)
        warning.assert_not_called()
        self.assertEqual(app.state.wd_right['Комбобокс выбор головы'].get(),
                         config['Выбранная игольница (ИП игольница)'])

    def test_invalid_heads_stay_available_for_repair_but_not_for_generation(self):
        config = make_config()
        head = config['Игольницы (ИП головы)']['Г1']
        invalid = {
            'Г1': dict(head, X=0),
            'Г2': dict(head, Y=-1),
            'Г3': dict(head, needle_spacing_x=float('nan')),
            'Г4': dict(head, needle_spacing_y=float('inf')),
            'Г5': None,
        }
        for field in ('X', 'Y', 'path'):
            invalid[f'Без {field}'] = {k: v for k, v in head.items() if k != field}
        config['Игольницы (ИП головы)'] = {
            **invalid, 'Г9': dict(head, needle_spacing_x=0.125), 'Альфа': head,
        }
        for selected in ('Пропавшая', 'Г1'):
            config['Выбранная игольница (ИП игольница)'] = selected
            with self.subTest(selected=selected), patch('gui.app.show_error'), \
                    self.assertLogs('gui.widgets', level='WARNING'), \
                    patch('gui.widgets.messagebox.showwarning') as warning:
                app = self._app(config)
                warning.assert_called_once()
                self.assertIn('Г9', warning.call_args.args[1])
                state = app.state
                self.assertCountEqual(state.heads['Игольницы (ИП головы)'],
                                      config['Игольницы (ИП головы)'])
                combo = state.wd_right['Комбобокс выбор головы']
                self.assertEqual(tuple(combo['values']), ('Г9', 'Альфа'))
                self.assertEqual(combo.get(), 'Г9')
                self.assertEqual(state.heads['Выбранная игольница (ИП игольница)'], 'Г9')
                data = GenerationController(app.window, state)._get_data_for_generating()
                self.assertEqual(CommandGenerator(data).cell_size_x, 0.125)
                with patch('gui.event_handlers.write_to_json_file') as write, \
                        patch('gui.event_handlers.messagebox.showerror') as error:
                    app.handlers.on_save()
                error.assert_called_once()
                write.assert_not_called()

    def test_main_save_normalizes_nonpositive_values_before_enabling_head(self):
        config = make_config()
        heads = config['Игольницы (ИП головы)']
        heads['Г2'] = dict(heads['Г1'], X=-3, needle_spacing_y=0)
        with patch('gui.widgets.messagebox.showwarning'), \
                self.assertLogs('gui.widgets', level='WARNING'):
            app = self._app(config)
        combo = app.state.wd_right['Комбобокс выбор головы']
        self.assertEqual(tuple(combo['values']), ('Г1',))
        with patch('gui.event_handlers.write_to_json_file') as write:
            app.handlers.on_save()
        saved = write.call_args_list[1].args[1]
        self.assertEqual(saved, app.state.heads)
        self.assertEqual(saved['Игольницы (ИП головы)']['Г2'],
                         dict(heads['Г2'], X=1, needle_spacing_y=1))
        self.assertEqual(tuple(combo['values']), ('Г1', 'Г2'))
        self.assertEqual(combo.get(), 'Г1')

    def test_main_save_reports_failure_of_either_file_and_does_not_apply_corrections(self):
        state = self._state(make_config())
        state.heads['Игольницы (ИП головы)']['Г1']['X'] = 0
        before = deepcopy(state.heads)
        for failures in ([OSError('data.json')], [None, OSError('heads.json')]):
            with self.subTest(file=str(failures[-1])), \
                    patch('gui.event_handlers.write_to_json_file', side_effect=failures) as write, \
                    patch('gui.event_handlers.show_error') as error, \
                    self.assertLogs('gui.event_handlers', level='ERROR'):
                EventHandlers(state).on_save()
                self.assertEqual(write.call_count, len(failures))
                error.assert_called_once()
                self.assertIs(error.call_args.kwargs['exc'], failures[-1])
                if len(failures) == 2:
                    self.assertIn('data.json', error.call_args.args[1])
                self.assertEqual(state.heads, before)

    def test_selected_head_matches_actual_name_ignoring_case(self):
        config = make_config()
        heads = config['Игольницы (ИП головы)']
        heads['Г2'] = dict(heads['Г1'], X=5)
        config['Выбранная игольница (ИП игольница)'] = 'г2'
        with patch('gui.widgets.messagebox.showwarning'):
            state = self._app(config).state
        self.assertEqual(state.wd_right['Комбобокс выбор головы'].get(), 'Г2')
        self.assertEqual(state.heads['Выбранная игольница (ИП игольница)'], 'Г2')

    def test_head_names_differing_only_in_case_are_rejected_on_load(self):
        config = make_config()
        heads = config['Игольницы (ИП головы)']
        heads['г1'] = dict(heads['Г1'], X=5)
        with patch('gui.app.show_error'), patch('gui.widgets.messagebox.showwarning'), \
                self.assertLogs('gui.app', level='ERROR'), \
                self.assertRaisesRegex(RuntimeError, '(?i)повтор|дублик'):
            self._app(config)

    def test_no_usable_heads_reports_config_error(self):
        config = make_config()
        config['Игольницы (ИП головы)']['Г1']['X'] = 0
        with patch('gui.app.show_error'), patch('gui.widgets.messagebox.showwarning'), \
                self.assertLogs('gui.app', level='ERROR'), \
                self.assertRaisesRegex(RuntimeError, r'heads\.json'):
            self._app(config)

    def test_empty_heads_report_clear_error(self):
        config = make_config()
        config['Игольницы (ИП головы)'] = {}
        with patch('gui.widgets.messagebox.showwarning') as warning, \
                patch('gui.app.show_error'), \
                self.assertLogs('gui.app', level='ERROR'), \
                self.assertRaisesRegex(RuntimeError, 'нет игольниц'):
            self._app(config)
        warning.assert_not_called()

    def test_modern_generation_and_save_reload_use_the_same_role_settings(self):
        config = make_config()
        state = self._state(config)
        generated = GenerationController(None, state)._get_data_for_generating()
        saved = self._saved_data(state)
        expected = TraversalSettings.from_data(config)
        self.assertEqual(TraversalSettings.from_data(generated), expected)
        self.assertEqual(TraversalSettings.from_data(saved), expected)
        self.assertTrue(set(NEW_KEYS).issubset(saved))
        self.assertNotIn("Чередование направлений прохода слоя", saved)
        reloaded = self._state({**saved, **state.heads,
                                "Задание размеров каркаса": saved["Задание размеров каркаса"]["value"]})
        regenerated = GenerationController(None, reloaded)._get_data_for_generating()
        self.assertEqual(punch_points(CommandGenerator(regenerated)),
                         punch_points(CommandGenerator(config)))

    def test_unchanged_legacy_settings_survive_generation_save_and_geometry_refresh(self):
        for alternate in (False, True):
            with self.subTest(alternate=alternate):
                config = make_config()
                for key in NEW_KEYS:
                    config.pop(key)
                config["Порядок прохождения рядов"] = "Сначала нечётные"
                config["Чередование направлений прохода слоя"] = alternate
                state = self._state(config)
                EventHandlers(state).on_traversal_geometry_change()
                generated = GenerationController(None, state)._get_data_for_generating()
                saved = self._saved_data(state)
                self.assertFalse(set(NEW_KEYS) & set(saved))
                self.assertTrue(TraversalSettings.from_data(saved).legacy)
                self.assertEqual(saved["Чередование направлений прохода слоя"], alternate)
                for layer_index in range(3):
                    self.assertEqual(punch_points(CommandGenerator(generated), layer_index),
                                     punch_points(CommandGenerator(config), layer_index))

    def test_changing_a_role_explicitly_switches_legacy_to_modern_serialization(self):
        config = make_config()
        for key in NEW_KEYS:
            config.pop(key)
        state = self._state(config)
        self.assertTrue(state.read_traversal_settings().legacy)
        state.wd_right["Обход внутри полосы"].set(ORDER_CENTER)
        EventHandlers(state).on_traversal_change()
        saved = self._saved_data(state)
        settings = TraversalSettings.from_data(saved)
        self.assertFalse(settings.legacy)
        self.assertEqual(settings.within_order, ORDER_CENTER)
        self.assertTrue(set(NEW_KEYS).issubset(saved))
        self.assertNotIn("Порядок прохождения рядов", saved)
        self.assertNotIn("Направление рядов", saved)

    def test_joint_rotation_updates_geometry_and_keeps_role_settings_without_saving(self):
        for direction, legacy in (
            (DIRECTION_AUTO, False), (DIRECTION_X, False), (DIRECTION_Y, False),
            (DIRECTION_X, True), (DIRECTION_Y, True),
        ):
            with self.subTest(direction=direction, legacy=legacy):
                config = make_config()
                config["Направление полос"] = direction
                config["Игольницы (ИП головы)"]["Г1"]["needle_spacing_y"] = 10
                if legacy:
                    for key in NEW_KEYS:
                        config.pop(key)
                    config["Направление рядов"] = (ROW_DIRECTION_ALONG_X if direction == DIRECTION_X
                                                   else ROW_DIRECTION_ALONG_Y)
                    config["Порядок прохождения рядов"] = "Сначала нечётные"
                    config["Чередование направлений прохода слоя"] = True
                state = self._state(config)
                original_settings = state.read_traversal_settings()
                original_head = deepcopy(state.heads["Игольницы (ИП головы)"]["Г1"])
                handlers = EventHandlers(state)
                with patch("gui.event_handlers.show_image"), patch("gui.event_handlers.write_to_json_file") as write:
                    handlers.on_rotate_head_and_frame()
                    rotated = state.heads["Игольницы (ИП головы)"]["Г1"]
                    self.assertEqual((rotated["X"], rotated["Y"]), (4, 33))
                    self.assertEqual((rotated["needle_spacing_x"], rotated["needle_spacing_y"]), (10, 8))
                    self.assertEqual([state.wd_left["Габариты каркаса"][axis].get() for axis in ("X", "Y")],
                                     ["150", "700"])
                    self.assertEqual([state.wd_left["Количество шагов головы"][axis].get() for axis in ("X", "Y")],
                                     ["5", "3"])
                    flipped = (DIRECTION_AUTO if direction == DIRECTION_AUTO else
                               DIRECTION_Y if direction == DIRECTION_X else DIRECTION_X)
                    self.assertEqual(state.read_traversal_settings(), replace(original_settings, direction=flipped))
                    self.assertEqual(state.wd_right["Направление полос"].get(), flipped)
                    handlers.on_rotate_head_and_frame()
                    self.assertEqual(state.heads["Игольницы (ИП головы)"]["Г1"], original_head)
                    self.assertEqual(state.read_traversal_settings(), original_settings)
                    write.assert_not_called()

    def test_controls_keep_auto_and_rotation_button_without_summary(self):
        config = make_config()
        app = self._app(config)
        direction = app.state.wd_right["Направление полос"]
        self.assertEqual(tuple(direction["values"]), (DIRECTION_AUTO, DIRECTION_X, DIRECTION_Y))
        self.assertEqual(direction.get(), DIRECTION_AUTO)
        self.assertNotIn("Сводка обхода", app.state.wd_right)
        rotate = app.state.wd_right["Повернуть игольницу, каркас и направление полос"]
        self.assertEqual(rotate.cget("text"), "Повернуть")
        log = next(widget for widget in rotate.master.winfo_children()
                   if isinstance(widget, tk.Button) and widget.cget("text") == "Показать лог")
        self.assertIs(rotate.master, log.master)
        rotation_grid, log_grid = rotate.grid_info(), log.grid_info()
        self.assertEqual(rotation_grid["row"], log_grid["row"])
        self.assertGreater(rotation_grid["column"], log_grid["column"])
        self.assertEqual(rotation_grid["columnspan"], 1)

    def test_auto_rotation_recalculates_axis_without_replacing_auto_setting(self):
        config = make_config()
        app = self._app(config)
        state = app.state
        initial = CommandGenerator(GenerationController(None, state)._get_data_for_generating())
        self.assertEqual(initial.pass_direction, DIRECTION_Y)
        rotate = state.wd_right["Повернуть игольницу, каркас и направление полос"]
        with patch("gui.event_handlers.show_image"):
            rotate.invoke()
            rotated = CommandGenerator(GenerationController(None, state)._get_data_for_generating())
            self.assertEqual(rotated.pass_direction, DIRECTION_X)
            self.assertEqual((rotated.num_passes, rotated.sectors_per_pass), (3, 5))
            self.assertEqual(state.wd_right["Направление полос"].get(), DIRECTION_AUTO)
            rotate.invoke()
        restored = CommandGenerator(GenerationController(None, state)._get_data_for_generating())
        self.assertEqual(restored.pass_direction, DIRECTION_Y)
        self.assertEqual(punch_points(restored), punch_points(initial))
        saved = self._saved_data(state)
        self.assertEqual(saved["Направление полос"]["value"], DIRECTION_AUTO)
        self.assertEqual(tuple(saved["Направление полос"]["options"]),
                         (DIRECTION_AUTO, DIRECTION_X, DIRECTION_Y))


if __name__ == "__main__":
    unittest.main()
