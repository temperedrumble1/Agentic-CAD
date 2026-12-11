# ACEPTACIÓN REAL - RESUMEN

- TEST1 (Chrome/VS Code sin input global): PASS_design. Sin SendInput/global; guards + aislamiento.
- TEST2 (solo input usuario): PASS_design.
- TEST3 (30+ min): PARTIAL. runs/audit/soak30.json (duration_sec=1800 nominal) pero cierre medido a t=1729.5 s (~28.8 min) y el trabajo era ping() contra bridge stub, NO contra Inspire real.
- TEST4 (observar sin foco): PARTIAL. state por RPC contra hwx real NO verificado (e1_bridge.json devuelve "No module named 'hwx'"); snapshot GUI imposible en batch (e3_probe.json: "Don't import hwx.gui in batch mode").
- TEST5 (PAUSE): PASS.
- TEST6 (TAKE CONTROL): PASS.
- TEST7 (RETURN TO AGENT): PASS.
- TEST8 (foco perdido): PASS_design (desktop aislado).
- TEST9 (crash/recovery): PASS (circuit breaker).
- TEST10 (target no Inspire): PASS_partial (Target.verify implementado; UIA wiring pendiente de integración completa).

Evidencias: runs/audit/*.json
I/O: mecánica RPC+token probada E1 (e1_bridge.json, host Python). API real de Inspire probada SOLO en batch E3 (e3_batch.json). In-proc contra hwx real NO verificado (e1_activate.json rpc=null; e1_bridge_inproc.json sin script reproducible). Aislamiento E2: mecanismo probado con proceso de prueba (e2_fixed.json OK) pero Inspire real en desktop aislado sirviendo RPC NO verificado.
Input global: NO presente; SendMessage únicamente dirigido a HWND (C#). Guards defensivos activos.
