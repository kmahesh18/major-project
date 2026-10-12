#!/usr/bin/env python3
"""Evaluate a checkpoint on an explicit patch directory and write metrics JSON.

The evaluator compares the model with visible-input persistence on the same
patches. It reports the SEN12MS-CR-style MAE/SAM/PSNR/SSIM metrics together
with RMSE, per-band errors, and cloud/clear-region diagnostics. It does not
invent accuracy for this continuous regression task.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import torch
from torch.utils.data import DataLoader

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.dataset import PatchDataset
from cloudremoval.metrics import compute_metrics, metric_definitions
from cloudremoval.models.baseline import ResidualUNet
from cloudremoval.settings import external_path, get_settings
from cloudremoval.training import resolve_device


def _load_model(checkpoint_path: Path, device: torch.device) -> tuple[ResidualUNet, dict[str, Any]]:
    checkpoint = torch.load(checkpoint_path, map_location=device)
    state = checkpoint["model_state_dict"]
    config = checkpoint.get("config") or {}
    model_config = config.get("model") or {}
    base_features = int(state["enc1.conv1.weight"].shape[0])
    optical_channels = int(state["out_conv.weight"].shape[0])
    model = ResidualUNet(
        optical_channels=optical_channels,
        use_cloud_mask=bool(model_config.get("use_cloud_mask", True)),
        use_sar=bool(model_config.get("use_sar", False)),
        use_history=bool(model_config.get("use_history", False)),
        base_features=base_features,
    ).to(device)
    model.load_state_dict(state)
    model.eval()
    return model, checkpoint


def _improvement(persistence: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, direction in (
        ("mae", "lower"),
        ("rmse", "lower"),
        ("psnr", "higher"),
        ("ssim", "higher"),
        ("sam_deg", "lower"),
    ):
        old, new = persistence.get(key), model.get(key)
        if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
            result[key] = None
        elif direction == "lower":
            result[key] = round(old - new, 6)
        else:
            result[key] = round(new - old, 6)
    return result


def _markdown_report(report: dict[str, Any]) -> str:
    """Render a concise human-readable companion to the JSON report."""
    persistence = report["persistence_metrics"]
    model = report["model_metrics"]
    improvement = report["improvement_over_persistence"]
    lines = [
        "# Cloud-removal evaluation report",
        "",
        "## Provenance",
        f"- Dataset type: `{report['dataset_type']}`",
        f"- Target provenance: {report['target_provenance']}",
        f"- Device: `{report['device']}` with {report['torch_threads']} PyTorch threads",
        f"- Patches: {report['num_patches']}; parameter count: {report['parameter_count']}",
        f"- Inference time: {report['inference_seconds']} s ({report['inference_seconds_per_patch']} s/patch)",
        f"- Normalization: {report['normalization']}",
        "",
        "## Headline metrics",
        "",
    ]
    labels = {
        "mae": "MAE (lower is better)",
        "rmse": "RMSE (lower is better)",
        "psnr": "PSNR dB (higher is better)",
        "ssim": "SSIM (higher is better)",
        "sam_deg": "SAM degrees (lower is better)",
    }
    for key, label in labels.items():
        lines.append(
            f"- **{label}:** persistence `{persistence.get(key)}`; model `{model.get(key)}`; "
            f"signed improvement `{improvement.get(key)}`"
        )
    lines.extend(
        [
            "",
            "## Region diagnostics",
            f"- Cloud fraction: `{model.get('cloud_fraction')}`",
            f"- Cloud-region MAE/RMSE/PSNR/SAM: `{model.get('mae_cloud')}` / `{model.get('rmse_cloud')}` / `{model.get('psnr_cloud')}` dB / `{model.get('sam_deg_cloud')}` degrees",
            f"- Clear-region MAE/RMSE/PSNR/SAM: `{model.get('mae_clear')}` / `{model.get('rmse_clear')}` / `{model.get('psnr_clear')}` dB / `{model.get('sam_deg_clear')}` degrees",
            "",
            "## Interpretation",
            "- Accuracy is not reported because this is continuous image regression.",
            "- The smoke report is an overfit/checkpoint-path verification, not a held-out or real-satellite benchmark.",
            "- SAM requires defensible spectral channel identity; synthetic channels are only fixture channels.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--patches-dir", type=Path, required=True)
    parser.add_argument("--dataset-type", default="synthetic")
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--markdown-output", type=Path)
    args = parser.parse_args()
    if args.batch_size <= 0:
        raise ValueError("batch-size must be positive")

    settings = get_settings()
    checkpoint_path = external_path(args.checkpoint)
    patches_dir = external_path(args.patches_dir)
    device = resolve_device(args.device)
    model, checkpoint = _load_model(checkpoint_path, device)
    model_config = (checkpoint.get("config") or {}).get("model") or {}
    dataset = PatchDataset(
        patches_dir=patches_dir,
        dataset_type=args.dataset_type,
        use_sar=bool(model_config.get("use_sar", False)),
        use_history=bool(model_config.get("use_history", False)),
    )
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=False, num_workers=0)
    predictions = []
    targets = []
    optical_inputs = []
    masks = []
    valid_masks = []
    started = time.perf_counter()
    with torch.no_grad():
        for batch in loader:
            optical = batch["optical"].to(device)
            mask = batch["cloud_mask"].to(device)
            target = batch["target_clear"].to(device)
            valid = batch["valid_mask"].to(device)
            sar = batch.get("sar")
            history = batch.get("history")
            if sar is not None:
                sar = sar.to(device)
            if history is not None:
                history = history.to(device)
            predictions.append(model(optical, cloud_mask=mask, sar=sar, history=history).cpu())
            optical_inputs.append(optical.cpu())
            targets.append(target.cpu())
            masks.append(mask.cpu())
            valid_masks.append(valid.cpu())
    duration = time.perf_counter() - started
    prediction_tensor = torch.cat(predictions)
    optical_tensor = torch.cat(optical_inputs)
    target_tensor = torch.cat(targets)
    mask_tensor = torch.cat(masks)
    valid_tensor = torch.cat(valid_masks)
    model_metrics = compute_metrics(prediction_tensor, target_tensor, cloud_mask=mask_tensor, valid_mask=valid_tensor)
    persistence_metrics = compute_metrics(optical_tensor, target_tensor, cloud_mask=mask_tensor, valid_mask=valid_tensor)

    metadata_path = patches_dir / "dataset_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
    report = {
        "model_name": "ResidualUNet",
        "dataset_type": args.dataset_type,
        "target_provenance": metadata.get("target_provenance", "unknown"),
        "device": str(device),
        "torch_threads": torch.get_num_threads(),
        "parameter_count": sum(p.numel() for p in model.parameters() if p.requires_grad),
        "num_patches": len(dataset),
        "batch_size": args.batch_size,
        "inference_seconds": round(duration, 3),
        "inference_seconds_per_patch": round(duration / max(len(dataset), 1), 6),
        "checkpoint_path": str(checkpoint_path),
        "persistence_metrics": persistence_metrics,
        "model_metrics": model_metrics,
        "improvement_over_persistence": _improvement(persistence_metrics, model_metrics),
        "metric_definitions": metric_definitions(),
        "normalization": metadata.get("normalization", "unknown"),
        "evaluation_note": "Smoke evaluation only unless dataset_type and target provenance establish a valid held-out benchmark.",
    }
    output = external_path(args.output or settings.metrics_dir / "evaluation_report.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_output = external_path(
        args.markdown_output or output.with_suffix(".md")
    )
    markdown_output.write_text(_markdown_report(report), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Metrics report saved to: {output}")
    print(f"Human-readable report saved to: {markdown_output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
