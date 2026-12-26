"""Local native iSyntax decoder. Only WSI geometry and RGBA pixels leave this process."""
from collections import OrderedDict
import json
import math
import os
from pathlib import Path
import sys

# Keep the C library's working set bounded across large registries. All I/O is
# serial within this worker, including access to the decoder's shared C cache.
MAX_OPEN = 2
CACHE_TILES = 384
MAX_CHUNK = 2048 * 1024


def _spacing(value):
    return float(value) if value is not None and math.isfinite(value) and .001 <= value <= 100 else None


def metadata(slide):
    if not 1 <= slide.level_count <= 32:
        raise ValueError('Invalid iSyntax level count.')
    dimensions = slide.level_dimensions
    scales = slide.level_downsamples
    if (len(scales) != len(dimensions) or len(scales) != slide.level_count
            or scales[0] != 1 or any(a >= b for a,b in zip(scales, scales[1:]))
            or any(not 1 <= n < 2**31 for pair in dimensions for n in pair)):
        raise ValueError('Invalid iSyntax pyramid.')
    if any(w > ow or h > oh for (ow,oh),(w,h) in zip(dimensions, dimensions[1:])):
        raise ValueError('Invalid iSyntax pyramid dimensions.')
    if any(n not in (base//d, -(-base//d)) for pair,d in zip(dimensions,scales)
           for n,base in zip(pair,dimensions[0])):
        raise ValueError('Inconsistent iSyntax pyramid geometry.')
    # An offset relative to the macro image is NOT an offset of the WSI.
    return dict(dimensions=dimensions, downsamples=scales,
                mpp=[_spacing(slide.mpp_x), _spacing(slide.mpp_y)])


class Readers:
    def __init__(self):
        self.opened = OrderedDict()

    def get(self, request):
        from isyntax import ISyntax
        path = Path(request['path'])
        stat = path.stat()
        if [stat.st_size, stat.st_mtime_ns] != request['stamp']:
            raise ValueError('Source file changed.')
        key = (path, stat.st_size, stat.st_mtime_ns)
        if key in self.opened:
            self.opened.move_to_end(key)
            return self.opened[key]
        if len(self.opened) >= MAX_OPEN:
            self.opened.popitem(last=False)[1][0].close()
        slide = ISyntax.open(path, cache_size=CACHE_TILES)
        try:
            meta = metadata(slide)
        except Exception:
            slide.close()
            raise
        self.opened[key] = (slide, meta)
        return slide, meta

    def execute(self, request):
        slide, meta = self.get(request)
        if 'region' not in request:
            return meta, b''
        level, x, y, w, h = request['region']
        if not 0 <= level < len(meta['dimensions']):
            raise ValueError('Invalid level.')
        width, height = meta['dimensions'][level]
        if min(x,y) < 0 or min(w,h) <= 0 or x+w > width or y+h > height or w*h > MAX_CHUNK:
            raise ValueError('Out of bounds region.')
        pixels = slide.read_region(x, y, w, h, level=level)
        if pixels.shape != (h,w,4) or pixels.dtype.name != 'uint8':
            raise ValueError('Invalid pixel layout.')
        return {}, memoryview(pixels).cast('B')

    def close(self):
        for slide, _ in self.opened.values():
            slide.close()
        self.opened.clear()


def main():
    if os.name == 'nt':
        import ctypes
        # A corrupt slide must not block unattended queues on a crash dialog.
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
    # Keep possible diagnostic output from native code away from the protocol.
    with os.fdopen(os.dup(sys.stdout.fileno()), 'wb') as out, open(os.devnull, 'wb') as sink:
        os.dup2(sink.fileno(), sys.stdout.fileno())
        readers = Readers()
        try:
            for line in sys.stdin.buffer:
                try:
                    meta, pixels = readers.execute(json.loads(line))
                except Exception:
                    # Do not relay header text, barcodes, paths or arbitrary native errors.
                    out.write(b'{"error":true}\n')
                    out.flush()
                    return
                out.write(json.dumps(meta,allow_nan=False).encode('ascii')+b'\n')
                if pixels:
                    out.write(pixels)
                out.flush()
        finally:
            readers.close()


if __name__ == '__main__':
    main()
