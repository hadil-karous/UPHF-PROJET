"""Verify actual RGB images, frame joins and moving actor visibility, without simulation."""
import argparse,collections,hashlib,json,math,pathlib,shutil
import cv2,numpy as np
p=argparse.ArgumentParser();p.add_argument('--source',required=True);a=p.parse_args();case=pathlib.Path(a.source);out=case/'attempt-01'
camera=[json.loads(l) for l in (out/'camera-frames.jsonl').read_text().splitlines()]
states={s['frame_id']:s for s in (json.loads(l) for l in (out/'visual-states.jsonl').read_text().splitlines())}
capture=json.loads((out/'visual-capture.json').read_text());assert not capture['errors'],capture
def project(c,v):
    mat=np.array(c['world_to_camera']);corners=np.array([x+[1.] for x in v['bbox_world']]);q=(mat@corners.T).T
    assert (q[:,0]>0).all()
    f=c['width']/(2*math.tan(math.radians(c['fov'])/2));x=f*q[:,1]/q[:,0]+c['width']/2;y=-f*q[:,2]/q[:,0]+c['height']/2
    box=[float(x.min()),float(y.min()),float(x.max()),float(y.max())]
    return {'sumo_id':v['sumo_id'],'carla_id':v['carla_id'],'box_pixels':box,
        'inside':box[0]>=0 and box[1]>=0 and box[2]<c['width'] and box[3]<c['height']}
checked=[]
for c in camera:
    im=cv2.imread(str(out/c['path']));assert im is not None and im.shape[:2]==(c['height'],c['width'])
    assert float(im.mean())>1,'Blank RGB image'
    assert c['frame_id'] in states,'Camera lacks same-frame actor state'
    s=states[c['frame_id']];assert abs(s['carla_time_s']-c['carla_time_s'])<1e-5
    checked.append({'view':c['view'],'frame_id':c['frame_id'],'sha256':hashlib.sha256((out/c['path']).read_bytes()).hexdigest(),
        'mean_rgb':float(im.mean()),'visible': [project(c,v) for v in s['vehicles']] if c['view']=='overview' else []})
overview=sorted([c for c in camera if c['view']=='overview'],key=lambda c:c['frame_id']);assert len(overview)>2
first,last=overview[0],overview[-1];start={v['carla_id']:v for v in states[first['frame_id']]['vehicles']};end={v['carla_id']:v for v in states[last['frame_id']]['vehicles']}
start_boxes=[project(first,v) for v in start.values()];end_boxes=[project(last,v) for v in end.values()]
visible={v['carla_id'] for v in start_boxes if v['inside']} & {v['carla_id'] for v in end_boxes if v['inside']}
moving=[{'carla_id':cid,'sumo_id':start[cid]['sumo_id'],'displacement_m':math.hypot(end[cid]['x']-start[cid]['x'],end[cid]['y']-start[cid]['y'])} for cid in visible if cid in end]
assert sum(v['displacement_m']>.2 for v in moving)>=2,'Fewer than two fully visible moving vehicles'
start_im=cv2.imread(str(out/first['path']));end_im=cv2.imread(str(out/last['path']));difference=float(np.abs(start_im.astype(float)-end_im.astype(float)).mean());assert difference>0
screens=case/'captures';screens.mkdir(exist_ok=True)
shutil.copyfile(out/first['path'],screens/'carla-debut.png');shutil.copyfile(out/last['path'],screens/'carla-fin.png')
result={'passed':True,'frames_checked':len(camera),'counts':dict(collections.Counter(c['view'] for c in camera)),
    'unique_overview_images':len({r['sha256'] for r in checked if r['view']=='overview'}),
    'first_frame':first['frame_id'],'last_frame':last['frame_id'],'start_boxes':start_boxes,'end_boxes':end_boxes,
    'moving_fully_visible_vehicles':moving,'mean_pixel_change_0_255':difference,'same_frame_actor_and_camera_times':True,
    'rendered_by_carla':True,'independent_physical_ground_truth':False,'checked_images':checked}
(case/'visual-validation.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='checked_images'},indent=2))
