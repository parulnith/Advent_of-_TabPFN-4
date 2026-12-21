"""Fetch pinned course companion and prepare the chronological lab benchmark."""

from pathlib import Path
import subprocess
import hashlib
import requests
import pandas as pd
import numpy as np


repo = Path(".deps/tabpfn-agent")
rev = "9fe0aa9168b538e6e6806cb58240eb57ab5cd934"
if not repo.exists():
    subprocess.run(
        [
            "git",
            "clone",
            "https://github.com/TuanaCelik/tabpfn-agent.git",
            str(repo),
        ],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "checkout", rev], check=True)
if (
    subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    != rev
):
    raise RuntimeError("Unexpected course revision")


def fetch(path, url, digest):
    if not path.exists():
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        content = response.content
    else:
        content = path.read_bytes()
    if (
        hashlib.new("md5" if len(digest) == 32 else "sha256", content).hexdigest()
        != digest
    ):
        raise ValueError(f"Unexpected checksum for {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


out = Path("data")
out.mkdir(exist_ok=True)
source = out / "Monitor_Fri_Aug_09_2024.xlsx"
fetch(
    source,
    "https://zenodo.org/records/17107426/files/" + source.name + "?download=1",
    "ef26be3ffbb23eefd556400a6403f129",
)
raw = pd.read_excel(source).sort_values("Timestamp")
df = raw[["Timestamp", "volt_A", "volt_B", "volt_C", "I_A", "I_B", "I_C"]].copy()
df.columns = ["timestamp", "vr", "vy", "vb", "ir", "iy", "ib"]
df.insert(0, "meter_id", "LAB")
df.to_csv(out / "original.csv", index=False)
rng = np.random.default_rng(42)
df["anomaly_type"] = "reference"
# One observation per original timestamp. Reference means unchanged, not inspected.
for i in rng.choice(len(df), size=len(df) // 2, replace=False):
    if rng.random() < 0.5:
        col = rng.choice(["vr", "vy", "vb"])
        df.loc[i, col] *= rng.uniform(0.70, 0.97)
        df.loc[i, "anomaly_type"] = "voltage dip"
    else:
        col = rng.choice(["ir", "iy", "ib"])
        df.loc[i, col] += rng.uniform(0.6, 2.2)
        df.loc[i, "anomaly_type"] = "current spike"
df.iloc[320:].to_csv(out / "test.csv", index=False)
df.loc[df.index[320:], "anomaly_type"] = ""
df.to_csv(out / "demo.csv", index=False, float_format="%.5f")

from feeder import make_feeder, make_large_sample

make_feeder().to_csv(out / "feeder.csv", index=False)

make_large_sample(out)

from fleet import generate
generate(out)
