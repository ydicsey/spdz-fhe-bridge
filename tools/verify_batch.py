#!/usr/bin/env python3
"""Independent ring oracle and full native output verification for feature SIMD."""
import argparse,csv,gc,hashlib,json,os,re,subprocess,tempfile,time
from pathlib import Path
import numpy as np
import validate as v
import quadratic_ir as q
import batch_ir as batch
from p0_fixture import grouped,write_fixture,file_sha256


def trial(path,binary,seed):
    p=json.loads((path/'plan.json').read_text());assert p['src']==q.source(path/'graph.json');certificate=batch.certify(p)
    manifest=json.loads((path/'manifest.json').read_text())
    assert set(manifest['artifact_hashes'])=={'plan.json','trace.csv','trace_pisa.csv','trace_pisa.tw.mem'}
    assert all(file_sha256(path/f)==h for f,h in manifest['artifact_hashes'].items())
    assert manifest['phase']==certificate and manifest['pisa']==p['estimated_pisa']
    assert sum(1 for _ in (path/'trace_pisa.csv').open())==p['estimated_pisa']
    assert all(manifest[k]==p[k] for k in ('batch','tile','input_ciphertexts','output_ciphertexts'))
    with (path/'trace.csv').open() as f:assert list(csv.reader(f))[1:]==p['rows']
    t=p['template'];n=p['src']['input']['n'];rng=np.random.default_rng(seed+2100);sk=rng.integers(-1,2,v.N);secret=[v.ntt(sk,qmod,g) for qmod,g in zip(v.QS,v.GS)];m,tw,itw=v.metadata();v.keygen(m,secret,rng)
    x=np.random.default_rng(seed+9900).integers(-20,21,(p['batch'],n));x[0,:]=np.arange(n)-2;want=q.reference(p['src'],x)[p['src']['output']]
    for z,w in t['pts'].items():
        # Constant polynomial in coefficient domain -> same value in every slot.
        for j,qmod in enumerate(v.Q):v.store(m,z,0,j,np.full(v.N,w%qmod,dtype=np.int64))
    ref={};encryption=0.;oracle=0.
    for group in p['groups']:
        lo,hi=group['start'],group['stop'];prefix=group['prefix'];size=hi-lo
        start=time.monotonic()
        for i,z in enumerate(group['inputs']):
            slots=np.zeros(v.N,dtype=np.int64);slots[:size]=x[lo:hi,i];v.encrypt(m,z,slots,secret,rng)
        encryption+=time.monotonic()-start;start=time.monotonic()
        vals={z:v.extract(m,prefix+z,2) for z in t['inputs']};vals.update({z:v.extract(m,z,1) for z in t['pts']})
        for row in t['rows']:
            op=row[0];z,a=[f.split('-')[0] for f in row[4:6]]
            if op=='relin':vals[z]=v.relin_reference(m,vals[a])
            else:
                b=row[6].split('-')[0];vals[z]=v.add(vals[a],vals[b]) if op=='add' else v.mult(vals[a],vals[b])
        for z in t['outputs']:
            for k in range(2):
                for j in range(3):v.store(ref,prefix+z,k,j,vals[z][k][j])
        del vals;oracle+=time.monotonic()-start
    with (path/'trace_pisa.tw.mem').open() as f:rows=[list(map(str.strip,r)) for r in csv.reader(f)]
    loads={r[3] for r in rows if r[:2]==['dload','poly']};stores={r[1] for r in rows if r[0]=='dstore'};assert loads<=m.keys() and stores==ref.keys(),(loads-m.keys(),stores-ref.keys(),ref.keys()-stores)
    # Avoid materializing Python integer lists for all polynomials at once.
    ip,imm=grouped(m);op,_=grouped(ref);metadata={'RNS_modulus':v.QS,'twiddle':{'ntt':[a.tolist() for a in tw],'intt':[a.tolist() for a in itw]},'immediate':imm}
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'fixture.json';out=Path(td)/'output.csv';start=time.monotonic();fixture_sha=write_fixture(f,metadata,ip,op);fixture_seconds=time.monotonic()-start;fixture_bytes=f.stat().st_size
        del m,ip,op,metadata,imm;gc.collect();start=time.monotonic()
        r=subprocess.run([str(binary),str(path/'trace_pisa.csv'),'--json',str(f),'--pof',str(out)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=900);wall=time.monotonic()-start
        (path/f'modeler-seed{seed}.log').write_text(r.stdout);assert r.returncode==0 and 'Validation: SUCCESS' in r.stdout and 'FAILURE' not in r.stdout,r.stdout[-3000:]
        start=time.monotonic();res={}
        for line in out.open():
            tag,k,rest=line.rstrip().split(',',2);assert tag=='memory' and k not in res;res[k]=np.fromstring(rest,dtype=np.uint64,sep=',')
        assert set(res)==stores and all(a.shape==(v.U,) for a in res.values())
        for k,a in ref.items():np.testing.assert_array_equal(res[k],a,err_msg=k)
        comparison=time.monotonic()-start;start=time.monotonic();observed=np.empty_like(want)
        for group in p['groups']:
            lo,hi=group['start'],group['stop']
            for i,z in enumerate(group['outputs']):
                got=v.decrypt(res,z,secret);expected=np.zeros(v.N,dtype=np.int64);expected[:hi-lo]=want[lo:hi,i];np.testing.assert_array_equal(got,expected,err_msg=z);observed[lo:hi,i]=got[:hi-lo]
        decryption=time.monotonic()-start;np.testing.assert_array_equal(observed,want)
        stats=dict(validation='PASS',seed=seed,pisa=manifest['pisa'],batch=p['batch'],tile=p['tile'],input_ciphertexts=p['input_ciphertexts'],output_ciphertexts=p['output_ciphertexts'],coefficients_checked=sum(len(a) for a in ref.values()),slots_checked=p['output_ciphertexts']*v.N,logical_outputs_checked=p['batch']*n,execution_ms=float(re.search(r'Execution: ([\d.eE+-]+)ms',r.stdout)[1]),wall_seconds=wall,encryption_seconds=encryption,reference_seconds=oracle,fixture_seconds=fixture_seconds,coefficient_comparison_seconds=comparison,decryption_seconds=decryption,fixture_bytes=fixture_bytes,fixture_sha256=fixture_sha,output_sha256=file_sha256(out),logical_output_sha256=hashlib.sha256(observed.astype('<i8').tobytes()).hexdigest(),phase=certificate)
    (path/f'verified-seed{seed}.json').write_text(json.dumps(stats,indent=2)+'\n');print(json.dumps(stats,indent=2));return stats


def main():
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):raise SystemExit('assertions required')
    p=argparse.ArgumentParser();p.add_argument('path',type=Path);p.add_argument('--modeler',required=True,type=Path);p.add_argument('--seed',type=int,default=1801);a=p.parse_args();trial(a.path.resolve(),a.modeler.resolve(),a.seed)
if __name__=='__main__':main()
