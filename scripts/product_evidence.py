#!/usr/bin/env python3
"""Fetch bounded official public product guides and report evidence per archive.

No credentials, catalogue sessions or speculative calibration are used here.
--fetch downloads only the fixed public documentation list, never satellite data.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import write_artifact
from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import get_settings, external_path

BASE = "https://bhoonidhi.nrsc.gov.in/bhoonidhi_resources/help/docs/"
DOCUMENTS = {
    "R2_data_user_handbook.pdf": BASE + "R2_data_user_handbook.pdf",
    "User-Guide-Surface_reflectance_from_Resourcesat-2A.pdf": BASE + "User-Guide-Surface_reflectance_from_Resourcesat-2A.pdf",
    "EOS_04_Data_Products_Format_Document.pdf": BASE + "EOS_04_Data_Products_Format_Document.pdf",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--decisions", type=Path, help="Reviewed evidence JSON, including page references")
    args = parser.parse_args()
    root = get_settings().data_root
    folder = root / "catalogue/reference_docs"
    folder.mkdir(parents=True, exist_ok=True)
    sources = []
    for name, url in DOCUMENTS.items():
        path = folder / name
        record = {"url": url, "file": name, "retrieved_at_utc": datetime.now(timezone.utc).isoformat()}
        if args.fetch and not path.exists():
            partial = path.with_suffix(".part")
            try:
                with urlopen(url, timeout=60) as response, partial.open("xb") as output:
                    count = 0
                    while block := response.read(1024 * 1024):
                        count += len(block)
                        if count > 40 * 1024**2:
                            raise ValueError("Public document exceeded 40 MiB budget")
                        output.write(block)
                with partial.open("rb") as stream:
                    if stream.read(5) != b"%PDF-":
                        raise ValueError("Response was not a PDF")
                partial.rename(path)
            except (HTTPError, URLError, OSError, ValueError) as exc:
                record["access_error"] = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
                partial.unlink(missing_ok=True)
        record["status"] = "downloaded" if path.is_file() else "unavailable"
        if path.is_file():
            record.update(sha256=sha256_file(path), bytes=path.stat().st_size)
            text = path.with_suffix(".txt")
            if not text.exists():
                subprocess.run(["pdftotext", "-layout", str(path), str(text)], check=True)
        sources.append(record)
    write_artifact(folder / "sources.json", {"documents": sources, "api_specification": "https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/"})
    decisions = json.loads(external_path(args.decisions).read_text()) if args.decisions else {}
    products = []
    for path in sorted((root / "qc").glob("product_inspection_*.json")):
        report = json.loads(path.read_text())
        fields = next((m["fields"] for m in report.get("metadata_text_files", [])
                       if m["member_name"].endswith("BAND_META.txt")), {})
        products.append({
            "product": report["archive_name"], "archive_sha256": report.get("sha256"),
            "observed": {key: fields.get(key) for key in ("SatID", "Sensor", "BandNumbers", "BitsPerPixel",
                        "ProdType", "ProcessingLevel", "ResampCode", "MapProjection", "Datum", "ZoneNo",
                        "B2_Lmin", "B3_Lmin", "B4_Lmin", "B2_Lmax", "B3_Lmax", "B4_Lmax", "CloudPercent", "Quality")},
            "observations_source": str(path.relative_to(root)),
            "evidence": decisions,
            "training_eligible": False,
            "remaining_gates": ["product-specific radiometry and invalid-value review", "reviewed cloud/valid labels",
                                "clear supervision reference and land-change review", "independent registration residuals", "scene-safe split"],
        })
    write_artifact(root / "qc/product_evidence.json", {"sources": sources, "products": products,
                    "unknown_values_policy": "Unknown remains null; source-family guidance is not product-specific validation."})
    print(f"Public guides: {sum(s['status'] == 'downloaded' for s in sources)}/{len(sources)}; product evidence: {len(products)}")


if __name__ == "__main__":
    main()
