# GUM/U95 con R + metRology 0.9.29.2 — Capacidades verificadas (proyecto anfitrión)

Ruta R: `C:\Program Files\R\R-4.6.1`; paquetes en `%USERPROFILE%\R-libs`
(ojo: la librería por defecto NO es escribible en esta máquina — siempre pasar
`lib=...`/`lib.loc=...` o una variable de entorno propia del proyecto).

Uso previsto: U95 según JCGM GUM LPUF + verificación Monte Carlo, para D-MET-001
y cualquier medida con incertidumbre (MEAS-001/MEAS-002).

## Entrada verificada (2026-10-12)
Wrapper: `tools\wrappers\uncertainty.R`
```
Rscript uncertainty.R --expr "x1+x2" --x "10,5" --u "0.1,0.05" --mc 20000
```
Emite SOLO un JSON por stdout con `y`, `u_comb`, `U95_gum`, contribuciones y,
si se pidió `--mc`, el U95 por Monte Carlo + flag de concordancia al 5 %.
Fail-closed: ante input malo imprime `{"ok":false,...}` y sale con código 2.

## API real verificada de la versión instalada (0.9.29.2)
- La llamada correcta es el método S3 para `expression`:
  `uncert(expression(<expr>), x=list(x1=.., ...), u=c(x1=.., ...), method='GUM'|'MC', B=<réplicas>)`
- `expr` debe ser `expression(...)`, NO `quote(...)` (quote cae en uncert.default
  y exige `c`). `x` como **lista nombrada**, `u` como vector nombrado.
- Campos del resultado: `$y`, `$u.y`, `$method`, `$budget` (data.frame con
  contribuciones u.c). U95 = `2 * u.y`.
- Verificado contra la solución analítica de y=x1+x2 (u=√(0.1²+0.05²): 0.1118034).
  MC con B=20000 concuerda al 0.85 %.

## Limitaciones
- Por defecto distribuciones normales y correlación cero; modelos con correlación
  requieren `cov`/`cor` explícitos en la llamada (wrapper actual: none).
- No usar el add-in de Excel de NIST: su instalación silenciosa no aterrizó en
  esta máquina; el paquete R hace lo mismo y es auditable.
