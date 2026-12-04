import sys, json
sys.path[0:0]=["D:/create/DATN/AI-Guardrails","D:/create/DATN/AI-Guardrails/src"]
from pathlib import Path
import pandas as pd
from eval.m1_ood import JsonTokClassifier
d=pd.read_parquet("data/processed/finetune/v1/aig_pg2_v1.parquet")
clf=JsonTokClassifier(Path("test-research/models/horizon-pig-base").resolve(),"cuda",True)
d["horizon"]=[clf.score(t) for t in d.text]
d[["id","horizon"]].to_parquet("var/v1_horizon_scores.parquet",index=False)
print("done",len(d))
