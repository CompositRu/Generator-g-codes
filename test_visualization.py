"""Проверки визуализации без WebGL и диагностики ошибок в сохранённом HTML."""

from collections import Counter
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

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


if __name__ == '__main__':
    unittest.main(verbosity=2)
