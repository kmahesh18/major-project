#!/usr/bin/env python3
"""Read-only project audit, plus an ignored versioned inventory report. No training."""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import rasterio
import torch

from cloudremoval.data import write_artifact
from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import REPOSITORY_ROOT, get_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-archives", action="store_true")
    args = parser.parse_args()
    root = get_settings().data_root
    archives = []
    for path in sorted((root / "raw").glob("*.zip")):
        row = {"path": str(path.relative_to(REPOSITORY_ROOT)), "bytes": path.stat().st_size}
        if args.verify_archives:
            row["sha256"] = sha256_file(path)
            with zipfile.ZipFile(path) as zf:
                row["crc_ok"] = zf.testzip() is None
                row["members"] = [item.filename for item in zf.infolist()]
        archives.append(row)
    checkpoints = []
    for path in sorted((root / "checkpoints").rglob("*.pt")):
        checkpoint = torch.load(path, weights_only=True, map_location="cpu")
        state = checkpoint["model_state_dict"]
        checkpoints.append({"path": str(path.relative_to(REPOSITORY_ROOT)), "sha256": sha256_file(path),
                            "bytes": path.stat().st_size, "epoch": checkpoint.get("epoch"),
                            "config_keys": sorted(checkpoint.get("config", {})),
                            "input_channels": list(state["enc1.conv1.weight"].shape)[1],
                            "output_channels": list(state["out_conv.weight"].shape)[0],
                            "finite_weights": all(bool(torch.isfinite(v).all()) for v in state.values())})
    manifests = []
    for path in sorted((root / "manifests").rglob("*.jsonl")):
        if "history" in path.parts:
            continue
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        manifests.append({"path": str(path.relative_to(root)), "rows": len(rows),
                          "fields": sorted({key for row in rows for key in row})})
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in {"MemTotal", "MemAvailable", "SwapTotal"}:
            memory[key + "_KiB"] = int(value.strip().split()[0])
    report = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "git_status": subprocess.check_output(["git", "status", "--short"], text=True).splitlines(),
        "source_files": sorted(str(p.relative_to(REPOSITORY_ROOT)) for folder in ("src", "scripts", "tests", "configs")
                               for p in (REPOSITORY_ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts),
        "environment": {"python": platform.python_version(), "torch": str(torch.__version__), "numpy": np.__version__,
                        "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__,
                        "cuda_available": torch.cuda.is_available(), "memory": memory,
                        "disk_free_bytes": shutil.disk_usage(root).free},
        "archives": archives, "checkpoints": checkpoints, "manifests": manifests,
        "standalone_rasters": [str(p.relative_to(root)) for p in root.rglob("*.tif")],
        "findings_at_start_of_milestone": [
            "Existing model is a 505571-parameter residual U-Net; no diffusion implementation found.",
            "Legacy synthetic checkpoint loads but config is empty; same two training patches were evaluated.",
            "Legacy train accepts a real_liss4 label without QC evidence; must gate before any optimization.",
            "Legacy loss and metrics do not mask invalid targets; SAM applied to synthetic channels is not physical validation.",
            "Legacy perfect-image PSNR is artificially 100 dB; undefined zero-vector region SAM can fail.",
            "No scene-safe split or real georeferenced inference contract in legacy checkpoint.",
            "Bhoonidhi cache still used home directory; moved to ignored project-local cache for future requests.",
        ],
        "training_ran": False,
    }
    out = root / "qc" / "project_audit.json"
    write_artifact(out, report)
    print(f"Audit: {out}; {len(archives)} archives, {len(checkpoints)} checkpoints; no training")


if __name__ == "__main__":
    main()
