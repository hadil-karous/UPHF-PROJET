"""
cpm_ros_bridge.py
Bridge CPM dedie (separe de artery_ros_bridge.py qui gere les CAM).

Recoit depuis Artery via UDP :
  - ports 9601/9602/9603 : bytes bruts GeoNet+BTP+CPM encode (apres PacketCapture)

Publie sur :
  - /simulator/vehicle{idx}/cpm  -> std_msgs/ByteMultiArray (paquet GeoNet+BTP+CPM)

Parallele exact du flux RAW CAM (/simulator/vehicle{idx}/cam) mais pour les CPM.
Le PacketCaptureRequestInterface route les paquets par port BTP :
  CAM (2001) -> 9301-9303,  CPM (2009) -> 9601-9603.
"""
import socket
import threading
import traceback
import rclpy
from rclpy.node import Node
from rclpy.executors import MultiThreadedExecutor
from std_msgs.msg import ByteMultiArray, MultiArrayDimension

# Ports RAW CPM (GeoNet+BTP+CPM encode), un par vehicule
UDP_CPM_PORTS = [9601, 9602, 9603]


class CpmRos2Bridge(Node):
    def __init__(self):
        super().__init__('cpm_ros2_bridge')
        self._cpm_pubs = {}

        # Pre-creer les publishers CPM pour vehicle1, vehicle2, vehicle3
        for idx in range(len(UDP_CPM_PORTS)):
            topic = f'/simulator/vehicle{idx + 1}/cpm'
            self._cpm_pubs[idx] = self.create_publisher(ByteMultiArray, topic, 10)
            self.get_logger().info(f'Publisher RAW CPM: {topic}')

        # Threads UDP CPM
        for i, port in enumerate(UDP_CPM_PORTS):
            t = threading.Thread(target=self._udp_cpm_listener, args=(port, i), daemon=True)
            t.start()

        self.get_logger().info('CPM -> ROS2 bridge demarre')

    def _udp_cpm_listener(self, port, vehicle_idx):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('0.0.0.0', port))
        self.get_logger().info(f'UDP RAW CPM listener port {port} -> vehicle{vehicle_idx + 1}')
        while rclpy.ok():
            try:
                data, _ = sock.recvfrom(4096)
                self._publish_cpm_raw(data, vehicle_idx)
            except Exception as e:
                self.get_logger().warn(f'UDP RAW CPM error port {port}: {e}')

    def _publish_cpm_raw(self, data: bytes, vehicle_idx: int):
        try:
            msg = ByteMultiArray()
            dim = MultiArrayDimension()
            dim.label  = 'bytes'
            dim.size   = len(data)
            dim.stride = len(data)
            msg.layout.dim.append(dim)
            msg.data = [bytes([b]) for b in data]

            pub = self._cpm_pubs[vehicle_idx]
            pub.publish(msg)
            self.get_logger().debug(
                f'vehicle{vehicle_idx + 1} RAW CPM -> {len(data)} bytes')

        except Exception as e:
            traceback.print_exc()
            self.get_logger().warn(f'publish_cpm_raw error: {e}')


def main():
    rclpy.init()
    node = CpmRos2Bridge()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        try:
            rclpy.shutdown()
        except Exception:
            pass


if __name__ == '__main__':
    main()
