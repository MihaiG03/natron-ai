"""Minimal TrueType metrics reader.

The OIIO text node anchors a string at the left of its baseline and offers no
alignment or measurement, so centring text means knowing its advance width
before it is drawn. Nothing in the bundled interpreter can measure a string, so
this module reads the advance widths straight out of the .ttf.

Only the tables needed for horizontal layout are parsed - head, hhea, hmtx,
cmap (formats 4 and 12) and OS/2 for cap height. Kerning is deliberately
ignored because the renderer does not apply it either, so the measurement
matches what actually lands on the canvas.
"""

import os
import struct

DEFAULT_CAP_RATIO = 0.70       # fallback when OS/2 has no sCapHeight
FALLBACK_ADVANCE = 0.55        # em, for characters missing from the font


class FontError(Exception):
    pass


class FontMetrics(object):
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as fh:
            self._data = fh.read()
        self._tables = {}
        self.units_per_em = 1000
        self.cap_height = None
        self.ascender = None
        self.descender = None
        self._advances = []
        self._cmap = {}
        self._parse()

    # -- helpers --------------------------------------------------------
    def _u16(self, offset):
        return struct.unpack_from(">H", self._data, offset)[0]

    def _s16(self, offset):
        return struct.unpack_from(">h", self._data, offset)[0]

    def _u32(self, offset):
        return struct.unpack_from(">I", self._data, offset)[0]

    # -- parsing --------------------------------------------------------
    def _parse(self):
        if len(self._data) < 12:
            raise FontError("file is too small to be a font")
        tag = self._data[:4]
        if tag == b"ttcf":                       # font collection: take face 0
            offset = self._u32(12)
        elif tag in (b"\x00\x01\x00\x00", b"true", b"ttcf", b"OTTO"):
            offset = 0
        else:
            raise FontError("unrecognised font signature %r" % tag)

        num_tables = self._u16(offset + 4)
        record = offset + 12
        for _ in range(num_tables):
            name = self._data[record:record + 4]
            self._tables[name] = (self._u32(record + 8), self._u32(record + 12))
            record += 16

        if b"head" not in self._tables or b"hhea" not in self._tables:
            raise FontError("font is missing head/hhea")

        head = self._tables[b"head"][0]
        self.units_per_em = self._u16(head + 18) or 1000

        hhea = self._tables[b"hhea"][0]
        self.ascender = self._s16(hhea + 4)
        self.descender = self._s16(hhea + 6)
        num_h_metrics = self._u16(hhea + 34)

        if b"OS/2" in self._tables:
            os2, length = self._tables[b"OS/2"]
            version = self._u16(os2)
            if version >= 2 and length >= 90:
                value = self._s16(os2 + 88)
                if value > 0:
                    self.cap_height = value
        if self.cap_height is None:
            self.cap_height = int(self.units_per_em * DEFAULT_CAP_RATIO)

        if b"hmtx" in self._tables:
            hmtx = self._tables[b"hmtx"][0]
            self._advances = [self._u16(hmtx + i * 4) for i in range(num_h_metrics)]

        if b"cmap" in self._tables:
            self._parse_cmap(self._tables[b"cmap"][0])

    def _parse_cmap(self, base):
        count = self._u16(base + 2)
        best = None
        for i in range(count):
            record = base + 4 + i * 8
            platform = self._u16(record)
            encoding = self._u16(record + 2)
            offset = base + self._u32(record + 4)
            fmt = self._u16(offset)
            # Prefer a full-Unicode format 12 table, then a BMP format 4 one.
            rank = {12: 3, 4: 2}.get(fmt, 0)
            if platform == 3 and encoding in (1, 10):
                rank += 1
            if rank and (best is None or rank > best[0]):
                best = (rank, fmt, offset)
        if best is None:
            return
        _rank, fmt, offset = best
        if fmt == 4:
            self._parse_cmap4(offset)
        elif fmt == 12:
            self._parse_cmap12(offset)

    def _parse_cmap4(self, offset):
        seg_x2 = self._u16(offset + 6)
        segments = seg_x2 // 2
        ends = offset + 14
        starts = ends + seg_x2 + 2
        deltas = starts + seg_x2
        ranges = deltas + seg_x2
        for seg in range(segments):
            end = self._u16(ends + seg * 2)
            start = self._u16(starts + seg * 2)
            delta = self._s16(deltas + seg * 2)
            range_offset = self._u16(ranges + seg * 2)
            if start > end:
                continue
            for code in range(start, min(end, 0xFFFF) + 1):
                if range_offset == 0:
                    glyph = (code + delta) & 0xFFFF
                else:
                    index = ranges + seg * 2 + range_offset + (code - start) * 2
                    if index + 1 >= len(self._data):
                        continue
                    glyph = self._u16(index)
                    if glyph:
                        glyph = (glyph + delta) & 0xFFFF
                if glyph:
                    self._cmap[code] = glyph

    def _parse_cmap12(self, offset):
        groups = self._u32(offset + 12)
        base = offset + 16
        for i in range(groups):
            record = base + i * 12
            start = self._u32(record)
            end = self._u32(record + 4)
            glyph = self._u32(record + 8)
            if end - start > 0x10000:            # guard against absurd tables
                end = start + 0x10000
            for step, code in enumerate(range(start, end + 1)):
                self._cmap[code] = glyph + step

    # -- measurement ----------------------------------------------------
    def advance_em(self, char):
        """Advance width of one character, in em units."""
        glyph = self._cmap.get(ord(char))
        if glyph is None or not self._advances:
            return FALLBACK_ADVANCE
        index = glyph if glyph < len(self._advances) else len(self._advances) - 1
        return self._advances[index] / float(self.units_per_em)

    def text_width(self, text, font_size):
        """Rendered advance width of a string, in pixels."""
        return sum(self.advance_em(ch) for ch in text) * float(font_size)

    def cap_height_px(self, font_size):
        return self.cap_height / float(self.units_per_em) * float(font_size)

    def line_height_px(self, font_size, factor=1.25):
        return font_size * factor


_cache = {}


def load(path):
    """Load and cache a font. Returns None if it cannot be read."""
    if not path:
        return None
    key = os.path.abspath(path)
    if key in _cache:
        return _cache[key]
    try:
        metrics = FontMetrics(key)
    except (FontError, OSError, struct.error):
        metrics = None
    _cache[key] = metrics
    return metrics


class EstimatedMetrics(object):
    """Stand-in when no font file could be read, so layout still works."""

    units_per_em = 1000
    cap_height = 700

    def advance_em(self, char):
        return FALLBACK_ADVANCE

    def text_width(self, text, font_size):
        return len(text) * FALLBACK_ADVANCE * float(font_size)

    def cap_height_px(self, font_size):
        return 0.70 * float(font_size)

    def line_height_px(self, font_size, factor=1.25):
        return font_size * factor
