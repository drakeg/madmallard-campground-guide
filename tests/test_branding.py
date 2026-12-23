import struct
import unittest
import zlib
from branding import PNG, png_chunk, normalize_logo, accent_color, public_origin, MAX_LOGO

def image(width=1,height=1,pixels=b'\x00\xff\x00\x00\xff'):
    return PNG+png_chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+png_chunk(b'IDAT',zlib.compress(pixels))+png_chunk(b'IEND',b'')

class BrandingValidationTests(unittest.TestCase):
    def test_png_rejects_truncation_bombs_and_trailing_data(self):
        clear=image()
        self.assertEqual(normalize_logo(clear),clear)
        for bad in (clear[:-1],clear+b'extra',image(801,1),image(pixels=b'\x00'*50000),image(pixels=b'\x05'*5),b'x'*(MAX_LOGO+1)):
            with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                normalize_logo(bad)
    def test_origins_and_contrast(self):
        self.assertEqual(public_origin('https://example.test/'),'https://example.test')
        self.assertEqual(public_origin('http://192.168.1.2:8114'),'http://192.168.1.2:8114')
        for bad in ('https://user:pass@example.test','https://example.test/path','https://example.test?x=y','https://example.test#','https://example.test:99999','https://example.test\\evil','javascript:alert(1)'):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                public_origin(bad)
        self.assertEqual(accent_color('#244F66'),'#244f66')
        for bad in ('#ffffff','#999999','red','#000000;}'):
            with self.subTest(value=bad),self.assertRaises(ValueError):
                accent_color(bad)
