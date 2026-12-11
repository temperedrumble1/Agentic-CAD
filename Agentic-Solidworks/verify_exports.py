"""Independently verify the Phase 0 fixture exports without SOLIDWORKS."""
import argparse
import itertools
import json
import math
from pathlib import Path
import re
import subprocess

import pdfplumber


ROOT = Path(__file__).resolve().parents[2]               # raiz del repo


def read_step(path):
    source = path.read_text(encoding="ascii")
    if not source.startswith("ISO-10303-21;") or "END-ISO-10303-21;" not in source:
        raise ValueError(f"Missing STEP envelope in {path.name}")
    if not re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", source):
        raise ValueError(f"Missing millimeter unit in {path.name}")
    return source


def step_points(source):
    points = {}
    for ident, coordinates in re.findall(
        r"#(\d+)\s*=\s*CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(([^)]*)\)", source
    ):
        point = tuple(map(float, coordinates.split(",")))
        if len(point) == 3:
            points[ident] = point
    return points


def verify_part(path):
    source = read_step(path)
    points = step_points(source)
    corners = {
        points[ident] for ident in re.findall(r"VERTEX_POINT\s*\(\s*'[^']*'\s*,\s*#(\d+)\s*\)", source)
    }
    expected = set(itertools.product((-50.0, 50.0), (-25.0, 25.0), (0.0, 80.0)))
    if corners != expected or len(re.findall(r"\bMANIFOLD_SOLID_BREP\s*\(", source)) != 1:
        raise ValueError("STEP part did not contain the expected eight corners and single solid")
    return {"units": "mm", "vertices": sorted(corners), "extents_mm": [100, 50, 80]}


def verify_assembly(path):
    source = read_step(path)
    points = step_points(source)
    axes = dict(re.findall(r"#(\d+)\s*=\s*AXIS2_PLACEMENT_3D\s*\(\s*'[^']*'\s*,\s*#(\d+)", source))
    translations = sorted(
        tuple(a - b for a, b in zip(points[axes[target]], points[axes[origin]], strict=True))
        for target, origin in re.findall(
            r"ITEM_DEFINED_TRANSFORMATION\s*\(\s*'[^']*'\s*,\s*'[^']*'\s*,\s*#(\d+)\s*,\s*#(\d+)", source
        )
    )
    occurrences = len(re.findall(r"\bNEXT_ASSEMBLY_USAGE_OCCURRENCE\s*\(", source))
    if occurrences != 2 or len(translations) != 2 or not all(
        math.isclose(actual, expected, abs_tol=1e-8)
        for translation, expected_translation in zip(translations, [(0, 0, 0), (200, 0, 0)], strict=True)
        for actual, expected in zip(translation, expected_translation, strict=True)
    ):
        raise ValueError("STEP assembly did not contain two occurrences at the expected offsets")
    return {"units": "mm", "occurrences": occurrences, "translation_mm": translations}


def verify_pdf(path, preview):
    info = subprocess.run(["pdfinfo", str(path)], check=True, capture_output=True, text=True).stdout
    if not re.search(r"^Pages:\s*1\s*$", info, re.MULTILINE):
        raise ValueError("Expected a single PDF drawing sheet")
    subprocess.run(
        ["pdftoppm", "-png", "-r", "180", "-f", "1", "-singlefile", str(path), str(preview.with_suffix(""))],
        check=True,
    )
    with pdfplumber.open(path) as pdf:
        page = pdf.pages[0]
        points_per_m = 72 / 0.0254
        endpoints_m = [
            tuple(line[axis] / points_per_m for axis in ("x0", "y0", "x1", "y1"))
            for line in page.lines
        ]
    expected_extents = [(0.04, 0.065, 0.13, 0.065), (0.12, 0.065, 0.13, 0.07), (0.12, 0.06, 0.13, 0.065)]
    arrow_line_extents = []
    for target in expected_extents:
        match = next((line for line in endpoints_m if all(
            math.isclose(actual, expected, abs_tol=0.0001)
            for actual, expected in zip(line, target, strict=True)
        )), None)
        if match is None:
            raise ValueError(f"Expected arrow line at sheet extents {target} m")
        arrow_line_extents.append(match)
    return {"pages": 1, "preview": str(preview), "pdfinfo": info, "arrow_line_extents_m": arrow_line_extents}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    if not re.fullmatch(r"live-\d{8}-\d{6}-\d{6}", args.run_id):
        parser.error("Expected a phase0/acceptance.py run ID.")
    fixture = ROOT / "proyecto_1" / "cad" / "sandbox_puente" / args.run_id
    reports = Path(__file__).resolve().parent / "informes"
    output = reports / f"{args.run_id}-exports.json"
    result = {
        "run_id": args.run_id,
        "part_step": verify_part(fixture / "phase0-block.step"),
        "assembly_step": verify_assembly(fixture / "phase0-two.step"),
        "drawing_pdf": verify_pdf(fixture / "phase0-diagram.pdf", reports / f"{args.run_id}-drawing.png"),
    }
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()

