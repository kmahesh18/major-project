#!/usr/bin/env python3
"""Training CLI for LISS-IV cloud removal baselines.

Supports optical-only and multimodal training, deterministic seed logging,
checkpoint save/reload, and smoke-test tiny overfit verification.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict

import torch
import yaml
from torch.utils.data import DataLoader

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.dataset import PatchDataset
from cloudremoval.data import load_jsonl, validate_real_split
from cloudremoval.losses import CloudRemovalLoss
from cloudremoval.metrics import compute_metrics
from cloudremoval.models.baseline import ResidualUNet
from cloudremoval.settings import external_path, get_settings
from cloudremoval.training import (
    parameter_count,
    resolve_device,
    run_tiny_overfit_check,
    save_checkpoint,
    seed_everything,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("train")


def main() -> int:
    parser = argparse.ArgumentParser(description="Train or test cloud removal baseline models.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/default.yaml"),
        help="Path to YAML training configuration",
    )
    parser.add_argument(
        "--patches-dir",
        type=Path,
        help="Directory containing patch subdirectories",
    )
    parser.add_argument(
        "--dataset-type",
        type=str,
        default=None,
        choices=["synthetic", "public_proxy", "real_liss4", "proxy", "real"],
        help="Explicit dataset type identifier; proxy/real are compatibility aliases",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        help="Number of training epochs (overrides config)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        help="Batch size (overrides config)",
    )
    parser.add_argument(
        "--lr",
        type=float,
        help="Learning rate (overrides config)",
    )
    parser.add_argument(
        "--overfit-check",
        action="store_true",
        help="Run 2-sample tiny overfit check and deterministic checkpoint reload verification",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Directory for saving checkpoints (defaults to $CLOUDREMOVAL_DATA_ROOT/checkpoints)",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        help="JSON metrics report path (defaults to $CLOUDREMOVAL_DATA_ROOT/metrics)",
    )
    parser.add_argument(
        "--device",
        choices=["auto", "cpu", "cuda"],
        default="auto",
        help="Execution device; auto keeps CUDA support and falls back to CPU",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        help="Accepted real_liss4 split manifest required for real-data training",
    )
    parser.add_argument(
        "--scenes",
        type=Path,
        help="Scene JSONL paired with --manifest for real-data evidence validation",
    )

    args = parser.parse_args()
    settings = get_settings()

    # Load YAML config
    config: Dict[str, Any] = {}
    if args.config.is_file():
        with open(args.config, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}

    train_cfg = config.get("training", {})
    model_cfg = config.get("model", {})
    data_cfg = config.get("data", {})

    seed = train_cfg.get("seed", 42)
    seed_everything(seed)

    epochs = args.epochs or train_cfg.get("epochs", 10)
    batch_size = args.batch_size or train_cfg.get("batch_size", 4)
    lr = args.lr or train_cfg.get("learning_rate", 1e-4)
    dataset_type = args.dataset_type or data_cfg.get("dataset_type", "synthetic")
    dataset_type = {"proxy": "public_proxy", "real": "real_liss4"}.get(dataset_type, dataset_type)
    if dataset_type == "real_liss4":
        if not args.manifest or not args.scenes:
            raise ValueError("real_liss4 training requires both --manifest and --scenes")
        manifest_path = external_path(args.manifest)
        scenes_path = external_path(args.scenes)
        if not manifest_path.is_file() or not scenes_path.is_file():
            raise ValueError("real_liss4 training manifest or scene JSONL does not exist")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        gate = validate_real_split(manifest, load_jsonl(scenes_path))
        if not gate["ready"]:
            raise ValueError("real_liss4 evidence gate failed: " + " | ".join(gate["errors"][:12]))
    if args.overfit_check and dataset_type != "synthetic":
        raise ValueError("--overfit-check is reserved for synthetic smoke fixtures")
    num_workers = int(train_cfg.get("num_workers", 0))
    if num_workers < 0:
        raise ValueError("num_workers must be non-negative")
    device = resolve_device(args.device)

    use_sar = model_cfg.get("use_sar", False)
    use_history = model_cfg.get("use_history", False)
    use_cloud_mask = model_cfg.get("use_cloud_mask", True)

    out_dir = external_path(args.output_dir or settings.checkpoints_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Locate patches
    patches_dir = external_path(args.patches_dir or settings.patches_dir)

    logger.info("Initializing PatchDataset from: %s (Type: %s)", patches_dir, dataset_type)
    try:
        dataset = PatchDataset(
            patches_dir=patches_dir,
            dataset_type=dataset_type,
            use_sar=use_sar,
            use_history=use_history,
        )
        logger.info("Loaded %d patches.", len(dataset))
    except Exception as e:
        logger.error("Failed to load dataset: %s", e)
        return 1

    # Overfit smoke check mode
    if args.overfit_check:
        print("\n" + "=" * 60)
        print("RUNNING TINY OVERFIT & CHECKPOINT RELOAD SMOKE CHECK")
        print("=" * 60)
        success, report = run_tiny_overfit_check(
            dataset=dataset,
            epochs=40,
            lr=1e-3,
            checkpoint_dir=out_dir,
            device=device,
        )
        report["model_name"] = model_cfg.get("name", "optical_residual_unet")
        report["normalization"] = "float32 optical/target values in [0, 1]"
        report["target_provenance"] = "deterministic synthetic fixture"
        report_path = external_path(
            args.report_path or settings.metrics_dir / "synthetic_cpu_smoke_report.json"
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Initial loss:          {report['initial_loss']}")
        print(f"Final loss (Epoch {report['epochs']}): {report['final_loss']}")
        print(f"Loss reduction passed: {report['loss_reduced']}")
        print(f"Deterministic reload:  {report['deterministic_reload']}")
        print(f"Checkpoint saved to:   {report['checkpoint_path']}")
        print(f"Metrics report saved:  {report_path}")
        print(f"Final metrics on batch: {json.dumps(report['final_metrics'], indent=2)}")
        print("=" * 60)

        if success:
            print("SMOKE TEST PASSED: Model overfits cleanly and checkpoint reload is bitwise consistent.\n")
            return 0
        else:
            print("SMOKE TEST FAILED: Verification criteria not met.\n")
            return 1

    # Standard training loop
    logger.info("Using device: %s", device)

    model = ResidualUNet(
        optical_channels=model_cfg.get("optical_channels", 3),
        use_cloud_mask=use_cloud_mask,
        use_sar=use_sar,
        use_history=use_history,
        base_features=model_cfg.get("base_features", 32),
    ).to(device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    criterion = CloudRemovalLoss(cloud_weight=0.7, ssim_weight=0.2)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=True, num_workers=num_workers)

    logger.info("Starting training: %d epochs, batch size %d, lr %s", epochs, batch_size, lr)
    started = time.perf_counter()
    epoch_losses = []

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        batches = 0

        for batch in loader:
            opt = batch["optical"].to(device)
            mask = batch["cloud_mask"].to(device) if use_cloud_mask else None
            valid = batch["valid_mask"].to(device)
            sar = batch["sar"].to(device) if use_sar and "sar" in batch else None
            hist = batch["history"].to(device) if use_history and "history" in batch else None
            tgt = batch["target_clear"].to(device)

            optimizer.zero_grad()
            pred = model(opt, cloud_mask=mask, sar=sar, history=hist)
            loss = criterion(pred, tgt, cloud_mask=mask, valid_mask=valid)
            loss.backward()
            optimizer.step()

            total_loss += float(loss.item())
            batches += 1

        avg_loss = total_loss / max(batches, 1)
        epoch_losses.append(round(avg_loss, 6))
        logger.info("Epoch [%d/%d] Loss: %.5f", epoch, epochs, avg_loss)

        if epoch % train_cfg.get("checkpoint_every", 1) == 0 or epoch == epochs:
            # Eval on last batch
            model.eval()
            with torch.no_grad():
                pred = model(opt, cloud_mask=mask, sar=sar, history=hist)
                metrics = compute_metrics(pred, tgt, cloud_mask=mask, valid_mask=valid)

            ckpt_file = out_dir / f"baseline_epoch_{epoch:03d}.pt"
            save_checkpoint(
                model=model,
                optimizer=optimizer,
                epoch=epoch,
                metrics=metrics,
                path=ckpt_file,
                extra_config=config,
            )

    logger.info("Training complete. Final checkpoint saved to: %s", ckpt_file)
    report = {
        "model_name": model_cfg.get("name", "optical_residual_unet"),
        "dataset_type": dataset_type,
        "device": str(device),
        "torch_threads": torch.get_num_threads(),
        "parameter_count": parameter_count(model),
        "num_patches": len(dataset),
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": lr,
        "epoch_losses": epoch_losses,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "checkpoint_path": str(ckpt_file),
        "final_metrics": metrics,
        "normalization": "float32 optical/target values in [0, 1]",
        "metric_scope": "last training batch; use the evaluation report for held-out metrics",
    }
    report_path = external_path(args.report_path or settings.metrics_dir / "training_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    logger.info("Metrics report saved to: %s", report_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
