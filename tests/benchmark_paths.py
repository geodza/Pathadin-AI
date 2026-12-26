"""Local microbenchmarks. No model or provider connections, optional iSyntax WSI."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from offline_fixtures import fixture_slide
from pathadinai.fields import prepare_fields
from pathadinai.regions import measurements
from pathadinai.slide import Slide
from pathadinai.tissue_mask import detect


def measure(name,operation,count=3):
    times=[]
    for _ in range(count):
        start=perf_counter()
        result=operation()
        times.append(round(perf_counter()-start,6))
    print(json.dumps(dict(operation=name,seconds=times,median_seconds=median(times))))
    return result


def main():
    slide=fixture_slide()
    mask=measure('mask',lambda:detect(slide.image))
    print(json.dumps(dict(mask_sha256=sha256(mask.tobytes()).hexdigest())))
    regions=[dict(id=i,kind='tumour' if i%2 else 'tissue',
                  points=[(500*(i%4)+100*math.sin(math.tau*j/64),
                           500*(i//4)+100*math.cos(math.tau*j/64)) for j in range(64)])
             for i in range(16)]
    area=measure('polygons',lambda:measurements(regions,[.25,.25]))
    print(json.dumps(dict(area_px2=area['tumour_area_px2'])))
    settings=dict(mode='physical',size=256,output_edge=256,detail=False,batch_size=4)

    def prepare():
        with tempfile.TemporaryDirectory() as temp,patch.object(slide,'overview',wraps=slide.overview) as calls:
            m=prepare_fields(slide,Path(temp),settings,None,lambda *args:None,lambda:False)
            return dict(fields=len(m['tiles']),batches=len(m['batches']),
                        fingerprint=m['fingerprint'],overview_requests=calls.call_count)

    print(json.dumps(measure('prepare',prepare)))
    source=os.environ.get('PATHADINAI_TEST_ISYNTAX','').strip().strip('"')
    if source:
        if Path(source).suffix.lower()!='.isyntax':
            raise ValueError('Select an authorised iSyntax slide.')
        wsi=Slide(source)
        first=measure('first overview',lambda:wsi.overview(1024),1)
        repeated=measure('repeat overview',lambda:wsi.overview(1024))
        if first.tobytes()!=repeated.tobytes():
            raise ValueError('Overview pixels changed between reads.')
        print(json.dumps(dict(overview_sha256=sha256(first.tobytes()).hexdigest())))


if __name__=='__main__':
    main()
