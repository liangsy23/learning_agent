"""Offline tests only. All ADB and socket operations are replaced."""
import sys, unittest, subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'desktop'))
import vault_bridge as v

class TestDevices(unittest.TestCase):
    def setUp(self):
        self.backup = (v.ADB_ARGS, v.USB)
        def restore():
            v.ADB_ARGS,v.USB=self.backup
        self.addCleanup(restore)

    def test_usb_target(self):
        with patch.object(v.subprocess,'check_output',return_value=b'Fake_Device001\n') as call:
            v.select_usb()
            self.assertEqual(call.call_args.args[0],v.ADB_BASE+['-d','get-serialno'])
            self.assertEqual(v.ADB_ARGS,v.ADB_BASE+['-s','Fake_Device001'])
            self.assertTrue(v.USB)
        with patch.object(v,'adb',side_effect=['device','package:/data/app/example/base.apk',v.PIN+'  /data/app/example/base.apk','8111']):
            v.verify_device()

    def test_usb_no_fallback(self):
        for wrong in ('unknown','emulator-5586','localhost:5555','a\nb',''):
            with patch.object(v,'adb',return_value=wrong), self.assertRaises(ValueError):
                v.select_usb()
        with patch.object(v,'adb',side_effect=subprocess.CalledProcessError(1,'adb')), self.assertRaises(subprocess.CalledProcessError):
            v.select_usb()

    def test_emulator_and_app_verification(self):
        for result in (['other'],['AlanHomework35','package:/sdcard/fake.apk'],
              ['AlanHomework35','package:/data/app/example/base.apk','bad  /data/app/example/base.apk'],
              ['AlanHomework35','package:/data/app/example/base.apk',v.PIN,'']):
            with patch.object(v,'adb',side_effect=result), self.assertRaises(ValueError):
                v.verify_device()

    def test_remove_forward_even_on_connect_error(self):
        with patch.object(v,'verify_device'),patch.object(v,'adb',side_effect=['55566','']) as call,patch.object(v.socket,'create_connection',side_effect=OSError),self.assertRaises(OSError):
            with v.active_link(False):
                self.fail()
        self.assertEqual(call.call_args.args,('forward','--remove','tcp:55566'))

if __name__=='__main__':unittest.main()
