import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from controller import Controller


def wait_for(predicate):
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        if predicate():return
        time.sleep(.01)
    raise AssertionError('Condition not reached')


class FakeCapture:
    monitors=[{},dict(left=0,top=0,width=120,height=68)]
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def grab(self,_):return SimpleNamespace(size=(120,68),bgra=bytes([0,0,255,255])*(120*68))


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(Controller,'_set_startup'))
        self.temp=tempfile.TemporaryDirectory();self.c=Controller(self.temp.name,hardware=False)
    def tearDown(self):self.c.close();self.temp.cleanup()
    @patch('mss.MSS',FakeCapture)
    def test_preview_off_keeps_capture_but_stops_encoding(self):
        self.c.toggle_sync();self.c.snapshot(include_preview=True)
        worker=threading.Thread(target=self.c._capture_loop,daemon=True);self.c.threads.append(worker);worker.start()
        wait_for(lambda:self.c.preview_encode_count>0)
        self.c.set('preview_enabled',False)
        before=self.c.capture_count;encodes=self.c.preview_encode_count
        wait_for(lambda:self.c.capture_count>=before+5)
        self.assertEqual(self.c.preview_encode_count,encodes)
        self.assertEqual(self.c.preview,'');self.assertEqual(self.c.settings['color'],[255,0,0])
        self.c.set('preview_enabled',True);self.c.snapshot(include_preview=True)
        wait_for(lambda:self.c.preview_encode_count>encodes)
    def test_preview_payload_is_not_repeated_or_requested_when_hidden(self):
        self.c.preview='data:image/jpeg;base64,fixture';self.c.preview_revision=4
        self.assertEqual(self.c.snapshot(include_preview=True)['preview'],self.c.preview)
        self.assertNotIn('preview',self.c.snapshot(include_preview=True,preview_revision=4))
        self.c.preview_requested_until=0
        self.assertNotIn('preview',self.c.snapshot(include_preview=False))
        self.assertEqual(self.c.preview_requested_until,0)
    def test_preview_preference_persists(self):
        self.c.set('preview_enabled',False);self.c.save()
        other=Controller(self.temp.name,hardware=False)
        self.assertFalse(other.settings['preview_enabled']);other.close()
    def test_fresh_install_has_no_configured_device(self):
        self.assertEqual(self.c.settings['device_address'],'');self.assertFalse(self.c.wanted)
        with self.assertRaises(ValueError):self.c.connect('','LED Strip')


if __name__=='__main__':unittest.main(verbosity=2)
