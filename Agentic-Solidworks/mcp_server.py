"""SOLIDWORKS MCP stdio server and Windows named-pipe RPC client."""
import argparse
import json
import os
import sys
import time


def pipe_name():
    import ctypes
    from ctypes import wintypes

    session = wintypes.DWORD()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
        raise ctypes.WinError()
    return rf"\\.\pipe\phase0-solidworks-{session.value}"


def rpc(method, **params):
    request = (json.dumps({"method": method, **params}, allow_nan=False) + "\n").encode("utf-8")
    if len(request) > 128 * 1024:
        raise ValueError("RPC request exceeds 128 KiB.")
    deadline = time.monotonic() + 3
    while True:
        try:
            connection = open(pipe_name(), "r+b", buffering=0)
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)
    with connection:
        # Do not reconnect after sending any bytes. The bridge may already have
        # persisted the job, and a write must be reconciled using operation_id.
        remaining = memoryview(request)
        while remaining:
            sent = connection.write(remaining)
            if not sent:
                raise OSError("Bridge connection closed during request.")
            remaining = remaining[sent:]
        response = bytearray()
        while not response.endswith(b"\n"):
            chunk = connection.read(65536)
            if not chunk or len(response) > 16 * 1024 * 1024:
                raise OSError("Incomplete or oversized bridge response.")
            response.extend(chunk)
    reply = json.loads(response)
    if not reply["ok"]:
        raise ValueError(reply["error"])
    return reply["data"]


def shape(fields, optional=()):
    return {
        "type": "object",
        "properties": fields,
        "required": [key for key in fields if key not in optional],
        "additionalProperties": False,
    }


PATH = {"type": "string", "description": "Native file path relative to the Phase 0 sandbox."}
NUMBER = {"type": "number", "description": "SOLIDWORKS API length in meters."}
STRING = {"type": "string"}
ID = {"type": "string", "pattern": "^[a-z0-9_-]{8,100}$"}
ROT = {"type": "array", "items": {"type": "number"}, "minItems": 9, "maxItems": 9,
       "description": "Optional rotation R, 3x3 row-major (9 numbers), x_global = R * x_local; the bridge writes the transpose into MathTransform.ArrayData (default identity)."}
COMPONENT = shape({"path": PATH, "x_m": NUMBER, "y_m": NUMBER, "z_m": NUMBER, "rot": ROT}, optional=("rot",))
NOTE = shape({"text": STRING, "x_m": NUMBER, "y_m": NUMBER})
LINE = shape({name: NUMBER for name in ("x1_m", "y1_m", "x2_m", "y2_m")})
TOOLS = {}


def register(name, description, fields=None, optional=(), write=False):
    fields = dict(fields or {})
    if write:
        fields["operation_id"] = ID
        description += " Requires a unique operation_id. On timeout query this same ID with job_status."
    TOOLS[name.replace(".", "_")] = (
        name, description, shape(fields, optional)
    )


register("bridge_ping", "Check named-pipe bridge health without using COM.")
register("diagnostics", "Queue a COM session diagnosis and return job_id.")
register("documents.list", "Queue a read-only list of open SOLIDWORKS documents.")
register("flow.inspect", "Queue a read-only inspection of the Flow Simulation add-in.")
register("flow.read_result", "Read pressure and velocity goals from a completed Flow solve without recomputing.",
         {"solve_job_id": ID})
register("flow.qualify", "Qualify Flow Simulation on a sandbox copy of the installed internal-flow fixture.",
         {"resume_job_id": ID}, optional=("resume_job_id",), write=True)
register("documents.open", "Open a sandbox CAD document (hidden:true opens a part without a window, so it does not count as visible).", {"path": PATH, "hidden": {"type": "boolean"}}, optional=("hidden",), write=True)
register("documents.close_owned", "Close a clean document owned by this bridge.", {"path": PATH}, write=True)
register("part.create_parametric", "Create and save a native rectangular extrusion.", {
    "path": PATH, "width_m": NUMBER, "height_m": NUMBER, "depth_m": NUMBER,
}, write=True)
register("part.create_pipe", "Create and save a hollow straight pipe (inch input, length in feet; axis +Z from origin; tries disc+cut, thin extrusion, rectangle revolve).", {
    "path": PATH, "od_in": {"type": "number"}, "id_in": {"type": "number"}, "length_ft": {"type": "number"},
    "material_density_kg_m3": {"type": "number"}, "name": STRING,
    "strategy": {"type": "string", "enum": ["auto", "disc_cut", "thin_dir0", "thin_dir1", "revolve_rect"]},
}, optional=("material_density_kg_m3", "name", "strategy"), write=True)
register("part.create_elbow", "Create and save a revolved hollow elbow (inch input, angle in degrees; profile in the Front plane revolved about the Y axis).", {
    "path": PATH, "od_in": {"type": "number"}, "id_in": {"type": "number"},
    "radio_al_eje_in": {"type": "number"}, "angulo_deg": {"type": "number"},
    "material_density_kg_m3": {"type": "number"}, "name": STRING,
    "strategy": {"type": "string", "enum": ["auto", "ring_revolve", "disc_cut", "thin_dir0", "thin_dir1"]},
}, optional=("material_density_kg_m3", "name", "strategy"), write=True)
PROPS = {"type": "object", "additionalProperties": {"type": "string"}, "description": "Custom properties (text) written to the part."}
RGB = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "Appearance color 0..1."}
_COMMON = {"material_density_kg_m3": {"type": "number"}, "name": STRING, "props": PROPS, "color_rgb": RGB, "transparency": {"type": "number"}}
_COMMON_OPT = tuple(_COMMON)


def part_tool(name, description, fields):
    register(name, description + " Inches in; metres only inside the bridge (Units). Common optional: density, name, props, color_rgb, transparency.",
             dict({"path": PATH}, **fields, **_COMMON), optional=_COMMON_OPT, write=True)


NUM = {"type": "number"}
part_tool("part.create_tee", "Hollow tee: run along Z centred, branch +X, bores = pipe OD + clearance.", {"od_in": NUM, "center_to_end_in": NUM})
part_tool("part.create_reducer", "Reducer (kind=reducer, axis Y, big end at -Y) or hex bushing sleeve (kind=bushing, y in [y_end-L, y_end]).",
          {"kind": {"type": "string", "enum": ["reducer", "bushing"]}, "od_big_in": NUM, "od_small_in": NUM, "length_in": NUM, "y_end_in": NUM})
part_tool("part.create_union", "Universal union (axis Y, centred).", {"od_in": NUM, "face_to_face_in": NUM})
part_tool("part.create_valve", "Generic valve body, axis Y, stem +Z, flow +Y; variants distinguishable: gate, globe, check, foot.",
          {"variant": {"type": "string", "enum": ["gate", "globe", "check", "foot"]}, "od_in": NUM, "face_to_face_in": NUM})
part_tool("part.create_pump", "Pump: axial suction flange at the origin (+X into the pump), top discharge, motor block, plinth.",
          {k: NUM for k in ("length_in", "half_width_in", "discharge_x_in", "discharge_z_in", "plinth_down_in", "port_flange_radius_in", "body_end_x_in", "body_half_width_in")})
part_tool("part.create_tank_box", "Closed hollow prism tank with one nozzle hole (-X side wall at x=0, z=0 bottom).",
          {k: NUM for k in ("length_in", "width_in", "height_in", "wall_in", "nozzle_z_in", "nozzle_od_in")})
part_tool("part.create_tank_cyl", "Closed hollow vertical cylinder tank, nozzle 1 toward -X, nozzle 2 toward -Y.",
          {k: NUM for k in ("diameter_in", "height_in", "wall_in", "nozzle1_z_in", "nozzle1_od_in", "nozzle2_z_in", "nozzle2_od_in")})
part_tool("part.create_tower", "Tower: 4 square legs + platform plate.",
          {k: NUM for k in ("leg_section_in", "leg_offset_in", "leg_height_in", "platform_half_in", "platform_thickness_in")})
part_tool("part.create_slab", "Thin slab plate with circular holes [[x_in,y_in,r_in],...].",
          {"length_in": NUM, "width_in": NUM, "thickness_in": NUM, "holes": {"type": "array", "items": {"type": "array", "items": NUM}}})
register("part.probe_planes", "Diagnostic: sketch-plane convention probe.", {"path": PATH}, write=True)
COMPONENT_FT = shape({"path": PATH, "x_ft": NUM, "y_ft": NUM, "z_ft": NUM, "rot": ROT, "name": STRING}, optional=("rot", "name"))
register("assembly.add_components", "Append up to 15 components (translation in feet, optional rot, optional instance name) to an owned assembly; creates it if absent.",
         {"path": PATH, "components": {"type": "array", "items": COMPONENT_FT, "maxItems": 15}}, write=True)
register("assembly.interference", "Run SOLIDWORKS interference detection on an open assembly (coincidence not counted).", {"path": PATH})
register("geometry.component_boxes", "Queue a batch read of mass, bounding box, transform, axis and end ports of every assembly component.", {"path": PATH})
register("assembly.create_from_manifest", "Create and save an assembly using part origins and optional rotation (9-number rot) per component.", {
    "path": PATH, "components": {"type": "array", "items": COMPONENT},
}, write=True)
register("drawing.create_from_spec", "Create and save a drawing with an optional model view, notes and sheet sketch.", {
    "path": PATH, "model_path": PATH, "notes": {"type": "array", "items": NOTE},
    "lines": {"type": "array", "items": LINE},
}, optional=("model_path", "notes", "lines"), write=True)
register("drawing.inspect", "Queue a read of drawing views, notes and line count.", {"path": PATH})
# --- Diagrama R1 (OT-SW-06..09): dibujo por lotes; unidades en pulgadas sobre hoja 1:1. PATH puede usar el prefijo @cad/R1/ (RAIZ\cad\R1).
SHEET = {"type": "string", "description": "Sheet name."}
register("drawing.new", "Create a drawing with one user-defined sheet (width_in x height_in, scale 1:1, no sheet format, IPS) and save it.",
         {"path": PATH, "width_in": NUM if False else {"type": "number"}, "height_in": {"type": "number"}, "sheet_name": STRING}, optional=("sheet_name",), write=True)
register("drawing.add_sheet", "Add a user-defined sheet to an owned drawing.", {"path": PATH, "sheet_name": STRING, "width_in": {"type": "number"}, "height_in": {"type": "number"}}, write=True)
register("drawing.draw", "Batch sheet-sketch primitives in inches. groups: [{w:0..9 line weight, style: swLineStyles, color: RGB int, lines:[[x1,y1,x2,y2]], circles:[[cx,cy,r]], arcs:[[cx,cy,x1,y1,x2,y2,dir]]}].",
         {"path": PATH, "sheet": SHEET, "groups": {"type": "array", "items": {"type": "object"}}}, write=True)
register("drawing.notes", "Batch native notes: [{text,x,y,h (in, >=0.12),ang (deg),just (l|c|r),bold}]; font optional.",
         {"path": PATH, "sheet": SHEET, "notes": {"type": "array", "items": {"type": "object"}}, "font": STRING}, optional=("font",), write=True)
register("drawing.add_model_view", "Insert a standard view of an open owned assembly/part on a sheet with a scale; display optional shaded|hidden.",
         {"path": PATH, "sheet": SHEET, "model_path": PATH, "view": {"type": "string", "enum": ["iso", "front", "top", "right"]}, "x_in": {"type": "number"}, "y_in": {"type": "number"},
          "scale_num": {"type": "number"}, "scale_den": {"type": "number"}, "display": STRING}, optional=("scale_num", "scale_den", "display", "view"), write=True)
register("drawing.counts", "Read back per sheet: line/arc segments, notes (text, position, height), views.", {"path": PATH})
register("drawing.export_png", "Export one sheet as PNG (optional zoom box_in [x1,y1,x2,y2] inches).",
         {"path": PATH, "output_path": PATH, "sheet": SHEET, "box_in": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}, "dpi": {"type": "number"}, "capture": {"type": "number"}}, optional=("box_in", "dpi", "capture"), write=True)
register("drawing.add_detail_view", "Detail view of a parent drawing view: circle in model feet in the parent view plane (cx_ft,cy_ft,r_ft), placed at x_in,y_in with scale; display optional shaded.",
         {"path": PATH, "sheet": SHEET, "parent_view": STRING, "cx_ft": {"type": "number"}, "cy_ft": {"type": "number"}, "r_ft": {"type": "number"}, "x_in": {"type": "number"}, "y_in": {"type": "number"},
          "scale_num": {"type": "number"}, "scale_den": {"type": "number"}, "label": STRING, "display": STRING}, optional=("label", "display"), write=True)
register("assembly.pack_and_go", "Pack and Go of an open owned assembly to a flat folder (output_dir PATH).", {"path": PATH, "output_dir": PATH}, write=True)
register("document.rebuild", "Rebuild an owned sandbox document.", {"path": PATH}, write=True)
register("document.save", "Save an owned sandbox document.", {"path": PATH}, write=True)
register("document.export", "Export native drawing to PDF, part/assembly to STEP (optional step_ap 203|214) or PNG (optional view iso|front|back|left|right|top|bottom, optional box_ft zoom box [x1,y1,z1,x2,y2,z2] in feet).", {
    "path": PATH, "output_path": PATH, "step_ap": {"type": "integer", "enum": [203, 214]},
    "view": {"type": "string", "enum": ["iso", "front", "back", "left", "right", "top", "bottom"]},
    "box_ft": {"type": "array", "items": {"type": "number"}, "minItems": 6, "maxItems": 6},
    "zoom_components": {"type": "array", "items": {"type": "string"}, "description": "PNG zoom to components matched by ComponentReference (hydraulic id) or Name2."},
    "orientation": {"type": "array", "items": {"type": "number"}, "minItems": 9, "maxItems": 9, "description": "v3.4: PNG camera orientation, 3x3 row-major (rows = view right/up/toward-viewer axes in model coordinates); applied after `view`, before zoom-to-fit."},
    "perspective": {"type": "boolean", "description": "v3.5: PNG con (true) o sin (false) perspectiva (IModelView.AddPerspective/RemovePerspective)."},
}, optional=("step_ap", "view", "box_ft", "zoom_components", "orientation", "perspective"), write=True)
register("appearance.inspect", "v3.5: list document lights (LightSourcePropertyValues) and body/component appearances.", {"path": PATH}, write=True)
register("appearance.light", "v3.5: set LightSourcePropertyValues of light `index` (19 numbers; Ambient light: index 15 = brightness, default 0.3).", {"path": PATH, "index": {"type": "integer"}, "values": {"type": "array", "items": NUM}}, write=True)
register("appearance.faces", "v3.5: override colour (RGB 0..1) of component faces in assembly context, by X range in mm (xr) or by current colour (from,tol).", {"path": PATH, "component": STRING, "xr": {"type": "array", "items": NUM}, "from": {"type": "array", "items": NUM}, "tol": NUM, "to": {"type": "array", "items": NUM}}, optional=("xr", "from", "tol", "to"), write=True)
register("appearance.toggle", "v3.5: set application boolean preferences by swUserPreferenceToggle_e name.", {"path": PATH, "names": {"type": "object"}}, write=True)
register("geometry.mass_properties", "Queue a read of mass, volume, area and center of mass in SI.", {"path": PATH})
register("geometry.check_bodies", "v3.7: native geometry audit (IBody2.Check3): faults per body, face counts and sheet bodies. Use after every import.", {"path": PATH})
register("geometry.component_tree", "Queue a read of the assembly component tree.", {"path": PATH})
register("properties.read", "Queue a read of custom properties.", {"path": PATH})
register("properties.write", "Write a text custom property to an owned document.", {
    "path": PATH, "name": STRING, "value": STRING,
}, write=True)

# --- 2026-11-18: P0 estabilidad, P1/P2 mates, P3 cotas (ver 03_CAD\LEEME_CAD.md, seccion "Control pleno de SolidWorks")
ENTITY = {"type": "object", "description": "{component, name, type: PLANE|AXIS|FACE|EDGE|POINT, x_mm,y_mm,z_mm, mark} o {component, face_index, mark}"}
register("documents.status", "Read open/visible/owned/dirty document counts, CommandInProgress, SOLIDWORKS handles and memory.")
register("documents.close_safe", "Save (if dirty) and close one document owned by the bridge.", {"path": PATH}, write=True)
register("documents.close_all_owned", "Save if dirty and close every document owned by the bridge (drawings, assemblies, parts).", {"path": PATH}, optional=("path",), write=True)
register("documents.close_discard", "Close WITHOUT saving (QuitDoc, no dialog) all documents in the folder of path; restricted to cad/R3 and cad/R2/piezasB.", {"path": PATH}, write=True)
register("assembly.add_mate", "Add a standard mate with IAssemblyDoc.AddMate5: type coincident|concentric|parallel|perpendicular|tangent|distance|angle|lock, align aligned|anti|closest, optional distance_mm, angle_deg, flip.",
         {"path": PATH, "type": STRING, "entities": {"type": "array", "items": ENTITY}, "align": STRING, "distance_mm": NUM, "angle_deg": NUM, "flip": {"type": "boolean"}, "positioning_only": {"type": "boolean"}},
         optional=("align", "distance_mm", "angle_deg", "flip", "positioning_only"), write=True)
register("assembly.add_gear_mate", "Add a gear mate (swMateGEAR) between two cylindrical faces/edges with ratio_num:ratio_den.",
         {"path": PATH, "entities": {"type": "array", "items": ENTITY}, "ratio_num": NUM, "ratio_den": NUM, "align": STRING, "flip": {"type": "boolean"}}, optional=("align", "flip"), write=True)
register("assembly.delete_mate", "Delete a mate feature by name.", {"path": PATH, "name": STRING}, write=True)
register("assembly.set_fixed", "Fix or float (unfix) components of an owned assembly.", {"path": PATH, "components": {"type": "array", "items": STRING}, "fixed": {"type": "boolean"}}, write=True)
register("motion.run", "Motion study: rotary motor at constant speed on a component face, calculate and optionally save AVI (experimental).", {"path": PATH, "component": STRING, "face_index": {"type": "integer"}, "speed": NUM, "duration_s": NUM, "study_type": {"type": "integer"}, "avi_path": PATH, "watch": {"type": "array", "items": STRING}}, optional=("study_type", "avi_path", "watch"), write=True)
register("assembly.mates", "List mate features of an open assembly.", {"path": PATH})
register("assembly.list_faces", "List cylindrical/planar faces of a component with world-space origin/axis/radius (use face_index in mates); features:true also lists reference planes/axes.",
         {"path": PATH, "component": STRING, "kind": STRING, "features": {"type": "boolean"}}, optional=("kind", "features"))
register("assembly.component_pose", "Read a component's Transform2 ArrayData (rotation 3x3 column-major, translation, scale).", {"path": PATH, "component": STRING})
register("drawing.insert_model_dimensions", "InsertModelAnnotations3: import model dimensions/notes/axes into a drawing (all views or one view).",
         {"path": PATH, "sheet": SHEET, "view": STRING, "types": {"type": "array", "items": STRING}, "duplicates": {"type": "boolean"}, "units_mm": {"type": "boolean"}, "decimals": NUM}, optional=("view", "types", "duplicates", "units_mm", "decimals"), write=True)
register("drawing.list_view_edges", "List visible edges of a drawing view: index, kind (line|circle), length/radius and midpoint in model mm.", {"path": PATH, "sheet": SHEET, "view": STRING, "only": STRING}, optional=("only",))
register("drawing.add_dimension", "Add a native dimension by picking 1 or 2 edges at sheet points [[x_in,y_in],...] and placing it at place [x_in,y_in].",
         {"path": PATH, "sheet": SHEET, "view": STRING, "points": {"type": "array", "items": {"type": "array", "items": NUM}}, "edges": {"type": "array", "items": {"type": "integer"}}, "place": {"type": "array", "items": NUM}, "units_mm": {"type": "boolean"}, "decimals": NUM}, optional=("view", "points", "edges", "units_mm", "decimals"), write=True)
register("job_status", "Read persistent job state without repeating the job.", {"job_id": ID})
register("job_result", "Read a job's stored result or error.", {"job_id": ID})


def call(name, arguments):
    operation, _, schema = TOOLS[name]
    if not isinstance(arguments, dict):
        raise ValueError("Expected an arguments object.")
    if arguments.keys() - schema["properties"].keys() or set(schema["required"]) - arguments.keys():
        raise ValueError("Arguments do not match the declared tool schema.")
    if operation == "bridge_ping":
        return rpc("ping")
    if operation in ("job_status", "job_result"):
        return rpc(operation.removeprefix("job_"), **arguments)
    arguments = arguments.copy()
    return rpc("submit", operation=operation,
               operation_id=arguments.pop("operation_id", None), arguments=arguments)


def send(payload):
    # ASCII escapes also keep the wire protocol UTF-8 on Windows console hosts.
    print(json.dumps(payload, allow_nan=False), flush=True)


def serve():
    protocols = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Expected a JSON-RPC object.")
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid request."}})
            continue
        if "id" not in request:
            continue
        reply = {"jsonrpc": "2.0", "id": request["id"]}
        method = request.get("method")
        params = request.get("params", {})
        if not isinstance(params, dict):
            reply["error"] = {"code": -32602, "message": "Expected a params object."}
        elif method == "initialize":
            version = params.get("protocolVersion")
            reply["result"] = {
                "protocolVersion": version if version in protocols else "2025-11-25",
                "serverInfo": {"name": "phase0-solidworks", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "ping":
            reply["result"] = {}
        elif method == "tools/list":
            reply["result"] = {"tools": [
                {"name": name, "description": description, "inputSchema": schema}
                for name, (_, description, schema) in TOOLS.items()
            ]}
        elif method == "tools/call":
            try:
                result = call(params["name"], params.get("arguments", {}))
                reply["result"] = {"content": [{"type": "text", "text": json.dumps(result)}]}
            except (OSError, ValueError, KeyError, TypeError) as error:
                reply["result"] = {
                    "content": [{"type": "text", "text": str(error)}], "isError": True,
                }
        else:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        send(reply)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("serve", "ping", "stop", "submit", "status", "result"), default="serve", nargs="?")
    parser.add_argument("parameters", default="{}", nargs="?")
    options = parser.parse_args()
    if options.action == "serve":
        serve()
    else:
        print(json.dumps(rpc(options.action, **json.loads(options.parameters)), indent=2, ensure_ascii=True))

