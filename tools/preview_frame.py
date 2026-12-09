"""Flatten an alpha frame onto a solid background so it can actually be seen.

White text on a transparent canvas looks like an empty image in any viewer that
paints transparency white, which makes a correct render indistinguishable from
a broken one. This composites the frame over a dark background and writes a
preview PNG next to it.

    natron-python.exe preview_frame.py <frame.png> [-o preview.png] [--bg 20,20,24]

Standard library only, so it runs anywhere natron-python does.
"""

import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_alpha import PngError, read_chunks, _paeth       # noqa: E402


def decode_rgba(path):
    """Return (width, height, bytearray of RGBA rows)."""
    (width, height, depth, colour, _c, _f, interlace), raw = read_chunks(path)
    if colour != 6 or depth != 8 or interlace:
        raise PngError("expected a non-interlaced 8-bit RGBA PNG")

    data = zlib.decompress(raw)
    stride = width * 4
    previous = bytearray(stride)
    pixels = bytearray()
    offset = 0

    for row in range(height):
        filter_type = data[offset]
        offset += 1
        line = bytearray(data[offset:offset + stride])
        offset += stride
        if filter_type == 1:
            for i in range(4, stride):
                line[i] = (line[i] + line[i - 4]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - 4] if i >= 4 else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = line[i - 4] if i >= 4 else 0
                upper_left = previous[i - 4] if i >= 4 else 0
                line[i] = (line[i] + _paeth(left, previous[i], upper_left)) & 0xFF
        elif filter_type != 0:
            raise PngError("unknown row filter %d" % filter_type)
        pixels += line
        previous = line
    return width, height, pixels


def composite(width, height, pixels, background):
    """Natron writes premultiplied alpha, so the blend is src + bg*(1-a)."""
    out = bytearray(width * height * 3)
    br, bg_, bb = background
    for i in range(width * height):
        r, g, b, a = pixels[i * 4:i * 4 + 4]
        inv = (255 - a) / 255.0
        out[i * 3] = min(255, int(r + br * inv))
        out[i * 3 + 1] = min(255, int(g + bg_ * inv))
        out[i * 3 + 2] = min(255, int(b + bb * inv))
    return out


def write_png(path, width, height, rgb):
    raw = bytearray()
    stride = width * 3
    for row in range(height):
        raw.append(0)                                  # no filter
        raw += rgb[row * stride:(row + 1) * stride]

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload +
                struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as handle:
        handle.write(b"\x89PNG\r\n\x1a\n")
        handle.write(chunk(b"IHDR", header))
        handle.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        handle.write(chunk(b"IEND", b""))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    source = argv[0]
    target = None
    background = (20, 20, 24)
    i = 1
    while i < len(argv):
        if argv[i] == "-o" and i + 1 < len(argv):
            target = argv[i + 1]
            i += 2
        elif argv[i] == "--bg" and i + 1 < len(argv):
            background = tuple(int(v) for v in argv[i + 1].split(","))[:3]
            i += 2
        else:
            i += 1
    if target is None:
        stem, _ext = os.path.splitext(source)
        target = stem + "_preview.png"

    width, height, pixels = decode_rgba(source)
    rgb = composite(width, height, pixels, background)
    write_png(target, width, height, rgb)
    print("wrote %s  (%dx%d over rgb%s)" % (target, width, height, background))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
