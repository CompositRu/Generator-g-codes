"""Переименование игольниц сохраняет согласованный выбор и геометрию."""

from copy import deepcopy
from contextlib import ExitStack
import unittest
from unittest.mock import patch

from gui.head_config import HeadConfigDialog
from gui.state import AppState


HEADS_KEY = 'Игольницы (ИП головы)'
SELECTED_KEY = 'Выбранная игольница (ИП игольница)'


class Field:
    def __init__(self, value):
        self.value = str(value)

    def get(self):
        return self.value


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

        with self.assertRaises(OSError):
            self.dialog._save_data_heads()

        self.assertEqual(self.state.heads, original_state)
        self.assertEqual(self.dialog.head_data, original_heads)
        self.assertEqual(self.dialog.widgets, original_widgets)
        self.assertEqual(self.combo.get(), 'лаб_Г1')
        self.head_change.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
