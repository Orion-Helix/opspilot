"""Offline YAML/configuration checks. Never invokes kubectl or applies manifests."""
from pathlib import Path
import subprocess,sys,json,shutil,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import full
os.chdir(full.ROOT)
full.config(True)
run=subprocess.run
chart="deploy/helm/opspilot"
helm=shutil.which("helm") or full.DATA/"tools/windows-amd64/helm.exe"
result={}
run(full.COMPOSE+["config","-q"],check=True)
result["local_compose"]="parsed"
def parse(files,resources=False):
    script="""const yaml=require('./services/pi-agent/node_modules/yaml');
    const data=yaml.parseAllDocuments(require('fs').readFileSync(0,'utf8'));
    const kinds=data.map(d=>{if(d.errors.length)throw d.errors[0]; const x=d.toJS();
    if(!x || !x.kind || !x.apiVersion || !x.metadata?.name) throw Error('missing metadata');
    return x.kind;}); console.log(JSON.stringify(kinds));""" if resources else """const yaml=require('./services/pi-agent/node_modules/yaml');
    const data=yaml.parse(require('fs').readFileSync(0,'utf8')); if(!data) throw Error("empty");
    console.log(JSON.stringify(Object.keys(data)));"""
    return json.loads(subprocess.check_output(["node","-e",script],input=files))
result["k8s"]={p.name:parse(p.read_bytes(),True) for p in Path("deploy/k8s").glob("*.yaml*")}
result["chart"]={p.name:parse(p.read_bytes()) for p in Path(chart).glob("*.yaml")}
result["original_compose"]=parse(Path("docker-compose.yml").read_bytes())
if Path(helm).exists():
    run([helm,"lint",chart],check=True)
    rendered=subprocess.check_output([helm,"template","opspilot",chart])
    result["helm_rendered"]=parse(rendered,True)
    result["helm_version"]=subprocess.check_output([helm,"version","--short"],text=True).strip()
else:
    result["helm_rendered"]=None
    print("Helm executable unavailable; parsed Chart.yaml and values.yaml only.")
result["cluster_deployed"]=False
Path("backend/evaluation/manifests.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
print("YAML OK",len(result["k8s"]),"Kubernetes files,",len(result["helm_rendered"] or []),"rendered objects")
