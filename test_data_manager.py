"""Проверки сохранности конфигурации при ошибках записи и ручной правке."""

import codecs
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gui.data_manager import is_opened_file, load_heads_json, write_to_json_file


class TestConfigFiles(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / 'heads.json'
        self.original = b'{"version": 1}'
        self.path.write_bytes(self.original)

    def test_write_replaces_existing_file_and_preserves_encoding(self):
        heads = {'Игольницы (ИП головы)': {'Г9': {'needle_spacing_x': 8.125}}}
        if os.name == 'posix':
            self.path.chmod(0o640)
        with patch('gui.data_manager.is_opened_file', return_value=True) as probe:
            write_to_json_file(self.path, heads)
        probe.assert_not_called()
        if os.name == 'posix':
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertTrue(self.path.read_bytes().startswith(codecs.BOM_UTF8))
        self.assertIn('Г9', self.path.read_text(encoding='utf-8-sig'))
        with patch('gui.data_manager.get_resource_path', return_value=self.path):
            self.assertEqual(load_heads_json(), heads)
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_failed_write_or_replace_keeps_original_and_cleans_up(self):
        for operation in ('fsync', 'replace'):
            with self.subTest(operation=operation), patch(
                'gui.data_manager.os.' + operation, side_effect=OSError('отказ записи')
            ) as failed:
                with self.assertRaises(OSError) as error:
                    write_to_json_file(self.path, {'version': 2})
                self.assertIn(str(self.path), str(error.exception))
                self.assertIn('отказ записи', str(error.exception))
                if operation == 'replace':
                    self.assertEqual(Path(failed.call_args.args[0]).parent, self.directory)
                self.assertEqual(self.path.read_bytes(), self.original)
                self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_serialization_error_does_not_damage_original(self):
        for value in (float('nan'), float('inf'), float('-inf'), object()):
            with self.subTest(value=value):
                with self.assertRaises(OSError) as error:
                    write_to_json_file(self.path, {'needle_spacing_x': value})
                self.assertIn(str(self.path), str(error.exception))
                self.assertEqual(self.path.read_bytes(), self.original)
                self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_duplicate_head_in_manually_edited_json_is_reported(self):
        self.path.write_text(
            '{"Игольницы (ИП головы)": {"Г9": {"X": 4}, "Г9": {"X": 1}}}',
            encoding='utf-8-sig',
        )
        with patch('gui.data_manager.get_resource_path', return_value=self.path):
            with self.assertRaises(RuntimeError) as error:
                load_heads_json()
        self.assertIn(str(self.path), str(error.exception))
        self.assertIn('Г9', str(error.exception))

    def test_access_check_does_not_rename_or_create_files(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.directory)
        other = self.directory / 'test.test'
        other.write_bytes(b'keep')
        missing = self.directory / 'missing.tap'
        self.assertFalse(is_opened_file(self.path))
        self.assertFalse(is_opened_file(missing))
        self.assertFalse(missing.exists())
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(other.read_bytes(), b'keep')
        with patch('builtins.open', side_effect=PermissionError):
            self.assertTrue(is_opened_file(self.path))


if __name__ == '__main__':
    unittest.main()
