# Index des modules lus pendant l’audit

Les dépendances et fichiers générés sont regroupés dans inventory.json. Chaque entrée ci-dessous correspond à un fichier source/texte lu.

## README.md

Lignes : 49 ; SHA-256 : `95df6ae38ff0710cdb29e93fdfeafe3638711cc7cb68e0406085861b7e1b2aab`.

Classes : .
Fonctions : .
Imports : .


## README_execution.md

Lignes : 55 ; SHA-256 : `2212677d6ad14c23a98a5e9a5a32f0161e45f5279b4fc45fa298bf810329187c`.

Classes : .
Fonctions : .
Imports : .

- L47 : `ROS requiert les interfaces standard sensor_msgs/nav_msgs/geometry_msgs/std_msgs et les interfaces ETSI etsi_its_cam_msgs et etsi_its_cpm_ts_msgs. Les bridges CAM souscrivent à /its/cam_received. Le générateur CPM publie sur`
- L49 : `Les bridges JSON de perception et les services Artery contiennent encore des chemins /home/syfra/artery_fresh/... ; ils devront partager un volume et des chemins explicitement configurés. Le client PointPillars attend un serveur`

## README_runtime.md

Lignes : 74 ; SHA-256 : `37fd34c6b0b92c8788fa9f3748bfba054239847e0f36181b12589605c1593892`.

Classes : .
Fonctions : .
Imports : .

- L32 : `docker/compose.runtime.yaml gère seulement exfmd-ros et exfmd-artery. CARLA existant est connecté au réseau exfmd-runtime sans remplacement. ROS partage le réseau et l'IPC d'Artery : les services C++ envoient leurs UDP à 127.0.0`
- L42 : `Le scénario original F2MD_Highway_CPM ne démarre pas tel quel : racines NED incorrectes, chemins /home/syfra, ligne INI concaténée, répertoire de résultats manquant et référence à route2 sans définition. Les traces et originaux so`
- L51 : `- FusionDetector suit 2 autres voitures. Le code utilise les identifiants et tags sémantiques CARLA pour regrouper les points, puis un suivi Kalman. Ce résultat n'est pas une inférence PointPillars ; son serveur TCP 9999 est absen`
- L52 : `- CAM décodés reçus par ROS : 37 + 38 + 38 = 113. CPM : 38 paquets bruts reçus sur /simulator/vehicle2/cpm. Ces CPM sont émis par CarlaPerceptionService à partir des objets réellement détectés. Le bridge fourni exporte des octets `
- L55 : `Le créateur de Router attribue les ports RAW par ordre de création : avec la RSU, les slots ne correspondent pas strictement à vehicle1/vehicle2/vehicle3. Le quatrième slot RAW n'est pas écouté par les bridges fournis ; les trois `

## artery-services/CarlaCaService.cc

Lignes : 216 ; SHA-256 : `128ce36f9ba554c9db85544ea515b0806837cfc9498b53290d464f0a18b799e9`.

Classes : .
Fonctions : CarlaCaService::initialize (L35), CarlaCaService::trigger (L51), CarlaCaService::indicate (L60), CarlaCaService::readHeroState (L67), CarlaCaService::sendCam (L79).
Imports : .

- L19 : `#include <sys/socket.h>`
- L46 : `mShmPath = "/dev/shm/agent_" + std::to_string(nodeIdx);`
- L192 : `int udp_port = 9001 + nodeIdx;`

## artery-services/CarlaCaService.h

Lignes : 46 ; SHA-256 : `940ed3088411b6e46880263cf10492bd0fdafcc80c952d072b7d28b6eb98670c`.

Classes : .
Fonctions : initialize (L29), trigger (L30), indicate (L31), readHeroState (L35), sendCam (L36).
Imports : .


## artery-services/CarlaCaService.ned

Lignes : 8 ; SHA-256 : `b6896b0054f634f482efc61458b0575865841f7b3bcd0b2850a13615493dfb75`.

Classes : .
Fonctions : .
Imports : .

- L7 : `string shmPath = default("/dev/shm/hero_state");`

## artery-services/CarlaPerceptionService.cc

Lignes : 245 ; SHA-256 : `fe4a2db545c163a35e85f478c3d5b1bc2aca99f67f4c6203c93f9eaa6a638c42`.

Classes : .
Fonctions : CarlaPerceptionService::initialize (L32), CarlaPerceptionService::trigger (L44), CarlaPerceptionService::indicate (L52), f (L85), file (L99), obj_regex (L105), CarlaPerceptionService::sendCpm (L123).
Imports : .


## artery-services/CarlaPerceptionService.h

Lignes : 46 ; SHA-256 : `aaf2a7822eba70b62ddd0793fc7fd0150df8464aa6d7cdd2919f682f4b9e924a`.

Classes : .
Fonctions : initialize (L26), trigger (L27), indicate (L28), sendCpm (L31).
Imports : .


## artery-services/CarlaPerceptionService.ned

Lignes : 10 ; SHA-256 : `5f8f583a705ec97584f670827b5ea3fbbe1158c62b6ef0cc3c5e3bda7c63a0a1`.

Classes : .
Fonctions : .
Imports : .

- L9 : `string carlaJsonPath = default("/home/syfra/artery_fresh/scenarios/F2MD_Highway_CPM/carla_perceived_objects.json");`

## artery-services/RsuCaService.cc

Lignes : 180 ; SHA-256 : `2f9572ff925badfdf07ee734548f2d776e03c0c9e4e5089632eaca0dfc514c5c`.

Classes : .
Fonctions : RsuCaService::initialize (L30), RsuCaService::trigger (L84), RsuCaService::indicate (L92), RsuCaService::sendCam (L105).
Imports : .


## artery-services/RsuCaService.h

Lignes : 61 ; SHA-256 : `31cdc7e283953a7808adb9d0050054fca6cf155fd34e4ab17cc49061acf947aa`.

Classes : .
Fonctions : initialize (L29), indicate (L30), trigger (L31), sendCam (L45).
Imports : .


## artery-services/RsuCaService.ned

Lignes : 22 ; SHA-256 : `aea7361b5afefd19cfb6b4d24bdc4a284717db616fad7f01bb5afec249d769d9`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/main.py

Lignes : 205 ; SHA-256 : `7e68ae87f15bf123c1868d285ef92c365ec6c6e9f1dbc3c96ab8f597e188ac8e`.

Classes : .
Fonctions : load_config (L37), main (L42), cleanup (L76).
Imports : argparse, carla, carla_multi_agent.vehicle_agent, logging, math, os, rclpy, rclpy.executors, run_synchronization, signal, sumo_integration.carla_simulation, sumo_integration.sumo_simulation, sys, threading, time, yaml.

- L18 : `sys.path.insert(0, '/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo')`
- L19 : `from sumo_integration.carla_simulation import CarlaSimulation`
- L20 : `from sumo_integration.sumo_simulation import SumoSimulation`
- L34 : `'/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/Town04.sumocfg'`
- L177 : `spec.set_transform(carla.Transform(`

## cosimulation/main1.py

Lignes : 194 ; SHA-256 : `e3b1e4feb09c9af01d358a1cfc5eb025ae430ac8e58213ed16ebd788d501518a`.

Classes : .
Fonctions : load_config (L37), main (L42), cleanup (L65).
Imports : argparse, carla, carla_multi_agent.vehicle_agent, logging, math, os, rclpy, rclpy.executors, run_synchronization, signal, sumo_integration.carla_simulation, sumo_integration.sumo_simulation, sys, threading, time, yaml.

- L18 : `sys.path.insert(0, '/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo')`
- L19 : `from sumo_integration.carla_simulation import CarlaSimulation`
- L20 : `from sumo_integration.sumo_simulation import SumoSimulation`
- L34 : `'/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/Town04.sumocfg'`
- L166 : `spec.set_transform(carla.Transform(`

## cosimulation/main_uphf.py

Lignes : 207 ; SHA-256 : `e282fd4f74eccbe875b5d943dbd038485b1621bb9b4047d20ebe574b9fa6c618`.

Classes : .
Fonctions : load_config (L37), main (L42), cleanup (L77).
Imports : argparse, carla, carla_multi_agent.vehicle_agent, logging, math, os, pathlib, rclpy, rclpy.executors, run_synchronization, signal, sumo_integration.carla_simulation, sumo_integration.sumo_simulation, sys, threading, time, yaml.

- L21 : `from sumo_integration.carla_simulation import CarlaSimulation`
- L22 : `from sumo_integration.sumo_simulation import SumoSimulation`
- L178 : `spec.set_transform(carla.Transform(`

## cosimulation/carla_multi_agent/fusion_detector.py

Lignes : 285 ; SHA-256 : `9cb4fe64b0b165a7240dac66edc124183d7dd486d0d1f3e9b9b5f0ab98ca1435`.

Classes : KalmanTracker (L24), FusionDetector (L75).
Fonctions : __init__ (L27), predict (L44), update (L48), get_state (L58), __init__ (L76), _attach (L94), _on_sem_cam (L141), _on_lidar (L148), _fuse_and_track (L159), _get_camera_class (L211), _update_trackers (L238), detect (L277), destroy (L281).
Imports : carla, math, numpy, threading.

- L110 : `cam.listen(self._on_sem_cam)`
- L136 : `lid.listen(self._on_lidar)`

## cosimulation/carla_multi_agent/pointpillar_client.py

Lignes : 26 ; SHA-256 : `dc7451931befd13c6932ad6c0c9c2afca7c4073c5f470b46beeacc6a8e064a12`.

Classes : PointPillarClient (L4).
Fonctions : __init__ (L5), detect (L9).
Imports : json, numpy, socket, struct.

- L5 : `def __init__(self, host='127.0.0.1', port=9999):`
- L15 : `with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:`

## cosimulation/carla_multi_agent/semantic_detector.py

Lignes : 116 ; SHA-256 : `dedbc9165c1ae19594def5c9283e8080804ccf12dcb98dd774286ce5c5f93e1a`.

Classes : SemanticDetector (L21).
Fonctions : __init__ (L22), _attach (L30), _callback (L47), detect (L108), destroy (L113).
Imports : carla, math, numpy, threading.

- L44 : `self._sensor.listen(self._callback)`

## cosimulation/carla_multi_agent/traffic_manager.py

Lignes : 54 ; SHA-256 : `7a073ae6c23beadca05a61bc2701b09d67dd4fc7ab7c31ff236aeed162e67061`.

Classes : TrafficManagerSetup (L7).
Fonctions : __init__ (L8), configure_ego_vehicle (L21), spawn_npc_traffic (L29), destroy (L50).
Imports : carla, logging, random.


## cosimulation/carla_multi_agent/vehicle_agent.py

Lignes : 319 ; SHA-256 : `fb84462b22efabd7fa78873a03913f43139f5ac7dd6f6af3ae230240702bccd0`.

Classes : VehicleAgent (L25).
Fonctions : __init__ (L26), _attach_sensors (L67), _q_put (L101), _header (L108), _timer_camera (L114), _lidar_callback (L130), _run_detection (L156), _lidar_publish_worker (L177), _timer_lidar (L187), _timer_gnss (L209), _timer_imu (L224), update_state (L243), _timer_transform (L260), _timer_odom_status (L277), destroy_agent (L302), _camera_callback (L313).
Imports : carla, carla_multi_agent.fusion_detector, carla_multi_agent.pointpillar_client, geometry_msgs.msg, json, logging, math, nav_msgs.msg, numpy, queue, rclpy.node, rclpy.qos, sensor_msgs.msg, std_msgs.msg, threading.

- L45 : `self._pub_camera = self.create_publisher(Image,        "camera/image_raw", SENSOR_QOS)`
- L46 : `self._pub_lidar  = self.create_publisher(PointCloud2,  "lidar/points",     SENSOR_QOS)`
- L47 : `self._pub_gnss   = self.create_publisher(NavSatFix,    "gnss/fix",         SENSOR_QOS)`
- L48 : `self._pub_imu    = self.create_publisher(Imu,          "imu/data",         SENSOR_QOS)`
- L49 : `self._pub_odom   = self.create_publisher(Odometry,     "odometry",         10)`
- L50 : `self._pub_status = self.create_publisher(TwistStamped, "vehicle_status",   10)`
- L52 : `self._pub_perceived = self.create_publisher(String, "/carla/hero/perceived_objects", 10)`
- L53 : `self._pub_transform = self.create_publisher(TransformStamped, "vehicle_transform", 10)`
- L75 : `s.listen(lambda d: self._camera_callback(d))`
- L87 : `s.listen(self._lidar_callback)`
- L92 : `s.listen(lambda d: self._q_put(self._q_gnss, d))`
- L97 : `s.listen(lambda d: self._q_put(self._q_imu, d))`

## cosimulation/carla_multi_agent/__init__.py

Lignes : 0 ; SHA-256 : `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/configs/gyrovia.yaml

Lignes : 12 ; SHA-256 : `aebc9ff8e36de2da6f28084faa97e16928ed817438dff0fa9bdc53a030fe0df2`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/README.md

Lignes : 78 ; SHA-256 : `955ee9c9de236dd9557d4cd699428c7297391076e7c0fcbd004aafbc07d379a6`.

Classes : .
Fonctions : check (L48).
Imports : .

- L38 : `-    python3.7 synchro_client.py --color-agents --color-cams --num-clients 2 --start-artery --artery-build-path /home/med/artery/build`

## cosimulation/sumo-integration/artery/src/artery/application/CaService.cc

Lignes : 374 ; SHA-256 : `957ee3a134f485c753d88fed74308f2366f29a7fd1e8c2a7c725c6a2a1e0e46f`.

Classes : .
Fonctions : CaService::initialize (L79), CaService::trigger (L110), sendSocketCamToPython (L116), CaService::indicate (L172), CaService::checkTriggeringConditions (L189), CaService::checkHeadingDelta (L214), CaService::checkPositionDelta (L219), CaService::checkSpeedDelta (L224), CaService::sendCam (L229), addLowFrequencyContainer (L341).
Imports : .

- L23 : `#include <sys/socket.h>`

## cosimulation/sumo-integration/artery/src/traci/BasicNodeManager.cc

Lignes : 376 ; SHA-256 : `021c58318ad0d7d62c7c17a68d95f04a1513a7da1d6c71b393f82659033189d7`.

Classes : .
Fonctions : getSpeed (L36), getSpeed (L50), BasicNodeManager::initialize (L71), BasicNodeManager::finish (L86), BasicNodeManager::traciInit (L92), BasicNodeManager::traciStep (L118), BasicNodeManager::traciClose (L127), BasicNodeManager::processVehicles (L134), BasicNodeManager::addVehicle (L188), BasicNodeManager::removeVehicle (L207), BasicNodeManager::updateVehicle (L214), BasicNodeManager::processPersons (L226), BasicNodeManager::addPerson (L249), BasicNodeManager::removePerson (L268), BasicNodeManager::updatePerson (L275), BasicNodeManager::removeNodeModule (L308), BasicNodeManager::getNumberOfNodes (L327).
Imports : .


## cosimulation/sumo-integration/artery/src/traci/Core.cc

Lignes : 115 ; SHA-256 : `9e3c42375d7f815b1d65a65735c1784c4d4d43449deed7ad4f43d590993a5d37`.

Classes : .
Fonctions : Core::initialize (L33), Core::finish (L45), Core::handleMessage (L53), Core::checkVersion (L79), Core::syncTime (L101).
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/arterysim/lte_channel.xml

Lignes : 62 ; SHA-256 : `6b84ae7814b5e37e2a771123b360ace1459dfab2c9f50528f0d0fe0aac216a61`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/arterysim/lte_network.xml

Lignes : 8 ; SHA-256 : `3e46cd2fd8f01d05b7a28640e484f3315e52eab51cabf936c50c8968b49bceec`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/arterysim/services.xml

Lignes : 6 ; SHA-256 : `b8e993966b56142863ab6e79d53cd59a9ab32f5464f22b32717e0b6a974539c6`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/arterysim/sumo-omnetpp-med.ini

Lignes : 189 ; SHA-256 : `a9d381b27209c93a704eec6045d6cb2925b69e3d2e421d4dbf52b5876b992b9d`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/run_synchronization.py

Lignes : 327 ; SHA-256 : `b3ca6d901362c798336c335f8f86277a34cacb1843d4cd9126ebd128a1a34294`.

Classes : SimulationSynchronization (L59).
Fonctions : synchronization_loop (L240), __init__ (L64), tick (L99), close (L218).
Imports : argparse, glob, logging, os, sumo_integration.bridge_helper, sumo_integration.carla_simulation, sumo_integration.constants, sumo_integration.sumo_simulation, sys, time.

- L46 : `# -- sumo integration imports ----------------------------------------------------------------------`
- L49 : `from sumo_integration.bridge_helper import BridgeHelper  # pylint: disable=wrong-import-position`
- L50 : `from sumo_integration.carla_simulation import CarlaSimulation  # pylint: disable=wrong-import-position`
- L51 : `from sumo_integration.constants import INVALID_ACTOR_ID  # pylint: disable=wrong-import-position`
- L52 : `from sumo_integration.sumo_simulation import SumoSimulation  # pylint: disable=wrong-import-position`
- L245 : `args.sumo_port, args.sumo_gui, args.client_order)`
- L286 : `argparser.add_argument('--sumo-port',`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/data/vtypes.json

Lignes : 94 ; SHA-256 : `d8d19dd92758a25c13a36424fdcf6cc053a3f7ada315a0c5edbab0400f4fd2b0`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/carlavtypes.rou.xml

Lignes : 31 ; SHA-256 : `4aa0310f4fd6df79fd406164a7bac7b2a16d17d46b6e3357ff2609c29c2affa7`.

Classes : .
Fonctions : .
Imports : .

- L8 : `<vType id="vehicle.jeep.wrangler_rubicon" length="3.8681068420410156" width="1.906570553779602" height="1.8799999952316284" vClass="passenger"/>`
- L29 : `<vType id="vehicle.nissan.patrol" length="4.519999980926514" width="1.9199999570846558" height="1.8871309757232666" vClass="passenger"/>`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/sumo-omnetpp-artery.ini

Lignes : 190 ; SHA-256 : `bf1a135851cf8aa7576f2e453c1409df58c80eec08b4e6ff25a1af16ab869aa0`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/Town01.sumocfg

Lignes : 13 ; SHA-256 : `e0cf229dc9106cf3ec0f415601dcbfe8807fadb483a9d31ae7db7fa0ec1caefa`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/Town04.sumocfg

Lignes : 13 ; SHA-256 : `0424c1a7e010d86f2db3746453227bac84badbb8d863c6f40696fa54655e076b`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/Town05.sumocfg

Lignes : 13 ; SHA-256 : `48c2c95b3ea0b2d4b35d537b0dd2b8fa21bbe1d8619c57ebaf487b7ae0bf6dbf`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/viewsettings.xml

Lignes : 774 ; SHA-256 : `1eea10a333d9e06c4a873c3b0f3197e0ff67f69c774c397d358f381962b3b382`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/net/Town01.net.xml

Lignes : 812 ; SHA-256 : `8b56543faf721541433c82571773be0317335901462740f843e6dbd7642e8caf`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/net/Town04.net.xml

Lignes : 2107 ; SHA-256 : `97c87e81fb011af1097054baeb7b0a37bf2eeb134555f0e5a8ffb034105d141c`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/net/Town05.net.xml

Lignes : 2373 ; SHA-256 : `bd3d79cfe767f15cb7e8b8a0d9a0aaafe2fdcd566ec0416de86453f310f3be62`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/rou/Town01.rou.xml

Lignes : 303 ; SHA-256 : `c30a4f17434e378f52b56f9e929006f0b032ae87bd57c0eba14389fe277527fa`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/rou/Town04.rou.xml

Lignes : 612 ; SHA-256 : `e3ce7a145a72f6bf500d2a4d981e0af4e5ff6eab413d8f2485cff1a6d6c8ff23`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/rou/Town05.rou.xml

Lignes : 603 ; SHA-256 : `a23d5b6887530bf8334baad541c9a48c66fc3b6ccf37477e2d16daa547ec8943`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/carlavtypes.rou.xml

Lignes : 45 ; SHA-256 : `bd581070a32f3b07f3144caca718843d35988c29c7b83ab8ec52e8780557601f`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/hero.rou.xml

Lignes : 10 ; SHA-256 : `5571dd07d05814c1566ccbb6da25da644bc3cd00cb80d5d9023066ac809812e5`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.net.xml

Lignes : 858 ; SHA-256 : `ba6739838a37244826918f8880fbe9254397c94953971a5b9cbbe60497ba51ce`.

Classes : .
Fonctions : .
Imports : .

- L7 : `<opendrive-files value="/home/syfra/carla_source/carla/Unreal/CarlaUE4/Content/Carla/Maps/uphf_piste/OpenDrive/uphf_piste.xodr"/>`
- L11 : `<output-file value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.net.xml"/>`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.alt.xml

Lignes : 3631 ; SHA-256 : `2606810f2e8160c1ab9a94710822ea25a80fbf0292f3f0fb84b91d842abfb799`.

Classes : .
Fonctions : .
Imports : .

- L7 : `<net-file value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.net.xml"/>`
- L12 : `<output-file value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.xml"/>`
- L13 : `<alternatives-output value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.alt.xml"/>`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.xml

Lignes : 2191 ; SHA-256 : `2078149c8d54ca52a26fb5d0262dc1e072c18793c5be3c986b45e0f08ccf74ed`.

Classes : .
Fonctions : .
Imports : .

- L7 : `<net-file value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.net.xml"/>`
- L12 : `<output-file value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.xml"/>`
- L13 : `<alternatives-output value="/home/syfra/CarlaSumoArtery-CoSimulation/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.rou.alt.xml"/>`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/examples/uphf_piste/uphf_piste.sumocfg

Lignes : 12 ; SHA-256 : `dfadfeb4110624c9294f01b78aa96229ad71614386b431d9af7a7dee5ab0be8f`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/sumo_integration/bridge_helper.py

Lignes : 368 ; SHA-256 : `e4c5424b87f2a40c3e49c3995c01a0cb3b83e537630a3ea79d0ad55bb7d25442`.

Classes : BridgeHelper (L30).
Fonctions : get_carla_transform (L44), get_sumo_transform (L72), _get_recommended_carla_blueprint (L99), get_carla_blueprint (L117), _create_sumo_vtype (L161), get_sumo_vtype (L210), get_carla_lights_state (L227), get_sumo_lights_state (L282), get_carla_traffic_light_state (L333), get_sumo_traffic_light_state (L354).
Imports : carla, json, logging, math, os, random, sumo_simulation, traci.

- L23 : `from .sumo_simulation import SumoSignalState, SumoVehSignal`
- L134 : `logging.error('sumo vtype %s not supported. No vehicle will be spawned in carla',`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/sumo_integration/carla_simulation.py

Lignes : 184 ; SHA-256 : `dda4a052e3bde818e7932fa841d8de7bd912ebfc2f07c227b1c6e35666d072b2`.

Classes : CarlaSimulation (L25).
Fonctions : __init__ (L29), get_actor (L54), get_actor_light_state (L63), traffic_light_ids (L76), get_traffic_light_state (L79), switch_off_traffic_lights (L89), spawn_actor (L100), destroy_actor (L122), synchronize_vehicle (L131), synchronize_traffic_light (L149), tick (L165), close (L178).
Imports : carla, constants, logging.

- L144 : `vehicle.set_transform(transform)`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/sumo_integration/constants.py

Lignes : 15 ; SHA-256 : `da756ed5ae8b808bb30eaaa34c6f8cebb9c7f97bfd86b408a87aa2cccfd39d92`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/sumo_integration/sumo_simulation.py

Lignes : 525 ; SHA-256 : `c8ccb280bdf18e30d7848f8d57e1ab5d50532135a08fa1858f0abcbe2b6dcd2e`.

Classes : SumoSignalState (L35), SumoVehSignal (L50), SumoActorClass (L71), SumoTLLogic (L111), SumoTLManager (L159), SumoSimulation (L309).
Fonctions : _get_sumo_net (L289), __init__ (L115), get_number_signals (L130), get_all_signals (L138), get_all_landmarks (L145), get_associated_signals (L151), __init__ (L164), subscribe (L186), unsubscribe (L199), get_all_signals (L205), get_all_landmarks (L214), get_all_associated_signals (L223), get_state (L233), set_state (L254), switch_off (L262), tick (L270), __init__ (L313), traffic_light_ids (L355), subscribe (L359), unsubscribe (L381), get_net_offset (L387), get_actor (L396), spawn_actor (L420), destroy_actor (L457), get_traffic_light_state (L469), switch_off_traffic_lights (L477), synchronize_vehicle (L483), synchronize_traffic_light (L500), tick (L510), close (L521).
Imports : carla, collections, constants, enum, logging, lxml.etree, os, sumolib, time, traci.

- L22 : `import sumolib  # pylint: disable=import-error`
- L333 : `logging.info('Connection to sumo server. Host: %s Port: %s', host, port)`

## cosimulation/sumo-integration/carla/Co-Simulation/Sumo/sumo_integration/__init__.py

Lignes : 0 ; SHA-256 : `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

Classes : .
Fonctions : .
Imports : .


## cosimulation/sumo-integration/simulation_modules/attacker_module.py

Lignes : 120 ; SHA-256 : `d523dbbfc3de59de0ebf1a4a12bef2092c5f2717a98d67df200257f07b8f1330`.

Classes : Attacker (L10), GhostAheadAttacker (L50), PositionAttacker (L71), RandomOnRoadPositionAttacker (L81), RandomPositionAttacker (L91), RandomOffsetPositionAttacker (L97), ConstantOffsetPositionAttacker (L110).
Fonctions : __init__ (L12), perform_attack (L17), is_ready (L20), kill_ghosts (L25), createGhostVehicle (L32), spawnGhost (L39), perform_attack (L52), computeGhostPositionAndControl (L58), perform_attack (L72), computeNewPositionAndControl (L78), computeNewPositionAndControl (L83), computeNewPositionAndControl (L93), computeNewPositionAndControl (L99), computeNewPositionAndControl (L112).
Imports : carla, matplotlib, numpy.

- L46 : `actor.set_simulate_physics(enabled=False)`

## cosimulation/sumo-integration/simulation_modules/carla_artery_connection.py

Lignes : 216 ; SHA-256 : `544813f91377623e7bf2c6e406ad7236fb963750f3135e7521c3833b9be6c2a1`.

Classes : ArterySynchronization (L24).
Fonctions : __init__ (L26), checkAndConnectclient (L35), is_connected (L47), getCarlaLocation (L50), camToDict (L69), get_ongoing_recv (L153), set_ongoing_recv (L164), recieve_cam_messages (L172), shutdownAndClose (L210).
Imports : ast, carla, errno, logging, numpy, select, socket, sumo_integration.bridge_helper, time, traceback, traci.

- L18 : `from sumo_integration.bridge_helper import BridgeHelper  # pylint: disable=wrong-import-position`
- L28 : `self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)`
- L29 : `self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)`
- L32 : `self.s.listen(5)`
- L212 : `self.s.shutdown(socket.SHUT_RDWR)`

## cosimulation/sumo-integration/simulation_modules/detection_module.py

Lignes : 83 ; SHA-256 : `770a429c9f76bd7aa33a995119e98b06a97786896d2aa071a9e563af0ed31798`.

Classes : Detector (L11), SSC (L20), RLDetector (L55).
Fonctions : __init__ (L13), check (L17), __init__ (L21), ssc_check (L25), check_cam (L32), check (L40), __init__ (L57), check (L65).
Imports : carla, collections, numpy.


## cosimulation/sumo-integration/simulation_modules/painting_module.py

Lignes : 62 ; SHA-256 : `45004a945690f83fdc38f2143cca629315b4b045f508496480af7f582956cb5e`.

Classes : Painter (L12).
Fonctions : __init__ (L14), color_agents (L23), color_communication (L29), colorAttackersAndGhosts (L37), colorVictims (L46), colorDetections (L54).
Imports : carla, sumo_integration.bridge_helper.

- L9 : `from sumo_integration.bridge_helper import BridgeHelper  # pylint: disable=wrong-import-position`

## cosimulation/sumo-integration/simulation_modules/synchro_client.py

Lignes : 288 ; SHA-256 : `c280bd873d562fb204b48ed1658b76881c0fcfd66db83dc483954b9ff5d7cf26`.

Classes : Simulation (L82).
Fonctions : __init__ (L83), run_artery (L120), kill_artery (L129), step (L146), loop (L177), close (L186).
Imports : argparse, attacker_module, carla_artery_connection, detection_module, glob, logging, numpy, os, painting_module, pandas, psutil, run_synchronization, signal, subprocess, sumo_integration.bridge_helper, sumo_integration.carla_simulation, sumo_integration.constants, sumo_integration.sumo_simulation, sumolib, sys, time.

- L51 : `# -- sumo integration imports ----------------------------------------------------------------------`
- L57 : `from sumo_integration.bridge_helper import BridgeHelper  # pylint: disable=wrong-import-position`
- L58 : `from sumo_integration.carla_simulation import CarlaSimulation  # pylint: disable=wrong-import-position`
- L59 : `from sumo_integration.constants import INVALID_ACTOR_ID  # pylint: disable=wrong-import-position`
- L60 : `from sumo_integration.sumo_simulation import SumoSimulation  # pylint: disable=wrong-import-position`
- L90 : `args.sumo_port, args.sumo_gui, args.client_order,args.num_clients)`
- L237 : `argparser.add_argument('--sumo-port',`

## cosimulation/sumo-integration/simulation_modules/__init__.py

Lignes : 0 ; SHA-256 : `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

Classes : .
Fonctions : .
Imports : .


## dashboards/art_dash.py

Lignes : 254 ; SHA-256 : `d485c7389baf820864a069cc1ee2881946a2d574838a2563260702ea1971501c`.

Classes : MapServer (L175), CamListener (L197).
Fonctions : decode_cam_bytes (L28), main (L228), do_GET (L176), log_message (L193), __init__ (L198), _on_cam (L211).
Imports : http.server, json, rclpy, rclpy.executors, rclpy.node, std_msgs.msg, struct, threading.

- L3 : `Souscrit aux topics /simulator/vehicle{n}/cam (ByteMultiArray 85 bytes)`
- L19 : `('/simulator/vehicle1/cam', 'v1', '#3498db'),`
- L20 : `('/simulator/vehicle2/cam', 'v2', '#2ecc71'),`
- L21 : `('/simulator/vehicle3/cam', 'v3', '#f39c12'),`
- L202 : `self.create_subscription(`

## dashboards/dash.py

Lignes : 242 ; SHA-256 : `f31b3389dd7b0f3b2b0d6ec79912c01f5824214e8258d31d165c91418763c555`.

Classes : MapServer (L147), CamListener (L169).
Fonctions : main (L219), do_GET (L148), log_message (L165), __init__ (L170), _discover_and_subscribe (L180), _on_cam (L200).
Imports : etsi_its_cam_msgs.msg, http.server, json, rclpy, rclpy.executors, rclpy.node, subprocess, threading, time.

- L3 : `Découvre automatiquement tous les topics /its/cam/v* et affiche`
- L186 : `if '/its/cam/v' in t]`
- L192 : `self._subs[topic] = self.create_subscription(`

## dashboards/map_dashboard.py

Lignes : 216 ; SHA-256 : `43276b7d4da49dba8bed9a7775888a49c76ea918af33e345d3ab68a743624ab8`.

Classes : MapServer (L141), CamListener (L163).
Fonctions : main (L191), do_GET (L142), log_message (L159), __init__ (L164), _on_cam (L174).
Imports : etsi_its_cam_msgs.msg, http.server, json, rclpy, rclpy.executors, rclpy.node, threading.

- L19 : `('/its/cam_received',    'ghost', '#e74c3c', 'DS7 réel'),`
- L20 : `('/its/cam/v1000000001', 'v1',    '#3498db', 'Véhicule 1'),`
- L21 : `('/its/cam/v1000000002', 'v2',    '#2ecc71', 'Véhicule 2'),`
- L22 : `('/its/cam/v1000000003', 'v3',    '#f39c12', 'Véhicule 3'),`
- L167 : `self.create_subscription(`

## demo/capture_gyrovia.py

Lignes : 72 ; SHA-256 : `15ae312a1f8f395289c2cd62c89614b7ad9674410b1cac1bf1541d27524949ff`.

Classes : .
Fonctions : save_image (L41).
Imports : carla, threading.

- L51 : `camera.listen(save_image)`

## demo/demo_gyrovia.py

Lignes : 70 ; SHA-256 : `2afda016eb2bfde0ae281819a0fed5e9613cdfb759e557efc265c5a8926a9d6b`.

Classes : .
Fonctions : .
Imports : carla, time.


## docker/compose.runtime.yaml

Lignes : 27 ; SHA-256 : `b1c37769f31d1a066a8d64f2c30f126f2dad9890624d807b5252a89f7421b5f5`.

Classes : .
Fonctions : .
Imports : .


## docker/Dockerfile

Lignes : 32 ; SHA-256 : `166bb1a9061d6f9b401d170b1dd001cd28dae64989db4918674dc90bff3ad8b6`.

Classes : .
Fonctions : .
Imports : .


## docker/IMAGE_DOWNLOAD.md

Lignes : 12 ; SHA-256 : `7a8e86d53510644c05fd1f59107186c77d816779d91e27c1a9a9b2882d47417d`.

Classes : .
Fonctions : .
Imports : .


## docker/launch_uphf.sh

Lignes : 47 ; SHA-256 : `b2f8d1a41954fbe00f81e574770a7fe8e19c48d748c437ace5fce7d36d20dd3d`.

Classes : .
Fonctions : .
Imports : .

- L37 : `spectator.set_transform(carla.Transform(`

## docker/README_tuteur.md

Lignes : 48 ; SHA-256 : `ed5cf773c4e86abc0d9a1225097e3b0fa29f8d54cdef013ea256b36896f78dde`.

Classes : .
Fonctions : .
Imports : .


## map-uphf/README.md

Lignes : 30 ; SHA-256 : `819214de9a3db1cac71f838e6fc422636cc6006da7cd87f3e8fa032042b20ccc`.

Classes : .
Fonctions : .
Imports : .


## map-uphf/uphf_piste.rrdata.xml

Lignes : 134 ; SHA-256 : `a079c31f913d203f8f4c05fe8db002054d9ffe455799d0e77b33690b3a3f09d5`.

Classes : .
Fonctions : .
Imports : .


## perception/multi_shm_bridge.py

Lignes : 112 ; SHA-256 : `ac669f25f9b14aef39d33e64177f010d97458ed2e9558c1cfc1fa153c34f5f3c`.

Classes : AgentBridge (L33).
Fonctions : quat_to_yaw (L24), yaw_to_heading (L29), main (L89), __init__ (L34), gnss_cb (L55), imu_cb (L61), status_cb (L69), write (L74), destroy_node (L83).
Imports : geometry_msgs.msg, math, mmap, os, rclpy, rclpy.executors, rclpy.node, rclpy.qos, sensor_msgs.msg, struct, time.

- L3 : `multi_shm_bridge.py — Bridge ROS2 → /dev/shm/agent_N`
- L6 : `Écrit /dev/shm/agent_N (7 doubles : lat, lon, heading, speed, accel, yaw_rate, timestamp)`
- L38 : `shm_path = f'/dev/shm/agent_{agent_index}'`
- L49 : `self.create_subscription(NavSatFix,    f'/{ns}/gnss/fix',       self.gnss_cb,   SENSOR_QOS)`
- L50 : `self.create_subscription(Imu,          f'/{ns}/imu/data',       self.imu_cb,    SENSOR_QOS)`
- L51 : `self.create_subscription(TwistStamped, f'/{ns}/vehicle_status', self.status_cb, 10)`

## perception/perception_shm_bridge.py

Lignes : 60 ; SHA-256 : `94d7e2d0d29908cf6691cda0fe23510f937b2a2cdfd853dc34d1095b54987a52`.

Classes : PerceptionShmBridge (L15).
Fonctions : main (L48), __init__ (L16), on_perceived (L33).
Imports : os, rclpy, rclpy.node, std_msgs.msg.

- L3 : `perception_shm_bridge.py — ROS2 /carla/hero/perceived_objects → /dev/shm/perceived_objects`
- L12 : `SHM_PATH = '/dev/shm/perceived_objects'`
- L23 : `self.create_subscription(`
- L31 : `JSON_PATH = '/home/syfra/artery_fresh/scenarios/F2MD_Highway_CPM/carla_perceived_objects.json'`

## perception/bridges/cambridge4.py

Lignes : 183 ; SHA-256 : `7d59be427a6c589db2f1117f184af6d590cd67e5beff4dc249bdfbacf1afa925`.

Classes : CamBridge (L34).
Fonctions : gps_to_carla (L28), main (L168), __init__ (L35), decode (L76), get_road_z (L93), world_tick (L100), cam_callback (L103), destroy (L155).
Imports : carla, etsi_its_cam_msgs.msg, math, pyproj, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, threading.

- L63 : `self.sub = self.create_subscription(`
- L64 : `CAM, '/its/cam_received', self.cam_callback, 10,`

## perception/bridges/cam_bridge.py

Lignes : 216 ; SHA-256 : `b5ea2f1e056f73c36a2534707ee0d8b7fb80f26fd1033319a3f28ffcd3f20120`.

Classes : CamBridge (L25).
Fonctions : main (L201), __init__ (L26), _preheat_z_cache (L73), get_road_z (L86), decode (L100), world_tick (L113), cam_callback (L117), destroy (L186).
Imports : carla, csv, etsi_its_cam_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, threading, time.

- L22 : `CSV_PATH     = '/home/syfra/workspace/moad_workspace/uphf_trajectory.csv'`
- L60 : `self.sub = self.create_subscription(`
- L61 : `CAM, '/its/cam_received', self.cam_callback, 10,`

## perception/bridges/cam_bridge2.py

Lignes : 204 ; SHA-256 : `7ddd38e1cb9b3222456b0888681f1ecf1196b717d202c355255887c204ebe655`.

Classes : CamBridge (L35).
Fonctions : gps_to_carla (L27), main (L189), __init__ (L36), decode (L78), get_road_z (L103), world_tick (L111), cam_callback (L115), destroy (L175).
Imports : carla, etsi_its_cam_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, threading, time.

- L64 : `self.sub = self.create_subscription(`
- L65 : `CAM, '/its/cam_received', self.cam_callback, 10,`

## perception/bridges/cam_bridge22.py

Lignes : 257 ; SHA-256 : `1eccf29cce23b22e1897ebed811f9d4ce5aa7336c738d85f870e32adfbfc60d7`.

Classes : CamBridge (L38).
Fonctions : gps_to_carla (L31), main (L242), __init__ (L39), decode (L86), get_road_z (L100), world_tick (L107), _write_perceived_objects (L110), cam_callback (L168), destroy (L228).
Imports : carla, etsi_its_cam_msgs.msg, json, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, struct, threading, time.

- L6 : `- Détection objets perçus via API CARLA → /dev/shm/perceived_hero`
- L28 : `SHM_PERCEIVED = '/dev/shm/perceived_hero'`
- L73 : `self.sub = self.create_subscription(`
- L74 : `CAM, '/its/cam_received', self.cam_callback, 10,`

## perception/bridges/cam_bridge3.py

Lignes : 234 ; SHA-256 : `7431ebd011da1f23a686960f4d4eb60fb0c75c0e02b4b6a24a6feaf855fb9504`.

Classes : CamBridge (L34).
Fonctions : gps_to_carla (L27), main (L219), __init__ (L35), get_road_z (L77), decode (L91), cam_callback (L109), interp_tick (L153), destroy (L210).
Imports : carla, etsi_its_cam_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, threading.

- L3 : `- Souscrit à /its/cam_received (vrais CAMs du cube C-ITS)`
- L5 : `- set_transform() interpolé à 20Hz → suit fidèlement la trajectoire réelle`
- L6 : `- set_simulate_physics(True) → LiDAR, caméras, collisions actifs`
- L64 : `self.sub = self.create_subscription(`
- L65 : `CAM, '/its/cam_received', self.cam_callback, 10,`
- L123 : `actor.set_simulate_physics(True)`
- L179 : `# set_transform → position exacte`
- L180 : `actor.set_transform(carla.Transform(`

## perception/bridges/cam_bridge4.py

Lignes : 246 ; SHA-256 : `98c54408f841c5aafe025635b74bcd87e2b78d172a4921861bf9516e38341c84`.

Classes : CamBridgeHybrid (L37).
Fonctions : gps_to_carla (L29), main (L231), __init__ (L38), get_road_z (L81), decode (L97), cam_callback (L115), world_tick (L162), destroy (L213).
Imports : carla, etsi_its_cam_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, threading.

- L70 : `self.sub = self.create_subscription(`
- L71 : `CAM, '/its/cam_received', self.cam_callback, 10,`
- L132 : `actor.set_simulate_physics(True)`
- L194 : `actor.set_transform(carla.Transform(`

## perception/bridges/cam_generator2.py

Lignes : 223 ; SHA-256 : `a1e8826b151786a82edc4fc4594e26a34c99bc638323307aafdfe4a7e8c23b0c`.

Classes : CamGeneratorV2 (L47).
Fonctions : quaternion_to_yaw (L34), main (L208), __init__ (L48), _on_gnss (L92), _on_imu (L114), _publish_cam (L129).
Imports : etsi_its_cam_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, sensor_msgs.msg.

- L4 : `et génère des CAMs ETSI conformes à 10 Hz sur /its/cam/1000000001.`
- L22 : `CAM_TOPIC   = f'/its/cam/v{STATION_ID}'`
- L68 : `self.cam_pub = self.create_publisher(`
- L72 : `self.create_subscription(`
- L77 : `self.create_subscription(`

## perception/cpm/cpm-generator.py

Lignes : 267 ; SHA-256 : `b193e666725e80221a7f7d3379d67a24f4ec13bb4a9a03bb3fa3f4ca3a93a207`.

Classes : DetectorAgent (L62), MultiCpmGenerator (L214).
Fonctions : carla_to_gps (L39), get_relative_position (L46), get_relative_velocity (L54), main (L252), __init__ (L63), find_actor (L77), detect_and_publish (L88), _build_perceived_object (L179), __init__ (L215), _tick (L236).
Imports : carla, etsi_its_cpm_ts_msgs.msg, math, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node.

- L6 : `Topics : /its/cpm/v1000000001 / v1000000002 / v1000000003`
- L69 : `self.cpm_pub = node.create_publisher(`
- L71 : `f'/its/cpm/v{station_id}', 10)`
- L75 : `f'→ /its/cpm/v{station_id}')`

## perception/cpm/cpm_bridge.py

Lignes : 133 ; SHA-256 : `1fdbd5952a9855b2e59542a3fda1b3f5435cc2ff93908ba468f00b11894dd4dc`.

Classes : .
Fonctions : gps_to_carla (L17), get_object_absolute_position (L23), validate_and_snap (L41).
Imports : carla, json, math, time.

- L15 : `CPM_PATH = '/home/syfra/artery_fresh/scenarios/F2MD_Highway_CPM/carla_received_cpm.json'`
- L125 : `perceived_vehicles[obj_id].set_transform(t)`

## perception/cpm/simulate_real_cpm.py

Lignes : 97 ; SHA-256 : `ccb5b6465949a286c222ebf78e2dd63f121a222504250b0bbb13d2fc06f28510`.

Classes : .
Fonctions : gps_to_carla (L20), carla_to_gps (L26).
Imports : carla, json, math, os, time.

- L18 : `CPM_OUTPUT = '/home/syfra/artery_fresh/scenarios/F2MD_Highway_CPM/carla_received_cpm.json'`

## real-vehicle/artery_ros_bridge.py

Lignes : 184 ; SHA-256 : `33ac267c88449f3f6c295bf08fd02494727c2641ad3359c171f184e5182c6fbb`.

Classes : ArteryRos2Bridge (L32).
Fonctions : main (L166), __init__ (L33), _get_cam_publisher (L57), _udp_json_listener (L66), _udp_raw_listener (L83), _publish_cam (L96), _publish_raw (L146).
Imports : etsi_its_cam_msgs.msg, json, math, rclpy, rclpy.executors, rclpy.node, socket, std_msgs.msg, threading, traceback.

- L4 : `- ports 9001/9002/9003 : données JSON → etsi_its_cam_msgs/CAM`
- L5 : `- ports 9301/9302/9303 : bytes bruts GeoNet+BTP+CAM → std_msgs/ByteMultiArray`
- L8 : `- /its/cam/v{station_id}           → etsi_its_cam_msgs/CAM`
- L9 : `- /simulator/vehicle{idx}/cam      → std_msgs/ByteMultiArray (GeoNet+BTP+CAM encodé)`
- L23 : `UDP_JSON_PORTS = [9001, 9002, 9003]`
- L26 : `UDP_RAW_PORTS  = [9301, 9302, 9303]`
- L41 : `topic = f'/simulator/vehicle{idx + 1}/cam'`
- L42 : `self._raw_pubs[idx] = self.create_publisher(ByteMultiArray, topic, 10)`
- L60 : `topic = f'/its/cam/v{station_id}'`
- L61 : `self._cam_pubs[station_id] = self.create_publisher(CAM, topic, 10)`
- L67 : `sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)`
- L68 : `sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)`
- L84 : `sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)`
- L85 : `sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)`

## real-vehicle/art_spawn.py

Lignes : 288 ; SHA-256 : `b827b6072104bb52cac821cacf664edfecdb119177de7e0557cf33b6df024c81`.

Classes : VehicleAgent (L42), MultiVehicleSpawner (L223).
Fonctions : carla_to_gps (L24), main (L273), __init__ (L43), write_shm (L77), spawn (L87), _attach_gnss (L108), _on_gnss (L117), publish_imu (L171), destroy (L207), __init__ (L224), _publish_all_imu (L262), destroy (L267).
Imports : carla, math, os, pyproj, random, rclpy, rclpy.callback_groups, rclpy.executors, rclpy.node, sensor_msgs.msg, struct, time.

- L5 : `Ecrit les positions dans /dev/shm/agent_{idx} pour CarlaCaService Artery.`
- L63 : `self._shm_path = f'/dev/shm/agent_{idx - 1}'`
- L72 : `self.gnss_pub = node.create_publisher(NavSatFix, f'/vehicle{idx}/gnss', 10)`
- L73 : `self.imu_pub  = node.create_publisher(Imu,       f'/vehicle{idx}/imu',  10)`
- L115 : `self.gnss_sensor.listen(self._on_gnss)`

## real-vehicle/fake_cam_publisher.py

Lignes : 121 ; SHA-256 : `4d010ef14fafe64b190e3f74a717125958fbcc4aaa86f752e5e40d40a4359e3c`.

Classes : FakeCamPublisher (L14).
Fonctions : main (L113), __init__ (L15), publish_cam (L48).
Imports : csv, etsi_its_cam_msgs.msg, math, rclpy, rclpy.node.

- L17 : `self.pub = self.create_publisher(CAM, '/its/cam_received', 10)`
- L20 : `with open('/home/syfra/workspace/moad_workspace/uphf_trajectory.csv') as f:`

## real-vehicle/gnss_to_shm.py

Lignes : 145 ; SHA-256 : `53dbf4e893c122b605f878721274b2e4ae4095161bd3bcd7c3d9b9ea1dd55eae`.

Classes : GnssToShm (L22).
Fonctions : main (L127), __init__ (L23), _on_gnss (L65), _on_imu (L94), _write_shm (L112).
Imports : math, rclpy, rclpy.executors, rclpy.node, sensor_msgs.msg, struct, time.

- L4 : `et écrit les données dans /dev/shm/agent_{n-1} pour CarlaCaService Artery.`
- L36 : `shm_path = f'/dev/shm/agent_{idx - 1}'`
- L47 : `self.create_subscription(`
- L56 : `self.create_subscription(`
- L114 : `shm_path = f'/dev/shm/agent_{idx - 1}'`

## real-vehicle/README.md

Lignes : 23 ; SHA-256 : `d6b054c436111b395593f1b4f033d1abca052154a7aa6aec609222ea3cd0e1bf`.

Classes : .
Fonctions : .
Imports : .

- L8 : `- gnss_to_shm.py : pont GNSS CARLA -> memoire partagee (/dev/shm)`

## real-vehicle/replay_trajectory.py

Lignes : 52 ; SHA-256 : `92d83a13f361810d2f402f9281d018af4f7e1f30b1b956c1c2f269bb7621ab2f`.

Classes : .
Fonctions : .
Imports : carla, csv, math, time.

- L8 : `with open('/home/syfra/workspace/moad_workspace/uphf_trajectory.csv') as f:`
- L40 : `vehicle.set_transform(carla.Transform(`
- L43 : `spectator.set_transform(carla.Transform(`

## real-vehicle/c-its/192.168.0-metadata.json

Lignes : 534 ; SHA-256 : `393f8c7c23ba166f8313e55816818fe3e77d9aade67048e769f0b5f640ca7897`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/central_server.py

Lignes : 276 ; SHA-256 : `d9fa5cf2829d601d21c6f9e348f6801093b7e0594beca84a657f0893a6a1c61a`.

Classes : PoimStore (L20), CamStore (L55), WebSocketHub (L109).
Fonctions : create_app (L147), main (L253), __init__ (L21), _now (L26), ingest_snapshot (L29), snapshot (L49), __init__ (L56), _now (L61), _record_key (L65), ingest_snapshot (L74), prune_stale (L90), snapshot (L103), __init__ (L110), set_loop (L115), connect (L118), disconnect (L123), broadcast (L127), broadcast_threadsafe (L141), _broadcast_cam_state_if_changed (L155), _cleanup_loop (L159), _on_startup (L166), _on_shutdown (L174), cam_state (L183), cam_ingest (L187), ws_cam (L195), ws_ingest (L207), ws_ingest_poim (L223), ws_poim (L239).
Imports : argparse, asyncio, fastapi, json, threading, time, typing, uvicorn.

- L119 : `await websocket.accept()`
- L197 : `await websocket.send_json(cam_store.snapshot())`
- L200 : `_ = await websocket.receive_text()`
- L208 : `await websocket.accept()`
- L211 : `data = await websocket.receive_text()`
- L224 : `await websocket.accept()`
- L227 : `data = await websocket.receive_text()`
- L241 : `await websocket.send_json(poim_store.snapshot())`
- L244 : `_ = await websocket.receive_text()`

## real-vehicle/c-its/fastrtps.xml

Lignes : 20 ; SHA-256 : `a20fc81cbc333a3f7ac95091fdcd68ad414aa5b7606b036f94ce6d43ca55d794`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/run_cits_stack.sh

Lignes : 347 ; SHA-256 : `e32a7d073924095c7b9686b1d97c61cc6d466c112bc974dabbbe40435602a9f2`.

Classes : .
Fonctions : .
Imports : .

- L206 : `CONTAINER_WORKSPACE_DIR="/home/cube/cube-its"`

## real-vehicle/c-its/test.py

Lignes : 240 ; SHA-256 : `db0a2bf2fbd171b052b7326f056a0aa90051fad5a79012c747be1b344a550d2a`.

Classes : .
Fonctions : _url (L62), _ok (L70), _fail (L74), _info (L78), test_ingest (L84), test_consume (L103), test_roundtrip (L131), main (L196).
Imports : argparse, asyncio, json, sys, time, websockets, websockets.asyncio.client.


## real-vehicle/c-its/test2.py

Lignes : 334 ; SHA-256 : `0f76dc458f4236b5a144bc3d0a4ededb6bdc29fe595abf370f2200e1a0f945e4`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/package.xml

Lignes : 20 ; SHA-256 : `92483bacb5efce49cbb7f51e09f632f0248e03615ee5e8ca8d27b88a4e029983`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/README.md

Lignes : 76 ; SHA-256 : `753fbbb24eaa5a326acf11c52b305bfd2913c02de9139b1a177e62d67af3e002`.

Classes : .
Fonctions : .
Imports : .

- L9 : `- /its/cam_received (CAM) → updates stations`
- L11 : `- /its/cpm (CPM) → updates perceived_objects`

## real-vehicle/c-its/v2x_apps/setup.cfg

Lignes : 4 ; SHA-256 : `de8cb5375340057f14122229c6e0fa6cf107243d60b4372ae496c38c1269c940`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/setup.py

Lignes : 60 ; SHA-256 : `7f5ee182f8463495429dc8df9d401540f20a381b540ec7cd7754059c12ea2fc1`.

Classes : .
Fonctions : _recursive_data_files (L11).
Imports : glob, os, pathlib, setuptools.


## real-vehicle/c-its/v2x_apps/c2c/stationary_vehicle_trigger.py

Lignes : 108 ; SHA-256 : `db23f38c93219a5294f7c0db96f610e70b475629cb0f850431bcb6a9e7f17b65`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/c2c/__init__.py

Lignes : 0 ; SHA-256 : `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/v2x_apps/btp_listener.py

Lignes : 34 ; SHA-256 : `c1dc804b914cf4b405b07e716330889c19c4577fa08a96f19fda39fc7728c364`.

Classes : BtpListener (L7).
Fonctions : main (L25), __init__ (L12), listener_callback (L19).
Imports : rclpy, rclpy.node, vanetza_msgs.msg.

- L15 : `self.subscription = self.create_subscription(`

## real-vehicle/c-its/v2x_apps/v2x_apps/btp_sender.py

Lignes : 60 ; SHA-256 : `6fc72a8f4d388a69857cbc954feb9e2c6e2958065f03c156044f8d4a69ca6655`.

Classes : BtpSender (L8).
Fonctions : main (L51), __init__ (L13), trigger (L21), request_transmission (L26), request_completed (L35).
Imports : rclpy, rclpy.node, vanetza_msgs.msg, vanetza_msgs.srv.


## real-vehicle/c-its/v2x_apps/v2x_apps/cam_listener.py

Lignes : 30 ; SHA-256 : `3797590edb077e474365a0c52b3c42cdd5a30c57564524be370ba2c03e8ffcf9`.

Classes : CamListener (L7).
Fonctions : main (L21), __init__ (L8), listener_callback (L17).
Imports : etsi_its_cam_msgs.msg, rclpy, rclpy.node.

- L11 : `self.subscription = self.create_subscription(`
- L13 : `'/its/cam_received',`

## real-vehicle/c-its/v2x_apps/v2x_apps/cam_provider_simulator_centralServer.py

Lignes : 618 ; SHA-256 : `28834794f52bdceb9b8c70ab4897006a384ecaccbe9042647bc299cb713ee56f`.

Classes : CamStore (L232), SnapshotForwarder (L264), CamProviderSimulatorCentralServer (L326).
Fonctions : _safe_nested_attr (L179), _extract_first (L188), _to_float_or_none (L196), _to_str_or_none (L205), _scaled_coord_to_decimal (L212), _etsi_heading_to_degrees (L220), _etsi_speed_to_mps (L226), main (L605), __init__ (L233), _now (L238), upsert (L241), prune_stale (L245), snapshot (L258), __init__ (L265), start (L274), stop (L278), publish_snapshot (L285), _wait_for_payload (L291), _run_sender (L303), _thread_main (L322), __init__ (L327), _load_patterns (L371), _subscribe_configured_topics (L380), _create_test_publishers (L385), _should_track_topic (L391), _discover_topics (L399), _subscribe_topic (L404), _extract_vehicle_id (L414), _clamp (L421), _to_cam_latitude (L425), _to_cam_longitude (L429), _bearing_deg (L433), _distance_m (L442), _build_test_cam_message (L452), _publish_test_cam_topics (L501), _extract_cam_record (L519), _publish_state (L585), _on_cam (L588), _on_cleanup_timer (L596), destroy_node (L600).
Imports : asyncio, etsi_its_cam_msgs.msg, json, math, rclpy, rclpy.node, re, threading, time, typing, websockets.

- L336 : `self.declare_parameter('input_topics', ['/its/cam_received'])`
- L387 : `self._test_publishers[topic] = self.create_publisher(CAM, topic, 10)`
- L411 : `self._cam_subscriptions[topic_name] = self.create_subscription(CAM, topic_name, callback, 10)`

## real-vehicle/c-its/v2x_apps/v2x_apps/cam_provider_static_path.py

Lignes : 122 ; SHA-256 : `fa74d0315454ef2c7567f8bf76cb01386fc7a603cdb8387a9bdbc372e6a02b7c`.

Classes : CamProviderStaticPath (L12).
Fonctions : main (L113), __init__ (L13), _clamp (L34), _to_cam_latitude (L38), _to_cam_longitude (L42), _bearing_deg (L46), _distance_m (L55), _generate_cam (L65), publish (L100).
Imports : etsi_its_cam_msgs.msg, math, rclpy, rclpy.node, typing.

- L17 : `self.cam_publisher = self.create_publisher(cam_msg.CAM, '/its/cam_provided', 1)`

## real-vehicle/c-its/v2x_apps/v2x_apps/cpm_bridge.py

Lignes : 77 ; SHA-256 : `81316b1127efdb0b1a6847709ebc286f569b89abb04fcf2eb44d7812eb89017d`.

Classes : LidarObjectDetector (L8).
Fonctions : main (L70), __init__ (L9), lidar_callback (L25).
Imports : numpy, rclpy, rclpy.node, sensor_msgs.msg, sensor_msgs_py, visualization_msgs.msg.

- L13 : `self.subscription = self.create_subscription(`
- L15 : `'/perception/lidar_object_detection/points_detected',`
- L20 : `self.publisher = self.create_publisher(`
- L22 : `'/perception/detected_objects_markers',`

## real-vehicle/c-its/v2x_apps/v2x_apps/cpm_listener.py

Lignes : 97 ; SHA-256 : `66d32c6c33b6eb3ad79137c26c205166350b99e368262cae0f749151af8f2d35`.

Classes : CpmListener (L7).
Fonctions : main (L88), __init__ (L8), _deg_from_1e7 (L19), _meters_from_cm (L23), _meters_from_dm (L27), listener_callback (L30).
Imports : etsi_its_cpm_ts_msgs.msg, rclpy, rclpy.node.

- L11 : `self.subscription = self.create_subscription(`
- L13 : `'/its/cpm_received',`

## real-vehicle/c-its/v2x_apps/v2x_apps/cpm_provider.py

Lignes : 179 ; SHA-256 : `0afc3309d37d3aa852c1de3f282b110b3c33f9cc9322d442f5fc89e19124ba7c`.

Classes : CpmValue (L11), CpmLatitudeValue (L38), CpmLongitudeValue (L43), CpmSemiAxisLengthValue (L48), CpmAltitudeValue (L53), CpmProvider (L59).
Fonctions : main (L167), __init__ (L13), range (L21), get (L27), __init__ (L39), __init__ (L44), __init__ (L49), __init__ (L54), __init__ (L60), position_update (L81), marker_callback (L84), get_reference_position (L89), generate_perceived_object_cpm (L102), publish (L158).
Imports : etsi_its_cpm_ts_msgs.msg, math, rclpy, rclpy.node, typing, vanetza_msgs.msg, visualization_msgs.msg.

- L66 : `self.pos_vector_subscription = self.create_subscription(`
- L67 : `PositionVector, '/its/position_vector', self.position_update, 1)`
- L71 : `self.marker_subscription = self.create_subscription(`
- L72 : `MarkerArray, '/perception/detected_objects_markers', self.marker_callback, 10)`
- L75 : `self.cpm_publisher = self.create_publisher(`
- L76 : `cpm_msg.CollectivePerceptionMessage, '/its/cpm_provided', 1)`

## real-vehicle/c-its/v2x_apps/v2x_apps/denm_node.py

Lignes : 177 ; SHA-256 : `fd1e5cfbf3fff04a3be99e19bbb6d246a7a196d865846186dc8ec0eb799902f3`.

Classes : DenmNode (L10).
Fonctions : main (L168), __init__ (L11), receive_callback (L35), position_update (L49), request_completed (L53), transmit (L69), generate_denm (L77), get_reference_position (L93), send_request (L147).
Imports : cube_den_msgs.srv, etsi_its_denm_msgs.msg, math, rclpy, rclpy.node, vanetza_msgs.msg.

- L17 : `self.pos_vector_subscription = self.create_subscription(`
- L18 : `PositionVector, '/its/position_vector', self.position_update, 1`
- L22 : `self.receive_subscription = self.create_subscription(`
- L23 : `denm_msg.DENM, '/its/denm_received', self.receive_callback, 1`
- L29 : `self.client = self.create_client(Transmission, '/its/den_request')`

## real-vehicle/c-its/v2x_apps/v2x_apps/ldm_server.py

Lignes : 762 ; SHA-256 : `5d7b551b119343f627aca0e73d45fb162067d7b936901b54debbdb28a8655141`.

Classes : LdmStore (L95), WebSocketHub (L494), LdmServer (L532).
Fonctions : _scaled_coord_to_decimal (L33), _to_float_or_none (L42), _to_str_or_none (L51), _safe_nested_attr (L58), _extract_first (L67), _heading_to_degrees (L75), _etsi_heading_to_degrees (L83), _etsi_speed_to_mps (L89), main (L749), __init__ (L96), _now (L105), _copy_for_wire (L109), update_ego_from_position_vector (L116), update_channel_metrics (L145), update_station_from_cam (L154), update_station_from_central_record (L220), update_from_cpm (L246), update_poi_from_json (L316), prune_stale (L383), snapshot (L397), geojson (L418), __init__ (L495), set_loop (L500), connect (L503), disconnect (L508), broadcast (L512), broadcast_threadsafe (L526), __init__ (L533), _configure_routes (L575), _resolve_www_directory (L613), _start_web_server (L633), _start_central_cam_listener_if_enabled (L642), _run_central_cam_listener (L652), _central_cam_listener_loop (L655), _on_central_cam_message (L680), _broadcast_snapshot (L699), _on_cam (L702), _on_cpm (L706), _on_position_vector (L710), _on_poim_object (L714), _on_channel_metrics (L724), _on_cleanup_timer (L734), destroy_node (L738), _on_app_startup (L577), ldm_geojson (L593), ldm_state (L597), ws_ldm (L601), _prefer_dist (L614), root (L585), map_html (L589).
Imports : ament_index_python.packages, asyncio, etsi_its_cam_msgs.msg, etsi_its_cpm_ts_msgs.msg, fastapi, fastapi.responses, fastapi.staticfiles, json, math, os, rclpy, rclpy.node, std_msgs.msg, threading, time, typing, uvicorn, vanetza_msgs.msg, websockets.

- L504 : `await websocket.accept()`
- L541 : `self.declare_parameter('cam_topic', '/its/cam_received')`
- L542 : `self.declare_parameter('cpm_topic', '/its/cpm')`
- L547 : `self.declare_parameter('position_vector_topic', '/its/position_vector')`
- L553 : `self.create_subscription(CAM, self.get_parameter('cam_topic').value, self._on_cam, 10)`
- L554 : `self.create_subscription(cpm_msg.CollectivePerceptionMessage, self.get_parameter('cpm_topic').value, self._on_cpm, 10)`
- L555 : `self.create_subscription(String, self.get_parameter('poim_outgoing_topic').value, self._on_poim_object, 10)`
- L556 : `self.create_subscription(String, self.get_parameter('poim_incoming_topic').value, self._on_poim_object, 10)`
- L557 : `self.create_subscription(String, self.get_parameter('poim_decoded_topic').value, self._on_poim_object, 10)`
- L558 : `self.create_subscription(String, self.get_parameter('channel_metrics_topic').value, self._on_channel_metrics, 10)`
- L559 : `self.create_subscription(PositionVector, self.get_parameter('position_vector_topic').value, self._on_position_vector, 1)`
- L603 : `await websocket.send_json(self._store.snapshot())`
- L607 : `_ = await websocket.receive_text()`
- L668 : `message = await asyncio.wait_for(websocket.recv(), timeout=_CENTRAL_RECV_TIMEOUT_SECONDS)`

## real-vehicle/c-its/v2x_apps/v2x_apps/poim_listener.py

Lignes : 148 ; SHA-256 : `5c55f098cd5b5b15486d90b74111394a97ce0c2ca245fec3bbe139121d0b93ff`.

Classes : PoimListener (L40).
Fonctions : main (L135), __init__ (L41), _on_btp (L78).
Imports : ament_index_python.packages, asn1tools, json, os, rclpy, rclpy.node, std_msgs.msg, typing, vanetza_msgs.msg.

- L60 : `self._decoded_publisher = self.create_publisher(`
- L65 : `self._incoming_object_publisher = self.create_publisher(`
- L71 : `self.create_subscription(`

## real-vehicle/c-its/v2x_apps/v2x_apps/poim_listenerV2.py

Lignes : 148 ; SHA-256 : `5c55f098cd5b5b15486d90b74111394a97ce0c2ca245fec3bbe139121d0b93ff`.

Classes : PoimListener (L40).
Fonctions : main (L135), __init__ (L41), _on_btp (L78).
Imports : ament_index_python.packages, asn1tools, json, os, rclpy, rclpy.node, std_msgs.msg, typing, vanetza_msgs.msg.

- L60 : `self._decoded_publisher = self.create_publisher(`
- L65 : `self._incoming_object_publisher = self.create_publisher(`
- L71 : `self.create_subscription(`

## real-vehicle/c-its/v2x_apps/v2x_apps/poim_provider.py

Lignes : 279 ; SHA-256 : `10a0a8254c845e2833503ace9d7fcc39532c2e508a9ef444de99db3a8783bb66`.

Classes : PoimProvider (L85).
Fonctions : main (L266), __init__ (L87), _on_avail (L134), _on_occ (L138), _simulate_occupied_spots (L143), _on_timer (L150), _send_btp (L247).
Imports : ament_index_python.packages, asn1tools, json, math, os, rclpy, rclpy.node, std_msgs.msg, time, vanetza_msgs.srv.

- L118 : `self.create_subscription(Int32, '/parking/spaces_available', self._on_avail, 10)`
- L119 : `self.create_subscription(Int32, '/parking/spaces_occupied',  self._on_occ,   10)`
- L123 : `self._poim_object_publisher = self.create_publisher(`

## real-vehicle/c-its/v2x_apps/v2x_apps/vam_provider.py

Lignes : 132 ; SHA-256 : `3c40dee6b17c87eccacbd8f96bd4ff0b87035c0163c8e6a86044288834f45eff`.

Classes : VamValue (L9), VamLatitudeValue (L36), VamLongitudeValue (L42), VamSemiAxisLengthValue (L48), VamAltitudeValue (L54), VamProvider (L60).
Fonctions : main (L123), __init__ (L11), range (L19), get (L25), __init__ (L37), __init__ (L43), __init__ (L49), __init__ (L55), __init__ (L61), position_update (L76), get_reference_position (L80), generate_vam (L94), publish (L115).
Imports : etsi_its_vam_ts_msgs.msg, math, rclpy, rclpy.node, typing, vanetza_msgs.msg.

- L67 : `self.pos_vector_subscription = self.create_subscription(`
- L68 : `PositionVector, '/its/position_vector', self.position_update, 1)`
- L71 : `self.vam_publisher = self.create_publisher(vam_msg.VAM, '/its/vam_provided', 1)`

## real-vehicle/c-its/v2x_apps/v2x_apps/__init__.py

Lignes : 0 ; SHA-256 : `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/eslint.config.js

Lignes : 21 ; SHA-256 : `9f9b44b8e55768eaf86e417b96919510b12055d87806e0e2f0703c5a0eb64817`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/index.html

Lignes : 12 ; SHA-256 : `3291dd1286994c17f45e422f5f14d359641f7f3f7b95c928bf2fbee8b2e0be1a`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/map.html

Lignes : 12 ; SHA-256 : `3291dd1286994c17f45e422f5f14d359641f7f3f7b95c928bf2fbee8b2e0be1a`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/package-lock.json

Lignes : 3400 ; SHA-256 : `d90f56aa2804f40d9c36a0fea4d849b4520bc5ce330212e6d08b8ac206ade39b`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/package.json

Lignes : 33 ; SHA-256 : `52183dbfc1782a8820b0f7d4c057f741da1265bc442368a47ebc42c015317f9f`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/postcss.config.js

Lignes : 6 ; SHA-256 : `374f669f08b18e67d0a7264fa45b71228017e604fe7f6db8a5c1bd5ba27e5c98`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/README.md

Lignes : 74 ; SHA-256 : `cf3e31a9abbf5bb1694db1c7931948edf73678822cc6ed6300d5a7ec6f2a81cf`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/tailwind.config.js

Lignes : 8 ; SHA-256 : `600c523e0f778dec00a699c98e692a52c3cb808365426d5c895893bd4feb59c9`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/vite.config.js

Lignes : 15 ; SHA-256 : `921769733467537ceef419209b71e5f12a433809a72d7aca8009df9b9db60668`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/App.jsx

Lignes : 15 ; SHA-256 : `a3eabdfde0f23661f30ceefd99a3ef18488b7943934a7b501917289ec5155902`.

Classes : .
Fonctions : App (L5).
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/index.css

Lignes : 26 ; SHA-256 : `b3cbae65b2e5857d88e36675051302bc53244f359d73f9562ef6f3d982801d88`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/main.jsx

Lignes : 14 ; SHA-256 : `fe8991e8cc6c4207310ca51b63996854690dbd0f6d94ab633cc308331b590d54`.

Classes : .
Fonctions : .
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/components/ChannelMetricsPage.jsx

Lignes : 136 ; SHA-256 : `3bca3d69412c7c19aabc9a6babae9863cbe6238bf006e1cb83c562cf39a95ce1`.

Classes : .
Fonctions : formatNumber (L4), MetricCard (L12), ChannelMetricsPage (L58).
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/components/LDMMap.jsx

Lignes : 415 ; SHA-256 : `c3585d5276b27c50cc588cacedbc9d49193bd9025522bb89173d7f49ef55458e`.

Classes : .
Fonctions : toNumber (L13), clampRotation (L18), formatCoordinate (L27), stationTypeIcon (L32), occupancyColor (L45), createStationIcon (L55), createParkingIcon (L67), createEgoIcon (L78), AutoCenter (L101), FollowEgoVehicle (L134), statusLabel (L161), LDMMap (L171).
Imports : .

- L60 : `html: <div style="width:30px;height:30px;border-radius:9999px;background:rgba(15,23,42,0.9);border:1px solid #334155;display:flex;align-items:center;justify-content:center;transform:rotate(${rotation}deg)">${renderToStaticMarkup(`
- L71 : `html: <div style="width:26px;height:26px;border-radius:9999px;background:rgba(15,23,42,0.9);border:1px solid #334155;display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 1px rgba(15,23,42,0.3)">${renderToStatic`
- L83 : `'border-radius:9999px',`

## real-vehicle/c-its/v2x_apps/www/src/components/ParkingInfoPanel.jsx

Lignes : 143 ; SHA-256 : `4e8364e2b3bb918f7b7f40e5306334d7470f66fabf63d0e6d0e8c0e83546ebdd`.

Classes : .
Fonctions : getStatusStyle (L10), getOccupancyColor (L18), ParkingInfoPanel (L24).
Imports : .


## real-vehicle/c-its/v2x_apps/www/src/context/LDMContext.jsx

Lignes : 143 ; SHA-256 : `f43f6f985f86b4b17f3d982d598992b0861a0bcd2b142340f3a8515fe37dddee`.

Classes : .
Fonctions : toNumber (L7), newestByAge (L12), buildEgoFeature (L22), LDMProvider (L43), useLDM (L137).
Imports : .


## results/dashboard/checked-script.js

Lignes : 8 ; SHA-256 : `07355f67867f833484242ac55c0bbd891bc373d83a55d2ef3952ef6f6720f465`.

Classes : .
Fonctions : chart (L3), activeRows (L4), selectVehicle (L4), draw (L4), drawLidar (L5), play (L6), refresh (L7).
Imports : .

- L7 : `async function refresh(){try{data=await fetch('/api/data').then(r=>r.json());$('run').textContent=data.run;$('vehicle').replaceChildren(...[...new Set(data.rows.map(r=>r.id))].map(id=>{let o=document.createElement('option');o.valu`

## results/dashboard/index.html

Lignes : 24 ; SHA-256 : `0f106c960bc5128ffe169a0a8c7ec473c6f8795c3124aced670fe1b2389ee39a`.

Classes : .
Fonctions : chart (L18), activeRows (L19), selectVehicle (L19), draw (L19), drawLidar (L20), play (L21), refresh (L22).
Imports : .

- L22 : `async function refresh(){try{data=await fetch('/api/data').then(r=>r.json());$('run').textContent=data.run;$('vehicle').replaceChildren(...[...new Set(data.rows.map(r=>r.id))].map(id=>{let o=document.createElement('option');o.valu`

## scripts/audit_artery.py

Lignes : 20 ; SHA-256 : `17411b3a4c4019e306a2aa6ead2a54e07dafa6c0e3760d1186ed220d2a83ac68`.

Classes : .
Fonctions : .
Imports : configparser, json, pathlib, re, subprocess.


## scripts/export_plots.py

Lignes : 26 ; SHA-256 : `c7f9ff61859758db00f02ce221eea8f3039be796a90f777097552555eec1e27d`.

Classes : .
Fonctions : .
Imports : csv, json, matplotlib, matplotlib.pyplot, numpy, os, pathlib, sys.


## scripts/prepare_ros.sh

Lignes : 7 ; SHA-256 : `c261fe9fec088250c761f39520e28aff27f2d59441300fc35bdf618a2e787fe9`.

Classes : .
Fonctions : .
Imports : .


## scripts/probe_f2md.py

Lignes : 25 ; SHA-256 : `7f3f9f3cd1e158b78e452a51652e4a753db23bec91f2821e9bea824805f39c1d`.

Classes : .
Fonctions : .
Imports : configparser, json, pathlib, shutil, subprocess.

- L9 : `for path in pathlib.Path('/dev/shm').glob('agent_*'):shutil.copyfile(path,out/path.name)`
- L10 : `if pathlib.Path('/dev/shm/perceived_0').exists():shutil.copyfile('/dev/shm/perceived_0',out/'perception-snapshot.json')`

## scripts/probe_f2md_native.py

Lignes : 25 ; SHA-256 : `696b25e7c5df9f70448f2af678cc76bbaa78b869a1a2a3f4e19fd23a4ee1e0cb`.

Classes : .
Fonctions : .
Imports : configparser, json, pathlib, shutil, subprocess.

- L9 : `for path in pathlib.Path('/dev/shm').glob('agent_*'):shutil.copyfile(path,out/path.name)`
- L10 : `if pathlib.Path('/dev/shm/perceived_0').exists():shutil.copyfile('/dev/shm/perceived_0',out/'perception-snapshot.json')`

## scripts/results_server.py

Lignes : 49 ; SHA-256 : `bca228e53f82fc482af251afeb76252a7ed61ba8e6e48dc9bfb4290734307816`.

Classes : Handler (L34).
Fonctions : dataset (L5), __init__ (L35), do_GET (L36).
Imports : csv, http.server, json, os, pathlib, subprocess, time.


## scripts/run_artery_diagnostic.py

Lignes : 61 ; SHA-256 : `e69b2f3f67cede0d65c6b1a37fc5d8a48daa71bda4abf2d8fa9073f0f5a588c6`.

Classes : .
Fonctions : .
Imports : configparser, copy, os, pathlib, subprocess, sys, xml.etree.ElementTree.

- L9 : `state=pathlib.Path('/dev/shm')/(stem+str(idx))`
- L11 : `(pathlib.Path('/dev/shm')/('agent_'+str(idx))).write_bytes(bytes(56))`
- L12 : `(pathlib.Path('/dev/shm')/('perceived_'+str(idx))).write_text('{"objects":[],"count":0}')`

## scripts/run_integrated_demo.py

Lignes : 111 ; SHA-256 : `220825dad263a5c0a73663d56d1dcd6594254a43310ea136677184f5307f1b18`.

Classes : Recorder (L24).
Fonctions : load (L19), stop (L57), __init__ (L25), discover (L34), add (L37), record (L41), save_rgb (L70).
Imports : argparse, carla, carla_multi_agent.vehicle_agent, csv, etsi_its_cam_msgs.msg, geometry_msgs.msg, importlib.util, json, math, numpy, os, pathlib, rclpy, rclpy.executors, rclpy.node, rosidl_runtime_py.convert, run_synchronization, sensor_msgs.msg, signal, std_msgs.msg, struct, sumo_integration.bridge_helper, sumo_integration.carla_simulation, sumo_integration.sumo_simulation, sys, threading, time, traci, yaml.

- L12 : `from sumo_integration.carla_simulation import CarlaSimulation`
- L13 : `from sumo_integration.sumo_simulation import SumoSimulation`
- L14 : `from sumo_integration.bridge_helper import BridgeHelper`
- L29 : `for kind in ['cam','cpm']: self.add(f'/simulator/vehicle{i}/{kind}',ByteMultiArray)`
- L40 : `self.subs.append(self.create_subscription(typ,topic,lambda msg:self.record(topic,msg),10))`
- L51 : `pathlib.Path('/dev/shm/perceived_0').write_text(json.dumps(perception))`
- L56 : `rows=[];agent=None;sync=None;sumo=None;extras=[];report={'scenario':'explicit Gyrovia diagnostic derivative','rsu_count':1};start=time.monotonic()`
- L73 : `camera=w.spawn_actor(b,carla.Transform(carla.Location(x=1.5,z=2.0)),attach_to=v);camera.listen(save_rgb);extras.append(camera)`
- L76 : `overview.listen(lambda image:image.save_to_disk(str(out/'overview.png')) if not (out/'overview.png').exists() else None);extras.append(overview)`
- L79 : `lidar.listen(lambda d:d.save_to_disk(str(out/'lidar.ply')) if not (out/'lidar.ply').exists() else None);extras.append(lidar)`
- L87 : `pathlib.Path('/dev/shm/agent_'+str(idx)).write_bytes(struct.pack('7d',gps.latitude,gps.longitude,(90+v.get_transform().rotation.yaw)%360,speed,0.,0.,w.get_snapshot().timestamp.elapsed_seconds))`

## scripts/run_ros_demo.sh

Lignes : 7 ; SHA-256 : `3d33facd6bbe6a62fba88f89de53b0046b12995d620b4059b78f15a345ead3d4`.

Classes : .
Fonctions : .
Imports : .


## scripts/setup-sumo.ps1

Lignes : 4 ; SHA-256 : `0bc654ea82eb38e7ad1fc046e5bd93ff037f1267947325e07565b22ce8ac9da0`.

Classes : .
Fonctions : .
Imports : .


## scripts/start-cosimulation.ps1

Lignes : 11 ; SHA-256 : `8de76e5532bcc1bc6ae5c547bdb32a5b891ac4499749bd0f91dc61f604b868d6`.

Classes : .
Fonctions : .
Imports : .


## scripts/start-dashboard.ps1

Lignes : 19 ; SHA-256 : `07a33afdf698eac00e40f861572ef344861ece655d7bbe178acaa8e0c5cfd78b`.

Classes : .
Fonctions : .
Imports : .


## scripts/start-exfmd.ps1

Lignes : 33 ; SHA-256 : `e1decb0301419c9396be2985a516b733fc27c73c6684ce4e496401e92e1f0a0c`.

Classes : .
Fonctions : .
Imports : .


## scripts/start-gyrovia.ps1

Lignes : 15 ; SHA-256 : `f71506b6dbf4a25172bb4ebe54efcb5f44b071faaeb8fbcf1cbcad9122d32900`.

Classes : .
Fonctions : .
Imports : .


## scripts/status-exfmd.ps1

Lignes : 5 ; SHA-256 : `6a8af0347482de74b398d68e60eb0143370e50e854db2c423881d2bcbc1a5f69`.

Classes : .
Fonctions : .
Imports : .


## scripts/stop-exfmd.ps1

Lignes : 13 ; SHA-256 : `f9779c1d79c86df347c3ebf8884232b4805b3d2288ca6e4d5e9457da3b80e4c7`.

Classes : .
Fonctions : .
Imports : .


## scripts/stop-gyrovia.ps1

Lignes : 3 ; SHA-256 : `51d9b90a8846bb1da5b46335ab499a82e72bd422be8c43306f2a9d984c3aa808`.

Classes : .
Fonctions : .
Imports : .


## scripts/stop_integrated.py

Lignes : 11 ; SHA-256 : `01d76e5ea38b086d00a07ab78394bb66e1ef30ab94faec092aaf0d960819c782`.

Classes : .
Fonctions : .
Imports : os, pathlib, signal.


## scripts/stop_validation.py

Lignes : 9 ; SHA-256 : `fc76a08a0cbea39c5a27c1dd3ec73419b9d4dc155deddc47813fe34614a531d0`.

Classes : .
Fonctions : .
Imports : os, signal.


## scripts/test_artery_adapted.py

Lignes : 16 ; SHA-256 : `2937817255e7f73b91c25b1a3e7d5bd429b6b0db6d46a25cf0614d4be4308757`.

Classes : .
Fonctions : .
Imports : configparser, pathlib, subprocess.

- L4 : `s=s.replace('/home/syfra/artery_fresh','/artery')`

## scripts/validate_cosimulation.py

Lignes : 49 ; SHA-256 : `5f9cb0391dcaccd33ec11b545c19b9d696dd09f8e44650e1e081aed87cb4fa47`.

Classes : .
Fonctions : interrupted (L12).
Imports : carla, csv, json, os, pathlib, run_synchronization, signal, sumo_integration.carla_simulation, sumo_integration.sumo_simulation, sys, time, traci.

- L7 : `from sumo_integration.carla_simulation import CarlaSimulation`
- L8 : `from sumo_integration.sumo_simulation import SumoSimulation`
- L11 : `rows=[]; sync=None; sumo=None; report={}; start=time.monotonic()`

## scripts/validate_gyrovia.py

Lignes : 89 ; SHA-256 : `bd247c004fe2237e59061bcb84746a653b05f145955716c67343815b06723958`.

Classes : .
Fonctions : interrupted (L15), image_cb (L36), sensor_cb (L40), cb (L41).
Imports : argparse, carla, csv, json, math, os, pathlib, queue, signal, time.

- L30 : `v.set_simulate_physics(True)`
- L53 : `actors.append(sensor); sensor.listen(image_cb if name == 'rgb' else sensor_cb(name))`
