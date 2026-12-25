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
        self.startup_patch=patch.object(Controller,'_set_startup');self.startup_patch.start()
        self.temp=tempfile.TemporaryDirectory();self.c=Controller(self.temp.name,hardware=False)
        self.guard=FakeGuard();self.c.capture_exclusion=self.guard
    def tearDown(self):self.c.close();self.temp.cleanup();self.startup_patch.stop()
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


if __name__=='__main__':unittest.main(verbosity=2)
