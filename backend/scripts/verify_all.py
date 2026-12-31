"""Run the full acceptance suite in two isolated QA processes with a restart."""
import os,sys,subprocess,time
from pathlib import Path
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import full

def check(script,*args):
    subprocess.run([sys.executable,"-u","backend/scripts/"+script+".py",*args],check=True)

def run():
    os.chdir(full.ROOT)
    full.config(True)
    address="http://127.0.0.1:8781"
    with httpx.Client(trust_env=False,timeout=5) as client:
        try:
            client.get(address+"/readyz")
        except httpx.ConnectError:
            pass
        else:
            raise RuntimeError("QA port 8781 in use. Check for a verification in progress.")
        full.prepare()
        check("verify_manifests")
        for i in (1,2):
            with (full.DATA/f"suite-{i}.log").open("w",encoding="utf-8") as logs:
                proc=subprocess.Popen([sys.executable,"-u","backend/full.py","--test","--skip-prepare"],
                    stdout=logs,stderr=subprocess.STDOUT)
                try:
                    for _ in range(150):
                        if proc.poll() is not None:
                            raise RuntimeError(f"QA startup failed. See data/suite-{i}.log")
                        try:
                            if client.get(address+"/readyz").is_success: break
                        except httpx.HTTPError: pass
                        time.sleep(1)
                    else: raise TimeoutError("QA startup")
                    if i==1:
                        check("verify_gpu")
                        check("verify_telemetry")
                        check("verify_controls")
                        check("verify_consistency")
                        check("verify_loop")
                    else:
                        check("verify_controls","restart")
                finally:
                    if proc.poll() is None:
                        (full.DATA/"stop-8781").touch()
                        proc.wait(timeout=45)
if __name__=="__main__":
    run()
