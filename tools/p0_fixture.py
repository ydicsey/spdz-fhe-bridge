"""Serialize the native JSON fixture without materializing every polynomial as Python ints."""
import hashlib
import json
import numpy as np


def grouped(memory):
    polys, imm = {}, {}
    for key, a in memory.items():
        if key in ('one', 'iN') or key.startswith(('R2_', 't_', 'it_mod_p_', 'iq_mod_p_')):
            assert np.all(a == a[0])
            imm[key] = int(a[0])
        else:
            root, unit = key.rsplit('_', 1)
            polys.setdefault(root, {})[int(unit)] = a
    assert all(set(a) == {0, 1} for a in polys.values())
    return polys, imm


def write_fixture(path, metadata, inputs, outputs):
    """Same JSON schema and ordering; at most one polynomial converted to a list."""
    def compact(x):
        return json.dumps(x, separators=(',', ':'))

    def write_polys(f, polys):
        f.write('{')
        for i, (key, parts) in enumerate(polys.items()):
            if i:
                f.write(',')
            f.write(compact(key) + ':')
            f.write(compact(np.concatenate([parts[0], parts[1]]).tolist()))
        f.write('}')

    with path.open('w', encoding='utf-8') as f:
        f.write('{"metadata":' + compact(metadata) + ',"input":')
        write_polys(f, inputs)
        f.write(',"output":')
        write_polys(f, outputs)
        f.write('}')
    return file_sha256(path)


def file_sha256(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
