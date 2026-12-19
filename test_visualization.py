"""Проверки визуализации без WebGL и диагностики ошибок в сохранённом HTML."""

from collections import Counter
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch

import plotly.graph_objects as go

from gui import visualization


class VisualizationHTMLParser(HTMLParser):
    """Выделяет HTML-элементы и скрипты, не привязываясь к формату шаблона."""

    def __init__(self):
        super().__init__()
        self.elements = []
        self.scripts = []
        self.current_script = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == 'script':
            self.current_script = {'attrs': attrs, 'text': ''}
            self.scripts.append(self.current_script)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.current_script = None

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script['text'] += data


class TestVisualizationPattern(unittest.TestCase):
    def test_large_pattern_uses_svg_and_preserves_points_and_colors(self):
        """120 исходных точек с соседями превышают порог auto-WebGL в Plotly."""
        points = [[x / 4, y / 4] for y in range(10) for x in range(12)]
        with patch('gui.visualization.save_and_open') as save, \
                patch('gui.visualization.messagebox') as messages:
            visualization._plot_offsets(points, 10, 8, 6, 'Тест паттерна')

        messages.showerror.assert_not_called()
        save.assert_called_once()
        figure, filename = save.call_args.args
        self.assertEqual(filename, visualization.VisualizationConfig.OUTPUT_FILENAME)
        self.assertTrue(figure.data)
        self.assertTrue(all(trace.type == 'scatter' for trace in figure.data))
        self.assertEqual(sum(len(trace.x) for trace in figure.data), 1080)
        self.assertTrue(all(trace.marker.size == 12 for trace in figure.data))
        self.assertTrue(all(trace.mode == 'markers' for trace in figure.data))
        self.assertEqual(figure.layout.yaxis.scaleanchor, 'x')
        self.assertEqual(figure.layout.yaxis.scaleratio, 1)

        base_traces = [trace for trace in figure.data if trace.name != 'Соседние']
        self.assertEqual(len(base_traces), 12)
        self.assertEqual(len({trace.marker.color for trace in base_traces}), 12)
        for group, trace in enumerate(base_traces):
            self.assertEqual(list(zip(trace.x, trace.y)),
                             [tuple(point) for point in points[group * 10:(group + 1) * 10]])

        neighbors = [trace for trace in figure.data if trace.name == 'Соседние']
        self.assertEqual(len(neighbors), 1)
        self.assertEqual(neighbors[0].marker.color, '#d3d3d3')
        expected_neighbors = Counter(
            (x + dx, y + dy)
            for x, y in points
            for dx in (-8, 0, 8)
            for dy in (-6, 0, 6)
            if dx != 0 or dy != 0
        )
        self.assertEqual(Counter(zip(neighbors[0].x, neighbors[0].y)), expected_neighbors)


class TestVisualizationHTML(unittest.TestCase):
    def temporary_html_path(self):
        notes_dir = Path(os.path.expanduser(
            '~/notes_claude/Generator-g-codes/edge-visualization'
        ))
        notes_dir.mkdir(parents=True, exist_ok=True)
        temporary_dir = tempfile.TemporaryDirectory(prefix='unittest-', dir=str(notes_dir))
        self.addCleanup(temporary_dir.cleanup)
        return Path(temporary_dir.name) / 'Визуализация паттерна & 100%.html'

    def test_saved_html_is_self_contained_and_diagnostic_before_browser_open(self):
        notes_dir = Path(os.path.expanduser(
            '~/notes_claude/Generator-g-codes/edge-visualization'
        ))
        notes_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='unittest-', dir=str(notes_dir)) as directory:
            html_path = Path(directory) / 'Визуализация паттерна & 100%.html'
            figure = go.Figure(go.Scatter(x=[0, 1], y=[1, 0]))
            inspected_html = []

            def open_after_save(path):
                self.assertEqual(Path(path), html_path)
                self.assertTrue(html_path.is_file())
                html = html_path.read_text(encoding='utf-8')
                parser = VisualizationHTMLParser()
                parser.feed(html)
                self.assertEqual(
                    sum(attrs.get('id') == 'visualization-status'
                        for _, attrs in parser.elements),
                    1,
                )
                self.assertTrue(any(tag == 'noscript' for tag, _ in parser.elements))
                self.assertFalse(any('src' in script['attrs'] for script in parser.scripts))

                # Встроенный Plotly занимает самый большой script-элемент.
                bundle_index = max(range(len(parser.scripts)),
                                   key=lambda index: len(parser.scripts[index]['text']))
                self.assertGreater(len(parser.scripts[bundle_index]['text']), 100_000)
                diagnostics = [index for index, script in enumerate(parser.scripts)
                               if 'unhandledrejection' in script['text']]
                self.assertTrue(diagnostics)
                diagnostics_index = diagnostics[0]
                self.assertLess(diagnostics_index, bundle_index)
                self.assertRegex(
                    parser.scripts[diagnostics_index]['text'],
                    r'(?:addEventListener\s*\(\s*[\'"]error[\'"]|onerror\s*=)',
                )

                plotting_scripts = [
                    (index, script['text'])
                    for index, script in enumerate(parser.scripts)
                    if index != bundle_index and 'Plotly.newPlot' in script['text']
                ]
                self.assertTrue(plotting_scripts)
                for index, script in plotting_scripts:
                    self.assertLess(diagnostics_index, index)
                    ready_call = re.search(r'window\.__visualizationReady\s*\(\s*\)', script)
                    self.assertIsNotNone(ready_call)
                    self.assertGreater(ready_call.start(), script.index('Plotly.newPlot'))
                inspected_html.append(html)
                return False

            with patch('gui.visualization.get_writable_path', return_value=str(html_path)), \
                    patch('gui.visualization.open_in_browser', side_effect=open_after_save) as open_browser, \
                    patch('gui.visualization.messagebox') as messages:
                visualization.save_and_open(figure, html_path.name)

            self.assertEqual(len(inspected_html), 1)
            open_browser.assert_called_once_with(str(html_path))
            messages.showerror.assert_not_called()
            messages.showwarning.assert_called_once()
            self.assertIn(str(html_path), messages.showwarning.call_args.args[1])

    def test_missing_offline_bundle_reports_error_without_cdn_or_browser(self):
        """Отсутствующий plotly.min.js не заменяется страницей, требующей сети."""
        html_path = self.temporary_html_path()
        figure = go.Figure(go.Scatter(x=[0, 1], y=[1, 0]))
        with patch('gui.visualization.get_writable_path', return_value=str(html_path)), \
                patch('plotly.io._html.get_plotlyjs',
                      side_effect=FileNotFoundError('plotly.min.js is missing')) as bundle, \
                patch('gui.visualization.open_in_browser') as open_browser, \
                patch('gui.visualization.messagebox') as messages, \
                self.assertLogs('gui.visualization', level='ERROR'):
            visualization.save_and_open(figure, html_path.name)

        bundle.assert_called_once_with()
        open_browser.assert_not_called()
        messages.showwarning.assert_not_called()
        messages.showerror.assert_called_once()
        message = messages.showerror.call_args.args[1]
        self.assertIn(str(html_path), message)
        self.assertIn('FileNotFoundError', message)
        self.assertIn('plotly.min.js', message)
        if html_path.exists():
            parser = VisualizationHTMLParser()
            parser.feed(html_path.read_text(encoding='utf-8'))
            self.assertFalse(any('src' in script['attrs'] for script in parser.scripts))

    def test_write_failure_does_not_retry_with_network_dependencies(self):
        html_path = self.temporary_html_path()
        figure = Mock()
        figure.write_html.side_effect = OSError('Cannot write HTML')
        with patch('gui.visualization.get_writable_path', return_value=str(html_path)), \
                patch('gui.visualization.open_in_browser') as open_browser, \
                patch('gui.visualization.messagebox') as messages, \
                self.assertLogs('gui.visualization', level='ERROR'):
            visualization.save_and_open(figure, html_path.name)

        figure.write_html.assert_called_once()
        arguments = figure.write_html.call_args.kwargs
        self.assertIs(arguments['include_plotlyjs'], True)
        self.assertIs(arguments['include_mathjax'], False)
        self.assertIs(arguments['auto_open'], False)
        open_browser.assert_not_called()
        messages.showwarning.assert_not_called()
        messages.showerror.assert_called_once()
        self.assertIn(str(html_path), messages.showerror.call_args.args[1])
        self.assertIn('OSError', messages.showerror.call_args.args[1])


class TestVisualizationBrowserOpening(unittest.TestCase):
    def setUp(self):
        self.html_path = (
            Path.home() / 'notes_claude' / 'Generator-g-codes'
            / 'operator-2026-12-19' / 'Новая папка (2) & 100%'
            / 'Визуализация точек & 50%.html'
        )
        self.absolute_path = os.path.abspath(self.html_path)
        self.uri = Path(self.absolute_path).as_uri()
        associations = patch('gui.visualization.log_windows_associations')
        associations.start()
        self.addCleanup(associations.stop)

    def test_windows_opens_native_path_before_trying_browser_uri(self):
        """Кнопка использует тот же способ, что успешный двойной щелчок по HTML."""
        with patch('gui.visualization.sys.platform', 'win32'), \
                patch('gui.visualization.os.startfile', create=True,
                      return_value=None) as startfile, \
                patch('gui.visualization.webbrowser.open', return_value=True) as browser:
            self.assertTrue(visualization.open_in_browser(self.html_path))

        startfile.assert_called_once_with(self.absolute_path)
        browser.assert_not_called()

    def test_windows_uses_encoded_uri_when_native_open_raises(self):
        with patch('gui.visualization.sys.platform', 'win32'), \
                patch('gui.visualization.os.startfile', create=True,
                      side_effect=OSError('File association failed')) as startfile, \
                patch('gui.visualization.webbrowser.open', return_value=True) as browser, \
                self.assertLogs('gui.visualization', level='ERROR'):
            self.assertTrue(visualization.open_in_browser(self.html_path))

        startfile.assert_called_once_with(self.absolute_path)
        browser.assert_called_once_with(self.uri)
        self.assertNotIn(' ', self.uri)
        self.assertIn('%25', self.uri)
        self.assertIn('%26', self.uri)

    def test_windows_reports_failure_without_starting_a_shell(self):
        with patch('gui.visualization.sys.platform', 'win32'), \
                patch('gui.visualization.os.startfile', create=True,
                      side_effect=OSError('File association failed')) as startfile, \
                patch('gui.visualization.webbrowser.open', return_value=False) as browser, \
                patch('subprocess.Popen') as popen, \
                patch('os.system') as system, \
                self.assertLogs('gui.visualization', level='ERROR'):
            self.assertFalse(visualization.open_in_browser(self.html_path))

        startfile.assert_called_once_with(self.absolute_path)
        browser.assert_called_once_with(self.uri)
        popen.assert_not_called()
        system.assert_not_called()

    def test_non_windows_opens_file_uri_without_using_windows_association(self):
        with patch('gui.visualization.sys.platform', 'linux'), \
                patch('gui.visualization.os.startfile', create=True) as startfile, \
                patch('gui.visualization.webbrowser.open', return_value=True) as browser:
            self.assertTrue(visualization.open_in_browser(self.html_path))

        browser.assert_called_once_with(self.uri)
        startfile.assert_not_called()

    def test_browser_exception_returns_failure(self):
        for platform in ('win32', 'linux'):
            with self.subTest(platform=platform), \
                    patch('gui.visualization.sys.platform', platform), \
                    patch('gui.visualization.os.startfile', create=True,
                          side_effect=OSError('File association failed')) as startfile, \
                    patch('gui.visualization.webbrowser.open',
                          side_effect=RuntimeError('Browser launch failed')) as browser, \
                    self.assertLogs('gui.visualization', level='ERROR'):
                self.assertFalse(visualization.open_in_browser(self.html_path))

            browser.assert_called_once_with(self.uri)
            if platform == 'win32':
                startfile.assert_called_once_with(self.absolute_path)
            else:
                startfile.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
