"""Translate the actual native post-DCE graph to legacy trace CSV; Mapper owns kernel composition."""
import pathlib,json
import vector_validation as vv,validate as v
import os
D=pathlib.Path(os.environ['FHE_RESULTS_DIR']).resolve();nodes=v.base.graph(D/'graph.json')
for mode,packed,lazy in [('scalar_immediate',False,False),('packed_immediate',True,False),('packed_lazy',True,True)]:
 p=D/mode;p.mkdir(exist_ok=True);ker,plan,groups=vv.lower(nodes,packed,lazy);(p/'program.ker').write_text(ker);(p/'plan.json').write_text(json.dumps(plan));(p/'groups.json').write_text(json.dumps(groups));shapes={};rows=[]
 for line in ker.splitlines():
  op,*a=line.split()
  if op=='DATA':shapes[a[0]]=int(a[1])
  elif op!='CONTEXT':rows.append(','.join([op.lower(),'BGV','16384','4']+[f'{x}-{shapes[x]}-3' for x in a]))
 (p/'trace.csv').write_text('op,scheme,n,key_rns,output,input0,input1\n'+'\n'.join(rows)+'\n')
