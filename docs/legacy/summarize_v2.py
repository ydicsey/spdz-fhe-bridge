import json, pathlib,csv
D=pathlib.Path(__file__).resolve().parents[1]/'results'
r=[json.loads(f.read_text()) for f in sorted(D.glob('*/verified-seed*.json'))];mix=json.loads((D/'mixed_keys_verification.json').read_text());neg=json.loads((D/'negative_tests.json').read_text())
comparisons=[]
for case,seed in [('matvec8',1200),('matvec16',1203),('sparse8',1201),('chain8',1202)]:
    vals={mode:next(x for x in r if x['case']==case+'_'+mode and x['seed']==seed) for mode in ('naive','bsgs','joint')}
    assert vals['naive']['output']==vals['bsgs']['output']==vals['joint']['output']
    d={'case':case,'seed':seed}
    for mode,x in vals.items():
        for metric in ('pisa','execution_ms','wall_seconds'):d[mode+'_'+metric]=x[metric]
        for key in ('rotations','decompositions'):d[mode+'_'+key]=sum(s[key] for s in x['selected'])
        d[mode+'_b']='+'.join(str(s['b']) for s in x['selected'])
    for mode in ('naive','bsgs'):
        d[mode+'_over_joint_pisa']=vals[mode]['pisa']/vals['joint']['pisa'];d[mode+'_over_joint_execution']=vals[mode]['execution_ms']/vals['joint']['execution_ms']
    comparisons.append(d)
with (D/'comparison.csv').open('w') as f:w=csv.DictWriter(f,fieldnames=list(comparisons[0]));w.writeheader();w.writerows(comparisons)
result=dict(comparisons=comparisons,matvec_runs=r,mixed_keys=mix,negative=neg,totals=dict(native_positive_runs=len(r)+len(mix['runs']),coefficient_comparisons=sum(x['coefficients_checked'] for x in r)+sum(x['coefficients_checked'] for x in mix['runs']),slot_comparisons=sum(x['slots_checked'] for x in r)+mix['slots_checked'],basis_coefficients=sum(x['logical_basis_coefficients'] for x in r)),regression=dict(kerngen_tests=45,mp_bytecode_hash_equal=4,arithmetic_pisa_mem_identical=True,cli_output_identical=True),assembler=dict(prep_rc=0,unmodified_assembler_rc=1,first_iterator_fix_assembler_rc=1,three_iterator_fix_assembler_rc=0,three_iterator_fix_linker_rc=1,linker_error='Could not find MStore with SPAD address 65 in kernel MInsts.'),limitations=['test-only fixed BGV context','public constant square matrix-vector chains only','one repeated Galois orbit and zero other orbit','local cost search with fixed layout, no general graph/layout optimum','O0 CPU modeler timings single same-seed runs; not hardware or end-to-end','HBM linker unresolved','100x runtime acceptance not reached'])
(D/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(result['totals']);print(comparisons)
