import ctypes
from fnmatch import fnmatchcase
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from pathadinai.picker import choose_file, windows_file


class PickerTests(unittest.TestCase):
    def test_isyntax_windows_filter_and_path(self):
        expected = r'C:\Slides\Näide case.iSyntax'
        def select(request):
            dialog = request.contents
            # LPCWSTR exposes only the first string of the Windows filter list.
            field = ctypes.addressof(dialog) + type(dialog).lpstrFilter.offset
            offset = (len(dialog.lpstrFilter) + 1) * ctypes.sizeof(ctypes.c_wchar)
            patterns = ctypes.wstring_at(ctypes.c_void_p.from_address(field).value + offset)
            self.assertIn('*.isyntax', patterns.split(';'))
            source = ctypes.create_unicode_buffer(expected)
            ctypes.memmove(dialog.lpstrFile, source, ctypes.sizeof(source))
            return 1
        self.assertEqual(windows_file(select), expected)

    def test_isyntax_tk_filter_is_case_insensitive(self):
        root, dialog = Mock(), Mock()
        tk = SimpleNamespace(Tk=lambda: root)
        dialog.askopenfilename.return_value = '/slides/Sample.ISYNTAX'
        with patch('pathadinai.picker.os', SimpleNamespace(name='posix')), \
             patch.dict('sys.modules', {'tkinter': tk, 'tkinter.filedialog': dialog}):
            self.assertEqual(choose_file(), '/slides/Sample.ISYNTAX')
        patterns = dialog.askopenfilename.call_args.kwargs['filetypes'][0][1].split()
        for suffix in ('isyntax', 'ISYNTAX', 'iSyntax', 'IsYnTaX'):
            self.assertTrue(any(fnmatchcase('slide.' + suffix, p) for p in patterns))
        self.assertFalse(any(fnmatchcase('slide.isyntax.bak', p) for p in patterns))
        root.destroy.assert_called_once()

    def test_selection_preserves_unicode_and_spaces(self):
        expected = 'C:\\Slides\\Näide case.svs'
        def select(request):
            source = ctypes.create_unicode_buffer(expected)
            ctypes.memmove(request.contents.lpstrFile,source,ctypes.sizeof(source))
            return 1
        self.assertEqual(windows_file(select),expected)

    def test_cancel_is_empty_path(self):
        self.assertEqual(windows_file(lambda request:0,lambda:0),'')

    def test_native_error_is_reported(self):
        with self.assertRaisesRegex(RuntimeError,'00003003'):
            windows_file(lambda request:0,lambda:0x3003)
