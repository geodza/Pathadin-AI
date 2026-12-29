"""Level-zero counts, sampling safeguards and migration of saved protocols."""
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import numpy as np
from PIL import Image,ImageDraw
from scipy import ndimage as ndi

import analysis_engine as ae
import object_count
import slide_canvas
import workflows
import workspace as ws


def old_protocol():
    p=dict(ae.defaults('threshold'),format=ae.VERSION,edge=128)
    del p['min_size_unit']
    return p


class ObjectCount(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        env=patch.dict(os.environ,PATHADIN_WORKSPACE_HOME=str(self.root/'home'))
        env.start()
        self.addCleanup(env.stop)

    def field(self,image,rect=None,mpp=(.25,.25)):
        path=self.root/'field.png'
        image.save(path)
        self.card,slide=ws.register(path,list(mpp) if mpp else None)
        ws.release(slide)
        self.doc=dict(ws.empty(),slides=[self.card])
        self.region=ws.add_region(self.card,rect or [0,0,*image.size],'Test field')

    def measure(self,p,**kwargs):
        task,=ae.prepare(self.doc,self.card,self.region,p)
        result=ae.execute(task,p,**kwargs)
        ws.validate(dict(self.doc,results=[result]))
        return result

    def test_native_count_density_and_round_trip(self):
        # 7.5 µm objects every 50 µm, 3 mm field, reduced fixture for routine CI.
        image=Image.new('L',(2400,2400),255)
        draw=ImageDraw.Draw(image)
        for y in range(20,2400,40):
            for x in range(20,2400,40):
                draw.ellipse([x-3,y-3,x+2,y+2],fill=32)
        self.field(image,mpp=(1.25,1.25))
        p=ae.defaults(calibrated=True)
        for side in (1600,1800,2000,2400):
            with self.subTest(side=side):
                self.region=ws.add_region(self.card,[0,0,side,side],str(side))
                result=self.measure(p)
                self.assertEqual(result['metrics']['Count'],(side//40)**2)
                self.assertEqual(result['metrics']['Density'],'400 /mm²')
                d=result['details']
                self.assertEqual(d['min_area_px'],13)
                self.assertEqual(d['sampled_size'],[side,side])
                self.assertFalse(d['downsampled'])
                self.assertEqual(d['mask_size'],[1024,1024])
                self.assertFalse(ae.legacy_sampled(result))
        doc=dict(self.doc,protocols=[p],results=[result])
        file=self.root/'objects.pathadin.json'
        ws.save(file,doc)
        self.assertEqual(ws.load(file),doc)

    @unittest.skipUnless(os.environ.get('PATHADIN_TEST_LARGE_COUNTS'),'Optional 144 MP count')
    def test_12000_px_field(self):
        # Keep the large image in memory. All analysis reads still go through the raster reader.
        image=Image.new('L',(12000,12000),255)
        draw=ImageDraw.Draw(image)
        for cy in range(100,12000,200):
            for cx in range(100,12000,200):
                draw.ellipse((cx-15,cy-15,cx+14,cy+14),fill=32)
        slide=SimpleNamespace(raster=True,isyntax=False,lock=threading.Lock(),image=image)
        card=dict(name='Grid',case='',id=ws.uid(),stamp='grid',regions=[],
                  info=dict(dimensions=list(image.size),mpp=[.25,.25]))
        region=ws.add_region(card,[0,0,*image.size],'3 mm')
        p=ae.defaults(calibrated=True)
        task,=ae.prepare(ws.empty(),card,region,p)
        with patch.object(ws,'check_source'),patch.object(ws,'open_registered',return_value=slide):
            result=ae.execute(task,p)
        self.assertEqual(result['metrics']['Count'],3600)
        self.assertEqual(result['metrics']['Density'],'400 /mm²')
        self.assertEqual(result['details']['min_area_px'],320)

    def test_seams_area_filter_first_pixel_order_and_diagonals(self):
        image=Image.new('RGB',(310,300),'white')
        # All four parts of the central square are undersized in isolation.
        image.paste('black',(17+125,10+125,17+128,10+131))
        image.paste('#646464',(17+128,10+125,17+131,10+131))
        image.paste('black',(17+124,10+10,17+128,10+16))
        image.paste('black',(17+128,10+16,17+132,10+22))
        image.paste('black',(17+255,10+4,17+258,10+8))
        self.field(image,[17,10,273,263])
        p=dict(ae.defaults('threshold'),edge=128,classes=[[210,'weak'],[255,'strong']])
        result=self.measure(p)
        self.assertEqual(result['points'],[[143.,23.],[147.,29.],[145.,138.]])
        self.assertEqual(result['details']['pixel_count'],84)
        self.assertEqual(result['details']['component_means'],[255.,255.,205.])
        self.assertEqual(result['details']['class_counts'],{'weak':1,'strong':2})
        self.assertEqual(result['metrics'],self.measure(dict(p,edge=1024))['metrics'])

    def test_global_otsu_and_opening_match_whole_array(self):
        from skimage.filters import threshold_otsu
        a=np.full((279,391),230,np.uint8)
        a[:,128:256]=175
        a[19:42,120:266]=100
        a[127:130,123:133]=0
        a[247:263,255:270]=40
        a[250,255:280]=0
        self.field(Image.fromarray(a))
        expected=255-a
        cut=threshold_otsu(expected)
        mask=ndi.binary_opening(expected>cut)
        labels,n=ndi.label(mask)
        centres=ndi.center_of_mass(mask,labels,np.arange(1,n+1))
        p=dict(ae.defaults(),edge=128,min_size=1)
        progress=[]
        res=self.measure(p,progress=lambda i,total:progress.append((i,total)))
        d=res['details']
        self.assertEqual(progress,[(i,24) for i in range(1,25)])
        self.assertEqual(d['threshold'],cut)
        self.assertEqual(d['pixel_count'],int(mask.sum()))
        self.assertEqual(res['points'],[[x+.5,y+.5] for y,x in centres])
        one=self.measure(dict(p,edge=1024))
        for key in ('threshold','component_means','labels','mask_png'):
            self.assertEqual(d[key],one['details'][key])
        self.assertEqual(res['metrics'],one['metrics'])

    def test_polygon_with_hole_matches_viewer_and_centroid_stays_in_region(self):
        self.field(Image.new('RGB',(293,293),'black'),[9,9,270,270])
        self.region.update(polygon=[[9,9],[279,9],[279,270],[9,279]],
                           holes=[[[99,99],[179,99],[179,179],[99,179]]])
        expected=sum(slide_canvas.contains(self.region,x+.5,y+.5)
                     for y in range(9,279) for x in range(9,279))
        result=self.measure(dict(ae.defaults('threshold'),edge=128))
        self.assertEqual(result['details']['valid_pixel_count'],expected)
        self.assertEqual(result['details']['pixel_count'],expected)
        self.assertEqual(len(result['points']),1)
        self.assertTrue(slide_canvas.contains(self.region,*result['points'][0]))
        import morphology
        import pixel_training
        from mask_editor import MaskLayer
        layer=MaskLayer(result,self.region)
        self.assertEqual(layer.total,expected)
        review=layer.record(self.card,'')
        foreground,valid=pixel_training._review(self.card,self.region,review)
        self.assertEqual(foreground.sum(),expected)
        self.assertEqual(valid.sum(),expected)
        heat=self.measure(dict(ae.defaults('threshold'),edge=128,output='heatmap'))
        for ref in morphology.choices([result,review,heat]):
            ids,n,valid=morphology.grid_for(ref)
            self.assertEqual(n,1)
            self.assertEqual(valid.sum(),expected)
            self.assertEqual(np.count_nonzero(ids),expected)

    def test_preview_samples_identical_region_pixels(self):
        region=dict(rect=[7,11,1503,323],polygon=[[7,11],[1510,11],[1431,334],[7,334]],
                    holes=[[[520,20],[540,21],[542,130],[490,130]]])
        mask=object_count._inside(region,region['rect'])
        xs=object_count._samples(1503,1024)
        ys=object_count._samples(323,220)
        preview=np.asarray(ae._mask(region,(1024,220),centres=True),bool)
        np.testing.assert_array_equal(preview,mask[np.ix_(ys,xs)])

    def test_empty_rerun_replaces_old_points_for_spatial_analysis(self):
        image=Image.new('L',(200,200),255)
        image.paste(0,(10,10,20,20))
        self.field(image)
        p=ae.defaults('threshold')
        old=self.measure(p)
        new=self.measure(dict(p,min_size=101))
        self.assertEqual(old['points'],[[15.,15.]])
        self.assertEqual(new['points'],[])
        self.doc['results']=[old,new]
        for source in ('',p['name']):
            result=self.measure(dict(ae.defaults('spatial'),source=source))
            self.assertEqual(result['details']['source_id'],new['id'])
            self.assertEqual(result['metrics']['Count'],0)

    def test_physical_cutoff_uses_both_axes_and_inclusive_integer_limit(self):
        image=Image.new('RGB',(180,150),'white')
        image.paste('black',(20,20,36,30))
        image.paste('black',(20,40,36,50))
        image.putpixel((20,40),(255,255,255))
        self.field(image,mpp=(.25,.5))
        p=ae.defaults('threshold',calibrated=True)
        result=self.measure(p)
        self.assertEqual(result['details']['min_area_px'],160)
        self.assertEqual(result['points'],[[28.,25.]])
        self.assertEqual(self.measure(dict(p,min_size=20.001))['points'],[])
        self.assertEqual(ae.object_plan(dict(info=dict(mpp=[.1,.2])),self.region,p)[0],1000)
        for value in (True,0,-1,20.0001,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                ae.validate_protocol(dict(p,min_size=value))
        with self.assertRaises(ValueError):
            ae.validate_protocol(dict(p,min_size=1.1,min_size_unit='px2'))

    def test_resolution_and_workflow_preflight_before_reads(self):
        self.field(Image.new('L',(260,200)),mpp=None)
        p=ae.defaults(calibrated=True)
        plan=workflows.make('Review',[workflows.step(ae.defaults('quality')),workflows.step(p)])
        with patch.object(ws,'open_registered') as reader:
            for mpp,reason in (([None,None],ae.NEED_MPP),([.25,None],ae.NEED_MPP),
                               ([.25,2.],ae.LOW_RESOLUTION)):
                self.card['info']['mpp']=mpp
                for fn in (lambda:ae.prepare(self.doc,self.card,self.region,p),
                           lambda:ae.execute(dict(card=self.card,region=self.region),p),
                           lambda:workflows.prepare(self.doc,self.card,self.region,plan),
                           lambda:workflows.prepare(self.doc,None,None,plan,retry=[(self.card,self.region)])):
                    with self.assertRaises(ValueError) as err:
                        fn()
                    self.assertEqual(str(err.exception),reason)
            with self.assertRaisesRegex(ValueError,'4096'):
                ae.object_plan(self.card,dict(rect=[0,0,65537,65536]),ae.defaults())
            reader.assert_not_called()

    def test_legacy_sampled_protocol_does_not_run_on_larger_field(self):
        self.field(Image.new('RGB',(129,128),'black'))
        p=old_protocol()
        self.assertEqual(ae.validate_protocol(p),p)
        with self.assertRaisesRegex(ValueError,'sampled pixels'):
            self.measure(p)
        self.region=ws.add_region(self.card,[0,0,128,128],'Small')
        result=self.measure(p)
        self.assertEqual(result['metrics']['Count'],1)
        self.assertEqual(result['details']['protocol'],p)
        self.assertFalse(ae.legacy_sampled(result))

    def test_cancel_and_limits_do_not_publish_partial_results(self):
        image=Image.new('L',(260,200),255)
        image.paste(0,(1,1,16,16))
        image.paste(0,(40,40,51,51))
        self.field(image)
        p=dict(ae.defaults('threshold'),edge=128)
        progress=[]
        with self.assertRaises(InterruptedError):
            self.measure(p,progress=lambda i,n:progress.append(i),cancelled=lambda:bool(progress))
        self.assertEqual(progress,[1])
        with patch.object(object_count,'MAX_FRAGMENTS',1),self.assertRaisesRegex(ValueError,'fragments'):
            self.measure(p)
        with patch.object(ae,'MAX_POINTS',1),self.assertRaisesRegex(ValueError,'Too many objects'):
            self.measure(p)

    def test_builder_shows_physical_area_and_requires_explicit_legacy_upgrade(self):
        from desktop_main import Window,application
        app=application()
        self.field(Image.new('RGB',(260,200),'white'))
        w=Window()
        self.addCleanup(w.close)
        w.doc=self.doc
        w.activate(self.card)
        w.choose(self.region['id'])
        w.page(5)
        builder=w.records[4].itemAt(0).widget().controller
        builder.fill(builder.preset('segment'))
        self.assertEqual(builder.values()['min_size_unit'],'um2')
        self.assertIn('320 px²',builder.notice.text())
        builder.size.setValue(.1)
        self.assertFalse(builder.run.isEnabled())
        builder.fill(old_protocol())
        self.assertFalse(builder.run.isEnabled())
        self.assertEqual(builder.values(),old_protocol())
        builder.area_unit.setCurrentIndex(builder.area_unit.findData('px2'))
        self.assertTrue(builder.run.isEnabled())
        self.assertEqual(builder.values(),ae.defaults('threshold'))
        app.processEvents()

    @unittest.skipUnless(os.environ.get('PATHADINAI_TEST_ISYNTAX'),'Optional iSyntax test')
    def test_isyntax_same_region_different_tile_sizes(self):
        card,slide=ws.register(os.environ['PATHADINAI_TEST_ISYNTAX'])
        self.addCleanup(ws.release,slide)
        w,h=slide.dimensions
        width,height=min(1121,w),min(313,h)
        self.doc=dict(ws.empty(),slides=[card])
        self.card=card
        self.region=ws.add_region(card,[(w-width)//2,(h-height)//2,width,height],'Centre')
        p=dict(ae.defaults('threshold'),edge=128)
        first=self.measure(p)
        other=self.measure(dict(p,edge=1024))
        self.assertEqual(first['points'],other['points'])
        self.assertEqual(first['metrics'],other['metrics'])
        self.assertEqual(first['details']['mask_png'],other['details']['mask_png'])
