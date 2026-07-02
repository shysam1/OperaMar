# OperaMar — guía para Claude Code

App de **ventanas operacionales marítimas**: ERA5 (oleaje + viento, 40 años) →
umbrales por faena → estadística de persistencia de ventanas de trabajo →
dashboard + Excel + informe .docx. Python + xarray + pywebview.

**Fuente de verdad del desarrollo:** `PLAN.md` (fases F0–F5, especificación del
motor en §4.3, convenciones críticas en §5). **Bitácora:** `HANDOFF.md`.

## HANDOFF obligatorio

Este proyecto se trabaja en **paralelo con Cursor**. No des por terminada una tarea
con cambios relevantes sin actualizar `HANDOFF.md` (entrada arriba del registro:
fecha, título, agente, qué/por qué, archivos, notas).

## Reglas duras

- **No importar nada desde la carpeta del Tablero Oleaje**: OperaMar es autónomo
  (módulos copiados desde el commit `c28af27` del Tablero; ver HANDOFF).
- **Convenciones críticas de PLAN.md §5**: direcciones de procedencia, hora local
  America/Santiago, NaN ⇒ no operable, ventana = racha ≥ mínimo. No improvisar.
- Comentarios y UI en **español neutro** (sin voseo), `snake_case`.
- Patrón **registro adaptativo** en productos (`requiere=[...]`).
- Correr `pytest -q` tras cambios de lógica.
- Commitea cambios relevantes con mensaje claro en español, incluyendo la entrada
  de HANDOFF en el mismo commit. No hagas push sin que el usuario lo pida.

## Punteros rápidos

| Qué | Dónde |
|-----|--------|
| Plan de desarrollo | `PLAN.md` (fases y especificaciones) |
| UI | `app_web.py` + `ui/` (pywebview) |
| Puente web | `api_web.py`, `motor_web.py` |
| Motor de ventanas | `ventanas.py` + `faenas.py` (F1) |
| Figuras | `productos_ventanas.py` + `tablero_ventanas.py` (F2) |
| Exports | `export_excel.py`, `informe_operamar.py` (F3) |
| Tests | `pytest test_ventanas.py test_copiados.py -q` |
