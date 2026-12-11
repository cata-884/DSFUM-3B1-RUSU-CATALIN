"""Conversie imagine -> RGB565 brut 320x240 little-endian (.565), formatul citit de SHOW."""
import struct

from PIL import Image, ImageOps

W, H = 320, 240


def to_rgb565(path):
    img = Image.open(path).convert('RGB')
    img = ImageOps.pad(img, (W, H), color=(0, 0, 0))
    raw = iter(img.tobytes())
    px = [((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3) for r, g, b in zip(raw, raw, raw)]
    return struct.pack(f'<{W * H}H', *px)


if __name__ == '__main__':
    import os, tempfile
    p = os.path.join(tempfile.mkdtemp(), 't.png')
    Image.new('RGB', (W, H), (255, 0, 0)).save(p)
    d = to_rgb565(p)
    assert len(d) == W * H * 2 and d[:2] == b'\x00\xf8', d[:2]
    Image.new('RGB', (100, 100), (0, 0, 255)).save(p)
    d = to_rgb565(p)
    assert d[:2] == b'\x00\x00' and d[2 * (120 * W + 160):][:2] == b'\x1f\x00'
    print('images.py OK')
