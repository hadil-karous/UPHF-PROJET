"""Fail closed rather than combine JSON v2 with an old or stale image core."""
import hashlib
import json
import os
from pathlib import Path


def validated_core(root=Path('/repo')):
    root=Path(root)
    core=Path(os.environ.get('EXFMD_CPM_CORE',str(root/'results/phase1/corrections/libartery_core.so')))
    manifest=core.with_name('component-build.json')
    if not core.is_file() or not manifest.is_file():
        raise RuntimeError('CPM v2 core missing: run scripts/cpm/run-tests.ps1 -Integration first')
    build=json.loads(manifest.read_text())
    for relative, digest in build['source_hashes'].items():
        content=(root/relative).read_bytes()
        if hashlib.sha256(content).hexdigest()!=digest:
            # Explicit archived build provenance also handles mixed LF/CRLF sources.
            # The archive must match the original manifest exactly, then only line
            # endings may differ in the current checkout. No other edits are ignored.
            archive=os.environ.get('EXFMD_CPM_SOURCE_ARCHIVE')
            archived=Path(archive)/relative if archive else None
            if (archived is None or not archived.is_file() or
                hashlib.sha256(archived.read_bytes()).hexdigest()!=digest or
                content.replace(b'\r\n',b'\n')!=archived.read_bytes().replace(b'\r\n',b'\n')):
                raise RuntimeError('CPM v2 source changed: rebuild before starting Artery')
    if hashlib.sha256(core.read_bytes()).hexdigest()!=build['patched_core_sha256']:
        raise RuntimeError('CPM v2 binary does not match build manifest')
    return core


if __name__=='__main__':
    print(validated_core())
