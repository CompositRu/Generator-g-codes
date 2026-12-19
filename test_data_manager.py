"""Проверки сохранности конфигурации при ошибках записи и ручной правке."""

import codecs
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gui.data_manager import (is_opened_file, load_data_json, load_heads_json,
                              write_configs, write_to_json_file)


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


class TestPairedSave(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.data_path = self.directory / 'data.json'
        self.heads_path = self.directory / 'heads.json'
        self.old_data = b'{ "X" : 280,  "Y" : 320 }\r\n'
        self.old_heads = b'{"X":4,"Y":33}'
        self.data_path.write_bytes(self.old_data)
        self.heads_path.write_bytes(self.old_heads)
        self.data = {'X': 320, 'Y': 280}
        self.heads = {'X': 33, 'Y': 4}
        paths = patch('gui.data_manager.get_resource_path',
                      side_effect=lambda path: self.directory / Path(path).name)
        paths.start()
        self.addCleanup(paths.stop)

    def assert_original_pair(self):
        self.assertEqual(self.data_path.read_bytes(), self.old_data)
        self.assertEqual(self.heads_path.read_bytes(), self.old_heads)
        self.assertCountEqual(self.directory.iterdir(), [self.data_path, self.heads_path])

    def test_write_failures_before_replacement_leave_both_originals(self):
        for failures in ([OSError('диск заполнен')], [None, OSError('диск заполнен')]):
            with self.subTest(file=len(failures)), \
                    patch('gui.data_manager.os.fsync', side_effect=failures), \
                    patch('gui.data_manager.os.replace') as replace:
                with self.assertRaisesRegex(OSError, 'диск заполнен'):
                    write_configs(self.data, self.heads)
                replace.assert_not_called()
                self.assert_original_pair()

    def test_failed_replace_restores_pair_then_retry_succeeds(self):
        replace = os.replace
        for target in (self.data_path, self.heads_path):
            def replace_unless_locked(source, destination):
                if destination == target:
                    raise PermissionError('файл занят')
                replace(source, destination)

            with self.subTest(file=target), \
                    patch('gui.data_manager.os.replace', side_effect=replace_unless_locked):
                with self.assertRaisesRegex(OSError, 'файл занят') as error:
                    write_configs(self.data, self.heads)
                self.assertIn(str(target), str(error.exception))
                self.assert_original_pair()

        write_configs(self.data, self.heads)
        self.assertEqual(load_data_json(), self.data)
        self.assertEqual(load_heads_json(), self.heads)
        self.assertCountEqual(self.directory.iterdir(), [self.data_path, self.heads_path])

    def test_failed_rollback_reports_inconsistent_pair(self):
        replace = os.replace

        def fail_after_first(source, destination):
            if self.data_path.read_bytes() != self.old_data:
                raise PermissionError('отказ замены')
            replace(source, destination)

        with patch('gui.data_manager.os.replace', side_effect=fail_after_first):
            with self.assertRaisesRegex(OSError, 'несогласованы') as error:
                write_configs(self.data, self.heads)
        self.assertIn(str(self.data_path), str(error.exception))
        self.assertIn(str(self.heads_path), str(error.exception))
        self.assertEqual(load_data_json(), self.data)
        self.assertEqual(self.heads_path.read_bytes(), self.old_heads)
        backup, = self.directory.glob('*.bak')
        self.assertIn(str(backup), str(error.exception))
        self.assertEqual(backup.read_bytes(), self.old_data)


if __name__ == '__main__':
    unittest.main()
