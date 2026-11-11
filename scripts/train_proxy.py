"""Train CloudBridge-IN ResidualUNet on Akash-LISS4-CR proxy LISS-IV data.

This trains on REAL LISS-IV satellite tiles (public proxy via HuggingFace),
demonstrating cloud removal capability on actual satellite imagery.

Usage:
    .venv/bin/python scripts/train_proxy.py [--max-train N] [--max-val N] [--epochs E]
                                            [--batch-size B] [--use-sar] [--lr LR]

All results are labeled as 'proxy' data per AGENTS.md rules.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cloudremoval.hf_dataset import AkashLISS4Dataset, create_proxy_dataloaders
from cloudremoval.losses import CloudRemovalLoss
from cloudremoval.metrics import MetricAccumulator, compute_metrics
from cloudremoval.models.baseline import ResidualUNet
from cloudremoval.training import (
    parameter_count,
    resolve_device,
    save_checkpoint,
    seed_everything,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("train_proxy")


def train_one_epoch(
    model: nn.Module,
    loader: DataLoader,
    criterion: CloudRemovalLoss,
    optimizer: torch.optim.Optimizer,
    device: torch.device,
    epoch: int,
    use_sar: bool = False,
) -> dict:
    """Train for one epoch, return loss statistics."""
    model.train()
    running_loss = 0.0
    num_batches = 0

    for batch_idx, batch in enumerate(loader):
        optical = batch["optical"].to(device)
        cloud_mask = batch["cloud_mask"].to(device)
        target = batch["target_clear"].to(device)
        valid_mask = batch["valid_mask"].to(device)

        sar = batch.get("sar")
        if use_sar and sar is not None:
            sar = sar.to(device)
        else:
            sar = None

        optimizer.zero_grad()
        pred = model(optical, cloud_mask=cloud_mask, sar=sar)
        loss = criterion(pred, target, cloud_mask=cloud_mask, valid_mask=valid_mask)
        loss.backward()

        # Gradient clipping for stability
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()

        running_loss += loss.item()
        num_batches += 1

        if batch_idx % 50 == 0:
            logger.info(
                "  Epoch %d | Batch %d/%d | Loss: %.6f",
                epoch, batch_idx, len(loader), loss.item(),
            )

    avg_loss = running_loss / max(num_batches, 1)
    return {"avg_loss": round(avg_loss, 6), "num_batches": num_batches}


@torch.no_grad()
def validate(
    model: nn.Module,
    loader: DataLoader,
    criterion: CloudRemovalLoss,
    device: torch.device,
    use_sar: bool = False,
) -> dict:
    """Validate model and compute metrics."""
    model.eval()
    running_loss = 0.0
    num_batches = 0
    accumulator = MetricAccumulator(max_val=1.0)
    persistence_accumulator = MetricAccumulator(max_val=1.0)

    for batch in loader:
        optical = batch["optical"].to(device)
        cloud_mask = batch["cloud_mask"].to(device)
        target = batch["target_clear"].to(device)
        valid_mask = batch["valid_mask"].to(device)

        sar = batch.get("sar")
        if use_sar and sar is not None:
            sar = sar.to(device)
        else:
            sar = None

        pred = model(optical, cloud_mask=cloud_mask, sar=sar)
        loss = criterion(pred, target, cloud_mask=cloud_mask, valid_mask=valid_mask)

        running_loss += loss.item()
        num_batches += 1

        # Accumulate metrics
        accumulator.update(pred, target, cloud_mask=cloud_mask, valid_mask=valid_mask)
        persistence_accumulator.update(
            optical, target, cloud_mask=cloud_mask, valid_mask=valid_mask
        )

    avg_loss = running_loss / max(num_batches, 1)
    metrics = accumulator.compute()
    persistence = persistence_accumulator.compute()

    return {
        "val_loss": round(avg_loss, 6),
        "num_batches": num_batches,
        "model_metrics": metrics,
        "persistence_baseline": persistence,
    }


def save_visual_samples(
    model: nn.Module,
    dataset: AkashLISS4Dataset,
    device: torch.device,
    output_dir: Path,
    num_samples: int = 8,
    use_sar: bool = False,
):
    """Save visual comparison grids: cloudy → predicted → ground truth."""
    from PIL import Image

    model.eval()
    output_dir.mkdir(parents=True, exist_ok=True)

    indices = list(range(min(num_samples, len(dataset))))

    for idx in indices:
        sample = dataset[idx]
        optical = sample["optical"].unsqueeze(0).to(device)
        cloud_mask = sample["cloud_mask"].unsqueeze(0).to(device)
        target = sample["target_clear"]

        sar = sample.get("sar")
        if use_sar and sar is not None:
            sar = sar.unsqueeze(0).to(device)
        else:
            sar = None

        with torch.no_grad():
            pred = model(optical, cloud_mask=cloud_mask, sar=sar)

        pred_np = pred.squeeze(0).cpu().numpy()
        cloudy_np = sample["optical"].numpy()
        target_np = target.numpy()
        mask_np = sample["cloud_mask"].numpy()

        # Create comparison image: [cloudy | predicted | ground truth]
        # Use bands as RGB (bands are Green, Red, NIR - use R,G,B order for display)
        def to_rgb(arr):
            """Convert [C, H, W] to [H, W, 3] RGB uint8."""
            # Bands: 0=Green, 1=Red, 2=NIR → display as R=band1, G=band0, B=band2
            rgb = np.stack([arr[1], arr[0], arr[2]], axis=-1)
            rgb = np.clip(rgb * 255, 0, 255).astype(np.uint8)
            return rgb

        cloudy_rgb = to_rgb(cloudy_np)
        pred_rgb = to_rgb(pred_np)
        target_rgb = to_rgb(target_np)

        # Cloud mask overlay (make cloudy regions slightly red)
        mask_overlay = cloudy_rgb.copy()
        cloud_pixels = mask_np[0] > 0.5
        mask_overlay[cloud_pixels, 0] = np.minimum(
            mask_overlay[cloud_pixels, 0].astype(int) + 60, 255
        ).astype(np.uint8)

        # Combine into grid
        gap = 4
        h, w = cloudy_rgb.shape[:2]
        grid = np.ones((h, w * 4 + gap * 3, 3), dtype=np.uint8) * 255
        grid[:, :w] = cloudy_rgb
        grid[:, w + gap:2 * w + gap] = mask_overlay
        grid[:, 2 * (w + gap):3 * w + 2 * gap] = pred_rgb
        grid[:, 3 * (w + gap):4 * w + 3 * gap] = target_rgb

        img = Image.fromarray(grid)
        cloud_class = sample.get("cloud_class", "unk")
        img.save(output_dir / f"sample_{idx}_{cloud_class}.png")

    logger.info("Saved %d visual samples to %s", len(indices), output_dir)


def main():
    parser = argparse.ArgumentParser(description="Train on Akash-LISS4-CR proxy data")
    parser.add_argument("--max-train", type=int, default=2000,
                        help="Max training tiles (default: 2000)")
    parser.add_argument("--max-val", type=int, default=500,
                        help="Max validation tiles (default: 500)")
    parser.add_argument("--epochs", type=int, default=5,
                        help="Number of training epochs (default: 5)")
    parser.add_argument("--batch-size", type=int, default=8,
                        help="Batch size (default: 8)")
    parser.add_argument("--lr", type=float, default=1e-4,
                        help="Learning rate (default: 1e-4)")
    parser.add_argument("--use-sar", action="store_true",
                        help="Include Sentinel-1 SAR data")
    parser.add_argument("--base-features", type=int, default=32,
                        help="Base features for U-Net (default: 32)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", type=str, default="auto")
    parser.add_argument("--output-dir", type=str,
                        default="data/liss4-cloud-removal-data/proxy_results")
    args = parser.parse_args()

    seed_everything(args.seed)
    device = resolve_device(args.device)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir = output_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    logger.info("=" * 60)
    logger.info("CloudBridge-IN: Training on PROXY LISS-IV data")
    logger.info("  Dataset: Akash-LISS4-CR (HuggingFace)")
    logger.info("  Data type: PUBLIC PROXY (Sentinel-1 SAR, not EOS-04)")
    logger.info("  Device: %s", device)
    logger.info("  Max train: %d, Max val: %d", args.max_train, args.max_val)
    logger.info("  Epochs: %d, Batch: %d, LR: %g", args.epochs, args.batch_size, args.lr)
    logger.info("  SAR: %s", args.use_sar)
    logger.info("=" * 60)

    # Create datasets and dataloaders
    train_loader, val_loader, train_ds, val_ds = create_proxy_dataloaders(
        batch_size=args.batch_size,
        max_train=args.max_train,
        max_val=args.max_val,
        use_sar=args.use_sar,
        num_workers=0,  # 0 workers for stability with HF datasets
    )

    logger.info("Train tiles: %d, Val tiles: %d", len(train_ds), len(val_ds))
    logger.info("Train batches: %d, Val batches: %d", len(train_loader), len(val_loader))

    # Create model
    model = ResidualUNet(
        optical_channels=OPTICAL_BANDS,
        use_cloud_mask=True,
        use_sar=args.use_sar,
        sar_channels=2,
        use_history=False,
        base_features=args.base_features,
    ).to(device)

    params = parameter_count(model)
    logger.info("Model: ResidualUNet (%d parameters)", params)

    # Loss and optimizer
    criterion = CloudRemovalLoss(cloud_weight=0.7, ssim_weight=0.2)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=args.lr, weight_decay=1e-4
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.epochs, eta_min=1e-6
    )

    # Training loop
    best_val_psnr = 0.0
    history = []
    start_time = time.time()

    for epoch in range(1, args.epochs + 1):
        epoch_start = time.time()

        # Train
        train_stats = train_one_epoch(
            model, train_loader, criterion, optimizer, device, epoch,
            use_sar=args.use_sar,
        )

        # Validate
        val_stats = validate(
            model, val_loader, criterion, device,
            use_sar=args.use_sar,
        )

        scheduler.step()

        epoch_time = time.time() - epoch_start
        val_psnr = val_stats["model_metrics"].get("psnr", 0) or 0
        val_ssim = val_stats["model_metrics"].get("ssim", 0) or 0
        persist_psnr = val_stats["persistence_baseline"].get("psnr", 0) or 0

        logger.info(
            "Epoch %d/%d | Train Loss: %.6f | Val Loss: %.6f | "
            "PSNR: %.2f (persist: %.2f) | SSIM: %.4f | Time: %.1fs",
            epoch, args.epochs,
            train_stats["avg_loss"], val_stats["val_loss"],
            val_psnr, persist_psnr, val_ssim, epoch_time,
        )

        # Record history
        epoch_record = {
            "epoch": epoch,
            "train_loss": train_stats["avg_loss"],
            "val_loss": val_stats["val_loss"],
            "val_psnr": val_psnr,
            "val_ssim": val_ssim,
            "persistence_psnr": persist_psnr,
            "lr": optimizer.param_groups[0]["lr"],
            "epoch_time_s": round(epoch_time, 1),
        }
        history.append(epoch_record)

        # Save best checkpoint
        if val_psnr > best_val_psnr:
            best_val_psnr = val_psnr
            save_checkpoint(
                model, optimizer, epoch,
                val_stats["model_metrics"],
                ckpt_dir / "best_proxy_checkpoint.pt",
                extra_config={
                    "model": {
                        "name": "CloudBridge-IN_ResidualUNet",
                        "optical_channels": OPTICAL_BANDS,
                        "use_cloud_mask": True,
                        "use_sar": args.use_sar,
                        "use_history": False,
                        "base_features": args.base_features,
                    },
                    "dataset": {
                        "type": "proxy",
                        "source": "Akash-LISS4-CR (HuggingFace)",
                        "sar_type": "Sentinel-1 VV/VH (NOT EOS-04/RISAT)",
                        "train_tiles": len(train_ds),
                        "val_tiles": len(val_ds),
                    },
                    "training": {
                        "seed": args.seed,
                        "lr": args.lr,
                        "batch_size": args.batch_size,
                        "epochs": args.epochs,
                    },
                },
            )

        # Save latest checkpoint
        save_checkpoint(
            model, optimizer, epoch,
            val_stats["model_metrics"],
            ckpt_dir / "latest_proxy_checkpoint.pt",
        )

    total_time = time.time() - start_time

    # Generate visual results
    logger.info("Generating visual comparison samples...")
    save_visual_samples(
        model, val_ds, device,
        output_dir / "visual_results",
        num_samples=8,
        use_sar=args.use_sar,
    )

    # Save training report
    report = {
        "experiment": "CloudBridge-IN proxy training",
        "dataset_type": "PROXY (Akash-LISS4-CR, HuggingFace)",
        "warning": "This uses Sentinel-1 SAR, NOT EOS-04/RISAT. Results are proxy only.",
        "model": {
            "name": "ResidualUNet",
            "parameters": params,
            "base_features": args.base_features,
            "use_sar": args.use_sar,
        },
        "data": {
            "train_tiles": len(train_ds),
            "val_tiles": len(val_ds),
            "tile_size": 256,
        },
        "training": {
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "lr": args.lr,
            "seed": args.seed,
            "total_time_s": round(total_time, 1),
            "device": str(device),
        },
        "best_val_psnr": best_val_psnr,
        "history": history,
        "final_validation": val_stats,
    }

    report_path = output_dir / "proxy_training_report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    logger.info("Training report saved to %s", report_path)

    logger.info("=" * 60)
    logger.info("TRAINING COMPLETE")
    logger.info("  Best val PSNR: %.2f dB", best_val_psnr)
    logger.info("  Total time: %.1f minutes", total_time / 60)
    logger.info("  Results: %s", output_dir)
    logger.info("=" * 60)


OPTICAL_BANDS = 3

if __name__ == "__main__":
    main()
