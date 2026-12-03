#!/usr/bin/env python3
"""Matched CPU client-to-Modeler transaction, independently checked afterward.

No expected ciphertexts in the timed server fixture. The native empty-output
validation is not evidence; full independent comparison is mandatory after
timing, with the original source certificate and exact native sink checks.
"""
import argparse,csv,gc,hashlib,json,math,os,re,subprocess,tempfile,time
from pathlib import Path
import numpy as np
import validate as v
import quadratic_ir as q
import batch_ir as batch
from p0_fixture import grouped,write_fixture,file_sha256

def execution_ms(stdout):
    """Require one finite, nonnegative native execution measurement."""
    values=re.findall(r'^Execution:\s+([^\s]+)ms\s*$',stdout,re.MULTILINE)
    if len(values)!=1:
        raise ValueError('expected exactly one Modeler Execution measurement')
    try: duration=float(values[0])
    except ValueError as exc:
        raise ValueError('invalid Modeler Execution measurement') from exc
    if not math.isfinite(duration) or duration<0:
        raise ValueError('invalid Modeler Execution measurement')
    return duration

def setup(p,seed):
    rng=np.random.default_rng(seed+2100);sk=rng.integers(-1,2,v.N)
    secret=[v.ntt(sk,qmod,g) for qmod,g in zip(v.QS,v.GS)]
    m,tw,itw=v.metadata();v.keygen(m,secret,rng)
    n=p['src']['input']['n']
    x=np.random.default_rng(seed+9900).integers(-20,21,(p['batch'],n));x[0,:]=np.arange(n)-2
    for z,w in p['template']['pts'].items():
        for j,qmod in enumerate(v.Q):v.store(m,z,0,j,np.full(v.N,w%qmod,dtype=np.int64))
    return m,tw,itw,secret,rng,x

def encrypt(p,m,secret,rng,x):
    for group in p['groups']:
        lo,hi=group['start'],group['stop']
        for i,z in enumerate(group['inputs']):
            slots=np.zeros(v.N,dtype=np.int64);slots[:hi-lo]=x[lo:hi,i]
            v.encrypt(m,z,slots,secret,rng)

def reference(p,m):
    t=p['template'];ref={}
    for group in p['groups']:
        prefix=group['prefix'];vals={z:v.extract(m,prefix+z,2) for z in t['inputs']}
        vals.update({z:v.extract(m,z,1) for z in t['pts']})
        for row in t['rows']:
            op=row[0];z,a=[f.split('-')[0] for f in row[4:6]]
            if op=='relin':vals[z]=v.relin_reference(m,vals[a])
            else:
                b=row[6].split('-')[0]
                vals[z]=v.add(vals[a],vals[b]) if op=='add' else v.mult(vals[a],vals[b])
        for z in t['outputs']:
            for k in range(2):
                for j in range(3):v.store(ref,prefix+z,k,j,vals[z][k][j])
    return ref

def trial(path,binary,seed):
    p=json.loads((path/'plan.json').read_text());assert p['src']==q.source(path/'graph.json')
    certificate=batch.certify(p);manifest=json.loads((path/'manifest.json').read_text())
    assert set(manifest['artifact_hashes'])=={'plan.json','trace.csv','trace_pisa.csv','trace_pisa.tw.mem'}
    assert all(file_sha256(path/f)==h for f,h in manifest['artifact_hashes'].items())
    assert manifest['phase']==certificate and manifest['pisa']==p['estimated_pisa']
    assert sum(1 for _ in (path/'trace_pisa.csv').open())==p['estimated_pisa']
    assert all(manifest[k]==p[k] for k in ('batch','tile','input_ciphertexts','output_ciphertexts'))
    with (path/'trace.csv').open() as f:assert list(csv.reader(f))[1:]==p['rows']
    with (path/'trace_pisa.tw.mem').open() as f:rows=[list(map(str.strip,r)) for r in csv.reader(f)]
    loads={r[3] for r in rows if r[:2]==['dload','poly']};stores={r[1] for r in rows if r[0]=='dstore'}
    expected_sinks={f'{z}_{k}_{j}_{u}' for g in p['groups'] for z in g['outputs'] for k in range(2) for j in range(3) for u in range(2)}
    assert stores==expected_sinks and len(stores)==p['output_ciphertexts']*12
    # Single contiguous timer, including client key/metadata/weight setup,
    # input encryption, local serialization, execution, reading and decode.
    begin=time.monotonic()
    m,tw,itw,secret,rng,x=setup(p,seed);setup_seconds=time.monotonic()-begin
    start=time.monotonic();encrypt(p,m,secret,rng,x);encryption=time.monotonic()-start
    assert loads<=m.keys()
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'fixture.json';out=Path(td)/'output.csv'
        start=time.monotonic();ip,imm=grouped(m)
        metadata={'RNS_modulus':v.QS,'twiddle':{'ntt':[a.tolist() for a in tw],'intt':[a.tolist() for a in itw]},'immediate':imm}
        fixture_sha=write_fixture(f,metadata,ip,{})
        fixture_seconds=time.monotonic()-start;fixture_bytes=f.stat().st_size
        del m,ip,imm,metadata,tw,itw;gc.collect()
        start=time.monotonic()
        r=subprocess.run([str(binary),str(path/'trace_pisa.csv'),'--json',str(f),'--pof',str(out)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=900)
        wall=time.monotonic()-start
        (path/f'modeler-seed{seed}.log').write_text(r.stdout)
        assert r.returncode==0 and 'FAILURE' not in r.stdout,r.stdout[-3000:]
        # Native output comparison has no ground-truth outputs in this
        # invocation. Do not count its SUCCESS as correctness validation.
        start=time.monotonic();res={}
        with out.open() as stream:
            for line in stream:
                tag,k,rest=line.rstrip().split(',',2);assert tag=='memory' and k not in res
                res[k]=np.fromstring(rest,dtype=np.uint64,sep=',')
        assert set(res)==stores and all(a.shape==(v.U,) for a in res.values())
        read_seconds=time.monotonic()-start
        start=time.monotonic();observed=np.empty_like(x);decoded={}
        for group in p['groups']:
            lo,hi=group['start'],group['stop']
            for i,z in enumerate(group['outputs']):
                got=v.decrypt(res,z,secret);decoded[z]=got;observed[lo:hi,i]=got[:hi-lo]
        decryption=time.monotonic()-start
        online=time.monotonic()-begin
        # Independent exact verification is deliberately after the timer.
        # Regenerate the same deterministic inputs (never serialize secret).
        start=time.monotonic()
        m2,tw2,itw2,secret2,rng2,x2=setup(p,seed)
        np.testing.assert_array_equal(x,x2)
        encrypt(p,m2,secret2,rng2,x2)
        ip2,imm2=grouped(m2)
        metadata2={'RNS_modulus':v.QS,'twiddle':{'ntt':[a.tolist() for a in tw2],'intt':[a.tolist() for a in itw2]},'immediate':imm2}
        # Verify deterministic fixture regeneration is byte identical.
        replay=Path(td)/'replay.json';assert write_fixture(replay,metadata2,ip2,{})==fixture_sha
        replay.unlink();del ip2,imm2,metadata2,tw2,itw2
        ref=reference(p,m2);del m2
        want=q.reference(p['src'],x)[p['src']['output']]
        oracle=time.monotonic()-start
        start=time.monotonic();assert set(ref)==stores
        for k,a in ref.items():np.testing.assert_array_equal(res[k],a,err_msg=k)
        for group in p['groups']:
            lo,hi=group['start'],group['stop']
            for i,z in enumerate(group['outputs']):
                expected=np.zeros(v.N,dtype=np.int64);expected[:hi-lo]=want[lo:hi,i]
                np.testing.assert_array_equal(decoded[z],expected,err_msg=z)
        np.testing.assert_array_equal(observed,want)
        comparison=time.monotonic()-start
        stats=dict(validation='PASS',seed=seed,pisa=manifest['pisa'],batch=p['batch'],tile=p['tile'],input_ciphertexts=p['input_ciphertexts'],output_ciphertexts=p['output_ciphertexts'],coefficients_checked=sum(len(a) for a in ref.values()),slots_checked=p['output_ciphertexts']*v.N,logical_outputs_checked=p['batch']*p['src']['input']['n'],execution_ms=execution_ms(r.stdout),wall_seconds=wall,key_setup_seconds=setup_seconds,encryption_seconds=encryption,reference_seconds=oracle,fixture_seconds=fixture_seconds,coefficient_comparison_seconds=comparison,decryption_seconds=decryption,output_read_seconds=read_seconds,online_transaction_seconds=online,fixture_bytes=fixture_bytes,fixture_sha256=fixture_sha,output_sha256=file_sha256(out),logical_output_sha256=hashlib.sha256(observed.astype('<i8').tobytes()).hexdigest(),phase=certificate,server_expected_outputs=0,scope='CPU local-file online transaction, independently verified afterward; excludes compilation and physical transport')
    (path/f'verified-seed{seed}.json').write_text(json.dumps(stats,indent=2)+'\n');print(json.dumps(stats,indent=2));return stats

def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    p=argparse.ArgumentParser();p.add_argument('path',type=Path);p.add_argument('--modeler',required=True,type=Path);p.add_argument('--seed',type=int,default=1801)
    a=p.parse_args();trial(a.path.resolve(),a.modeler.resolve(),a.seed)
if __name__=='__main__':main()
