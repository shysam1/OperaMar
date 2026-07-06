# HANDOFF — OperaMar

Bitácora compartida entre agentes (Cursor + Claude Code). **Leer al empezar,
actualizar al cerrar cambios relevantes.** El plan de desarrollo completo (fases
F0–F5, especificación del motor y convenciones) está en `PLAN.md`.

## Qué es OperaMar

App de escritorio (GUI web pywebview) que estima **operatividad y ventanas de
trabajo marítimas** desde 40 años de reanálisis ERA5 (oleaje + viento):
umbrales por faena → % operatividad mes×año, ventanas válidas, tiempos de
espera → dashboard + Excel/CSV + informe .docx.

## Origen del código

Los módulos base fueron **copiados del Tablero Oleaje** (repo hermano en
`Herramientas computacionales/Tablero Oleaje/`, commit `c28af27`, rama
`cursor/setup-dev-environment-4f30`, 2026-07-01) y podados. OperaMar **no
importa nada** del Tablero: si allá corrigen un bug en un módulo compartido
(p. ej. `io_era5.py`), portar el fix a mano.

| Copiado | Poda aplicada |
|---|---|
| `io_era5.py` | Sin espectro 2D; `descargar_serie` con `incluir_viento=True` por defecto |
| `io_oleaje.py` | + atributos `u10`, `v10`, `Vel_v`, `Dir_v` |
| `validacion.py` | + chequeo `Vel_v` en 0–60 m/s |
| `motor_web.py` | Sin SWAN/mallas/batimetría/espectro; `_imagen_a_base64` inlineado (antes en `previews.py`) |
| `api_web.py` | Sin SWAN; endpoints de ventanas (listar_faenas, analizar_faenas, exportar_*) |
| `productos.py` | Sin partición sea/swell (no se copió `productos_particion.py`) |
| `tablero_oleaje.py`, `borde_oleaje.py`, `prioridad.py` | Sin cambios |
| `config.py`, `rutas.py`, `seguridad.py`, `sistema.py` | Sin cambios |
| `app_web.py` | Branding (título de ventana OperaMar) |
| `ui/` | Podada: wizard único `wizard-ventanas.js` (5 pasos); sin SWAN ni modo avanzado |
| `requirements.txt` | − `pyproj`, `scikit-image` · + `openpyxl`, `python-docx` |

## Estado por fase (ver PLAN.md)

- **F0 Scaffold** — HECHO (Claude Code, 2026-07-01)
- **F1 Motor de ventanas + tests** — HECHO (Claude Code, 2026-07-01)
- **F2 Productos/figuras** — HECHO (Cursor, 2026-07-01)
- **F3 Export Excel + informe docx** — HECHA COMPLETA (Excel: Cursor; informe docx: Claude Code, 2026-07-01)
- **F4 UI wizard OperaMar** — HECHO (Cursor, 2026-07-01; QA Claude Code 2026-07-02)
- **F5 Cierre: README, lanzadores, demo San Vicente/Coronel** — HECHO (Cursor, 2026-07-02; QA final Claude Code 2026-07-02). **Demo 40 años regenerada** 2026-07-06 (`generar_demo.py`, serie 1985–2024). **PROYECTO COMPLETO**.

## Entorno

Python 3.10+ (probado 3.13 en el Tablero). `pip install -r requirements.txt`.
Lanzar: `python app_web.py` (con consola) o `--gui` (sin consola).
Tests: `pytest -q`. Credenciales CDS en `~/.cdsapirc` (la UI las gestiona).

## Registro de cambios

### 2026-07-06 · Fix MEDIO: Tp desde mwp con factor JONSWAP 1,2 (Cursor)
*Qué/por qué:* En la ruta timeseries pura, ERA5 entrega `mwp` (período medio) pero
la app lo trataba como peak en `tp_max`, umbrales e informes — subestimaba Tp
~20–30 % y ablandaba criterios (p. ej. izaje con grúa). Ahora `_finalizar_serie_parseada`
convierte `mwp → Tp_peak` con `FACTOR_TM_A_TP = 1.2` (relación empírica JONSWAP,
aproximada; el usuario puede revisar el factor). El flujo mensual `pp1d` no cambia.
Se registra `ds["Tp"].attrs["origen"]` (`pp1d (peak, ERA5)` o
`mwp*1.2 (medio→peak aprox, ERA5)`). Excel e informe docx muestran nota al pie
cuando el origen es mwp. `stats["tp_origen"]` propaga el attr al motor.
*Archivos:* `io_era5.py`, `ventanas.py`, `export_excel.py`, `informe_operamar.py`,
`test_copiados.py`, `HANDOFF.md`.
*Notas:* `pytest -q`: 71 tests en verde (+1 `test_origen_periodo_tp_pp1d_y_mwp`).
Caché 40 años `ERA5_-36p9700_-73p1600_...` (pp1d) **no tocado**. Factor 1,2
discutible — pendiente decisión del usuario si ajustar. Regenerar zip de entrega
cuando corresponda.

### 2026-07-06 · Paridad con el Tablero: guarda de caché por convención de Dir (Claude Code)
*Qué/por qué:* completa el fix de Dir del mismo día para igualar la robustez de
la corrección que la auditoría hizo en el Tablero Oleaje. Antes el fix dependía
de haber corregido los .nc a mano; ahora `_finalizar_serie_parseada` sella cada
serie con `ds.attrs["dir_convencion"] = "procedencia"` y `_serie_cache_limpia`
solo acepta cachés con esa marca. Así una caché de una versión previa (Dir
invertida 180°) se considera sucia y se re-descarga/re-parsea en vez de usarse.
Las 488 cachés de `salidas/` (485 chunks + 3 series, ya con Dir corregida) se
sellaron con la marca para que NO se invaliden (la de 40 años sigue aceptada,
verificado). Nuevo test `test_cache_sin_marca_convencion_se_descarta`.
*Archivos:* `io_era5.py`, `test_copiados.py`, atributos de los .nc en `salidas/`.
*Notas:* 70 tests en verde. El zip de entrega no cambia (excluye .nc y el guarda
es interno). Mecanismo idéntico al del Tablero (`dir_convencion`).

### 2026-07-06 · QA tareas 1–4 aprobado + fix CRÍTICO: Dir invertida 180° (Claude Code)
*Qué/por qué:* QA de las 4 tareas de Cursor: **aprobadas** (timeseries con híbrido
correcto, caché 40 años sano en Hs/Tp — Tp mediana 12,9 s = pp1d real —, previews
bajo demanda con confinamiento OK, zip completo con 32 archivos, 69 tests).
Hallazgo crítico **preexistente** (heredado del Tablero, no de las tareas): el
parser sumaba 180° a `mwd` asumiendo que ECMWF entrega propagación, pero `mwd`
**ya es procedencia** (convención meteorológica, 0=desde N — Bidlot, "Ocean wave
model output parameters" §3.4). Resultado: `Dir` invertida en todos los caches
(Coronel quedaba "del NE", mediana 58°; lo físico es SW ~238°). Afectaba faenas
con `sectores_dir_bloqueados` y el `Dir` del CSV; los KPIs de la demo no (ninguna
faena del catálogo usa sectores). **Fix:** eliminado el +180 en
`_finalizar_serie_parseada`, test actualizado (Dir se conserva), corregidos los
488 .nc de `salidas/` (+180 una vez, verificado: mediana 238°/p95 287°) y demo
regenerada desde el caché corregido.
*Archivos:* `io_era5.py`, `test_copiados.py`, caches y demo bajo `salidas/`.
*Notas:* 69 tests en verde. **El mismo bug existe en el Tablero Oleaje**
(`io_era5.py` de origen; allá SWAN consume Dir → se aborda en la auditoría del
Tablero). Pendiente para Cursor (MEDIO): en la ruta timeseries pura, `Tp` viene
de `mwp` (período MEDIO) pero la app lo etiqueta "período peak" (faenas con
`tp_max`, Excel e informe) — subestima Tp ~20–30 % en swell; etiquetar el origen
en attrs/UI o convertir con factor documentado. El zip de entrega quedó
desactualizado tras este fix: regenerar con `empaquetar_entrega.bat`.

### 2026-07-06 · Tarea 4: zip de entrega regenerado (Cursor)
*Qué/por qué:* `empaquetar_entrega.bat` → `dist/OperaMar_entrega_20260706.zip` con
`io_era5.py` (timeseries), previews bajo demanda y resto del runtime.
*Archivos:* `dist/OperaMar_entrega_20260706.zip`, `HANDOFF.md`.
*Notas:* zip autocontenido (~0.09 MB código); sin salidas ni tests.

### 2026-07-06 · Tarea 2: caché 40 años + demo definitiva (Cursor)
*Qué/por qué:* descarga completada en `salidas/ERA5_-36p9700_-73p1600_19850101_20241231_serie/era5_serie.nc`
(116 880 pasos, 1985-01-01 — 2024-12-31; híbrido viento timeseries + 480 tramos
oleaje mensual). `python generar_demo.py` → demo **completa** (dragado + buceo):
7 PNG + multipanel + xlsx + csv + docx por faena; matriz mes×año 1984–2024 en heatmap.
*Archivos:* caché y salidas bajo `salidas/ERA5_-36p9700_-73p1600_19850101_20241231_serie/`.
*Notas:* `pytest -q`: 69 tests en verde. Duración descarga ~5,4 h (CDS).

### 2026-07-06 · Tarea 2: caché 40 años — EN CURSO (Cursor)
*Qué/por qué:* descarga `descargar_serie_timeseries(-36.97, -73.16, 1985-01-01,
2024-12-31)` hacia
`salidas/ERA5_-36p9700_-73p1600_19850101_20241231_serie/era5_serie.nc`.
Viento: 1 petición timeseries (12 MiB, OK). Oleaje: híbrido — grilla timeseries
0.5° da NaN en costa; ~480 tramos mensuales (solo pp1d) en cola CDS, 2 en paralelo.
*Archivos:* (ninguno nuevo aún; proceso en `salidas/.../chunks/`).
*Notas:* **Bloqueo temporal por tiempo** (~6–8 h estimadas). Proceso en background;
log: `salidas/descarga_40y.log`. Al terminar: `python generar_demo.py` y cerrar
Tarea 2 + Tarea 4 (zip). Reanudable: los chunks cacheados no se repiden.

### 2026-07-06 · Tarea 3: previews bajo demanda (B3, Cursor)
*Qué/por qué:* `analizar_faenas` ya no embebe PNG en base64 (~1–2 MB/faena); devuelve
solo rutas (`multipanel`, `individuales`). El paso Resultados del wizard pide cada
imagen con `preview_archivo` al renderizar (misma confinación que exports).
*Archivos:* `motor_web.py`, `ui/js/wizard-ventanas.js`, `test_motor_web.py`.
*Notas:* `pytest -q`: 69 tests en verde. `app_web.py` arranca sin error de import.

### 2026-07-06 · Tarea 1: descarga rápida ERA5 timeseries (Cursor)
*Qué/por qué:* `descargar_serie_timeseries()` en `io_era5.py` — una petición al dataset
`reanalysis-era5-single-levels-timeseries` (viento horario + oleaje). El parser mapea
`mwp → Tp` (el timeseries no expone `peak_wave_period`; el flujo mensual sigue usando
`pp1d`). En costa (p. ej. Coronel -36.97/-73.16) la grilla de olas 0.5° puede devolver
NaN: fallback híbrido (viento timeseries + oleaje mensual) y selección de celda marina
en descargas por área (`delta=1°`).
*Archivos:* `io_era5.py`, `test_copiados.py`.
*Notas:* `pytest -q`: 69 tests en verde. Prueba CDS enero 2024 Coronel: carga y validación
OK vía híbrido. Punto -35.58/-72.66: timeseries puro (744 h) sin híbrido.

### 2026-07-02 · Publicado en GitHub (Claude Code)
*Qué/por qué:* repo público en **https://github.com/shysam1/OperaMar** (remote
`origin`, rama main con tracking). README con sección de capturas de la app
(`docs/capturas/`: inicio, faenas, resultados, comparación + tablero demo) y
topics de descubrimiento (coastal-engineering, metocean, era5…). Zip de
entrega regenerado con los fixes QA (`dist/OperaMar_entrega_20260702.zip`).
*Archivos:* `README.md`, `docs/capturas/*` (nuevos).
*Notas:* desde ahora los commits pueden pushearse a origin (seguir pidiendo
confirmación al usuario según CLAUDE.md). El usuario probó la app con una
serie real 1979–2015 (capturas). Pendiente: demo de 40 años cuando termine la
descarga; considerar licencia (hoy sin licencia = todos los derechos
reservados, decisión del usuario si permite reuso).

### 2026-07-02 · Fixes de la auditoría QA (Claude Code)
*Qué/por qué:* aplicados los hallazgos del reporte QA (ver conversación /
commit). **A1** editar faenas, marcar/desmarcar o tocar la personalizada ahora
invalida `analisisHecho` (antes "Siguiente" mostraba resultados obsoletos).
**A2** `io_oleaje.cargar` ordena por tiempo y elimina duplicados
(`_normalizar_tiempo`); `ventanas.paso_horas` rechaza dt ≤ 0 con mensaje claro.
**A3** `Faena.__post_init__` valida None/NaN/texto con ValueError en español
(antes TypeError críptico) y convierte strings numéricos. **M1**
`analizar_faenas` sufija nombres duplicados para no pisar resultados. **M3**
`ruta_salida` de los exports pasa por `confina_usuario`. **M4**
`validar_rango_fechas` rechaza fechas futuras y pre-1940. **M5** los exports
sincrónicos se niegan si hay tarea en hilo corriendo (`Api._ocupado`). **B2**
`revision_datos_ventanas` es standalone: ya no ejecuta los productos legacy
del Tablero (más rápido, sin listado confuso) e informa paso temporal, % NaN
por variable y aviso si no hay viento. **B1** eliminado `prioridad.py`
(throttling de swan.exe, huérfano) y quitado del empaquetador. **M6**
documentada la resolución 3-horaria de las descargas ERA5 en README y
renombrado "CSV serie horaria" → "CSV de la serie" en UI/README. Además la UI
quedó sin iconos en las tarjetas del inicio (pedido del usuario).
*Archivos:* `io_oleaje.py`, `ventanas.py`, `faenas.py`, `motor_web.py`,
`api_web.py`, `io_era5.py`, `empaquetar_entrega.ps1`, `README.md`,
`ui/js/wizard-ventanas.js`, `ui/js/views.js`, `ui/js/core.js`,
`test_fixes_qa.py` (nuevo), `prioridad.py` (eliminado).
*Notas:* 66 tests en verde (17 de regresión nuevos en `test_fixes_qa.py`,
uno por hallazgo). App verificada arrancando sin errores. Pendientes
aceptados: M2 se considera cubierto por A1 (el flujo regenera figuras antes de
exportar); B3 (previews bajo demanda) sigue anotado por si se siente lento con
40 años; el zip de entrega debe regenerarse (`empaquetar_entrega.bat`).

### 2026-07-02 · Mejoras UI por feedback del usuario (Claude Code)
*Qué/por qué:* cuatro ajustes pedidos tras probar la app: (1) **inicio
rediseñado** — la única "card de módulo" heredada del Tablero se veía pelada;
ahora es un hero con botón CTA "Nuevo análisis", 3 tarjetas de características
no clickeables y una tira con los 5 pasos del flujo (se eliminó el CSS de
`.cards/.card`, ya sin uso); (2) **textarea de Descripción arreglado** — no
estaba estilizado en `.field` y salía como recuadro mínimo del navegador
(afectaba a "Editar faena" y a "Faena personalizada"); (3) **edición de faenas
por dropdown** — reemplaza el mecanismo de "marca una sola para editar": un
selector "Editar faena" elige cuál editar, los cambios se guardan solos en
`ctx.faenaOverrides` (por índice) y se aplican al análisis si la faena está
marcada; el checklist y el dropdown actualizan nombre/umbral en vivo; (4)
footer del inicio ahora dice "OperaMar — creado por Javier Tarrazón".
*Archivos:* `ui/styles.css`, `ui/js/views.js`, `ui/js/wizard-ventanas.js`.
*Notas:* sintaxis JS verificada con node --check; app arranca sin errores.
Los overrides persisten en la sesión del wizard (ctx serializable).

### 2026-07-02 · QA final F5: aprobado — proyecto completo (Claude Code)
*Qué/por qué:* QA de cierre. Verificado: README consistente con la UI (el menú
"Credenciales ERA5" existe en index.html/views.js), zip de entrega completo y
autocontenido (33 archivos: todos los módulos runtime + ui + lanzadores +
README + requirements, sin .venv/salidas/tests/docs internos), **instalación
limpia simulada**: extraído el zip en carpeta temporal, imports de todos los
módulos OK y la app arranca y se mantiene viva sin errores. Demo provisional
verificada (buceo: 11 archivos = 7 PNG + multipanel + xlsx + csv + docx).
Fix menor: README decía `YYYY-MM-DD` para el nombre del zip (es `YYYYMMDD`).
*Archivos:* `README.md`.
*Notas:* 49 tests en verde. Las 5 fases del PLAN.md están CERRADAS. Pendiente
único (no bloqueante): regenerar la demo con el caché ERA5 de 40 años cuando
termine la descarga (`python generar_demo.py`). Ideas futuras anotadas en QA
F4 (previews bajo demanda) y PLAN.md §9 (spike dataset timeseries del CDS).

### 2026-07-02 · F5: cierre — README, lanzadores, demo, empaquetado (Cursor)
*Qué/por qué:* cierre de producto según PLAN.md §6 F5. README.md para usuario final
(instalación con `iniciar_windows.bat`, credenciales CDS, wizard 5 pasos, formatos,
esquema `salidas/<stem>/<faena_slug>/`, metodología y disclaimer de umbrales).
Lanzadores: `iniciar_windows.bat` (OperaMar, Python 3.10+), `crear_acceso_directo.ps1`
→ `OperaMar.lnk`, `Crear OperaMar.bat`, `empaquetar_entrega.ps1/.bat` →
`dist/OperaMar_entrega_YYYYMMDD.zip`. Limpieza CSS: reglas `.card.modelar/procesar/ver`,
variables `--mac-teal/purple/orange` y bloques SWAN muertos (borde/batimetría/checklist).
Demo portafolio con `generar_demo.py`: dragado TSHD + buceo, tablero + Excel + CSV +
informe (autor Javier Tarrazón, proyecto Bahía de San Vicente / Coronel).
*Archivos:* `README.md`, `iniciar_windows.bat`, `crear_acceso_directo.ps1`,
`Crear OperaMar.bat`, `empaquetar_entrega.ps1`, `empaquetar_entrega.bat`,
`generar_demo.py`, `ui/styles.css`, `app_web.py`, `HANDOFF.md`.
*Notas:* `pytest -q`: 49 tests en verde. Demo **provisional** (serie corta del Tablero;
caché 40 años -36.97/-73.16 aún no listo). Regenerar demo completa cuando exista:
```text
python generar_demo.py
```
(esperado: `salidas/ERA5_-36p9700_-73p1600_19850101_20241231_serie/era5_serie.nc`).
Salidas demo en `salidas/era5_serie/dragado_tshd/` y
`salidas/era5_serie/buceo_trabajos_submarinos/`. Zip de entrega verificado en
`dist/OperaMar_entrega_20260702.zip`. F5 CERRADA.

### 2026-07-02 · QA F4: aprobado con un fix menor (Claude Code)
*Qué/por qué:* revisión completa de F4. Verificado: nombres de endpoints
JS↔Python calzan todos (O.py en wizard-ventanas.js vs métodos de Api), sin
referencias SWAN vivas en la UI (solo 2 reglas CSS muertas `.card.modelar` en
styles.css — limpiar en F5), branding OperaMar en index.html, la app abre y
se mantiene viva sin errores de consola, 49 tests en verde. Fix aplicado:
`exportar_informe_ventanas` validaba la serie cruda sin derivar viento, por lo
que el chequeo de Vel_v salía "no aplicable" en el informe; ahora valida con
`agregar_viento_derivado` (mismo criterio que el CLI de informe_operamar).
*Archivos:* `motor_web.py`.
*Notas:* riesgo conocido para F5: `analizar_faenas` manda TODAS las vistas
previas en base64 por el puente JS (~1–2 MB por faena); con series de 40 años
y varias faenas conviene medir y, si se nota lento, cambiar a `preview_archivo`
bajo demanda. Los 6 warnings de matplotlib en tests son de `tight_layout` con
figuras chicas sintéticas, inofensivos. F4 CERRADA.

### 2026-07-01 · F4: UI wizard OperaMar + puente web (Cursor)
*Qué/por qué:* reemplazada la UI heredada del Tablero por wizard único de 5 pasos
(PLAN.md §4.1): datos ERA5/archivo, revisión, faenas, resultados con KPIs y
figuras, exportar Excel/CSV/docx. Puente en `motor_web.py`/`api_web.py`:
`listar_faenas`, `analizar_faenas` (tarea en hilo), `exportar_excel_ventanas`,
`exportar_csv_serie`, `exportar_informe`. Eliminados stubs SWAN, wizards
modelar/ver/analizar y modo avanzado. Branding OperaMar en `index.html`.
*Archivos:* `motor_web.py`, `api_web.py`, `ui/*` (nuevo `wizard-ventanas.js`),
`test_motor_web.py`, `test_copiados.py`.
*Notas:* `pytest -q`: 49 tests en verde. Cadena: `analizar_faenas` →
`generar_tablero` por faena; exports recalculan stats desde ruta+faena (sin
duplicar lógica en los módulos F1–F3). **Decisión:** carpeta de salida sigue
`salidas/<stem_serie>/<faena_slug>/` de `tablero_ventanas` (no el literal
`OperaMar_<lat>_<lon>_<fechas>/` del plan); unificar nomenclatura en F5 si aplica.
Revisión usa `revision_datos_ventanas` (exige Hs, no productos de oleaje).

### 2026-07-01 · F3 (informe docx) + QA del Excel (Claude Code)
*Qué/por qué:* cierre de F3. QA del Excel de Cursor: APROBADO sin cambios
(verificación cruzada del xlsx real contra el motor: KPIs 94,1/94,0 idénticos,
celda 2025-Jul "89.6*" con faltante 7,3 % correctamente marcada, formato
condicional presente). Implementado `informe_operamar.py` según PLAN.md §4.6:
memoria técnica profesional (portada, Objetivo, Datos con validación física,
Metodología con tabla de umbrales y definiciones, Resultados con KPIs +
climatología + figuras numeradas con caption itálica, Limitaciones; sin
Conclusiones, TNR 11, coma decimal). Consume stats + PNGs de
`tablero_ventanas.generar_tablero()` sin recalcular; CLI propio para generar
figuras+informe de una vez.
*Archivos:* `informe_operamar.py`, `test_informe_operamar.py`.
*Notas:* 42 tests en verde. Informe real verificado visualmente página a
página (export PDF + render). Para F4: la UI debe llamar `generar_tablero()`
→ `exportar_excel()`/`exportar_csv()` → `generar_informe()` con los campos
proyecto/autor editables del wizard. F3 CERRADA.

### 2026-07-01 · F3 (Excel): export_excel.py (Cursor)
*Qué/por qué:* exportación Excel/CSV según PLAN.md §4.5. `exportar_excel(stats)`
escribe 5 hojas (Resumen con faena+KPIs+disclaimer, Operatividad con matriz
útil y formato condicional rojo-amarillo-verde, Climatología, Ventanas válidas,
Esperas mensual+detalle) en Calibri 11. `exportar_csv(ds, stats)` exporta la
serie horaria con columnas disponibles y flag operable desde la máscara.
*Archivos:* `export_excel.py`, `test_export_excel.py`.
*Notas:* consume `estadisticas_operatividad()` sin recalcular. Verificado con
`era5_serie.nc` del Tablero (`salidas/era5_serie/dragado_tshd/`). `pytest -q`:
38 tests en verde. Pendiente F3: `informe_operamar.py` (Claude Code).

### 2026-07-01 · QA F2: eje de fechas y detalles de figuras (Claude Code)
*Qué/por qué:* revisión de F2 contra PLAN.md §4.4/§5. F2 quedó bien (números
cruzados contra el motor: Hs 5,9 % y viento 0,3 % de bloqueo coinciden). Tres
arreglos: (1) eje de fechas de la serie anual ilegible — `MaxNLocator` sobre
fechas reemplazado por `AutoDateLocator` + formateador propio con meses en
español (el locale del SO no es confiable); (2) banda P10–P90 de la
climatología quedaba oculta tras las barras — ahora naranja con zorder sobre
ellas; (3) variable local `rutas` en `tablero_ventanas._guardar_individuales`
sombreaba el módulo `rutas` — renombrada a `generados`.
*Archivos:* `productos_ventanas.py`, `tablero_ventanas.py`.
*Notas:* 33 tests en verde; tablero real regenerado y verificado visualmente.
F2 CERRADA. Siguiente: F3 (Cursor hace `export_excel.py`; el informe docx
`informe_operamar.py` lo hace Claude Code).

### 2026-07-01 · F2: productos y figuras de ventanas (Cursor)
*Qué/por qué:* implementados los 7 productos de PLAN.md §4.4 con registro
adaptativo (`requiere=[...]`, `aplicable` para duración/espera/sensibilidad) y
el orquestador que genera multipanel + PNGs individuales a 160 dpi. Las figuras
consumen `ventanas.estadisticas_operatividad()` y `ventanas.sensibilidad_hs()`
sin recalcular estadística.
*Archivos:* `productos_ventanas.py`, `tablero_ventanas.py`, `test_productos_ventanas.py`.
*Notas:* verificado con `era5_serie.nc` del Tablero (7 PNG + multipanel);
multipanel también con serie sin viento (productos de viento se adaptan en la
serie anual y diagnóstico omite criterio omitido). `pytest -q`: 33 tests en
verde. Para F3: `generar_tablero()` ya devuelve `kpi` y rutas en `destino/`.

### 2026-07-01 · F1: motor de ventanas + faenas + tests (Claude Code)
*Qué/por qué:* implementado el corazón del producto según PLAN.md §4.2–4.3:
`faenas.py` (dataclass Faena + catálogo de 6 faenas referenciales editables) y
`ventanas.py` (viento u10/v10 → Vel_v/Dir_v, hora local America/Santiago,
máscara operable con NaN⇒no operable, rachas cortadas en huecos temporales,
ventanas válidas ≥ mínimo, matrices mes×año bruta/útil/faltante, climatología
con P10–P90, esperas, diagnóstico de restricciones, curva de sensibilidad Hs).
*Archivos:* `faenas.py`, `ventanas.py`, `test_ventanas.py`.
*Notas:* 15 tests con verdades a mano (DST verano/invierno, sector que cruza
norte, racha==mínimo, NaN, hueco temporal, mes cruzado). Verificado sobre serie
ERA5 real del Tablero (punto -35.58/-72.66, 1 año, resultó 3-horaria y el paso
adaptativo la manejó sin cambios): dragado TSHD 94% bruta con invierno peor que
verano; buceo diurno bloquea exactamente 50% por noche y espera mediana 12 h.
Para F2: `estadisticas_operatividad()` devuelve todos los insumos de las 7
figuras (ver docstring); `sensibilidad_hs()` alimenta la figura 6.

### 2026-07-01 · F0: scaffold del proyecto (Claude Code)
*Qué/por qué:* creación del repo OperaMar según PLAN.md. Copia de módulos del
Tablero Oleaje (commit c28af27) con las podas de la tabla de arriba; PLAN.md,
CLAUDE.md, reglas Cursor y requirements propios.
*Archivos:* todos los del árbol inicial.
*Notas:* la UI todavía es la del Tablero (3 wizards); el wizard "Analizar" y la
descarga ERA5 funcionan, los de SWAN muestran "no disponible". F4 la reemplaza.
