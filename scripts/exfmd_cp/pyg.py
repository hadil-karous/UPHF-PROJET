"""Optional PyG adapter. Core import/build/test never requires torch."""
from .schema import EDGE_FEATURES, NODE_FEATURES
from .storage import json_lines


def to_pyg(graph):
    import torch
    from torch_geometric.data import Data

    def tensor(values, width):
        return torch.tensor([[float('nan') if v is None else v for v in row] for row in values],
                            dtype=torch.float32).reshape(-1, width)

    n, e = len(graph['node_ids']), len(graph['observation_ids'])
    data = Data(x=tensor(graph['x'], len(NODE_FEATURES)),
                edge_index=torch.tensor(graph['edge_index'], dtype=torch.long).reshape(2, e),
                edge_attr=tensor(graph['edge_attr'], len(EDGE_FEATURES)), num_nodes=n)
    data.x_mask = torch.tensor(graph['x_mask'], dtype=torch.bool).reshape(n, len(NODE_FEATURES))
    data.edge_attr_mask = torch.tensor(graph['edge_attr_mask'], dtype=torch.bool).reshape(e, len(EDGE_FEATURES))
    # Strings/metadata are auxiliary attributes, never embedded numerically.
    for key in ('node_ids', 'observation_ids', 'track_keys', 'timestamp', 'time_base',
                'annotation_refs', 'reference_refs', 'run_id', 'node_categorical', 'edge_categorical',
                'edge_context', 'node_coordinate_context', 'metadata', 'synchronization', 'graph_id'):
        # Avoid None attributes disappearing from PyG's mapping.
        setattr(data, key, float('nan') if key == 'timestamp' and graph[key] is None else graph[key])
    data.validate(raise_on_error=True)
    return data


def iter_pyg(path):
    for graph in json_lines(path):
        yield to_pyg(graph)
