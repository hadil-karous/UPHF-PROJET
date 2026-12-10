"""Real-browser checks of RGB arrival, playback and controls. Own fresh Edge profile."""
import argparse,base64,json,pathlib,subprocess,time,urllib.request
import websocket
p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--port',type=int,default=8767);p.add_argument('--mode',choices=['Live','Replay'],required=True);a=p.parse_args()
out=pathlib.Path(a.source);profile=out/('browser-profile-visual-'+str(time.time_ns()));label=a.mode.lower();shots=out/'captures';shots.mkdir(exist_ok=True)
proc=subprocess.Popen(['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','--headless=new','--disable-gpu','--no-proxy-server','--disable-extensions','--disable-background-networking','--no-first-run','--no-default-browser-check','--remote-debugging-port=0','--remote-allow-origins=*','--user-data-dir='+str(profile.resolve()),'about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
ws=None;serial=0;errors=[]
try:
    for _ in range(200):
        try:debug=int((profile/'DevToolsActivePort').read_text().splitlines()[0]);break
        except (OSError,ValueError,IndexError):time.sleep(.1)
    tabs=json.load(urllib.request.urlopen('http://127.0.0.1:'+str(debug)+'/json'))
    ws=websocket.create_connection(next(t['webSocketDebuggerUrl'] for t in tabs if t['type']=='page'),timeout=45)
    def call(method,params=None):
        global serial
        serial+=1;ws.send(json.dumps({'id':serial,'method':method,'params':params or {}}))
        while True:
            r=json.loads(ws.recv())
            if r.get('method')=='Runtime.exceptionThrown':errors.append(r)
            if r.get('id')==serial:
                assert 'error' not in r,r
                return r.get('result',{})
    def ev(expression):
        r=call('Runtime.evaluate',{'expression':expression,'returnByValue':True,'awaitPromise':True});assert 'exceptionDetails' not in r,r
        return r.get('result',{}).get('value')
    call('Runtime.enable');call('Page.enable');call('Emulation.setDeviceMetricsOverride',{'width':1600,'height':1100,'deviceScaleFactor':1,'mobile':False});call('Page.navigate',{'url':'http://127.0.0.1:'+str(a.port)+'/'})
    for i in range(480):
        ready=ev("typeof data!=='undefined' && data && data.objects.length>4 && data.camera_frames.length>4 && document.getElementById('rgb').naturalWidth>0")
        if ready:break
        if i%40==0:print('Waiting for real RGB frames...',flush=True)
        time.sleep(.25)
    assert ready,'No rendered camera images in browser'
    def snapshot():return ev("({mode:data.mode,frame:document.getElementById('rgb').dataset.cameraFrame,perception_frame:data.objects[+document.getElementById('scrub').value].frame_id,pixels:document.getElementById('rgb').naturalWidth,camera_frames:data.camera_frames.length,metrics:data.metrics,errors:document.getElementById('error').textContent,overflow:document.documentElement.scrollWidth>innerWidth})")
    start=snapshot();assert start['mode']==label,start
    if a.mode=='Live':
        time.sleep(6);end=snapshot();assert int(end['frame'])>int(start['frame']) and end['camera_frames']>start['camera_frames'],(start,end)
        assert end['metrics']['controlled']>0
        result={'live_camera_advances':True,'before':start,'after':end}
    else:
        ev('setPlaying(false);');pause_before=ev("document.getElementById('scrub').value");time.sleep(.3);assert ev("document.getElementById('scrub').value")==pause_before
        def advance(rate):
            ev("document.getElementById('scrub').value=10;document.getElementById('scrub').dispatchEvent(new Event('input'));document.getElementById('rate').value='"+str(rate)+"';document.getElementById('play').click()")
            time.sleep(.7);value=ev("+document.getElementById('scrub').value");ev('setPlaying(false)');return value-10
        slow=advance(.25);fast=advance(2);assert fast>slow>=1,(slow,fast)
        ev("document.getElementById('object').value='1';document.getElementById('scrub').value=35;document.getElementById('scrub').dispatchEvent(new Event('input'))")
        time.sleep(.3);overview=snapshot();ev("document.getElementById('view').value='onboard';document.getElementById('view').dispatchEvent(new Event('change'))")
        time.sleep(.4);assert ev("document.getElementById('rgb').dataset.view")== 'onboard'
        ev("document.getElementById('view').value='overview';document.getElementById('view').dispatchEvent(new Event('change'))");time.sleep(.4)
        final=snapshot();assert int(final['frame'])==final['perception_frame'],final
        result={'pause_stable':True,'slow_step_count':slow,'fast_step_count':fast,'camera_switch_passed':True,'object_selection_passed':ev("document.getElementById('object').value")== '1','snapshot':final,'camera_and_perception_same_frame':True}
    assert not snapshot()['errors'] and not snapshot()['overflow'] and not errors
    screenshot=call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False});(shots/('dashboard-'+label+'.png')).write_bytes(base64.b64decode(screenshot['data']))
    result.update(passed=True,runtime_errors=errors)
    (out/('browser-'+label+'.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result))
finally:
    if ws:
        try:ws.send(json.dumps({'id':99999,'method':'Browser.close'}));ws.close()
        except Exception:pass
    try:proc.wait(timeout=10)
    except subprocess.TimeoutExpired:proc.terminate();proc.wait(timeout=10)
