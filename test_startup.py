"""Registry integration is mocked: tests never alter the user's startup entries."""
import unittest
from unittest.mock import patch
from controller import Controller


class StartupTests(unittest.TestCase):
    def test_disabling_without_run_key_is_noop(self):
        with patch('winreg.OpenKey',side_effect=FileNotFoundError),patch('winreg.CreateKeyEx') as create:
            Controller._set_startup(False)
            create.assert_not_called()
    def test_enabling_creates_missing_run_key(self):
        with patch('winreg.OpenKey',side_effect=FileNotFoundError),patch('winreg.CreateKeyEx') as create,patch('winreg.SetValueEx') as store:
            Controller._set_startup(True)
            create.assert_called_once();store.assert_called_once()
            self.assertEqual(store.call_args.args[1],'LumaLink')


if __name__=='__main__':unittest.main(verbosity=2)
