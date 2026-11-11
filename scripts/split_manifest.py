#!/usr/bin/env python3
"""Create a scene-safe split report from an accepted pair manifest.

The command refuses to manufacture a benchmark when there are no accepted
pairs or fewer than three independent connected scene groups. It preserves the
input manifest and writes a new split artifact under the project data root.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import load_jsonl, validate_real_pair, write_artifact
from cloudremoval.settings import external_path


def components(pairs: list[dict[str, Any]]) -> list[list[int]]:
    parent = list(range(len(pairs)))

    def find(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left: int, right: int) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    scene_owner: dict[str, int] = {}
    for index, pair in enumerate(pairs):
        for key in ("target_scene_id", "historical_scene_id", "reference_scene_id", "sar_scene_id", "aoi"):
            scene_id = pair.get(key)
            if not scene_id:
                continue
            if scene_id in scene_owner:
                union(index, scene_owner[scene_id])
            else:
                scene_owner[scene_id] = index
    grouped: dict[int, list[int]] = {}
    for index in range(len(pairs)):
        grouped.setdefault(find(index), []).append(index)
    return list(grouped.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--scenes", type=Path, required=True,
                        help="Scene JSONL used to re-check every real-data evidence gate")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pilot", action="store_true",
                        help="Allow pilot 2-way train/val split across 2 independent AOIs")
    args = parser.parse_args()
    pairs_path = external_path(args.pairs)
    output = external_path(args.output)
    pairs = [json.loads(line) for line in pairs_path.read_text().splitlines() if line.strip()]
    scenes = {row["scene_id"]: row for row in load_jsonl(external_path(args.scenes))}
    accepted = [pair for pair in pairs if pair.get("status") == "accepted" and pair.get("dataset_type") == "real_liss4"]
    gate_errors = {
        str(pair.get("pair_id", "<missing-pair-id>")): validate_real_pair(
            pair, scenes, require_split=False
        )
        for pair in accepted
    }
    gate_errors = {pair_id: errors for pair_id, errors in gate_errors.items() if errors}
    eligible = [pair for pair in accepted if str(pair.get("pair_id")) not in gate_errors]
    groups = components(eligible)
    report: dict[str, Any] = {
        "source_pairs": str(pairs_path), "status": "blocked", "accepted_pairs": [],
        "source_scenes": str(external_path(args.scenes)), "group_count": len(groups), "groups": [],
        "gate_errors": gate_errors,
        "split_rule": "scene/AOI-connected components before patch extraction",
    }
    if not accepted:
        report["reason"] = "No accepted real_liss4 pairs; unresolved/rejected records cannot enter a split."
    elif gate_errors:
        report["reason"] = "Accepted pairs failed the independent real-data evidence gate."
    elif len(groups) < 2:
        report["reason"] = "Fewer than two independent scene groups; cannot split across independent AOIs."
    elif len(groups) == 2 and not args.pilot:
        report["reason"] = "Fewer than three independent scene groups; train/validation/test would be fabricated. Use --pilot for 2-way train/val split."
    elif len(groups) == 2 and args.pilot:
        # Sort so chilika (or first AOI) is train and second is val
        sorted_groups = sorted(
            groups,
            key=lambda values: 0 if eligible[values[0]].get("aoi") == "chilika_lake_odisha" else 1,
        )
        names = ("train", "val")
        for position, group in enumerate(sorted_groups):
            split = names[position]
            group_ids = [eligible[index]["pair_id"] for index in group]
            report["groups"].append({"split": split, "pair_ids": group_ids})
            for index in group:
                eligible[index]["split"] = split
        report["accepted_pairs"] = eligible
        report["pilot"] = True
        report["pilot_note"] = "Pilot 2-way split (train/val) across 2 independent AOIs. Full 3-way benchmark requires a third independent AOI."
        report["status"] = "ready_for_training"
    else:
        names = ("train", "val", "test")
        for position, group in enumerate(sorted(groups, key=lambda values: min(eligible[index]["pair_id"] for index in values))):
            split = names[position % 3]
            group_ids = [eligible[index]["pair_id"] for index in group]
            report["groups"].append({"split": split, "pair_ids": group_ids})
            for index in group:
                eligible[index]["split"] = split
        report["accepted_pairs"] = eligible
        report["status"] = "ready_for_training"
    write_artifact(output, report)
    print(json.dumps({"status": report["status"], "groups": len(groups), "accepted_pairs": len(eligible), "gate_errors": len(gate_errors), "output": str(output)}, indent=2))
    return 0 if report["status"] == "ready_for_training" else 2


if __name__ == "__main__":
    raise SystemExit(main())
