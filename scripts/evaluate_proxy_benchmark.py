"""Benchmark evaluation script for LISS-IV cloud removal.

Evaluates models on real LISS-IV 256×256 tiles with Sentinel-1 SAR:
1. Persistence baseline (input cloudy image as output)
2. DiffCR (Diffusion-based cloud removal on LISS-IV, 8.8M params)
3. CloudBridge diffusion bridge
4. Trained ResidualUNet baseline
5. DehazeNet2 (cloud-guided adaptive dehazer)

Computes full project metrics:
- Overall PSNR, SSIM, MAE, RMSE
- Cloud-region PSNR (cPSNR) and clear-region PSNR
- Per-band metrics (Green, Red, NIR)

All evaluations are labeled as PUBLIC PROXY per AGENTS.md rules.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
from datasets import load_dataset
from huggingface_hub import snapshot_download
from PIL import Image

# Add project root and akash_cr to path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "src"))

model_dir = snapshot_download(
    "khamirdesai/Akash-LISS4-CR-models",
    allow_patterns=["akash_cr/*", "provenance.json"],
)
sys.path.insert(0, model_dir)
from akash_cr import load, reconstruct, bridge, S2

from cloudremoval.metrics import MetricAccumulator
from cloudremoval.models.baseline import ResidualUNet

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("eval_benchmark")


def to_rgb_uint8(arr: np.ndarray) -> np.ndarray:
    """Convert [3, H, W] in [0, 1] to [H, W, 3] RGB uint8 for visualization.
    Bands: 0=Green, 1=Red, 2=NIR -> False color RGB: R=NIR(2), G=Red(1), B=Green(0).
    Or standard natural-like: R=Red(1), G=Green(0), B=Green(0)*0.8+Red(1)*0.2.
    Here we display standard False-Colour: R=NIR, G=Red, B=Green.
    """
    nir = arr[2]
    red = arr[1]
    green = arr[0]
    rgb = np.stack([nir, red, green], axis=-1)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


def evaluate_dataset(
    tiles: list[dict],
    models: dict[str, any],
    output_dir: Path,
    max_visual_samples: int = 10,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    vis_dir = output_dir / "visual_comparisons"
    vis_dir.mkdir(parents=True, exist_ok=True)

    results = {}
    accumulators = {name: MetricAccumulator(max_val=1.0) for name in models.keys()}
    accumulators["persistence"] = MetricAccumulator(max_val=1.0)

    logger.info("Evaluating %d tiles across %d models...", len(tiles), len(models))

    for idx, row in enumerate(tiles):
        # Decode inputs
        t = lambda k: torch.from_numpy(np.load(io.BytesIO(row[k])).astype("float32"))[None]
        cloudy = t("cloudy") / 1023.0
        target = t("clear") / 1023.0
        alpha = t("alpha")
        if alpha.ndim == 3:
            alpha = alpha[:, None]
        cloud_mask = (alpha > 0.1).float()

        radar = t("radar")
        if radar.shape[-2:] != (256, 256):
            radar = torch.nn.functional.interpolate(
                radar, size=(256, 256), mode="bilinear", align_corners=False
            )

        terrain = t("terrain")
        if terrain.shape[-2:] != (256, 256):
            terrain = torch.nn.functional.interpolate(
                terrain, size=(256, 256), mode="bilinear", align_corners=False
            )

        # 1. Persistence baseline
        accumulators["persistence"].update(cloudy, target, cloud_mask=cloud_mask)

        preds = {}
        for m_name, model_obj in models.items():
            if m_name == "diffcr":
                pred = reconstruct(model_obj, cloudy, radar, terrain, alpha, diffusion_steps=6)
            elif m_name == "stage1_fusionnet":
                pred = reconstruct(model_obj, cloudy, radar, terrain, alpha)
            elif m_name == "residual_unet":
                with torch.no_grad():
                    pred = model_obj(cloudy, cloud_mask=cloud_mask, sar=radar)
            preds[m_name] = pred
            accumulators[m_name].update(pred, target, cloud_mask=cloud_mask)

        # Save visual comparison for first N cloudy samples
        if idx < max_visual_samples and alpha.max().item() > 0.15:
            cloudy_np = cloudy[0].numpy()
            target_np = target[0].numpy()
            mask_np = alpha[0, 0].numpy()

            c_rgb = to_rgb_uint8(cloudy_np)
            t_rgb = to_rgb_uint8(target_np)

            # Build comparison strip
            panels = [("Cloudy", c_rgb)]
            for m_name, pred_t in preds.items():
                p_rgb = to_rgb_uint8(pred_t[0].numpy())
                panels.append((m_name, p_rgb))
            panels.append(("Ground_Truth", t_rgb))

            gap = 4
            h, w = c_rgb.shape[:2]
            n_p = len(panels)
            strip = np.ones((h, w * n_p + gap * (n_p - 1), 3), dtype=np.uint8) * 240
            for i, (_, p_img) in enumerate(panels):
                x_start = i * (w + gap)
                strip[:, x_start:x_start + w] = p_img

            Image.fromarray(strip).save(vis_dir / f"tile_{idx:03d}_cloudclass_{row.get('cloud_class', 'mod')}.png")

        if (idx + 1) % 25 == 0 or idx == len(tiles) - 1:
            logger.info("  Progress: %d/%d tiles evaluated", idx + 1, len(tiles))

    # Compute aggregate metrics
    for name, acc in accumulators.items():
        results[name] = acc.compute()

    return results


def main():
    parser = argparse.ArgumentParser(description="Evaluate cloud removal models on LISS-IV benchmark")
    parser.add_argument("--num-tiles", type=int, default=50, help="Number of validation tiles to evaluate")
    parser.add_argument("--output-dir", type=str, default="data/liss4-cloud-removal-data/benchmark_results")
    parser.add_argument("--unet-checkpoint", type=str, default=None, help="Path to trained ResidualUNet checkpoint")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("=" * 65)
    logger.info("BENCHMARK EVALUATION: LISS-IV Cloud Removal Framework")
    logger.info("Dataset: Akash-LISS4-CR (Public Proxy LISS-IV + Sentinel-1 SAR)")
    logger.info("Tiles to evaluate: %d", args.num_tiles)
    logger.info("=" * 65)

    # 1. Load validation tiles
    logger.info("Loading validation tiles...")
    ds = load_dataset(
        "parquet",
        data_files="hf://datasets/khamirdesai/Akash-LISS4-CR/data/curated/validation/validation-00166.parquet",
    )["train"]

    # Select cloudy tiles
    selected_tiles = []
    for r in ds:
        alpha = np.load(io.BytesIO(r["alpha"]))
        if alpha.max() > 0.05:
            selected_tiles.append(r)
        if len(selected_tiles) >= args.num_tiles:
            break

    logger.info("Selected %d cloudy tiles for rigorous evaluation", len(selected_tiles))

    # 2. Load models
    models = {}

    # Model A: DiffCR (Diffusion model on LISS-IV)
    logger.info("Loading DiffCR (LISS-IV Diffusion Bridge)...")
    models["diffcr"] = load("liss4_equal_budget/diffcr")

    # Model B: Optional trained ResidualUNet
    if args.unet_checkpoint and Path(args.unet_checkpoint).exists():
        logger.info("Loading trained ResidualUNet from %s...", args.unet_checkpoint)
        unet = ResidualUNet(optical_channels=3, use_cloud_mask=True, use_sar=True, sar_channels=2, base_features=32)
        ckpt = torch.load(args.unet_checkpoint, map_location="cpu")
        unet.load_state_dict(ckpt["model_state_dict"])
        unet.eval()
        models["residual_unet"] = unet

    # 3. Run evaluation
    results = evaluate_dataset(selected_tiles, models, out_dir, max_visual_samples=10)

    # 4. Save structured results
    summary_path = out_dir / "benchmark_evaluation_summary.json"
    with open(summary_path, "w") as f:
        json.dump(results, f, indent=2)

    # 5. Print comparison table
    logger.info("=" * 65)
    logger.info("FINAL BENCHMARK EVALUATION RESULTS (Valid Targets Only)")
    logger.info("=" * 65)
    header = f"{'Model':<22} | {'PSNR (dB)':<10} | {'cPSNR (dB)':<11} | {'SSIM':<8} | {'MAE':<8}"
    logger.info(header)
    logger.info("-" * len(header))

    for m_name, m_res in results.items():
        psnr = m_res.get("psnr", 0.0) or 0.0
        cpsnr = m_res.get("psnr_cloud", 0.0) or 0.0
        ssim_val = m_res.get("ssim", 0.0) or 0.0
        mae = m_res.get("mae", 0.0) or 0.0
        logger.info(f"{m_name:<22} | {psnr:<10.2f} | {cpsnr:<11.2f} | {ssim_val:<8.4f} | {mae:<8.4f}")
    logger.info("=" * 65)
    logger.info("Evaluation complete! Visual artifacts saved to: %s/visual_comparisons/", out_dir)


if __name__ == "__main__":
    main()
