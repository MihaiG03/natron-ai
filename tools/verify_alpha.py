"""Verify that rendered PNG frames carry a real alpha channel.

Pure standard library - it runs under natron-python.exe or any CPython 3, with
no Pillow/numpy dependency, so it works on a machine that only has the
installed application.

    natron-python.exe verify_alpha.py <file-or-directory> [...]

Every row is inspected and columns are sampled, so a thin band of text can
never fall between samples. A leading or trailing empty frame is reported but
not treated as a failure: the engine fades in from and out to zero alpha, so
the first and last frame of a clip are legitimately blank.

Exit code 0 when every sequence is RGBA, has visible content, and has no blank
frame in its interior; 1 otherwise.
"""

import os
import re
import struct
import sys
import zlib
from collections import OrderedDict

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
COLUMN_STEP = 2          # inspect every other pixel across a row


class PngError(Exception):
    pass


def read_chunks(path):
    with open(path, "rb") as fh:
        if fh.read(8) != PNG_MAGIC:
            raise PngError("not a PNG")
        header, idat = None, []
        while True:
            head = fh.read(8)
            if len(head) < 8:
                break
            length, kind = struct.unpack(">I4s", head)
            data = fh.read(length)
            fh.read(4)                      # CRC, not verified
            if kind == b"IHDR":
                header = struct.unpack(">IIBBBBB", data)
            elif kind == b"IDAT":
                idat.append(data)
            elif kind == b"IEND":
                break
    if header is None:
        raise PngError("no IHDR")
    return header, b"".join(idat)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def alpha_stats(path):
    """Return (width, height, visible_fraction, peak_alpha).

    visible_fraction counts pixels with any alpha at all; peak_alpha is the
    strongest alpha found. Both are taken over every row of the image.
    """
    (width, height, depth, colour, _comp, _filt, interlace), raw = read_chunks(path)
    if colour != 6:
        raise PngError("colour type %d (expected 6 = RGBA)" % colour)
    if depth != 8:
        raise PngError("bit depth %d (expected 8)" % depth)
    if interlace:
        raise PngError("interlaced PNGs are not supported")

    data = zlib.decompress(raw)
    stride = width * 4
    previous = bytearray(stride)
    visible = counted = peak = 0
    offset = 0
    alpha_columns = range(3, stride, 4 * COLUMN_STEP)

    for row in range(height):
        if offset + stride >= len(data) + 1:
            raise PngError("truncated image data at row %d" % row)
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

        for x in alpha_columns:
            a = line[x]
            counted += 1
            if a:
                visible += 1
                if a > peak:
                    peak = a
        previous = line

    if not counted:
        raise PngError("no pixels sampled")
    return width, height, visible / float(counted), peak


_FRAME_RE = re.compile(r"^(.*)_(\d+)\.png$", re.IGNORECASE)


def group_sequences(files):
    """Group frame files by their stem so interior gaps can be judged."""
    sequences = OrderedDict()
    for path in files:
        match = _FRAME_RE.match(os.path.basename(path))
        key = (os.path.dirname(path), match.group(1) if match else os.path.basename(path))
        sequences.setdefault(key, []).append(path)
    for paths in sequences.values():
        paths.sort()
    return sequences


def collect(targets):
    files = []
    for target in targets:
        if os.path.isdir(target):
            for root, _dirs, names in os.walk(target):
                files.extend(os.path.join(root, n) for n in sorted(names)
                             if n.lower().endswith(".png"))
        elif target.lower().endswith(".png"):
            files.append(target)
    return files


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    files = collect(argv)
    if not files:
        print("no PNG files found in: %s" % ", ".join(argv))
        return 1

    failures = []
    for (directory, stem), paths in group_sequences(files).items():
        print("\n%s  (%d frame(s) in %s)" % (stem, len(paths), directory))
        blanks, rows = [], []
        for index, path in enumerate(paths):
            try:
                width, height, visible, peak = alpha_stats(path)
            except (PngError, OSError, zlib.error) as exc:
                failures.append((os.path.basename(path), str(exc)))
                print("   %-42s ERROR %s" % (os.path.basename(path), exc))
                continue
            if visible <= 0.0:
                blanks.append(index)
            rows.append((path, width, height, visible, peak))
            print("   %-42s %dx%d  content %6.3f%%  peak alpha %3d"
                  % (os.path.basename(path), width, height, visible * 100.0, peak))

        if not rows:
            continue
        if all(v <= 0.0 for _p, _w, _h, v, _pk in rows):
            failures.append((stem, "every frame is blank - nothing was rendered"))
        elif all(v >= 0.9999 for _p, _w, _h, v, _pk in rows):
            failures.append((stem, "no transparent pixels - the alpha channel was flattened"))
        interior = [i for i in blanks if 0 < i < len(rows) - 1]
        if interior:
            failures.append((stem, "blank interior frame(s) at index %s"
                             % ", ".join(str(i + 1) for i in interior)))
        elif blanks:
            print("   note: frame(s) %s are blank at the ends of the fade (expected)"
                  % ", ".join(str(i + 1) for i in blanks))

    print("\n%d file(s) inspected, %d problem(s)" % (len(files), len(failures)))
    for name, why in failures:
        print("  FAIL %s: %s" % (name, why))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
