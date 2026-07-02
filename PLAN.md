# Plan OperaMar — Ventanas operacionales marítimas

> Plan de desarrollo completo. Pensado por Claude (Fable), para ser implementado principalmente por **Cursor**.
> Al aprobar este plan, se copiará como `PLAN.md` dentro del proyecto para que Cursor lo consuma por fases.

## 1. Contexto

**Problema:** contratistas de obras marítimas y consultoras necesitan estimar cuántas horas/días al mes se puede trabajar en el mar según oleaje y viento (para plazos, costos, EIA de puertos). Hoy lo hacen con scripts internos o Excel con datos comprados. No existe herramienta gratuita que cubra el flujo completo: **ERA5 (40 años) → umbrales por faena → estadística de persistencia de ventanas → informe**.

**Producto:** OperaMar — app de escritorio (GUI web con pywebview, misma stack del Tablero Oleaje) que entrega dashboard de operatividad, export Excel/CSV e informe .docx automático. Público: contratistas marítimos, consultoras costeras (PRDW, INH, Ecotecnos), DOP-MOP.

**Decisiones ya fijadas con el usuario:**
- Datos: **híbrido** — descarga automática vía API Copernicus CDS (con caché) + carga de NetCDF/mat/csv locales.
- Variables MVP: **oleaje (Hs, Tp, Dir) + viento 10 m (u10, v10)**.
- Stack: **la misma del Tablero Oleaje** (pywebview + SPA HTML/JS + motor Python).
- Entregables MVP: dashboard interactivo + export Excel/CSV + informe .docx. (Demo hosteada: NO por ahora.)
- Arquitectura: **app separada con repo git propio**, copiando los módulos reutilizables del Tablero (sin refactor del Tablero, sin imports cruzados).
- Nombre: **OperaMar**.

---

## 2. Inventario: qué ya existe y se reutiliza (verificado por exploración)

Origen: `c:\Users\123ja\OneDrive\Escritorio\Proyectos\Herramientas computacionales\Tablero Oleaje\` (repo git activo, rama `cursor`, 147 tests en verde).

### Módulos que se COPIAN tal cual (o casi)
| Módulo origen | Qué aporta | Cambios al copiar |
|---|---|---|
| `io_era5.py` (726 líneas) | Descarga CDS con `cdsapi`: tramos mensuales, 2 en paralelo, caché en `chunks/*.nc` + `era5_serie.nc`, parseo ZIP multi-stream, credenciales `~/.cdsapirc` con UI (`estado_credenciales_cds`, `guardar_credenciales_cds`, `probar_credenciales_cds`). Ya soporta `incluir_viento=True` (u10, v10) y ya convierte `mwd → dirección de procedencia` (+180°) | Eliminar funciones de espectro 2D (`descargar_espectro`, `_parsear_espectro_nc`). En OperaMar `incluir_viento=True` es el **default** |
| `io_oleaje.py` | Carga `.mat`/`.csv`/`.nc` → Dataset xarray con `time, Hs, Tp, Dir`; `construir_dataset()`, `guardar_netcdf()`, `ATRIBUTOS_VARIABLES` | Agregar atributos para `u10`, `v10`, `Vel_v`, `Dir_v` |
| `validacion.py` | Chequeos físicos: Hs 0–20 m, Tp 2–30 s, Dir [0,360], peralte ≤ 1/7, continuidad temporal | Agregar chequeo viento: `Vel_v` en 0–60 m/s |
| `config.py`, `rutas.py`, `seguridad.py`, `sistema.py` | Persistencia JSON, salidas bajo `salidas/<fuente>/`, confinamiento de rutas, apertura de archivos por SO | Sin cambios |
| `app_web.py` | Punto de entrada pywebview, flag `--gui` sin consola | Solo branding (título ventana) |
| `motor_web.py` / `api_web.py` | Lógica de negocio sin GUI + puente JS↔Python (tareas en hilo, eventos `log`/`progress`/`task_done`, endpoints `descargar_era5`, `cargar_archivo`, `revisar_datos`) | Podar endpoints SWAN; agregar endpoints de faenas/ventanas/export |
| `ui/` (index.html, styles.css, js/core.js, js/views.js, js/feedback.js, wizard-analizar.js) | SPA, enrutador, cola de eventos, patrón wizard paso a paso | Podar wizards SWAN (`wizard-modelar.js`, `wizard-ver.js`); crear `wizard-ventanas.js`; branding OperaMar |
| `iniciar_windows.bat`, `crear_acceso_directo.ps1`, `empaquetar_entrega.bat/.ps1` | Lanzadores y empaquetado zip de entrega | Renombrar a OperaMar |

### Patrones que se copian como referencia (no módulo completo)
- **Estadística** de `productos.py`: percentiles, `groupby("time.month")`, curva de excedencia, ajuste Gumbel (`_calc_retorno`) — útil para producto opcional de contexto de clima.
- **Registro adaptativo**: cada producto declara `requiere=[...]` y el pipeline genera solo lo que los datos permiten. **Mantener este patrón** en `productos_ventanas.py`.
- **Orquestador PNG** de `tablero_oleaje.py`: serie → validación → productos → PNG multipanel.
- **Helpers docx** de `c:\...\Proyectos\Python\Tarea 4 Costas\construir_informe.py`: `set_normal()`, `parrafo()`, `negrita()`, `figura()` (caption itálica), `tabla_resultados()` — copiar y adaptar a `informe_operamar.py`.

### Módulos del Tablero que NO se copian
`io_swan*.py`, `swan_builder.py`, `swan_runner.py`, `tablero_swan.py`, `video_swan.py`, `geo_malla.py`, `io_batimetria.py`, `particion_espectral.py`, `productos_particion.py`, `productos_swan.py`, `gui_swan.py`, todo el código tkinter obsoleto (`app_tablero.py`, `asistente.py`, `pasos_*.py`, `estilo.py`, `previews.py`).

---

## 3. Estructura del proyecto nuevo

```
Herramientas computacionales/OperaMar/          ← repo git propio (git init, rama main)
├── PLAN.md                  ← este plan (fuente de verdad para Cursor)
├── HANDOFF.md               ← bitácora Cursor + Claude Code (protocolo COORDINACION.md)
├── CLAUDE.md                ← guía corta: leer HANDOFF, correr tests, no tocar Tablero
├── .cursor/rules/           ← mismas reglas de proyecto que el Tablero, adaptadas
├── README.md                ← para usuario final (al final, F5)
├── requirements.txt         ← el del Tablero MENOS scikit-image/pyproj, MÁS openpyxl y python-docx
│
├── app_web.py               ← copiado (branding)
├── motor_web.py             ← adaptado
├── api_web.py               ← adaptado
├── ui/                      ← copiado y podado + wizard-ventanas.js (NUEVO)
│
├── io_era5.py  io_oleaje.py  validacion.py      ← copiados
├── config.py  rutas.py  seguridad.py  sistema.py ← copiados
│
├── faenas.py                ← NUEVO: catálogo de faenas + modelo de umbrales
├── ventanas.py              ← NUEVO: motor de persistencia (corazón del producto)
├── productos_ventanas.py    ← NUEVO: figuras/productos con registro adaptativo
├── tablero_ventanas.py      ← NUEVO: orquestador → PNG multipanel + PNGs sueltos
├── export_excel.py          ← NUEVO: libro xlsx (Calibri 11)
├── informe_operamar.py      ← NUEVO: .docx automático
│
├── test_ventanas.py         ← NUEVO: tests del motor con valores conocidos a mano
├── test_copiados.py         ← smoke tests de módulos copiados (subset del test_regresion del Tablero)
├── test_motor_web.py        ← adaptado del Tablero
└── salidas/                 ← outputs del usuario (gitignored)
```

En `HANDOFF.md` inicial dejar registrado: **commit del Tablero desde el que se copiaron los módulos** (para rastrear divergencia futura).

---

## 4. Especificación funcional

### 4.1 Flujo de usuario (wizard único, 5 pasos)

1. **Datos** — dos caminos (patrón de `wizard-analizar.js`):
   - *Descargar ERA5*: lat/lon (con placeholder de ejemplo chileno), período (default: 1985 → año pasado completo; advertir tiempo de descarga; el caché por tramos permite reanudar), viento incluido siempre.
   - *Cargar archivo*: `.nc` de una descarga anterior, o `.mat`/`.csv` (mapeo de columnas como en el Tablero). Si no trae viento, la app sigue funcionando: los criterios de viento se desactivan (registro adaptativo).
2. **Revisión** — resumen del dataset (período, paso temporal, % huecos por variable) + tabla de validación física (reuso directo de `validacion.py` y la pantalla de revisión existente).
3. **Faenas** — elegir 1..N faenas del catálogo o crear una propia; editar umbrales en formulario (Hs máx, Tp máx opcional, sectores de dirección bloqueados opcional, viento máx opcional, duración mínima de ventana en horas, "solo horario diurno" on/off). Mostrar disclaimer: *umbrales referenciales; dependen del equipo y del procedimiento del contratista*.
4. **Resultados** — dashboard por faena (pestañas si hay varias): KPIs arriba (operatividad bruta anual, útil, nº ventanas/año, espera mediana), figuras abajo (ver 4.4), tabla comparativa si hay más de una faena.
5. **Exportar** — botones: Excel, CSV serie horaria, informe .docx, carpeta de PNGs. Todo cae en `salidas/OperaMar_<lat>_<lon>_<fechas>/<faena>/`.

### 4.2 Catálogo de faenas (`faenas.py`)

`dataclass Faena`: `nombre, hs_max, tp_max=None, sectores_dir_bloqueados=None (lista de tuplas (desde°, hasta°) de procedencia), viento_max=None, duracion_min_h, solo_diurno=False`.

Catálogo inicial (valores **referenciales típicos**, todos editables en la UI — así se declaran en UI e informe):

| Faena | Hs máx (m) | Viento máx (m/s) | Ventana mín (h) | Otros |
|---|---|---|---|---|
| Dragado (TSHD) | 2.0 | 15 | 6 | — |
| Dragado retroexcavadora | 1.0 | 12 | 6 | — |
| Izaje con grúa flotante | 0.8 | 10 | 4 | Tp máx 8 s |
| Buceo / trabajos submarinos | 1.2 | 12 | 4 | solo diurno |
| Hormigonado tremie | 1.0 | 12 | 8 | — |
| Tendido de tubería / emisario | 1.2 | 12 | 12 | — |
| Personalizada | — | — | — | usuario define todo |

El catálogo vive como estructura Python simple (lista de dicts o dataclasses) para que la UI la lea vía endpoint; no hardcodear en JS.

### 4.3 Motor de ventanas (`ventanas.py`) — especificación exacta

Es la pieza correctness-critical. Implementar exactamente así:

**a) Derivadas de viento** (una vez al cargar datos):
```
Vel_v = sqrt(u10² + v10²)                      [m/s]
Dir_v = (degrees(arctan2(-u10, -v10))) % 360    [° de procedencia, 0=N, 90=E]
```
(Verificación cardinal: viento DESDE el norte → u10=0, v10<0 → Dir_v=0 ✓; desde el oeste → u10>0, v10=0 → Dir_v=270 ✓. Incluir estos 4 casos en tests.)

**b) Zona horaria**: ERA5 viene en UTC. Convertir el eje de tiempo a hora local `America/Santiago` (con `zoneinfo`, respeta DST) **al inicio del análisis**. Todas las estadísticas, el filtro diurno y las figuras quedan en hora local. Declararlo en informe y UI.

**c) Máscara operable por faena** (paso horario): AND de todos los criterios activos:
- `Hs <= hs_max`
- `Tp <= tp_max` (si está definido)
- `Dir` fuera de todos los `sectores_dir_bloqueados` (sectores que cruzan 0°/360° deben manejarse: p. ej. (315, 45))
- `Vel_v <= viento_max` (si está definido y hay viento en los datos)
- si `solo_diurno`: hora local en [08, 20) — constante configurable
- **NaN en cualquier variable requerida ⇒ hora NO operable** (conservador) y se contabiliza aparte como "dato faltante"

**d) Detección de ventanas**: run-length encoding sobre la máscara (np.diff de la máscara como int8, índices de cambio, cuidando bordes de la serie). Una **ventana válida** es una racha operable continua con duración ≥ `duracion_min_h`. Una racha de 10 h con mínimo 6 h cuenta como **1 ventana de 10 h** (no floor(10/6)). Salida: DataFrame `[inicio, fin, duracion_h]`.

**e) Estadísticas**:
- **Operatividad bruta**: % de horas que cumplen criterios (por mes×año, por mes climatológico, anual).
- **Operatividad útil**: % de horas que están dentro de ventanas válidas (siempre ≤ bruta; es la métrica que le importa al contratista).
- **Ventanas**: nº por mes (asignada al mes de su **inicio**), duración media / P50 / máx.
- **Espera**: tiempo entre el fin de una ventana válida y el inicio de la siguiente; mediana y P90 por mes climatológico y anual.
- **Diagnóstico de restricciones**: para cada hora no operable (sin NaN), qué criterio(s) fallan → % de bloqueo atribuible a Hs / viento / Tp / dirección / noche (una hora puede sumar a varios).
- **Datos faltantes**: % por mes; si un mes×año tiene > 5 % faltante, marcarlo (asterisco en heatmap, nota en informe).
- Las horas se atribuyen al mes en que realmente ocurren (agregación horaria, independiente de a qué mes se asignó la ventana).

**f) API del motor** (todo retorna diccionarios, patrón del usuario):
```python
agregar_viento_derivado(ds) -> ds            # Vel_v, Dir_v
mascara_operable(ds, faena) -> (DataArray bool, dict diagnostico)
detectar_ventanas(mascara, dt_h, duracion_min_h) -> DataFrame
estadisticas_operatividad(ds, faena) -> dict  # orquesta todo lo anterior
```

### 4.4 Productos / figuras (`productos_ventanas.py`, registro adaptativo, español, ejes con unidades)

1. **Heatmap operatividad mes×año** (la figura estrella): matriz % operatividad útil, colormap `RdYlGn`, valores anotados, columna extra con media climatológica, asteriscos en celdas con datos faltantes > 5 %.
2. **Climatología mensual**: barras de operatividad media por mes con banda P10–P90 interanual (muestra variabilidad, no solo promedio).
3. **Distribución de duración de ventanas**: histograma + curva acumulada, línea vertical en `duracion_min_h`.
4. **Espera entre ventanas**: boxplot por mes.
5. **Serie anual marcada**: Hs y Vel_v de un año (seleccionable; default último completo) con fondo sombreado verde/rojo según operable, líneas de umbral.
6. **Sensibilidad al umbral**: % operatividad vs Hs máx (curvas separadas verano DEF / invierno JJA) — argumento de venta consultor: "si tu equipo tolera 0.5 m más, ganas X % de operatividad".
7. **Diagnóstico de restricciones**: barras % de horas bloqueadas por cada criterio.

`tablero_ventanas.py` compone el PNG multipanel (patrón `tablero_oleaje.py`) + guarda cada figura individual a 160 dpi (`bbox_inches="tight"`).

### 4.5 Export Excel (`export_excel.py`, openpyxl, **Calibri 11**)

Hojas: `Resumen` (config de faena + KPIs), `Operatividad` (matriz mes×año), `Climatología`, `Ventanas` (listado inicio/fin/duración), `Esperas`. La serie horaria completa (~350k filas para 40 años) NO va al xlsx: botón aparte "CSV serie horaria" con columnas `time_local, Hs, Tp, Dir, Vel_v, Dir_v, operable`.

### 4.6 Informe .docx (`informe_operamar.py`)

Adaptar helpers de `Python/Tarea 4 Costas/construir_informe.py`. Tono: memoria técnica profesional en español (no académico-tarea). Secciones:
1. Portada simple (título, proyecto/cliente y autor editables en UI, fecha).
2. Objetivo y alcance.
3. Datos utilizados: fuente (ERA5/ECMWF, cita), punto, período, resolución, completitud, resultado de la validación física.
4. Metodología: definición de faena y umbrales usados, definición de ventana válida y de espera, convención horaria local.
5. Resultados: tabla KPI + figuras con caption `Figura N:` en itálica + tabla de operatividad mensual.
6. Limitaciones: reanálisis ≠ mediciones locales (recomendar validar con boya si hay), umbrales referenciales, no incluye corrientes ni visibilidad.
- Sin sección Conclusiones. Sin fragmentos de código. Ecuaciones: no se requieren (todo es criterio lógico, se describe en texto).

---

## 5. Convenciones críticas (Cursor: NO improvisar en esto)

- **Direcciones siempre de PROCEDENCIA** (náutica, 0=N, 90=E). `io_era5.py` ya convierte oleaje; el viento se convierte con la fórmula de 4.3a.
- **Hora local America/Santiago** para todo el análisis (4.3b).
- **NaN ⇒ no operable + contador de faltantes** (4.3c).
- **Ventana = racha ≥ mínimo; se asigna al mes de inicio; horas se agregan a su mes real** (4.3d/e).
- Paso temporal: asumir horario pero **leerlo de los datos** (`dt` más frecuente, como hace `validacion.py`); si el archivo local es 3-horario, todo debe seguir funcionando (duraciones en horas, no en pasos).
- Sectores direccionales que cruzan norte: (315°, 45°) significa bloqueado 315→360 y 0→45.
- Comentarios en español, `snake_case`, figuras con título/ejes/unidades, sin prints de debug.
- Nunca importar desde la carpeta del Tablero Oleaje: OperaMar es autónomo.

---

## 6. Fases de implementación

### F0 — Scaffold del proyecto *(recomendado: Claude Code — mecánico pero define todo lo demás)*
- Crear `Herramientas computacionales/OperaMar/`, `git init`, `.gitignore` (copiar del Tablero).
- Copiar módulos de la tabla §2 con sus podas; copiar `ui/` podada; requirements.
- `PLAN.md` (este documento), `HANDOFF.md` inicial (con commit de origen del Tablero), `CLAUDE.md`, `.cursor/rules/`.
- `test_copiados.py`: smoke tests (cargar un .nc de fixture, validar, parseo ERA5 con fixture pequeña del Tablero).
- **Aceptación**: `python app_web.py` abre la ventana (aunque el wizard aún sea el viejo), `pytest -q` verde.

### F1 — Motor de ventanas + faenas + tests *(recomendado: Claude Code — corazón correctness-critical)*
- `faenas.py`, `ventanas.py` según §4.2–4.3.
- `test_ventanas.py` con verdades calculadas a mano: serie sintética de 10 días con ventanas conocidas; racha == mínimo (cuenta) y mínimo−1 (no cuenta); racha que cruza cambio de mes; NaN; 4 casos cardinales de viento; filtro diurno con DST (un caso enero, un caso julio); % bruta vs útil conocidos; sector que cruza norte.
- *Spike opcional (30 min)*: probar el dataset "ERA5 hourly time series" del CDS (extracción de punto en una sola petición, mucho más rápido que 480 peticiones mensuales). Si soporta las 5 variables → usarlo como camino rápido en `io_era5.py`; si no → mantener chunks mensuales (código probado).
- **Aceptación**: `pytest test_ventanas.py -q` verde; motor corre sobre un `era5_serie.nc` real ya cacheado del Tablero y entrega estadísticas plausibles.

### F2 — Productos y figuras *(Cursor)*
- `productos_ventanas.py` (7 productos de §4.4 con `requiere=[...]`) + `tablero_ventanas.py`.
- **Aceptación**: script de prueba genera los 7 PNG desde el .nc real; figuras con título, ejes, unidades, español; el multipanel se arma sin viento también (registro adaptativo omite lo que no aplica).

### F3 — Export Excel + informe docx *(Cursor el Excel; Claude Code el informe docx o al menos su revisión)*
- `export_excel.py` (§4.5) y `informe_operamar.py` (§4.6).
- **Aceptación**: xlsx abre en Excel con Calibri 11 y las 5 hojas; docx abre en Word con figuras, captions itálica y tabla; CSV horaria correcta.

### F4 — UI: wizard OperaMar *(Cursor — su fuerte, es el mayor volumen)*
- Podar `ui/` (quitar wizards SWAN, modo avanzado), branding OperaMar.
- `wizard-ventanas.js` con los 5 pasos de §4.1; endpoints nuevos en `api_web.py`/`motor_web.py`: `listar_faenas`, `analizar_faenas`, `exportar_excel`, `exportar_informe`, `exportar_csv` (patrón de tareas en hilo con `log`/`progress` existente).
- Reusar sin cambios el flujo de credenciales CDS y la pantalla de revisión/validación.
- **Aceptación**: flujo completo con datos reales de punta a cabo desde la GUI; `test_motor_web.py` adaptado en verde.

### F5 — Cierre *(Cursor, con QA final de Claude Code)*
- `README.md`, guía de uso, lanzadores renombrados, `empaquetar_entrega` → `OperaMar_entrega_YYYYMMDD.zip`.
- **Caso demo real**: bahía de San Vicente/Coronel (hay datos y contexto del proyecto SWAN Coronel), período 1985–2024, 2 faenas (dragado + buceo) — outputs guardados como material de portafolio.
- QA final: revisión de convenciones §5, correr toda la suite.
- **Aceptación**: zip instalable en máquina limpia siguiendo el README; demo generada.

---

## 7. Verificación end-to-end

1. `pytest -q` completo en verde (F0–F4 acumulan tests).
2. **Validación numérica independiente**: notebook/script aparte que calcule la operatividad bruta de un mes con pandas puro (3 líneas) y se compare contra el motor — deben coincidir exactamente.
3. Corrida real corta (2020–2024, un punto chileno) revisando: % operatividad razonable (invierno < verano), ventanas de invierno más cortas, espera mayor en invierno.
4. Corrida completa 40 años → demo de portafolio (F5).
5. Flujo GUI completo: descargar → revisar → faena → resultados → los 3 exports abren bien.

---

## 8. División del trabajo Claude (Fable) vs Cursor — respuesta a tu pregunta de cuota

**Ya hecho por Claude (este plan):** diseño de producto, algoritmo del motor especificado al detalle (§4.3), convenciones que evitan los bugs típicos (§5).

**Recomiendo gastar cuota de Claude en (en orden de importancia):**
1. **F1 completa** (motor `ventanas.py` + `faenas.py` + `test_ventanas.py`): es el corazón del producto; un bug silencioso aquí (rachas mal contadas, viento mal convertido, DST) invalida todos los informes que generes para terceros. Es código compacto (~400 líneas + tests), barato en tokens comparado con la UI.
2. **F0** (scaffold): mecánico pero define la estructura sobre la que Cursor trabajará semanas; hacerlo bien una vez evita fricción después. Barato.
3. **QA al cierre de cada fase de Cursor**: leer el diff y verificar convenciones §5 (especialmente F2 y F4). Mucho más barato que implementar y detecta los errores caros.
4. **`informe_operamar.py`** (F3): el formato docx fino ya lo domino con tus patrones; a Cursor le suele quedar tosco.

**Cursor hace el resto:** F2 (figuras, con especificación cerrada), Excel de F3, toda F4 (JS/UI, el mayor volumen de tokens), F5. Con `PLAN.md` + `HANDOFF.md` en el repo, Cursor tiene contexto completo sin que le repitas nada.

## 9. Riesgos y mitigaciones

- **Descarga CDS lenta** (480 peticiones para 40 años): caché por tramos ya reanuda; spike del dataset timeseries en F1; para probar la app usar períodos cortos o el `era5_serie.nc` ya cacheado en el Tablero.
- **Umbrales referenciales cuestionables**: disclaimers en UI + sección Limitaciones del informe; todo editable.
- **Divergencia con el Tablero**: aceptada por diseño; HANDOFF registra el commit de origen por si conviene retro-portar fixes (p. ej. a `io_era5.py`).
- **Volumen de datos**: 40 años horario ≈ 350k filas × 7 vars ≈ ~20 MB en memoria — sin problema; solo cuidar no volcar la serie completa al xlsx (por eso CSV aparte).
