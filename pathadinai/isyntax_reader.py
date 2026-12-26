"""Philips iSyntax WSI adapter. Public locations are uncropped level-zero pixels."""
import atexit
from functools import lru_cache
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading

from PIL import Image

from .isyntax_worker import MAX_CHUNK

FORMAT = 'Philips iSyntax'
FRAME = 'isyntax_uncropped_level_zero'
MAX_PIXELS = 67_108_864
INSTALL = ('Philips iSyntax reader unavailable. Run UPDATE DEPENDENCIES.bat '
           'or python setup.py in the project folder, then restart Pathadin.')
DECODE = ('Cannot decode this Philips iSyntax slide. Check that the entire file is local, '
          'readable and supported by pyisyntax. The original slide is unchanged.')


@lru_cache(maxsize=1)
def reader_status():
    try:
        # Importing the extension checks its dependencies without opening a slide.
        from isyntax import ISyntax
        return dict(available=True, version=version('pyisyntax'), error=None)
    except (ImportError, OSError, RuntimeError, AttributeError):
        return dict(available=False, version=None, error=INSTALL)


def signature(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


class LocalDecoder:
    """One bounded, restartable process. Decoder crashes cannot take down the viewer."""
    def __init__(self):
        self.lock = threading.RLock()
        self.process = None

    def close(self):
        with self.lock:
            proc, self.process = self.process, None
            if proc is None:
                return
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
            finally:
                proc.stdout.close()

    def _ensure_process(self):
        if self.process is None or self.process.poll() is not None:
            self.close()
            # No credentials are needed to decode a local image.
            keep = {'SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','PATH','PATHEXT','PYTHONPATH',
                    'PYTHONHOME','PYTHONUTF8','HOME','USERPROFILE','LOCALAPPDATA','LANG','LC_ALL',
                    'LD_LIBRARY_PATH','DYLD_LIBRARY_PATH','VIRTUAL_ENV'}
            env = {k:v for k,v in os.environ.items() if k.upper() in keep}
            self.process = subprocess.Popen(
                [sys.executable,'-B','-m','pathadinai.isyntax_worker'],
                cwd=Path(__file__).resolve().parents[1], env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return self.process

    def request(self, path, stamp, region=None):
        data = dict(path=str(path),stamp=stamp)
        size = 0
        if region is not None:
            data['region'] = region
            size = region[-1]*region[-2]*4
        with self.lock:
            try:
                proc = self._ensure_process()
                timer = threading.Timer(90, proc.kill)
                timer.daemon = True
                timer.start()
                try:
                    proc.stdin.write(json.dumps(data).encode('ascii')+b'\n')
                    proc.stdin.flush()
                    response = json.loads(proc.stdout.readline(8192))
                    if not isinstance(response,dict) or response.get('error'):
                        raise ValueError(DECODE)
                    if region is None:
                        return response
                    pixels = proc.stdout.read(size)
                    if len(pixels) != size:
                        raise ValueError(DECODE)
                    return pixels
                finally:
                    timer.cancel()
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                self.close()
                raise ValueError(DECODE) from exc


_DECODER = LocalDecoder()
atexit.register(_DECODER.close)


class ISyntaxReader:
    def __init__(self, path):
        self.path = Path(path).resolve()
        status = reader_status()
        if not status['available']:
            raise ValueError(INSTALL)
        self.version = status['version']
        self.stamp = signature(self.path)
        with self.path.open('rb') as f:
            start = f.read(65536)
        if b'DataObject' not in start or not (b'DPUfsImport' in start or b'PIM_DP_' in start):
            raise ValueError('This file has no recognised Philips iSyntax header. Check its format and completeness.')
        info = _DECODER.request(self.path, self.stamp)
        self.level_dimensions = tuple(tuple(d) for d in info['dimensions'])
        self.level_downsamples = tuple(info['downsamples'])
        self.dimensions = self.level_dimensions[0]
        self.level_count = len(self.level_dimensions)
        self.properties = {'openslide.vendor':FORMAT}
        for axis,value in zip('xy',info['mpp']):
            if value is not None:
                self.properties['openslide.mpp-'+axis] = str(value)

    def verify_source(self):
        try:
            if signature(self.path) == self.stamp:
                return
        except OSError:
            pass
        raise ValueError('The iSyntax file changed or is unavailable. Reopen the original slide before continuing.')

    def get_best_level_for_downsample(self, ratio):
        return max((i for i,d in enumerate(self.level_downsamples) if d <= ratio), default=0)

    def _region(self, level, x, y, w, h):
        """Read level-space coordinates. The native library sees only in-bounds pixels."""
        if min(w,h) <= 0 or w*h > MAX_PIXELS:
            raise ValueError('Choose an iSyntax region between one pixel and 64 megapixels.')
        self.verify_source()
        width,height = self.level_dimensions[level]
        left,top = max(x,0),max(y,0)
        right,bottom = min(x+w,width),min(y+h,height)
        if left >= right or top >= bottom:
            return Image.new('RGBA',(w,h),(255,255,255,0))
        result = None
        # Bound each native request and each pipe transfer independently of the ROI.
        cw = min(right-left,2048)
        ch = MAX_CHUNK//cw
        for j in range(top,bottom,ch):
            for i in range(left,right,cw):
                size = (min(cw,right-i),min(ch,bottom-j))
                raw = _DECODER.request(self.path,self.stamp,[level,i,j,*size])
                block = Image.frombytes('RGBA',size,raw)
                if size == (w,h):
                    return block
                if result is None:
                    result = Image.new('RGBA',(w,h),(255,255,255,0))
                result.paste(block,(i-x,j-y))
        return result

    def read_region(self, location, level, size):
        if not 0 <= level < self.level_count:
            raise ValueError('Invalid iSyntax pyramid level.')
        d = self.level_downsamples[level]
        return self._region(level,location[0]//d,location[1]//d,*size)

    def _finish_edges(self, image, level, x0, y0):
        """Recover partial edge cells omitted from floor-sized native levels."""
        if not level:
            return
        width, height = self.level_dimensions[level]
        d = self.level_downsamples[level]
        full_w, full_h = self.dimensions
        right = width*d < full_w and x0 <= width < x0+image.width
        bottom = height*d < full_h and y0 <= height < y0+image.height
        if not right and not bottom:
            return
        # Use the coarsest finer level covering the original last pixel.
        # Only the missing strips are decoded, never the level-zero interior.
        finer = max(i for i in range(level) if all(
            n*self.level_downsamples[i] >= full
            for n,full in zip(self.level_dimensions[i], self.dimensions)))
        first_x,first_y = max(0,x0),max(0,y0)
        end_x,end_y = min(width,x0+image.width),min(height,y0+image.height)
        if right and first_y < end_y:
            rect = (width*d,first_y*d,full_w-width*d,(end_y-first_y)*d)
            strip = self.render(rect,(1,end_y-first_y),level=finer)
            image.paste(strip,(width-x0,first_y-y0))
        if bottom and first_x < end_x:
            rect = (first_x*d,height*d,(end_x-first_x)*d,full_h-height*d)
            strip = self.render(rect,(end_x-first_x,1),level=finer)
            image.paste(strip,(first_x-x0,height-y0))
        if right and bottom:
            rect = (width*d,height*d,full_w-width*d,full_h-height*d)
            image.paste(self.render(rect,(1,1),level=finer),(width-x0,height-y0))

    def render(self, rect, size, *, level=None):
        """Retain the fractional origin when resampling a calibrated ROI."""
        x,y,w,h = rect
        ow,oh = size
        if min(w,h,ow,oh) <= 0 or ow*oh > MAX_PIXELS:
            raise ValueError('Invalid iSyntax output size.')
        if level is None:
            level = self.get_best_level_for_downsample(min(w/ow,h/oh))
        d = self.level_downsamples[level]
        x0,y0 = x//d,y//d
        sw,sh = math.ceil((x+w)/d)-x0, math.ceil((y+h)/d)-y0
        if sw*sh > MAX_PIXELS:
            # Very shallow pyramids can require a large source even for a
            # thumbnail. Resample bounded strips into the final image.
            if ow == oh == 1:
                raise ValueError('The iSyntax pyramid lacks a suitable overview level.')
            out = Image.new('RGB',size,'white')
            horizontal = (ow > 1 and (oh == 1 or sw >= sh))
            axis = 0 if horizontal else 1
            half = size[axis]//2
            split = round(rect[axis+2]*half/size[axis])
            for i in (0,1):
                sub,output,offset = list(rect),list(size),[0,0]
                sub[axis] += split*i
                sub[axis+2] = rect[axis+2]-split if i else split
                output[axis] = size[axis]-half if i else half
                offset[axis] = i*half
                out.paste(self.render(sub,tuple(output),level=level),tuple(offset))
            return out
        rgba = self._region(level,x0,y0,sw,sh)
        im = Image.new('RGB',rgba.size,'white')
        im.paste(rgba,mask=rgba.getchannel('A'))
        self._finish_edges(im,level,x0,y0)
        box = (x/d-x0,y/d-y0,(x+w)/d-x0,(y+h)/d-y0)
        if im.size == tuple(size) and box == (0,0,sw,sh):
            return im
        return im.resize(size,Image.Resampling.LANCZOS,box=box)

    def get_thumbnail(self, size):
        w,h = self.dimensions
        scale = min(1.,size[0]/w,size[1]/h)
        return self.render((0,0,w,h),(max(1,round(w*scale)),max(1,round(h*scale))))
