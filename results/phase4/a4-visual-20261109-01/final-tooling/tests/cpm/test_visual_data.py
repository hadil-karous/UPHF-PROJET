import json,pathlib,sys,tempfile,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/'scripts'))
from a4_data import dataset
class VisualDataTests(unittest.TestCase):
    def test_camera_frame_and_actor_ids_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);out=root/'attempt-01';out.mkdir()
            camera={'view':'overview','frame_id':42,'path':'video/overview/frame-00000042.png','carla_time_s':7.5}
            (out/'camera-frames.jsonl').write_text(json.dumps(camera)+'\n')
            state={'frame_id':42,'sumo_time_s':.5,'carla_time_s':7.5,'vehicles':[{'sumo_id':'hero1','carla_id':9,'x':1.,'y':2.,'speed_m_s':3.}]}
            (out/'visual-states.jsonl').write_text(json.dumps(state)+'\n')
            d=dataset(root);self.assertEqual(d['camera_frames'][0]['frame_id'],42)
            self.assertEqual(d['camera_frames'][0]['url'],'/video/overview/42.png')
            self.assertEqual(d['metrics']['vehicles'],1);self.assertEqual(d['positions'][0]['carla_id'],9)
            self.assertEqual(d['metrics']['radio_rx'],0)
    def test_absent_rgb_is_not_a_fabricated_video(self):
        with tempfile.TemporaryDirectory() as tmp:self.assertEqual(dataset(pathlib.Path(tmp))['camera_frames'],[])
if __name__=='__main__':unittest.main()
