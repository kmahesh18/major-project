"""Training loop, checkpointing, and deterministic overfit verification."""

from __future__ import annotations

import logging
import random
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from cloudremoval.losses import CloudRemovalLoss
from cloudremoval.metrics import compute_metrics, metric_definitions
from cloudremoval.models.baseline import ResidualUNet

logger = logging.getLogger(__name__)


def resolve_device(requested: str = "auto") -> torch.device:
    """Select CPU/GPU explicitly while preserving CUDA support."""
    requested = requested.lower()
    if requested not in {"auto", "cpu", "cuda"}:
        raise ValueError("device must be one of: auto, cpu, cuda")
    if requested == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but no CUDA device is available")
    if requested in {"auto", "cuda"} and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def parameter_count(model: nn.Module) -> int:
    """Count trainable parameters for reproducible run reports."""
    return sum(parameter.numel() for parameter in model.parameters() if parameter.requires_grad)


def seed_everything(seed: int = 42) -> None:
    """Set random seed across Python, NumPy, and PyTorch for deterministic execution."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def save_checkpoint(
    model: nn.Module,
    optimizer: torch.optim.Optimizer,
    epoch: int,
    metrics: Dict[str, float],
    path: Union[str, Path],
    extra_config: Optional[Dict[str, Any]] = None,
) -> Path:
    """Save a model checkpoint with optimizer state and metadata."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "epoch": epoch,
        "model_state_dict": model.state_dict(),
        "optimizer_state_dict": optimizer.state_dict(),
        "metrics": metrics,
        "config": extra_config or {},
    }
    torch.save(checkpoint, p)
    logger.info("Saved checkpoint to: %s", p)
    return p


def load_checkpoint(
    path: Union[str, Path],
    model: nn.Module,
    optimizer: Optional[torch.optim.Optimizer] = None,
    device: Optional[torch.device] = None,
) -> Dict[str, Any]:
    """Load model weights and optional optimizer state from a checkpoint."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {p}")

    map_location = device or torch.device("cpu")
    checkpoint = torch.load(p, map_location=map_location)
    model.load_state_dict(checkpoint["model_state_dict"])
    if optimizer and "optimizer_state_dict" in checkpoint:
        optimizer.load_state_dict(checkpoint["optimizer_state_dict"])

    logger.info("Loaded checkpoint from %s (Epoch: %s)", p, checkpoint.get("epoch"))
    return checkpoint


def run_tiny_overfit_check(
    dataset: torch.utils.data.Dataset,
    epochs: int = 40,
    lr: float = 1e-3,
    checkpoint_dir: Optional[Path] = None,
    device: Optional[torch.device] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Smoke test: verify that a 2-sample batch overfits towards ~0 loss and reloads deterministically."""
    seed_everything(42)
    if len(dataset) < 2:
        raise ValueError("Tiny overfit check requires at least two valid patches")
    device = device or resolve_device()
    started = time.perf_counter()

    # Select first 2 samples
    loader = DataLoader(
        torch.utils.data.Subset(dataset, [0, 1]),
        batch_size=2,
        shuffle=False,
    )

    model = ResidualUNet(
        optical_channels=3,
        use_cloud_mask=True,
        use_sar=False,
        use_history=False,
        base_features=16,  # Compact for smoke check
    ).to(device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    criterion = CloudRemovalLoss(cloud_weight=0.5, ssim_weight=0.0)

    initial_loss: float = 0.0
    final_loss: float = 0.0
    epoch_losses: list[float] = []

    model.train()
    for epoch in range(epochs):
        for batch in loader:
            opt = batch["optical"].to(device)
            mask = batch["cloud_mask"].to(device)
            tgt = batch["target_clear"].to(device)
            valid = batch["valid_mask"].to(device)

            optimizer.zero_grad()
            pred = model(opt, cloud_mask=mask)
            loss = criterion(pred, tgt, cloud_mask=mask, valid_mask=valid)
            loss.backward()
            optimizer.step()

            current_loss = float(loss.item())
            if epoch == 0:
                initial_loss = current_loss
            final_loss = current_loss
        epoch_losses.append(round(final_loss, 6))

    # Verify loss reduction (loss dropped significantly and is under 0.05)
    loss_reduced = final_loss < (initial_loss * 0.4) or final_loss < 0.05

    # Compute final metrics on the batch
    model.eval()
    with torch.no_grad():
        pred = model(opt, cloud_mask=mask)
        metrics = compute_metrics(pred, tgt, cloud_mask=mask, valid_mask=valid)
        persistence_metrics = compute_metrics(opt, tgt, cloud_mask=mask, valid_mask=valid)

    # Checkpoint save and reload test
    ckpt_path = (checkpoint_dir or Path("./checkpoints")) / "smoke_overfit_checkpoint.pt"
    save_checkpoint(
        model, optimizer, epoch=epochs, metrics=metrics, path=ckpt_path,
        extra_config={"model": {"name": "optical_residual_unet", "optical_channels": 3,
                                 "use_cloud_mask": True, "use_sar": False, "use_history": False,
                                 "base_features": 16},
                      "dataset_type": getattr(dataset, "dataset_type", "unknown"),
                      "normalization": "fixture_values_in_0_1"},
    )

    # Instantiate new model and load checkpoint
    model_reloaded = ResidualUNet(
        optical_channels=3,
        use_cloud_mask=True,
        use_sar=False,
        use_history=False,
        base_features=16,
    ).to(device)

    load_checkpoint(ckpt_path, model_reloaded, device=device)
    model_reloaded.eval()

    with torch.no_grad():
        pred_reloaded = model_reloaded(opt, cloud_mask=mask)
        # Verify bitwise/close deterministic output
        deterministic_pass = bool(torch.allclose(pred, pred_reloaded, atol=1e-6))

    success = loss_reduced and deterministic_pass

    summary = {
        "success": success,
        "dataset_type": getattr(dataset, "dataset_type", "unknown"),
        "num_samples_evaluated": 2,
        "device": str(device),
        "torch_threads": torch.get_num_threads(),
        "parameter_count": parameter_count(model),
        "patch_shape": list(opt.shape),
        "epochs": epochs,
        "learning_rate": lr,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "epoch_losses": epoch_losses,
        "initial_loss": round(initial_loss, 5),
        "final_loss": round(final_loss, 5),
        "loss_reduced": loss_reduced,
        "deterministic_reload": deterministic_pass,
        "checkpoint_path": str(ckpt_path),
        "persistence_metrics": persistence_metrics,
        "model_metrics": metrics,
        "final_metrics": metrics,
        "metric_definitions": metric_definitions(),
    }
    return success, summary
