"""Run the live acceptance through MCP stdio and persist every response."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime, timezone


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                                   # raiz del repo (herramienta/puente_sw/ -> ../..)
REPORTS = HERE / "informes"
SANDBOX = ROOT / "proyecto_1" / "cad" / "sandbox_puente"   # carpeta con que se inicia el puente (start.ps1 -Proyecto)
RUN = "live-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
REPORT = REPORTS / f"{RUN}.json"
events = []
checks = {}
sequence = 0


def persist():
    temp = REPORT.with_suffix(".tmp")
    temp.write_text(json.dumps({"run_id": RUN, "checks": checks, "events": events},
                               indent=2, ensure_ascii=False), encoding="utf-8")
    for attempt in range(10):
        try:
            temp.replace(REPORT)
            break
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.1)


def request(method, params=None):
    global sequence
    sequence += 1
    packet = {"jsonrpc": "2.0", "id": sequence, "method": method}
    if params is not None:
        packet["params"] = params
    process.stdin.write(json.dumps(packet) + "\n")
    process.stdin.flush()
    reply = json.loads(process.stdout.readline())
    events.append({"request": packet, "response": reply})
    persist()
    if reply.get("id") != sequence or "error" in reply:
        raise RuntimeError(reply)
    return reply["result"]


def call(name, /, **arguments):
    reply = request("tools/call", {"name": name, "arguments": arguments})
    if reply.get("isError"):
        raise RuntimeError(reply)
    return json.loads(reply["content"][0]["text"])


def wait(job_id):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        status = call("job_status", job_id=job_id)
        if status["state"] not in ("queued", "running"):
            return call("job_result", job_id=job_id)
        time.sleep(0.15)
    raise TimeoutError(f"Check {job_id}; no write was resubmitted.")


def operation(name, write=None, /, **arguments):
    if write:
        arguments["operation_id"] = RUN + "-" + write
    accepted = call(name, **arguments)
    finished = wait(accepted["job_id"])
    if finished["state"] != "succeeded":
        raise RuntimeError(finished)
    checks[name + (f":{write}" if write else "")] = True
    persist()
    return finished["result"]


def expect(name, condition):
    checks[name] = bool(condition)
    persist()
    if not condition:
        raise AssertionError(name)


def number(result, key):
    # Names in the native bridge are SI with these documented labels.
    aliases = {"volume": ("volume_m3", "volumeM3"), "mass": ("mass_kg", "massKg"),
               "area": ("surface_area_m2", "surfaceAreaM2", "area_m2")}
    for candidate in aliases[key]:
        if candidate in result:
            return result[candidate]
    raise KeyError((key, result))


def digest(path):
    payload = (SANDBOX / path).read_bytes()
    return {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def acceptance():
    request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                            "clientInfo": {"name": "phase0-live", "version": "1"}})
    process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    process.stdin.flush()
    available = request("tools/list")["tools"]
    expect("mcp_tool_catalog", len(available) >= 17)
    expect("bridge_named_pipe", call("bridge_ping")["transport"] == "local_named_pipe")
    expect("com_connected", operation("diagnostics")["connected"])
    initial = operation("documents_list")

    suffix = RUN[-6:]
    folder = SANDBOX / RUN
    folder.mkdir()
    part, assembly, drawing, step, assembly_step, pdf = [
        f"{RUN}/{name}" for name in (f"phase0-block-{suffix}.sldprt", f"phase0-two-{suffix}.sldasm",
                                      f"phase0-diagram-{suffix}.slddrw", "phase0-block.step", "phase0-two.step", "phase0-diagram.pdf")
    ]
    arguments = {"operation_id": RUN + "-part", "path": part,
                 "width_m": 0.10, "height_m": 0.05, "depth_m": 0.08}
    accepted = call("part_create_parametric", **arguments)
    expect("write_ack_job_id", accepted["job_id"] == arguments["operation_id"])
    original = wait(accepted["job_id"])
    if original["state"] != "succeeded":
        raise RuntimeError(original)
    checks["part_create_parametric"] = True
    same = call("part_create_parametric", **arguments)
    expect("idempotent_replay_same_result", same["job_id"] == accepted["job_id"]
           and call("job_result", job_id=same["job_id"]) == original)
    try:
        call("part_create_parametric", **dict(arguments, depth_m=0.09))
    except RuntimeError as error:
        expect("idempotency_conflict_rejected", "different arguments" in str(error))
    else:
        expect("idempotency_conflict_rejected", False)
    operation("document_rebuild", "rebuild-part", path=part)
    operation("properties_write", "property", path=part, name="Phase0Fixture", value="AnalyticalBlock")
    operation("document_save", "save-part", path=part)
    properties = operation("properties_read", path=part)
    expect("property_readback", "AnalyticalBlock" in json.dumps(properties))
    geometry = operation("geometry_mass_properties", path=part)
    expect("block_volume_m3", abs(number(geometry, "volume") - 0.0004) < 1e-9)
    expect("block_area_m2", abs(number(geometry, "area") - 0.034) < 1e-8)
    expect("block_mass_positive", number(geometry, "mass") > 0)
    expect("block_center_of_mass_m", all(abs(a - b) < 1e-8 for a, b in zip(geometry["center_of_mass_m"], (0, 0, 0.04), strict=True)))
    expect("block_extents_m", all(abs(actual - expected) < 1e-8 for actual, expected in zip(sorted(geometry["extents_m"]), [0.05, 0.08, 0.10], strict=True)))
    operation("document_export", "step", path=part, output_path=step)
    operation("assembly_create_from_manifest", "assembly", path=assembly, components=[
        {"path": part, "x_m": 0.0, "y_m": 0.0, "z_m": 0.0},
        {"path": part, "x_m": 0.2, "y_m": 0.0, "z_m": 0.0},
    ])
    operation("document_rebuild", "rebuild-assembly", path=assembly)
    operation("document_save", "save-assembly", path=assembly)
    tree = operation("geometry_component_tree", path=assembly)
    components = tree.get("components", []) if isinstance(tree, dict) else tree
    expect("two_components", len(components) == 2)
    expect("assembly_origins", all(abs(actual - expected) < 1e-9 for actual, expected in zip(sorted(row["transform"][9] for row in components), [0.0, 0.2], strict=True)))
    combined = operation("geometry_mass_properties", path=assembly)
    expect("assembly_volume_m3", abs(number(combined, "volume") - 0.0008) < 1e-9)
    expect("assembly_mass_additivity", abs(number(combined, "mass") - 2 * number(geometry, "mass")) < 1e-7)
    expect("assembly_center_of_mass_m", all(abs(a - b) < 1e-8 for a, b in zip(combined["center_of_mass_m"], (0.1, 0, 0.04), strict=True)))
    operation("document_export", "step-assembly", path=assembly, output_path=assembly_step)
    operation("drawing_create_from_spec", "drawing", path=drawing, model_path=assembly, notes=[
        {"text": "PHASE 0 | SOLIDWORKS API", "x_m": 0.035, "y_m": 0.12},
        {"text": "TEST FLOW DIRECTION", "x_m": 0.035, "y_m": 0.08},
    ], lines=[
        {"x1_m": 0.04, "y1_m": 0.065, "x2_m": 0.13, "y2_m": 0.065},
        {"x1_m": 0.13, "y1_m": 0.065, "x2_m": 0.12, "y2_m": 0.07},
        {"x1_m": 0.13, "y1_m": 0.065, "x2_m": 0.12, "y2_m": 0.06},
    ])
    finish_drawing(initial, part, assembly, drawing, step, assembly_step, pdf)


def finish_drawing(initial, part, assembly, drawing, step, assembly_step, pdf):
    operation("document_rebuild", "rebuild-drawing", path=drawing)
    operation("document_save", "save-drawing", path=drawing)
    operation("document_export", "pdf", path=drawing, output_path=pdf)
    operation("documents_close_owned", "close-drawing", path=drawing)
    operation("documents_open", "reopen-drawing", path=drawing)
    drawing_info = operation("drawing_inspect", path=drawing)
    expect("drawing_persisted_note", "TEST FLOW DIRECTION" in json.dumps(drawing_info))
    line_count = drawing_info["sheet_sketch_segments"]
    expect("drawing_persisted_lines", (len(line_count) if isinstance(line_count, list) else line_count) >= 3)
    expect("drawing_model_view", "phase0-two" in json.dumps(drawing_info).lower())
    expect("step_magic", (SANDBOX / step).read_bytes().startswith(b"ISO-10303-21"))
    expect("assembly_step_magic", (SANDBOX / assembly_step).read_bytes().startswith(b"ISO-10303-21"))
    expect("pdf_magic", (SANDBOX / pdf).read_bytes().startswith(b"%PDF-"))
    operation("document_save", "save-reopened-drawing", path=drawing)
    operation("documents_close_owned", "close-reopened-drawing", path=drawing)
    operation("document_save", "save-assembly-after-drawing", path=assembly)
    operation("documents_close_owned", "close-assembly", path=assembly)
    operation("document_save", "save-part-after-assembly", path=part)
    operation("documents_close_owned", "close-part", path=part)
    events.append({"files": {path: digest(path) for path in (part, assembly, drawing, step, assembly_step, pdf)}})
    final = operation("documents_list")
    by_identity = lambda doc: (doc["path"].lower(), doc["title"].lower())
    expect("initial_documents_preserved", sorted(final, key=by_identity) == sorted(initial, key=by_identity))
    events.append({"final_documents": final})
    persist()


if __name__ == "__main__":
    REPORTS.mkdir(parents=True, exist_ok=True)
    print(f"Evidence: {REPORT}", flush=True)
    with subprocess.Popen([sys.executable, str(HERE / "mcp_server.py")],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as process:
        try:
            acceptance()
        except BaseException as error:
            events.append({"failure": str(error)})
            persist()
            raise
        finally:
            process.stdin.close()

