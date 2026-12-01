"""Fixed native feature schema; no dataset-fitted encoders or scaling."""
NUMERIC = ["x", "y", "z", "vx", "vy", "speed", "acceleration", "heading",
           "distance", "score", "sensor_range", "hits", "class_id"]
CATEGORICAL = ["category", "sensor_type"]
NODE_FEATURES = ["is_station", "x", "y", "z", "vx", "vy", "speed", "acceleration",
                 "heading", "class_id", "hits"]
# Every observation is also retained on its edge, including all node measurements.
EDGE_FEATURES = NUMERIC
IDENTIFIERS = ["observation_id", "record_id", "run_id", "observer_id", "object_id", "track_key",
               "timestamp", "time_base", "frame_id", "acquisition_monotonic_s", "sequence_index",
               "coordinate_frame", "velocity_frame", "source", "velocity_status", "acceleration_source"]
TABLE_COLUMNS = IDENTIFIERS + NUMERIC + CATEGORICAL
CLOCKS = ("carla_simulation_seconds", "sumo_simulation_seconds")

DEFINITIONS = {
    "x": ("m", "Native observed position component; relative ENU or declared producer frame", "object.x"),
    "y": ("m", "Native observed position component", "object.y"),
    "z": ("m", "Native observed position component", "object.z"),
    "vx": ("m/s", "Native ground velocity only when declared; legacy frame unresolved", "object.vx"),
    "vy": ("m/s", "Native ground velocity only when declared; legacy frame unresolved", "object.vy"),
    "speed": ("m/s", "Native scalar velocity/speed, otherwise hypot(vx,vy) for ground_ENU", "object.velocity | object.speed | vx,vy"),
    "acceleration": ("m/s^2", "Native acceleration, or causal scalar speed difference on same track/clock within 1 s", "object.acceleration | past observations"),
    "heading": ("degree", "Observed object heading_deg only; never ego reference heading", "object.heading_deg"),
    "distance": ("m", "Native observation distance, or planar hypot(x,y) for declared relative ENU", "object.distance | x,y"),
    "score": ("1", "Native producer score; Fusion emits 1.0, not calibrated confidence", "object.score"),
    "sensor_range": ("m", "Recorded per-object/payload range or explicit run sensor_range_m", "object.sensor_range_m | payload.sensor_range_m | metadata.sensor_range_m"),
    "hits": ("count", "Native cumulative tracker hits, not number of recorded observations", "object.hits"),
    "class_id": ("native ID", "Producer category identifier; no learned encoding", "object.class_id"),
    "category": ("string", "Producer category name", "object.class"),
    "sensor_type": ("string", "Recorded sensor provenance; absent stays null", "object.sensor_type | payload.sensor_type | metadata.sensor_type"),
}


def schema():
    return {"schema_version": 1, "table_columns": TABLE_COLUMNS, "numeric_features": NUMERIC,
            "categorical_features": CATEGORICAL, "x_columns": NODE_FEATURES,
            "edge_attr_columns": EDGE_FEATURES, "missing_json": None, "missing_csv": "",
            "graph_shapes": {"x": "[N,11]", "edge_index": "[2,E]", "edge_attr": "[E,13]"},
            "feature_units": {k: v[0] for k, v in DEFINITIONS.items()},
            "annotation_join": "observation_id; annotations and reference sidecars only",
            "id_scope": "run + observer namespace + tracker_epoch + local track ID",
            "unknown_clock_policy": "one acquisition graph per record, timestamp=null; no simulated timestep claim",
            "object_association": "observer-scoped track hypotheses; no cross-observer identity inference"}
