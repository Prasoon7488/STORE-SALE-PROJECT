"""Break one generated input, capture the failing process, repair the same bytes and rerun."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
import pandas as pd
from retail.contract import write_json
from workshop.fixtures import raw_fixture

def demonstrate(report):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        raw_fixture(root/"raw")
        path=root/"raw/train.csv"
        original=path.read_bytes()
        pd.read_csv(path).drop(columns="sales").to_csv(path,index=False)
        cmd=[sys.executable,"-m","retail.data.prepare","--source",str(root/"raw"),"--lake",str(root/"lake")]
        red=subprocess.run(cmd,capture_output=True,text=True)
        assert red.returncode and "train: required columns" in red.stderr
        path.write_bytes(original)
        green=subprocess.run(cmd,capture_output=True,text=True)
        assert green.returncode==0,green.stderr
        evidence={"step":"Prepare fixture data","broken_input":"train.csv missing sales","red_exit":red.returncode,
                  "error":red.stderr.strip().splitlines()[-1],"repair":"Restore the original sales column",
                  "green_exit":green.returncode,"command":"python -m workshop.red_green",
                  "green_stdout":green.stdout.splitlines()[-1].split("gold")[-1].replace(str(root),"TEMP")}
        report.parent.mkdir(parents=True,exist_ok=True)
        write_json(report,evidence)
        print(evidence)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=Path("reports/red-green.json"))
    demonstrate(p.parse_args().out)
