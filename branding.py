"""Bounded, dependency-free validation for public campground identity."""
import re
import struct
import zlib
from urllib.parse import urlsplit

DEFAULT_ACCENT = '#244f66'
MAX_LOGO = 128 * 1024
PNG = b'\x89PNG\r\n\x1a\n'

def accent_color(value):
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        raise ValueError('Choose a six-digit hexadecimal color.')
    def luminance(color):
        channels = [int(color[i:i+2], 16)/255 for i in (1,3,5)]
        linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in channels]
        return sum(c*w for c,w in zip(linear,(.2126,.7152,.0722)))
    if any((luminance(bg)+.05)/(luminance(value)+.05) < 4.5 for bg in ('#ffffff','#f7f8f4')):
        raise ValueError('Choose a darker accent for readable links and white button text.')
    return value.lower()

def public_origin(value):
    if not value:
        return ''
    if len(value)>300 or any(ord(c)<33 or ord(c)>126 for c in value) or '\\' in value:
        raise ValueError('Enter an HTTP or HTTPS origin, without a path.')
    try:
        parts=urlsplit(value)
        host=parts.hostname
        port=parts.port
        if (parts.scheme not in ('http','https') or not host or parts.username is not None
                or parts.password is not None or parts.path not in ('','/') or parts.query
                or parts.fragment or '?' in value or '#' in value
                or not re.fullmatch(r'[a-zA-Z0-9.:-]+',host) or port==0):
            raise ValueError
    except ValueError:
        raise ValueError('Enter an HTTP or HTTPS origin, without credentials, path, query or fragment.') from None
    return f'{parts.scheme}://{parts.netloc}'

def png_chunk(kind, data):
    return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))

def normalize_logo(raw):
    # Accept bounded, non-interlaced 8-bit truecolor PNG only. Strip metadata,
    # reject malformed streams and rebuild with just essential chunks.
    if len(raw)>MAX_LOGO or not raw.startswith(PNG):
        raise ValueError('Upload a PNG no larger than 128 KiB.')
    offset=8
    header=None
    compressed=bytearray()
    ended=False
    seen_data=False
    after_data=False
    while offset+12<=len(raw):
        size=struct.unpack_from('>I',raw,offset)[0]
        end=offset+12+size
        if end>len(raw):
            raise ValueError('Invalid PNG chunk.')
        kind=raw[offset+4:offset+8]
        data=raw[offset+8:end-4]
        if zlib.crc32(kind+data)!=struct.unpack_from('>I',raw,end-4)[0]:
            raise ValueError('Invalid PNG checksum.')
        if header is None and kind!=b'IHDR':
            raise ValueError('Invalid PNG header.')
        if kind==b'IHDR':
            if header is not None or size!=13:
                raise ValueError('Invalid PNG header.')
            width,height,depth,color,compression,filter_method,interlace=struct.unpack('>IIBBBBB',data)
            if not (1<=width<=800 and 1<=height<=400 and depth==8 and color in (2,6)
                    and compression==filter_method==interlace==0):
                raise ValueError('Use an RGB or RGBA PNG, up to 800 × 400 pixels, without interlacing.')
            header=data
            stride=1+width*(3 if color==2 else 4)
            expected=stride*height
        elif kind==b'IDAT':
            if after_data:
                raise ValueError('Invalid PNG data order.')
            compressed.extend(data)
            seen_data=True
        elif kind==b'IEND':
            if size or not seen_data or end!=len(raw):
                raise ValueError('Invalid PNG ending.')
            ended=True
            break
        elif not kind[0]&32:
            raise ValueError('Unsupported PNG chunk.')
        elif seen_data:
            after_data=True
        offset=end
    if not ended:
        raise ValueError('Incomplete PNG.')
    try:
        decoder=zlib.decompressobj()
        pixels=decoder.decompress(bytes(compressed),expected+1)
        if (len(pixels)!=expected or not decoder.eof or decoder.unused_data
                or decoder.unconsumed_tail or any(pixels[i]>4 for i in range(0,expected,stride))):
            raise ValueError('Invalid PNG pixels.')
    except zlib.error:
        raise ValueError('Invalid PNG pixels.') from None
    normalized=PNG+png_chunk(b'IHDR',header)+png_chunk(b'IDAT',zlib.compress(pixels))+png_chunk(b'IEND',b'')
    if len(normalized)>MAX_LOGO:
        raise ValueError('The normalized PNG exceeds 128 KiB.')
    return normalized
