import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from speech_backend import KOKORO_FILES, make_speech, speech_defaults


class SpeechBackendTests(unittest.TestCase):
    def test_existing_qwen_profile_unchanged(self):
        self.assertEqual(make_speech("qwen","saved-model","cuda:0","English").identity,
                         "qwen-customvoice-v2:saved-model:cuda:0:English")

    def test_kokoro_validates_cpu_local_assets_and_cache_identity(self):
        with TemporaryDirectory() as folder:
            p=Path(folder)
            with self.assertRaises(ValueError):
                make_speech("kokoro",p,"cpu","en-us")
            for item in KOKORO_FILES:
                (p/item).write_bytes(item.encode())
            self.assertEqual(speech_defaults("kokoro"),("cpu","en-us","am_michael","am_fenrir"))
            with self.assertRaises(ValueError):
                make_speech("kokoro",p,"cuda:0","en-us")
            with self.assertRaises(ValueError):
                make_speech("kokoro",p,"cpu","English")
            first=make_speech("kokoro",p,"cpu","en-us")
            self.assertIsNone(first.engine)
            self.assertEqual(first.identity,make_speech("kokoro",p,"cpu","en-us").identity)
            (p/KOKORO_FILES[1]).write_bytes(b"replacement")
            self.assertNotEqual(first.identity,make_speech("kokoro",p,"cpu","en-us").identity)
