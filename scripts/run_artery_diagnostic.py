import os
"""Explicit diagnostic derivative, using shipped Gyrovia network and Artery services."""
import pathlib, xml.etree.ElementTree as ET, configparser, subprocess, os, sys, copy, json
from cpm.runtime import validated_core
core=validated_core()
out=pathlib.Path(os.environ.get('EXFMD_OUTPUT_DIR',str(pathlib.Path('/repo/results/integrated')/os.environ.get('EXFMD_RUN','demo-002')))); out.mkdir(parents=True,exist_ok=True)
# Archive and clear only the project's own shared state, so a fresh run cannot emit stale perception.
prior=out/'prior-shm';prior.mkdir(exist_ok=True)
for idx in range(3):
    for stem in ['agent_','perceived_']:
        state=pathlib.Path('/dev/shm')/(stem+str(idx))
        if state.exists(): (prior/state.name).write_bytes(state.read_bytes())
    (pathlib.Path('/dev/shm')/('agent_'+str(idx))).write_bytes(bytes(56))
    (pathlib.Path('/dev/shm')/('perceived_'+str(idx))).write_text('{"objects":[],"count":0}')
base=pathlib.Path('/repo/cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste')
root=ET.parse(base/'uphf_piste.rou.xml').getroot(); routes=ET.Element('routes')
steps=int(os.environ.get('EXFMD_STEPS','75'))
spacing=float(os.environ.get('EXFMD_SPACING_M','7'))
seed=os.environ.get('EXFMD_SEED')
limit=(steps+5)/20
ET.SubElement(routes,'vType',id='vehicle.tesla.model3',accel='1.5',decel='4.5',length='4.5',minGap='2',maxSpeed='4')
v=root.find('vehicle'); v.set('id','hero'); v.set('type','vehicle.tesla.model3'); v.set('depart','0'); v.set('departPos','3'); routes.append(v)
for idx in range(1,int(os.environ.get('EXFMD_VEHICLES','1'))):
    other=copy.deepcopy(v); other.set('id','hero'+str(idx)); other.set('departPos',f'{3+spacing*idx:g}');routes.append(other)
ET.ElementTree(routes).write(out/'hero.rou.xml')
(out/'gyrovia.sumocfg').write_text('<configuration><input><net-file value="'+str(base/'uphf_piste.net.xml')+'"/><route-files value="hero.rou.xml"/></input><time><step-length value="0.05"/><end value="'+f'{limit+1:g}'+'"/></time></configuration>')
# This diagnostic deliberately instantiates no F2MD or attack service.
(out/'services.xml').write_text('''<services>
<service type="artery.application.CarlaCaService"><listener port="2001"/></service>
<service type="artery.application.CamUdpExportService"><listener port="2001"/></service>
<service type="artery.application.CarlaPerceptionService"><listener port="2009"/></service>
</services>''')
(out/'services-rsu.xml').write_text('<services><service type="artery.application.RsuCaService"><listener port="2001"/></service></services>')
config='''[General]
network = artery.envmod.World
sim-time-limit = 4s
cmdenv-express-mode = true
cmdenv-interactive = false
print-undisposed = false
result-dir = omnet-results
**.vector-recording = false
**.scalar-recording = true
*.traci.core.version = -1
*.traci.launcher.typename = "PosixLauncher"
*.traci.launcher.sumo = "/repo/results/runtime-audit/deps/sumo/bin/sumo"
*.traci.launcher.sumocfg = "gyrovia.sumocfg"
*.traci.launcher.port = 8813
*.traci.launcher.extraOptions = "--num-clients 2 --step-length 0.05"
*.traci.mapper.vehicleType = "artery.envmod.Car"
**.identityRegistryModule = "idRegistry"
*.withPhysicalEnvironment = false
*.node*.environmentModel.sensors = xml("<sensors/>")
*.node*.middleware.datetime = "2018-03-19 10:00:00"
*.node*.middleware.updateInterval = 0.1s
*.node*.middleware.services = xmldoc("services.xml")
*.node*.middleware.CarlaCaService.maxInterval = 0.1s
*.node*.middleware.CarlaPerceptionService.maxInterval = 0.1s
*.node*.middleware.CarlaPerceptionService.fixedRate = true
*.numRoadSideUnits = 1
*.rsu[0].mobility.initialX = 95m
*.rsu[0].mobility.initialY = 45m
*.rsu[0].mobility.initialZ = 3m
*.rsu[*].middleware.datetime = "2018-03-19 10:00:00"
*.rsu[*].middleware.services = xmldoc("services-rsu.xml")
*.rsu[*].middleware.RsuCaService.reception.result-recording-modes = count
*.rsu[*].middleware.RsuCaService.transmission.result-recording-modes = count
'''
config=config.replace('sim-time-limit = 4s',f'sim-time-limit = {limit:g}s')
if seed is not None:
    config=config.replace('[General]\n',f'[General]\nseed-set = {int(seed)}\n',1)
(out/'diagnostic.ini').write_text(config)
(out/'omnet-results').mkdir(exist_ok=True)
cfg=configparser.ConfigParser(); cfg.read('/artery/build/run-artery.ini')
libraries=['-l/artery/build/extern/libveins.so','-l/artery/extern/inet/out/gcc-release/src/libINET.so',
    '-l/artery/build/src/traci/libtraci.so','-l/artery/build/src/artery/envmod/libartery_envmod.so','-l'+str(core)]
if os.environ.get('EXFMD_A4_F2MD'):
    # Dedicated opt-in: the original diagnostic keeps its A1-only configuration.
    import hashlib
    f2md=pathlib.Path(os.environ['EXFMD_A4_F2MD'])
    manifest=json.loads(f2md.with_name('manifest.json').read_text())
    source_checks={}
    for relative,digest in manifest['source_hashes'].items():
        content=(pathlib.Path('/repo')/relative).read_bytes()
        exact=hashlib.sha256(content).hexdigest()==digest
        lf=hashlib.sha256(content.replace(b'\r\n',b'\n')).hexdigest()==digest
        assert exact or lf, relative
        source_checks[relative]={'expected_sha256':digest,'actual_sha256':hashlib.sha256(content).hexdigest(),'exact':exact,'only_crlf_conversion':not exact and lf}
    (out/'f2md-source-verification.json').write_text(json.dumps(source_checks,indent=2))
    assert hashlib.sha256(f2md.read_bytes()).hexdigest()=='1d18655c07c943b0514d2453d139eb1b004329edcefe09a3bd05193d5557e229'
    (out/'receiver.xml').write_text('<services><service type="artery.application.CarlaCaService"><listener port="2001"/></service><service type="artery.application.F2MD.F2MD_CPService"><listener port="2009"/></service></services>')
    config=(out/'diagnostic.ini').read_text().replace('*.node*.middleware.services = xmldoc("services.xml")',
        '*.node0.middleware.services = xmldoc("services.xml")\n*.node*.middleware.services = xmldoc("receiver.xml")')
    config+='''
**.F2MD_CPService.CP_LOCAL_ATTACKER_PROB = 0
**.F2MD_CPService.CP_LOCAL_ATTACK_TYPE = 0
**.F2MD_CPService.MixCpLocalAttacks = false
**.F2MD_CPService.RandomCpLocalMix = false
**.F2MD_CPService.EnablePC = false
**.F2MD_CPService.MAX_PLAUSIBLE_ACCEL = 3
**.F2MD_CPService.MAX_PLAUSIBLE_DECEL = 4.5
**.F2MD_CPService.MAX_PLAUSIBLE_ANGLE_CHANGE = 90
**.F2MD_CPService.TOLERANCE_EXCEED_SPEED = 3
'''
    (out/'diagnostic.ini').write_text(config)
    for directory in ['output/Log','output/GENUINE/CPM/RX','output/GENUINE/CPM/TX','output/GENUINE/LP','output/ATTACK/CPM/Report']:
        (out/directory).mkdir(parents=True,exist_ok=True)
    os.environ.update(EXFMD_F2MD_RX_ONLY='1',EXFMD_A3_TEMPORAL='1',EXFMD_A3_DIR=str(out/'f2md-events'))
    libraries.insert(0,'-l'+str(f2md))
    os.environ['LD_LIBRARY_PATH']=str(f2md.parent)+':'+os.environ.get('LD_LIBRARY_PATH','')
cmd=['/omnetpp/bin/opp_run','-u','Cmdenv','-n','/artery/src:/artery/extern/veins/src/veins:/artery/extern/inet/src']+list(dict.fromkeys(libraries))+['-f','diagnostic.ini']
os.environ['LD_LIBRARY_PATH']=str(core.parent)+':'+os.environ.get('LD_LIBRARY_PATH','')
print('Diagnostic Gyrovia derivative, not the original highway scenario',flush=True)
process=subprocess.Popen(cmd,cwd=out)
(out/'artery-process.json').write_text(json.dumps({'pid':process.pid,'command':cmd,'core':str(core)},indent=2))
raise SystemExit(process.wait())
