import argparse
from pathlib import Path
from retail.data.features import gold
from retail.data.ingest import bronze, silver

def prepare(source, lake):
    captured = bronze(source, lake)
    print("Bronze", captured, flush=True)
    typed = silver(captured, lake)
    print("Silver", typed, flush=True)
    features = gold(typed, lake)
    print("Gold", features, flush=True)
    return features

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--lake", type=Path, default=Path("lake"))
    a = p.parse_args()
    prepare(a.source, a.lake)
