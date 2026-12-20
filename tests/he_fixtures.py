"""Generated images and fixed replies used only by the automated H&E checks."""
import json
from PIL import Image, ImageDraw
from pathadinai.he_study import new_id


def fixture_image(path):
    """Only for the segregated offline exercise. No template diagnosis or real slide."""
    picture=Image.new('RGB',(2220,1460),'white')
    d=ImageDraw.Draw(picture)
    for x,y,w,h in [(110,160,1190,1060),(1560,400,580,640)]:
        d.ellipse((x,y,x+w,y+h),'#dfbac9')
        for u in range(x+110,x+w-40,135):
            for v in range(y+100,y+h-40,130):
                if ((u-x-w/2)/(w*.47))**2+((v-y-h/2)/(h*.47))**2<1:
                    d.ellipse((u-41,v-31,u+38,v+44),'#fdf8f3','#995889',12)
                    d.ellipse((u+40,v+42,u+53,v+54),'#76446d')
    d.text((40,34),'SYNTHETIC / SOFTWARE TEST ONLY',fill='#363d42',font_size=30)
    picture.save(path)


def exercise(protocol):
    """Local deterministic schema check. Never a source of accuracy or reference labels."""
    choices=protocol['diagnostic_classes']
    label=choices[0] if choices else 'test_category'
    def transport(req):
        stage=req['stage'];data=req['data']
        if stage=='image_batch':
            ids=data['field_ids']
            out=dict(assessed_field_ids=ids,observations=['Generated shapes'],provisional_class=label)
        else:
            ids=[i for r in data['reports'] for e in r['evidence'] for i in e['field_ids']]
            out=(dict(considered_report_ids=data['report_ids'],provisional_class=label) if stage=='adjacent_aggregation'
                 else dict(diagnosis=label,morphological_label=''))
        out.update(explanation='Synthetic workflow check. The first configured category exercises the schema.',
                   uncertainty='Generated shapes have no diagnostic meaning.',
                   evidence=[dict(claim='Generated shapes are present.',field_ids=ids[:1])])
        return {'raw':json.dumps(out),'resolved_model':'offline-fixture','request_id':new_id()}
    return transport


def make_case(db,open_slide,OpenInput,get_slide,masks,body):
    folder=db.base/'fixtures';folder.mkdir(exist_ok=True)
    file=folder/(new_id()+'.png');fixture_image(file)
    slide=open_slide(OpenInput(path=str(file),manual_mpp=(.5,.5)))
    sid=slide['id'];obj=get_slide(sid)
    mask=masks.generate(sid,obj)
    masks.save(sid,mask.image,obj.dimensions,True,mask.metadata['revision'])
    rows=[dict(case_id='test1',patient_id='test1',source='synthetic',material='generated shapes',scanner='none',
               calibration_source='software test',slide_id=sid,cohort=body.get('cohort','pilot'))]
    return rows


def install_fixtures(app):
    queue=app.state.he_queue
    queue.test_case=make_case
    queue.test_transport=exercise
