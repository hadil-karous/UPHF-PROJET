"""A1/A2 offline checks: saved packets and isolated Python methods only.
No Docker, network, ROS middleware, CARLA, SUMO, or production source writes.
"""
import ast, collections, hashlib, importlib.util, json, math, pathlib, sys, types
ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / 'results/phase1'
checks = []
def check(name, ok, details):
    checks.append({'name': name, 'passed': bool(ok), 'details': details})
def read(rel): return (ROOT / rel).read_text(encoding='utf-8-sig')
def method(rel, cls, name, namespace):
    tree = ast.parse(read(rel))
    node = next(n for c in tree.body if isinstance(c, ast.ClassDef) and c.name == cls for n in c.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), rel, 'exec'), namespace)
    return namespace[name]
summary = {'scope': 'Offline A1/A2; fixed-offset envelope inspection, NOT full ASN.1 decoding', 'python': sys.version, 'runs': {}, 'checks': checks}
for run in ['demo-003', 'run-20261104-193341', 'run-20261105-151425']:
    path = ROOT / 'results/integrated' / run / 'ros-messages.jsonl'
    records = [json.loads(line) for line in path.open(encoding='utf-8')]
    cpms = [r for r in records if r['topic'].endswith('/cpm')]
    perceptions = [json.loads(r['message']['data']) for r in records if r['topic'] == '/carla/hero/perceived_objects']
    objects = [o for p in perceptions for o in p['objects']]
    envelopes = []
    for i, r in enumerate(cpms):
        b = bytes.fromhex(r['message']['hex'])
        assert len(b) == r['message']['bytes']
        assert len(b) >= 50
        e = {'index': i, 'topic': r['topic'], 'packet_bytes': len(b), 'gn_payload_length': int.from_bytes(b[8:10], 'big'), 'btp_destination': int.from_bytes(b[40:42], 'big'), 'btp_info': int.from_bytes(b[42:44], 'big'), 'application_bytes': len(b[44:]), 'its_header_hex': b[44:50].hex(), 'protocolVersion': b[44], 'messageId': b[45], 'stationId': int.from_bytes(b[46:50], 'big'), 'packet_sha256': hashlib.sha256(b).hexdigest()}
        envelopes.append(e)
        if run == 'run-20261105-151425' and i == 0:
            (OUT / 'cpm-first-geonet-btp.bin').write_bytes(b)
            (OUT / 'cpm-first-application.uper').write_bytes(b[44:])
    check(run + ': packet envelopes', len(envelopes) == 38 and all(e['btp_destination'] == 2009 and e['gn_payload_length'] == e['packet_bytes'] - 40 and e['protocolVersion'] == 2 and e['messageId'] == 14 for e in envelopes), {'packets': len(envelopes), 'note': 'Offsets valid for captured unsecured SHB/BTP-B packets only; header is common to both CPM formats.'})
    stats = {'jsonl_sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'cpm_count': len(cpms), 'envelopes': envelopes, 'perception_messages': len(perceptions), 'object_count_histogram': dict(collections.Counter(len(p['objects']) for p in perceptions)), 'objects_total': len(objects), 'field_presence': {k: sum(k in o for o in objects) for k in ['track_id', 'x', 'y', 'z', 'vx', 'vy', 'velocity', 'length', 'width', 'height', 'ax', 'ay', 'obj_type', 'class', 'timestamp', 'sensor_id', 'point_count']}, 'track_ids': sorted(set(o['track_id'] for o in objects)), 'classes': dict(collections.Counter(o.get('class') for o in objects)), 'ranges': {k: [min(o[k] for o in objects), max(o[k] for o in objects)] for k in ['x', 'y', 'z', 'vx', 'vy', 'velocity']}, 'first_nonempty_perception': next(p for p in perceptions if p['objects'])}
    summary['runs'][run] = stats
    check(run + ': actual missing fields', all(not any(k in o for o in objects) for k in ['length', 'width', 'ax', 'ay', 'obj_type', 'timestamp', 'sensor_id']), stats['field_presence'])
# Execute original FusionDetector get_state in isolation, with controlled tracker state.
fusion = 'cosimulation/carla_multi_agent/fusion_detector.py'
state_fn = method(fusion, 'KalmanTracker', 'get_state', {'math': math})
tracker = types.SimpleNamespace(x=[1., 2., 3., -3., 4., 0.], cls='Pedestrian', cls_id=2, id=91, hits=5)
state = state_fn(tracker)
check('actual get_state preserves vector and track id', state['vx'] == -3 and state['vy'] == 4 and state['velocity'] == 5 and state['track_id'] == 91, state)
# Faithful arithmetic models of the inspected C++ assignments, not execution of C++.
modeled = {'input_vx': state['vx'], 'input_vy': state['vy'], 'input_track_id': state['track_id'], 'encoded_xVelocity_cms': max(-16383, min(16383, int(abs(state['velocity']) * 100))), 'encoded_yVelocity_cms': 0, 'assigned_object_id_first_entry': 1, 'class_without_obj_type': 'passengerCar', 'dimensions_without_length_width': 'absent'}
check('C++ arithmetic model exposes velocity/id/class information loss', modeled['encoded_xVelocity_cms'] == 500 and modeled['encoded_yVelocity_cms'] == 0 and modeled['assigned_object_id_first_entry'] != state['track_id'], modeled)
check('C++ time and integer division model', int((10100 - 10000) / 1e3) == 0 and math.trunc(123 / 100) == 1 and math.trunc((50 - 65500) / 1e3) == -65, {'delta_100ms_as_long_seconds': 0, 'positive_123cm_int_division_m': 1, 'wrap_65500_to_50_bad_seconds': -65, 'correct_wrap_seconds': ((50 - 65500) % 65536) / 1000.0, 'note': 'xDistance.value is an integer ASN.1 field; source divides by integer literal 100.'})
# Execute original RAW bridge function with message/publisher stubs; no middleware.
class FakeMessage:
    def __init__(self): self.layout = types.SimpleNamespace(dim=[]); self.data = []
class FakeDimension: pass
class FakePublisher:
    def __init__(self): self.messages = []
    def publish(self, msg): self.messages.append(msg)
pub = FakePublisher()
logger = types.SimpleNamespace(debug=lambda text: None, warn=lambda text: None)
bridge = types.SimpleNamespace(_cpm_pubs={1: pub}, get_logger=lambda: logger)
bridge_path = 'results/audit-support/container-sources/ros/cpm_os_bidge.py'
bridge_fn = method(bridge_path, 'CpmRos2Bridge', '_publish_cpm_raw', {'ByteMultiArray': FakeMessage, 'MultiArrayDimension': FakeDimension})
b = (OUT / 'cpm-first-geonet-btp.bin').read_bytes()
bridge_fn(bridge, b, 1)
check('actual bridge method preserves all bytes with ROS message stubs', len(pub.messages) == 1 and b''.join(pub.messages[0].data) == b, {'bytes': len(b), 'application_decode_performed': False, 'note': 'Tests serialization method only, not UDP or ROS transport.'})
service = read('results/audit-support/container-sources/artery/CarlaPerceptionService.cc')
f2md = read('results/audit-support/container-sources/artery/F2MD/F2MD_CPService.cc')
check('source contract R2 emitter / legacy receiver', 'make_shared<const asn1::r2::Cpm>' in service and 'Asn1PacketVisitor<vanetza::asn1::Cpm>' in f2md and 'Asn1PacketVisitor<vanetza::asn1::r2::Cpm>' not in f2md, {'emitter': 'vanetza::asn1::r2::Cpm', 'F2MD_visitor': 'vanetza::asn1::Cpm', 'note': 'Static contract check, not a runtime decoder rejection test.'})
summary['decoding_availability'] = {'asn1tools': bool(importlib.util.find_spec('asn1tools')), 'pycrate_asn1rt': bool(importlib.util.find_spec('pycrate_asn1rt')), 'docker': 'docker ps failed: dockerDesktopLinuxEngine named pipe absent; engine not started for this task', 'full_r2_decode': 'not performed', 'legacy_decode_of_r2_bytes': 'not performed'}
summary['hashes'] = {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in [fusion, bridge_path, 'results/audit-support/container-sources/artery/CarlaPerceptionService.cc', 'artery-services/CarlaPerceptionService.cc', 'results/audit-support/container-sources/artery/F2MD/F2MD_CPService.cc', 'results/audit-support/container-sources/artery/F2MD/mdFiles/mdChecks/CpmChecks.cc']}
summary['result'] = {'passed': sum(c['passed'] for c in checks), 'failed': sum(not c['passed'] for c in checks)}
(OUT / 'tests_a1_a2.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
print(json.dumps({'result': summary['result'], 'latest': {k:v for k,v in summary['runs']['run-20261105-151425'].items() if k not in ['envelopes']}, 'first_envelope': summary['runs']['run-20261105-151425']['envelopes'][0]}, indent=2, ensure_ascii=False))
if summary['result']['failed']: raise SystemExit(1)
