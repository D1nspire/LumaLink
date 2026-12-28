"""Startup regression tests use a fully mocked registry, never the user's Run key."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from controller import Controller, ROOT


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.registry = MagicMock()
        self.registry.HKEY_CURRENT_USER = 'HKCU'
        self.registry.KEY_SET_VALUE = 2
        self.registry.REG_SZ = 1
        self.key = MagicMock()
        self.key.__enter__.return_value = self.key
        self.registry.OpenKey.return_value = self.key
        self.registry.CreateKeyEx.return_value = self.key
        self.enterContext(patch.dict(sys.modules, {'winreg': self.registry}))
        self.path = r'Software\Microsoft\Windows\CurrentVersion\Run'

    def test_disabling_without_run_key_is_noop(self):
        self.registry.OpenKey.side_effect = FileNotFoundError(2, 'missing key')
        Controller._set_startup(False)
        self.registry.CreateKeyEx.assert_not_called()
        self.registry.DeleteValue.assert_not_called()
        self.registry.SetValueEx.assert_not_called()

    def test_disabling_without_value_is_noop(self):
        self.registry.DeleteValue.side_effect = FileNotFoundError(2, 'missing value')
        Controller._set_startup(False)
        self.registry.DeleteValue.assert_called_once_with(self.key, 'LumaLink')
        self.registry.CreateKeyEx.assert_not_called()
        self.key.__exit__.assert_called_once()

    def test_disabling_deletes_only_lumalink(self):
        Controller._set_startup(False)
        self.registry.OpenKey.assert_called_once_with('HKCU', self.path, 0, 2)
        self.registry.DeleteValue.assert_called_once_with(self.key, 'LumaLink')
        self.registry.CreateKeyEx.assert_not_called()
        self.registry.SetValueEx.assert_not_called()
        self.key.__exit__.assert_called_once()

    def test_enabling_creates_or_opens_run_key(self):
        Controller._set_startup(True)
        self.registry.CreateKeyEx.assert_called_once_with('HKCU', self.path, 0, 2)
        self.registry.OpenKey.assert_not_called()
        self.registry.SetValueEx.assert_called_once()
        self.registry.DeleteValue.assert_not_called()
        self.key.__exit__.assert_called_once()

    def test_python_launch_quotes_interpreter_and_script(self):
        executable = str(ROOT / 'Python Install' / 'python.exe')
        with patch.object(sys, 'executable', executable), patch.object(sys, 'frozen', False, create=True):
            Controller._set_startup(True)
        command = f'"{Path(executable).with_name("pythonw.exe")}" "{ROOT / "lumalink.py"}"'
        self.registry.SetValueEx.assert_called_once_with(self.key, 'LumaLink', 0, 1, command)

    def test_frozen_launch_quotes_exe_without_python_script(self):
        executable = str(ROOT / 'App Install' / 'LumaLink.exe')
        with patch.object(sys, 'executable', executable), patch.object(sys, 'frozen', True, create=True):
            Controller._set_startup(True)
        self.registry.SetValueEx.assert_called_once_with(self.key, 'LumaLink', 0, 1, f'"{executable}"')

    def test_unexpected_registry_errors_propagate(self):
        for enabled, operation in ((True, 'CreateKeyEx'), (True, 'SetValueEx'),
                                   (False, 'OpenKey'), (False, 'DeleteValue')):
            for error in (PermissionError(13, 'denied'), OSError(5, 'registry failure')):
                with self.subTest(enabled=enabled, operation=operation, error=type(error).__name__):
                    method = getattr(self.registry, operation)
                    method.side_effect = error
                    try:
                        with self.assertRaises(type(error)) as raised:
                            Controller._set_startup(enabled)
                        self.assertIs(raised.exception, error)
                    finally:
                        method.side_effect = None

    def test_missing_key_or_value_while_enabling_is_not_suppressed(self):
        for operation in ('CreateKeyEx', 'SetValueEx'):
            with self.subTest(operation=operation):
                method = getattr(self.registry, operation)
                method.side_effect = FileNotFoundError(2, 'unexpected failure')
                try:
                    with self.assertRaises(FileNotFoundError):
                        Controller._set_startup(True)
                finally:
                    method.side_effect = None

    def test_reset_with_missing_run_key_persists_disabled_startup(self):
        self.registry.OpenKey.side_effect = FileNotFoundError(2, 'missing key')
        with tempfile.TemporaryDirectory() as folder:
            controller = Controller(folder, hardware=False)
            try:
                controller.settings['startup'] = True
                self.assertTrue(controller.reset())
                self.assertFalse(controller.settings['startup'])
                self.registry.CreateKeyEx.assert_not_called()
                self.registry.DeleteValue.assert_not_called()
            finally:
                controller.close()

    def test_reset_with_missing_startup_value_succeeds(self):
        self.registry.DeleteValue.side_effect = FileNotFoundError(2, 'missing value')
        with tempfile.TemporaryDirectory() as folder:
            controller = Controller(folder, hardware=False)
            try:
                self.assertTrue(controller.reset())
                self.assertFalse(controller.settings['startup'])
                self.registry.DeleteValue.assert_called_once_with(self.key, 'LumaLink')
                self.registry.CreateKeyEx.assert_not_called()
            finally:
                controller.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
