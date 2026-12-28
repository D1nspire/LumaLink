import tempfile
import unittest
from unittest.mock import patch
from controller import Controller


class FakeGuard:
    def __init__(self):self.enabled=False;self.fail=False
    def enable(self):
        if self.fail:raise RuntimeError('Capture exclusion unavailable')
        self.enabled=True
    def disable(self):self.enabled=False


class CaptureLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.startup_mock=self.enterContext(patch.object(Controller,'_set_startup'))
        self.temp=tempfile.TemporaryDirectory();self.c=Controller(self.temp.name,hardware=False)
        self.guard=FakeGuard();self.c.capture_exclusion=self.guard
    def tearDown(self):self.c.close();self.temp.cleanup()
    def test_enable_before_capture_and_restore_on_stop(self):
        self.assertTrue(self.c.toggle_sync());self.assertTrue(self.guard.enabled)
        epoch=self.c.capture_epoch
        self.assertFalse(self.c.toggle_sync());self.assertFalse(self.guard.enabled)
        self.assertGreater(self.c.capture_epoch,epoch)
    def test_failed_exclusion_never_starts_capture(self):
        self.guard.fail=True
        with self.assertRaises(RuntimeError):self.c.toggle_sync()
        self.assertFalse(self.c.sync)
    def test_manual_color_power_and_disconnect_restore_normal_capture(self):
        for action in (lambda:self.c.set('color',[1,2,3]),lambda:self.c.set('power',False),self.c.disconnect,self.c.reset):
            self.c.toggle_sync();action()
            self.assertFalse(self.c.sync);self.assertFalse(self.guard.enabled)
    def test_close_releases_exclusion(self):
        self.c.toggle_sync();self.c.close();self.assertFalse(self.guard.enabled)
    def test_reset_disables_startup_and_persists_defaults(self):
        self.c.set('startup',True)
        self.c.settings.update(device_address='11:22:33:44:55:66',device_name='Test strip')
        self.c.set('brightness',12);self.c.set('color',[1,2,3]);self.c.toggle_sync()
        self.startup_mock.reset_mock()
        self.assertTrue(self.c.reset())
        self.startup_mock.assert_called_once_with(False)
        self.assertFalse(self.c.sync);self.assertFalse(self.guard.enabled)
        self.assertFalse(self.c.settings['startup'])
        self.assertEqual(self.c.settings['brightness'],50)
        self.assertEqual(self.c.settings['device_address'],'11:22:33:44:55:66')
        other=Controller(self.temp.name,hardware=False)
        other.close()
        self.assertEqual(other.settings,self.c.settings)


if __name__=='__main__':unittest.main(verbosity=2)
