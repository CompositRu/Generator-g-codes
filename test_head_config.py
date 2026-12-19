"""Проверки выбора, переименования и сохранения геометрии игольниц."""

from copy import deepcopy
from contextlib import ExitStack
import json
import tkinter as tk
import unittest
from unittest.mock import patch

from gui.head_config import HeadConfigDialog
from gui.state import AppState
from gui.ui_helpers import set_text


HEADS_KEY = 'Игольницы (ИП головы)'
SELECTED_KEY = 'Выбранная игольница (ИП игольница)'


class Field:
    def __init__(self, value):
        self.value = str(value)

    def get(self):
        return self.value

    def delete(self, start, end):
        self.value = ''

    def insert(self, index, value):
        self.value = str(value)


class DeleteButton:
    def config(self, **options):
        self.command = options['command']


class HeadCombo(dict):
    def __init__(self, values, selected):
        super().__init__(values=list(values))
        self.selected = selected

    def get(self):
        return self.selected

    def set(self, value):
        self.selected = value

    def current(self, index):
        self.selected = self['values'][index]


class TestHeadConfig(unittest.TestCase):
    def setUp(self):
        head = {
            'X': 80, 'Y': 5,
            'needle_spacing_x': 7.5, 'needle_spacing_y': 9.25,
            'path': 'head.png',
            'geometry': {'origin': [12, -3], 'description': 'Параметры оператора'},
        }
        heads = {'лаб_Г1': head, 'Г2': dict(head, X=4, Y=33)}
        self.combo = HeadCombo(heads, 'лаб_Г1')
        self.state = AppState(
            heads={HEADS_KEY: deepcopy(heads), SELECTED_KEY: 'лаб_Г1',
                   'metadata': {'source': 'custom'}},
            wd_right={'Комбобокс выбор головы': self.combo},
        )
        self.dialog = HeadConfigDialog(None, self.state)
        self.dialog.head_data = deepcopy(heads)
        self.dialog.widgets = {
            name: dict(
                {key: Field(value) for key, value in data.items() if key != 'geometry'},
                head_name=Field(name), delete_button=DeleteButton(),
            )
            for name, data in heads.items()
        }
        self.saved_configs = []
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.writer = contexts.enter_context(patch(
            'gui.head_config.write_to_json_file',
            side_effect=lambda path, data: self.saved_configs.append(deepcopy(data)),
        ))
        self.messages = contexts.enter_context(patch('gui.head_config.messagebox'))
        self.head_change = contexts.enter_context(patch(
            'gui.event_handlers.EventHandlers.on_head_change',
        ))

    def test_selected_rename_is_saved_with_consistent_choice_and_geometry(self):
        original_head = deepcopy(self.state.heads[HEADS_KEY]['лаб_Г1'])
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г9'

        self.dialog._save_data_heads()

        self.writer.assert_called_once()
        self.messages.showerror.assert_not_called()
        saved = self.saved_configs[0]
        self.assertEqual(saved[SELECTED_KEY], 'Г9')
        self.assertIn(saved[SELECTED_KEY], saved[HEADS_KEY])
        self.assertNotIn('лаб_Г1', saved[HEADS_KEY])
        self.assertEqual(saved[HEADS_KEY]['Г9'], original_head)
        self.assertEqual(saved['metadata'], {'source': 'custom'})
        self.assertEqual(self.state.heads, saved)
        self.assertEqual(self.combo.get(), 'Г9')
        self.assertEqual(list(self.dialog.widgets), ['Г9', 'Г2'])
        self.head_change.assert_called_once_with(None)

    def test_repeated_save_and_delete_use_the_renamed_widget(self):
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г9'

        self.dialog._save_data_heads()
        self.dialog._save_data_heads()

        self.assertEqual(self.writer.call_count, 2)
        self.assertEqual(self.saved_configs[0], self.saved_configs[1])
        self.messages.showerror.assert_not_called()
        with patch.object(self.dialog, '_rebuild_layout') as rebuild:
            self.dialog.widgets['Г9']['delete_button'].command()
        rebuild.assert_called_once_with()
        self.assertNotIn('Г9', self.dialog.head_data)
        self.assertIn('Г9', self.state.heads[HEADS_KEY])

    def test_renaming_another_head_keeps_the_explicit_selection(self):
        self.dialog.widgets['Г2']['head_name'].value = 'Г9'

        self.dialog._save_data_heads()

        saved = self.saved_configs[0]
        self.assertEqual(saved[SELECTED_KEY], 'лаб_Г1')
        self.assertEqual(self.combo.get(), 'лаб_Г1')
        self.assertEqual(saved[HEADS_KEY]['Г9']['X'], 4)
        self.assertEqual(saved[HEADS_KEY]['Г9']['Y'], 33)

    def test_renaming_and_repeated_save_preserve_exact_spacing(self):
        for key, value in (('needle_spacing_x', 8.125), ('needle_spacing_y', 0.001)):
            self.state.heads[HEADS_KEY]['Г2'][key] = value
            self.dialog.head_data['Г2'][key] = value
            self.dialog.widgets['Г2'][key].value = str(value)
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г9'
        self.dialog.widgets['лаб_Г1']['needle_spacing_x'].value = '0.125'

        self.dialog._save_data_heads()
        self.dialog._save_data_heads()

        self.assertEqual(len(self.saved_configs), 2)
        self.assertEqual(self.saved_configs[0], self.saved_configs[1])
        saved = self.saved_configs[0][HEADS_KEY]
        self.assertEqual(saved['Г2']['needle_spacing_x'], 8.125)
        self.assertEqual(saved['Г2']['needle_spacing_y'], 0.001)
        self.assertEqual(saved['Г9']['needle_spacing_x'], 0.125)
        self.assertEqual(self.state.heads[HEADS_KEY], saved)

    def test_nonpositive_counts_and_spacing_become_one_in_file_state_and_form(self):
        keys = ('X', 'Y', 'needle_spacing_x', 'needle_spacing_y')
        for name, values in [('лаб_Г1', ('0', '-3', '0', '-0.25')),
                             ('Г2', ('-0.5', '0.0', '-1.5', '0.0'))]:
            for key, value in zip(keys, values):
                self.dialog.widgets[name][key].value = value

        self.dialog._save_data_heads()

        self.writer.assert_called_once()
        self.messages.showerror.assert_not_called()
        saved = self.saved_configs[0][HEADS_KEY]
        self.assertEqual(self.state.heads[HEADS_KEY], saved)
        self.assertEqual(self.dialog.head_data, saved)
        for name in ('лаб_Г1', 'Г2'):
            for key in keys:
                with self.subTest(head=name, field=key):
                    self.assertEqual(saved[name][key], 1)
                    self.assertEqual(float(self.dialog.widgets[name][key].get()), 1)

        self.dialog._save_data_heads()
        self.assertEqual(json.dumps(self.saved_configs[0]), json.dumps(self.saved_configs[1]))

    def test_auto_name_avoids_existing_lowercase_name(self):
        self.dialog.head_data['г1'] = self.dialog.head_data.pop('лаб_Г1')
        with patch.object(self.dialog, '_rebuild_layout'):
            self.dialog._add_widget()
        self.assertEqual(set(self.dialog.head_data), {'г1', 'Г2', 'Г3'})

    def _open_tk_dialog(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f'Для Tk-проверок нужен дисплей: {error}')
        self.addCleanup(root.destroy)
        root.withdraw()
        window = tk.Toplevel(root)
        window.withdraw()
        images = patch('gui.head_config.show_image')
        images.start()
        self.addCleanup(images.stop)
        dialog = HeadConfigDialog(root, self.state)
        with patch('gui.head_config.Toplevel', return_value=window):
            dialog.show()
        return dialog

    def test_add_and_delete_preserve_unfinished_edits_and_compact_columns(self):
        dialog = self._open_tk_dialog()
        fields = dialog.widgets['лаб_Г1']
        removed = dialog.widgets['Г2']['X']
        draft = {'head_name': ' г1 ', 'X': '12', 'Y': '', 'path': 'new.png',
                 'needle_spacing_x': '8.125', 'needle_spacing_y': '-'}
        for key, text in draft.items():
            set_text(fields[key], text)

        dialog.add_button.invoke()
        self.assertIn('Г3', dialog.widgets)  # Имя «г1» уже занято в черновике.
        self.assertEqual(dialog.save_button.grid_info()['columnspan'], 3)
        dialog.widgets['Г2']['delete_button'].invoke()

        self.assertFalse(removed.winfo_exists())
        self.assertEqual(sorted(w['frame'].grid_info()['column'] for w in dialog.widgets.values()),
                         [0, 1])
        for button in (dialog.add_button, dialog.save_button):
            self.assertEqual(button.grid_info()['columnspan'], 2)
        for key, text in draft.items():
            self.assertIs(dialog.widgets['лаб_Г1'][key], fields[key])
            self.assertEqual(fields[key].get(), text)
        self.writer.assert_not_called()
        self.messages.showerror.assert_not_called()

        set_text(fields['Y'], '7')
        set_text(fields['needle_spacing_y'], '9.25')
        set_text(dialog.widgets['Г3']['head_name'], 'Г4')
        dialog.save_button.invoke()
        dialog.save_button.invoke()
        self.assertEqual(self.saved_configs[0], self.saved_configs[1])
        self.assertEqual(self.combo.get(), 'г1')
        self.assertEqual(self.saved_configs[0][HEADS_KEY]['г1']['X'], 12)
        set_text(fields['X'], '21')
        dialog.widgets['Г4']['delete_button'].invoke()
        self.assertEqual(list(dialog.widgets), ['г1'])
        self.assertEqual(dialog.widgets['г1']['X'].get(), '21')
        self.assertEqual(dialog.save_button.grid_info()['columnspan'], 1)

    def test_unsaved_delete_and_readd_does_not_transfer_rotation(self):
        self.state.rotated_heads = {'Г2'}
        dialog = self._open_tk_dialog()
        dialog.widgets['Г2']['delete_button'].invoke()
        dialog.add_button.invoke()
        dialog.add_button.invoke()
        self.assertIn('Г2', dialog.widgets)
        self.assertNotIn('Г2', dialog.rotated_heads)
        self.assertEqual(self.state.rotated_heads, {'Г2'})
        self.writer.assert_not_called()

    def test_nonfinite_spacing_in_second_head_blocks_entire_save(self):
        self.dialog.widgets['лаб_Г1']['X'].value = '10'
        for key in ('needle_spacing_x', 'needle_spacing_y'):
            field = self.dialog.widgets['Г2'][key]
            original_value = field.get()
            for value in ('nan', 'inf', '-inf', '1e999'):
                with self.subTest(field=key, value=value):
                    original_state = deepcopy(self.state.heads)
                    field.value = value
                    self.writer.reset_mock()
                    self.messages.reset_mock()
                    self.head_change.reset_mock()

                    self.dialog._save_data_heads()

                    self.writer.assert_not_called()
                    self.messages.showerror.assert_called_once()
                    self.head_change.assert_not_called()
                    self.assertEqual(self.state.heads, original_state)
                    self.assertEqual(self.dialog.head_data, original_state[HEADS_KEY])
            field.value = original_value

    def test_names_must_be_unique_ignoring_case_and_surrounding_spaces(self):
        original_state = deepcopy(self.state.heads)
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г1'
        self.dialog.widgets['Г2']['head_name'].value = ' г1 '

        self.dialog._save_data_heads()

        self.writer.assert_not_called()
        self.messages.showerror.assert_called_once()
        self.assertEqual(self.state.heads, original_state)
        self.assertEqual(self.dialog.head_data, original_state[HEADS_KEY])

    def test_invalid_names_leave_all_data_and_files_unchanged(self):
        for invalid_name in ('', '   ', 'лаб_Г1'):
            with self.subTest(name=invalid_name):
                original_state = deepcopy(self.state.heads)
                original_heads = deepcopy(self.dialog.head_data)
                original_widgets = dict(self.dialog.widgets)
                self.dialog.widgets['Г2']['head_name'].value = invalid_name
                self.writer.reset_mock()
                self.messages.reset_mock()

                self.dialog._save_data_heads()

                self.writer.assert_not_called()
                self.messages.showerror.assert_called_once()
                self.assertEqual(self.state.heads, original_state)
                self.assertEqual(self.dialog.head_data, original_heads)
                self.assertEqual(self.dialog.widgets, original_widgets)
                self.assertEqual(self.combo.get(), 'лаб_Г1')

    def test_invalid_later_head_does_not_apply_an_earlier_rename(self):
        original_state = deepcopy(self.state.heads)
        original_heads = deepcopy(self.dialog.head_data)
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г9'
        self.dialog.widgets['Г2']['X'].value = 'не число'

        self.dialog._save_data_heads()

        self.writer.assert_not_called()
        self.messages.showerror.assert_called_once()
        self.assertEqual(self.state.heads, original_state)
        self.assertEqual(self.dialog.head_data, original_heads)
        self.assertIn('лаб_Г1', self.dialog.widgets)

    def test_deleted_selection_is_not_replaced_with_another_head(self):
        original_state = deepcopy(self.state.heads)
        del self.dialog.head_data['лаб_Г1']
        del self.dialog.widgets['лаб_Г1']

        self.dialog._save_data_heads()

        self.writer.assert_not_called()
        self.messages.showerror.assert_called_once()
        self.assertEqual(self.state.heads, original_state)
        self.assertEqual(self.combo.get(), 'лаб_Г1')

    def test_write_error_leaves_data_and_widgets_unchanged(self):
        original_state = deepcopy(self.state.heads)
        original_heads = deepcopy(self.dialog.head_data)
        original_widgets = dict(self.dialog.widgets)
        self.dialog.widgets['лаб_Г1']['head_name'].value = 'Г9'
        self.writer.side_effect = OSError('Конфигурацию нельзя записать')

        with self.assertLogs('gui.head_config', level='ERROR'):
            self.dialog._save_data_heads()

        self.messages.showerror.assert_called_once()
        self.assertIn('Конфигурацию нельзя записать', self.messages.showerror.call_args.args[1])
        self.assertEqual(self.state.heads, original_state)
        self.assertEqual(self.dialog.head_data, original_heads)
        self.assertEqual(self.dialog.widgets, original_widgets)
        self.assertEqual(self.combo.get(), 'лаб_Г1')
        self.head_change.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
