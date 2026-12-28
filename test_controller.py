"""Behaviour tests for the real engine using a fake BLE transport."""
import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from controller import Controller,packet,DEFAULTS


class FakeScanner:
    @staticmethod
    async def find_device_by_address(address,timeout=5):return SimpleNamespace(address=address)
    @staticmethod
    async def discover(**_):
        return {'one':(SimpleNamespace(name='ELK-BLEDOB',address='11:22:33:44:55:66'),SimpleNamespace(local_name='ELK-BLEDOB',rssi=-40))}


class FakeClient:
    writes=[]
    connects=[]
    def __init__(self,device,**_):
        self.address=device.address;self.is_connected=False
        self.services=SimpleNamespace(get_characteristic=lambda _:SimpleNamespace(properties=['write-without-response']))
    async def connect(self):self.is_connected=True;self.connects.append(self.address)
    async def disconnect(self):self.is_connected=False
    async def write_gatt_char(self,uuid,data,response=False):self.writes.append((self.address,bytes(data)))


def wait_for(predicate,timeout=3):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate():return
        time.sleep(.015)
    raise AssertionError('Condition not reached')


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(Controller,'_set_startup'))
        self.temp=tempfile.TemporaryDirectory();self.c=Controller(self.temp.name,hardware=False)
        self.c.calibration=__import__('color_tools').ColorTools.load_calibration({})
        FakeClient.writes=[];FakeClient.connects=[]
    def tearDown(self):self.c.close();self.temp.cleanup()
    def run_ble(self):
        self.c.settings['device_address']='11:22:33:44:55:66'
        self.c.wanted=True
        thread=threading.Thread(target=self.c._ble_thread,daemon=True);self.c.threads.append(thread);thread.start()
        wait_for(lambda:self.c.connected)
    def test_wire_packets(self):
        self.assertEqual(packet('power',False),bytes.fromhex('7e 00 04 00 00 00 00 00 ef'))
        self.assertEqual(packet('color',[1,2,255]),bytes.fromhex('7e 00 05 03 01 02 ff 00 ef'))
    def test_missing_data_directories_and_settings_are_created(self):
        folder=Path(self.temp.name)/'new'/'nested'
        other=Controller(folder,hardware=False)
        self.assertEqual(other.settings,DEFAULTS)
        self.assertTrue(other.file.is_file())
        other.file.unlink();folder.rmdir()
        other.save()
        other.close()
        self.assertEqual(json.loads(other.file.read_text(encoding='utf-8'))['brightness'],50)
    def test_validation_and_persistence(self):
        for key,value in [('color',[256,0,0]),('brightness',True),('fps',20),('channel_order','RRR'),('auto_connect','yes')]:
            with self.assertRaises(ValueError):self.c.set(key,value)
        self.c.set('color',[5,60,200]);self.c.set('channel_order','GRB');self.c.save_color();self.c.save()
        other=Controller(self.temp.name,hardware=False)
        self.assertEqual(other.snapshot()['saved_colors'],[[5,60,200]])
        self.assertEqual(other.corrected([5,60,200]),[60,5,200]);other.close()
    @patch('controller.BleakScanner',FakeScanner)
    @patch('controller.BleakClient',FakeClient)
    def test_disconnect_and_device_switch(self):
        self.run_ble();wait_for(lambda:len(FakeClient.writes)>=3)
        self.c.disconnect();time.sleep(.12);count=len(FakeClient.writes);connects=len(FakeClient.connects)
        time.sleep(.15);self.assertEqual(len(FakeClient.writes),count);self.assertEqual(len(FakeClient.connects),connects)
        self.c.connect('AA:BB:CC:DD:EE:FF','ELK-TEST');wait_for(lambda:self.c.connected)
        self.c.set('brightness',37);wait_for(lambda:any(a=='AA:BB:CC:DD:EE:FF' and p==packet('brightness',37) for a,p in FakeClient.writes))
    @patch('controller.BleakScanner',FakeScanner)
    @patch('controller.BleakClient',FakeClient)
    def test_blackout_restore_and_fade_converges(self):
        self.c.set('smoothing',4);self.run_ble();wait_for(lambda:self.c.last_sent is not None)
        self.c.set('color',[7,8,9]);wait_for(lambda:self.c.last_sent==[7,8,9])
        self.c.set('brightness',0);wait_for(lambda:FakeClient.writes[-1][1] in (packet('brightness',1),packet('power',False)))
        time.sleep(.08);start=len(FakeClient.writes);self.c.set('color',[250,240,230]);time.sleep(.08)
        self.assertFalse(any(p[2]==5 for _,p in FakeClient.writes[start:]))
        self.c.set('brightness',48);wait_for(lambda:self.c.last_sent==[250,240,230])
    @patch('controller.BleakScanner',FakeScanner)
    @patch('controller.BleakClient',FakeClient)
    def test_restore_disabled_and_exit_off(self):
        self.c.set('restore_color',False);self.c.set('off_on_exit',True);self.run_ble();time.sleep(.08)
        self.assertEqual(FakeClient.writes,[])
        self.c.scan();wait_for(lambda:not self.c.scanning)
        self.assertEqual(self.c.devices[0]['name'],'ELK-BLEDOB')
        self.c.close();self.assertEqual(FakeClient.writes[-1][1],packet('power',False))


if __name__=='__main__':unittest.main(verbosity=2)
