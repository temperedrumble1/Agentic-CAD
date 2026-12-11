# Acceptance tests checklist (1-10) — estado verificado 2026-10-08
# Resultados y evidencia en docs/ACCEPTANCE.md y runs/audit/*.json
#
# TEST1: agent runs while Chrome open -> Chrome gets 0 keys/clicks
#        PASS por diseño: no hay SendInput global; guard bloquea pyautogui/pynput/keyboard.
# TEST2: write in VS Code -> only user input
#        PASS por diseño: el agente no inyecta input global.
# TEST3: 30+ min autonomous
#        PARTIAL: runs/audit/soak30.json duration_sec=1800 nominal, cierre medido t=1729.5 s
#        (~28.8 min) y trabajo=ping() contra bridge stub (no Inspire real).
# TEST4: observe without focus
#        PASS parcial: API-first/state sin foco; snapshot in-proc requiere sesión GUI.
# TEST5: PAUSE stops actions
#        PASS: loop_integration.json (iteraciones congeladas en AGENT_PAUSED).
# TEST6: TAKE CONTROL manual
#        PASS: dashboard_test.json + loop_integration.json (USER_CONTROL).
# TEST7: RETURN TO AGENT reconcile
#        PASS: /return -> AGENT_RESUMING -> AGENT_RUNNING; loop retoma.
# TEST8: Inspire loses focus -> continues
#        PASS por diseño: proceso en desktop dedicado (AgenticInspire-Agent), sin foco.
# TEST9: crash -> recovery
#        PASS: circuit breaker abre y se recupera (loop_integration.json).
# TEST10: act on non-Inspire -> rejected
#        PASS parcial: Target.verify prueba mismatch; falta engancharlo a UIA.
