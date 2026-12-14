# Sensor model configuration

Used by `exfmd/sim/sensors.py` (task M1-2). One YAML file per sensor type, plus
`suites.yaml`, which assigns sensors to station roles. All units are SI. Angles are in
radians, and `fov_center_rad` is relative to the station heading (0 = straight ahead).

The model works at **object level**: each sensor outputs the list of objects it reports per
scan, not raw points. The values below are deliberately round modelling assumptions, chosen
to sit within the ranges commonly stated for each sensor class in public product
documentation and the automotive-perception literature. **No value is taken from a specific
datasheet or paper.** They are plausible defaults for a simulation study, not measurements.
Change them in the YAML, and record the change in the run config (the run ID hash covers
the sensor suite and every sensor type).

## Model summary (applies to every type)

| Field | Meaning |
| --- | --- |
| `range_m` | Maximum range. Targets whose centre is farther are never detected. |
| `fov_width_rad`, `fov_center_rad` | Horizontal FoV. A width of 2π is omnidirectional. |
| `mount` | Sensor origin: `ref: front` measures `x` from the front bumper (negative = inward), `ref: centre` from the body centre. `y` is to the left. |
| `pd0`, `pd_min`, `decay_start_frac` | pd = `pd0` up to `decay_start_frac · range` (0.6), then linear down to `pd_min` at full range. Multiplied by the visible fraction and by the weather `pd_scale`. |
| `min_visible_frac` | Below this visible fraction the target is not detected at all. |
| `radial`, `tangential` | Noise σ(r) = `sigma0 + k · r` (m) along the line of sight and across it, per class, multiplied by the weather `sigma_scale`. |
| `clutter_rate` | Mean number of false detections per scan (Poisson), uniform over the FoV area, multiplied by the weather `clutter_scale`. |
| `clutter_class_probs` | Class distribution of false detections. |
| `confusion` | Row = true class, values = probabilities of the reported class. Only pedestrian↔cyclist and car↔truck_bus confusions are modelled. |
| `weather` | Per condition (`clear`, `rain`, `fog`): `pd_scale`, `sigma_scale`, `clutter_scale`. The active condition is set by `suites.yaml: weather`. |

Classes are named as in the contract: `pedestrian`, `cyclist`, `car`, `truck_bus`. VRUs
(pedestrians and cyclists) get lower pd and larger σ0 for every sensor type. They are small,
have weak radar returns and few lidar points, and their centre is less well defined.

## front_radar

| Value | Default | Justification |
| --- | --- | --- |
| range | 150 m | Forward long-range automotive radars (77 GHz class) are commonly specified for detection out to roughly 150–250 m. 150 m keeps it conservative. |
| FoV | 20° | The long-range beam of forward radars is narrow, typically on the order of ±10°. |
| mount | front, −0.2 m | Behind the bumper fascia. |
| pd0 | car 0.95, truck 0.97, cyclist 0.70, pedestrian 0.55 | Large metallic targets have a high radar cross-section, while VRUs have a weak, fluctuating return. Radar is generally described as the weakest of the three modalities for VRUs. |
| pd_min | 0.60 / 0.70 / 0.30 / 0.20 | Detection degrades towards maximum range, more strongly for weak targets. |
| min visible | 0.2 | Radar can still pick up partially hidden objects (multipath, returns from under or around other vehicles), so it accepts the smallest visible fraction. |
| radial σ | 0.20–0.30 m + 0.001–0.002 m/m | Radar measures range directly and precisely. The centre offset dominates (a return comes from an unknown point on the body, not the centre). |
| tangential σ | 0.25–0.40 m + 0.009–0.012 m/m | Angular accuracy on the order of 0.5° gives about 0.009 m of cross-range error per metre of range. This is radar's weak axis. |
| clutter | 0.3 per scan | Guard rails, signs and ghost targets cause occasional false objects in radar object lists. Radar gets the highest clutter rate of the four types. |
| confusion | ped↔cyc 0.15, car→truck 0.10, truck→car 0.12 | Radar classification relies on extent and micro-Doppler and is coarse. |
| weather | rain pd ×0.97, σ ×1.05, clutter ×1.3; fog no effect | Radar is largely insensitive to fog. Rain causes mild attenuation and more spurious returns. |

## front_camera

| Value | Default | Justification |
| --- | --- | --- |
| range | 70 m | Monocular object detection is usually reliable up to several tens of metres. Beyond that, objects cover too few pixels. |
| FoV | 60° | A typical forward ADAS camera horizontal FoV (roughly 50–100°). The legacy CARLA camera used 90°. |
| mount | front, −1.5 m | Behind the windscreen. |
| pd0 | car 0.97, truck 0.97, cyclist 0.90, pedestrian 0.88 | Vision detectors are strong on all classes in daylight, slightly weaker for VRUs. |
| pd_min | 0.60 / 0.65 / 0.45 / 0.40 | Small objects near maximum range are often missed. |
| min visible | 0.4 | Vision needs a substantial part of the object to be visible to classify it. |
| radial σ | 0.25–0.30 m + 0.030–0.035 m/m | Monocular depth from object size or ground-plane cues has an error of a few percent of range. This is the camera's weak axis. |
| tangential σ | 0.10–0.15 m + 0.003–0.004 m/m | The bearing is measured accurately from the pixel position. |
| clutter | 0.2 per scan | Occasional false positives (shadows, reflections, posters). |
| confusion | ped↔cyc 0.05–0.06, car↔truck 0.03–0.05 | Appearance-based classification is the most reliable of the four types. |
| weather | rain pd ×0.85, σ ×1.3, clutter ×1.5; fog pd ×0.60, σ ×1.6, clutter ×1.2 | Cameras are the most affected by rain and fog (contrast loss, droplets on the lens). |

## lidar_360

| Value | Default | Justification |
| --- | --- | --- |
| range | 60 m | Spinning lidars are often specified for up to about 100 m or more, but object detection with enough points per object is more limited. The legacy CARLA lidar used 40 m. |
| FoV | 360° | Roof-mounted spinning sensor. |
| mount | centre, 0 m | Roof centre. In 2-D, the vehicle's own body is excluded from the occluders. |
| pd0 | car 0.97, truck 0.98, cyclist 0.88, pedestrian 0.85 | Good geometric detection. VRUs return fewer points. |
| pd_min | 0.70 / 0.75 / 0.40 / 0.35 | Point density falls with range, so detection degrades. |
| min visible | 0.3 | Clustering needs a visible part of the object. |
| radial σ | 0.10–0.15 m + 0.001–0.002 m/m | Lidar range is accurate to centimetres. The error is dominated by estimating the centre from a partial outline. |
| tangential σ | 0.10–0.15 m + 0.003–0.004 m/m | Angular resolution of a few tenths of a degree, plus outline effects. The legacy tracker's R = 0.5 m² (σ ≈ 0.7 m) is a loose upper bound. |
| clutter | 0.2 per scan | Vegetation, dust and spray clusters. |
| confusion | ped↔cyc 0.07–0.08, car↔truck 0.04–0.05 | Shape-based classification is fairly good. |
| weather | rain pd ×0.90, σ ×1.2, clutter ×1.8; fog pd ×0.50, σ ×1.5, clutter ×2.0 | Lidar is strongly attenuated by fog and produces spurious returns from rain and spray. |

## rsu_360

| Value | Default | Justification |
| --- | --- | --- |
| range | 80 m | Pole-mounted infrastructure sensors (camera plus lidar or radar heads) typically cover one junction, a few tens of metres in every direction. |
| FoV | 360° | Covers all approaches of the junction. |
| mount | centre, 0 m | At the RSU position. Its 1 × 1 m footprint is not an occluder target. |
| pd0 | car 0.98, truck 0.98, cyclist 0.92, pedestrian 0.90 | Elevated, static, calibrated sensors usually outperform vehicle sensors. The 2-D model does not represent the height advantage for occlusion, so pd is set slightly higher instead. |
| pd_min | 0.75 / 0.80 / 0.50 / 0.45 | |
| min visible | 0.3 | |
| radial / tangential σ | 0.10–0.15 m + 0.002–0.003 m/m and 0.003–0.004 m/m | Fixed, surveyed mounting gives better accuracy than a moving vehicle's sensors. |
| clutter | 0.2 per scan | |
| confusion | ped↔cyc 0.05–0.06, car↔truck 0.03–0.04 | |
| weather | rain pd ×0.90, σ ×1.2, clutter ×1.5; fog pd ×0.60, σ ×1.5, clutter ×1.5 | Mixed camera and lidar head. |

## suites.yaml

| Field | Default | Meaning |
| --- | --- | --- |
| `weather` | `clear` | Active weather condition for every sensor in the run. |
| `n_rays` | 9 | Rays per target for the visible fraction (exfmd/sim/occlusion.py). |
| `cpm_sender` | `[front_radar, front_camera]` | Sensors on CPM-sender vehicles. |
| `cpm_sender_lidar` | `false` | If `true`, adds `lidar_360` to every CPM sender (CLI flag `--lidar`). |
| `rsu` | `[rsu_360]` | Sensors on RSUs. |
| `cam_only` | `[]` | CAM-only vehicles have no sensors. |

`sensor_id` equals the sensor type name (one sensor of each type per station).

Plot the configured curves with `python -m exfmd.sim.diagnostics_sensors`. It writes
`reports/diagnostics/sensor_<type>_<weather>.png`, overlaid with empirical points from
simulated scans.
