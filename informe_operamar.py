"""
Informe .docx de operatividad marítima (OperaMar F3).

Genera una memoria técnica profesional desde el dict de
ventanas.estadisticas_operatividad() y los PNG de tablero_ventanas, sin
recalcular nada. Formato: Times New Roman 11, captions de figura en itálica,
números con coma decimal, sin sección de conclusiones ni fragmentos de código
(PLAN.md §4.6). Helpers adaptados de Python/Tarea 4 Costas/construir_informe.py.

Uso como función (lo que llamará la UI en F4):
    from informe_operamar import generar_informe
    generar_informe(stats, "informe.docx", figuras=res["individuales"], ...)

Uso directo (genera figuras + informe desde un .nc):
    python informe_operamar.py ruta\\era5_serie.nc --faena dragado
"""

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from ventanas import UMBRAL_FALTANTE_PCT, ZONA_LOCAL

_MESES_LARGO = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                "agosto", "septiembre", "octubre", "noviembre", "diciembre")
_MESES_CORTO = ("Ene", "Feb", "Mar", "Abr", "May", "Jun",
                "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")

_DISCLAIMER = (
    "Los umbrales operacionales utilizados son valores referenciales típicos "
    "de la práctica; dependen del equipo específico y del procedimiento del "
    "contratista, por lo que deben validarse para cada proyecto."
)

_NOTA_TP_DESDE_MWP = (
    "Período peak estimado desde el período medio de ERA5 (factor 1,2)."
)

# Orden y captions de las figuras del tablero (claves = nombres de producto).
_FIGURAS_INFORME = (
    ("Heatmap operatividad mes×año",
     "Operatividad útil mensual por año. Los meses marcados con * tienen "
     f"datos faltantes superiores al {UMBRAL_FALTANTE_PCT:.0f} % del calendario."),
    ("Climatología mensual",
     "Climatología mensual de operatividad útil, con banda P10–P90 de "
     "variabilidad interanual."),
    ("Distribución de duración de ventanas",
     "Distribución de duración de las ventanas de trabajo válidas."),
    ("Espera entre ventanas",
     "Tiempo de espera entre ventanas válidas consecutivas, por mes de inicio "
     "de la espera."),
    ("Serie anual marcada",
     "Serie temporal de un año representativo con los períodos operables "
     "(verde) y no operables (rojo)."),
    ("Sensibilidad al umbral Hs",
     "Sensibilidad de la operatividad bruta al umbral de altura significativa, "
     "para verano (DEF) e invierno (JJA)."),
    ("Diagnóstico de restricciones",
     "Porcentaje de horas bloqueadas atribuible a cada criterio operacional."),
)


# ------------------------------------------------------------------ formato
def _num(valor, dec=1):
    """Número con coma decimal (convención chilena); NaN/None → guión."""
    import numpy as np
    if valor is None or (isinstance(valor, float) and not np.isfinite(valor)):
        return "–"
    return f"{valor:.{dec}f}".replace(".", ",")


def _fecha_larga(d=None):
    d = d or date.today()
    return f"{d.day} de {_MESES_LARGO[d.month - 1]} de {d.year}"


def _set_normal(doc):
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(11)
    st.paragraph_format.space_after = Pt(8)
    st.paragraph_format.line_spacing = 1.15


def _titulo_seccion(doc, texto, size=13, space_before=14):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(texto)
    r.bold = True
    r.font.size = Pt(size)
    return p


def _parrafo(doc, texto):
    p = doc.add_paragraph(texto)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return p


def _bullets(doc, items):
    for it in items:
        doc.add_paragraph(it, style="List Bullet")


def _figura(doc, ruta, caption, n_figura, width=5.8):
    doc.add_picture(str(ruta), width=Inches(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(f"Figura {n_figura}: {caption}")
    r.italic = True
    r.font.size = Pt(10)


def _tabla(doc, encabezados, filas):
    t = doc.add_table(rows=1, cols=len(encabezados))
    t.style = "Light Grid Accent 1"
    for j, h in enumerate(encabezados):
        c = t.rows[0].cells[j]
        c.text = ""
        c.paragraphs[0].add_run(h).bold = True
    for fila in filas:
        celdas = t.add_row().cells
        for j, val in enumerate(fila):
            celdas[j].text = str(val)
    return t


# ---------------------------------------------------------------- secciones
def _portada(doc, titulo, proyecto, autor):
    for _ in range(9):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(titulo)
    r.bold = True
    r.font.size = Pt(18)
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rs = sub.add_run("Análisis de ventanas de trabajo — OperaMar")
    rs.font.size = Pt(13)
    for _ in range(9):
        doc.add_paragraph()
    campos = []
    if proyecto:
        campos.append(("Proyecto: ", proyecto))
    if autor:
        campos.append(("Elaborado por: ", autor))
    campos.append(("Fecha: ", _fecha_larga()))
    for etiqueta, valor in campos:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        p.add_run(etiqueta).bold = True
        p.add_run(valor)
    doc.add_page_break()


def _seccion_objetivo(doc, faena):
    _titulo_seccion(doc, "1. Objetivo y alcance")
    _parrafo(doc, (
        f"Este informe cuantifica la operatividad histórica para la faena "
        f"“{faena['nombre']}” en el punto de análisis, a partir de series "
        "de reanálisis de oleaje y viento. Se estima el porcentaje de tiempo "
        "operable, la disponibilidad de ventanas de trabajo continuas y los "
        "tiempos de espera entre ellas, como insumo para la planificación de "
        "plazos y costos de obras marítimas."))
    _parrafo(doc, (
        "El análisis es de carácter estadístico e histórico; no constituye un "
        "pronóstico operacional ni reemplaza la evaluación en terreno."))


def _seccion_datos(doc, stats, fuente_datos, punto, validacion_items):
    _titulo_seccion(doc, "2. Datos utilizados")
    t0, t1 = stats["periodo"]
    filas = []
    filas.append(("Fuente de datos", fuente_datos or
                  "Reanálisis ERA5 (ECMWF), Copernicus Climate Data Store"))
    if punto:
        filas.append(("Punto de análisis",
                      f"{_num(punto[0], 3)}°, {_num(punto[1], 3)}°"))
    filas.append(("Período (hora local)",
                  f"{t0:%d-%m-%Y} a {t1:%d-%m-%Y}"))
    filas.append(("Zona horaria", stats.get("zona_horaria", ZONA_LOCAL)))
    filas.append(("Paso temporal", f"{_num(stats['dt_h'], 1)} h"))
    filas.append(("Pasos de tiempo", f"{stats['n_pasos']}"))
    filas.append(("Datos faltantes",
                  f"{_num(stats['kpi']['datos_faltantes_pct'])} %"))
    _tabla(doc, ("Ítem", "Valor"), filas)

    if validacion_items:
        con_falla = [r for r in validacion_items
                     if r.get("aplicable") and r.get("n_falla", 0) > 0]
        if con_falla:
            detalle = "; ".join(
                f"{r['nombre']} ({r['n_falla']} de {r['n_total']} registros)"
                for r in con_falla)
            _parrafo(doc, (
                "La validación física de la serie detectó incidencias en: "
                f"{detalle}. Los registros afectados se tratan de forma "
                "conservadora (hora no operable)."))
        else:
            _parrafo(doc, (
                "La serie superó la validación física automática (rangos de "
                "Hs, Tp y dirección, peralte y continuidad temporal) sin "
                "incidencias."))


def _seccion_metodologia(doc, stats):
    _titulo_seccion(doc, "3. Metodología")
    faena = stats["faena"]
    _parrafo(doc, (
        "Se definió la faena mediante umbrales ambientales límite. Una hora "
        "se considera operable cuando todos los criterios activos se cumplen "
        "simultáneamente; los registros sin dato se consideran no operables "
        "(criterio conservador)."))

    filas = [("Altura significativa máxima", f"{_num(faena['hs_max'])} m")]
    if faena.get("tp_max") is not None:
        filas.append(("Período peak máximo", f"{_num(faena['tp_max'])} s"))
    if faena.get("viento_max") is not None:
        filas.append(("Velocidad de viento máxima (10 m)",
                      f"{_num(faena['viento_max'])} m/s"))
    if faena.get("sectores_dir_bloqueados"):
        sectores = "; ".join(
            f"{_num(a, 0)}°–{_num(b, 0)}°"
            for a, b in faena["sectores_dir_bloqueados"])
        filas.append(("Sectores de procedencia bloqueados", sectores))
    if faena.get("solo_diurno"):
        filas.append(("Horario", "Solo diurno (hora local)"))
    filas.append(("Duración mínima de ventana",
                  f"{_num(faena['duracion_min_h'], 0)} h"))
    _tabla(doc, ("Criterio", "Umbral"), filas)

    if "mwp" in stats.get("tp_origen", ""):
        _parrafo(doc, _NOTA_TP_DESDE_MWP)

    _bullets(doc, [
        ("Ventana de trabajo válida: período operable continuo con duración "
         f"mayor o igual a {_num(faena['duracion_min_h'], 0)} h. Las ventanas "
         "se asignan al mes en que inician."),
        ("Operatividad bruta: porcentaje de horas que cumplen los criterios. "
         "Operatividad útil: porcentaje de horas dentro de ventanas válidas "
         "(la métrica relevante para planificación)."),
        ("Tiempo de espera: lapso entre el término de una ventana válida y el "
         "inicio de la siguiente."),
        (f"Todo el análisis se expresa en hora local ({ZONA_LOCAL}); los "
         "datos de origen (UTC) fueron convertidos al inicio del proceso."),
    ])
    _parrafo(doc, _DISCLAIMER)


def _seccion_resultados(doc, stats, figuras):
    _titulo_seccion(doc, "4. Resultados")
    kpi = stats["kpi"]
    _tabla(doc, ("Indicador", "Valor"), [
        ("Operatividad bruta anual", f"{_num(kpi['operatividad_bruta_pct'])} %"),
        ("Operatividad útil anual", f"{_num(kpi['operatividad_util_pct'])} %"),
        ("Ventanas válidas en el período", f"{kpi['n_ventanas_validas']}"),
        ("Ventanas válidas por año", _num(kpi["ventanas_por_anio"])),
        ("Duración mediana de ventana", f"{_num(kpi['duracion_mediana_h'], 0)} h"),
        ("Duración máxima de ventana", f"{_num(kpi['duracion_max_h'], 0)} h"),
        ("Espera mediana entre ventanas", f"{_num(kpi['espera_mediana_h'], 0)} h"),
        ("Espera P90 entre ventanas", f"{_num(kpi['espera_p90_h'], 0)} h"),
    ])

    clima = stats["clima_mensual"]
    _parrafo(doc, (
        "La operatividad útil media por mes, junto con su variabilidad "
        "interanual (percentiles 10 y 90), se resume a continuación."))
    filas = []
    for mes in range(1, 13):
        filas.append((
            _MESES_CORTO[mes - 1],
            f"{_num(clima.loc[mes, 'util_media'])} %",
            f"{_num(clima.loc[mes, 'util_p10'])} %",
            f"{_num(clima.loc[mes, 'util_p90'])} %",
        ))
    _tabla(doc, ("Mes", "Útil media", "P10", "P90"), filas)

    n = 0
    for nombre, caption in _FIGURAS_INFORME:
        ruta = (figuras or {}).get(nombre)
        if not ruta or not Path(ruta).is_file():
            continue
        n += 1
        _figura(doc, ruta, caption, n)


def _seccion_limitaciones(doc):
    _titulo_seccion(doc, "5. Limitaciones")
    _bullets(doc, [
        ("Los datos provienen de un reanálisis global: representan "
         "condiciones de escala regional y pueden diferir de mediciones "
         "locales, especialmente en zonas abrigadas o de batimetría compleja. "
         "Se recomienda contrastar con mediciones de boya o ADCP si están "
         "disponibles."),
        ("Los umbrales de faena son referenciales y deben ajustarse al "
         "equipo y procedimiento específicos del contratista."),
        ("El análisis no incluye corrientes, visibilidad, agitación local "
         "dentro de dársenas ni restricciones logísticas u operacionales "
         "ajenas al clima marítimo."),
        ("La estadística histórica no constituye pronóstico; la programación "
         "de faenas debe apoyarse además en pronósticos operacionales."),
    ])


# ------------------------------------------------------------------ público
def generar_informe(stats, ruta, figuras=None, titulo=None, proyecto="",
                    autor="", fuente_datos=None, punto=None,
                    validacion_items=None):
    """
    Genera la memoria técnica .docx y devuelve la ruta.

    stats: dict de ventanas.estadisticas_operatividad().
    figuras: dict {nombre_producto: ruta_png} (individuales de
        tablero_ventanas.generar_tablero()); las que falten se omiten.
    titulo/proyecto/autor: metadatos de portada (editables en la UI).
    fuente_datos: texto de la fuente; por defecto ERA5/CDS.
    punto: tupla (lat, lon) si aplica.
    validacion_items: lista de validacion.validar() para la sección de datos.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    faena = stats["faena"]
    titulo = titulo or f"Estudio de operatividad marítima — {faena['nombre']}"

    doc = Document()
    _set_normal(doc)
    for margen in ("top", "bottom", "left", "right"):
        setattr(doc.sections[0], f"{margen}_margin", Inches(1.0))

    _portada(doc, titulo, proyecto, autor)
    _seccion_objetivo(doc, faena)
    _seccion_datos(doc, stats, fuente_datos, punto, validacion_items)
    _seccion_metodologia(doc, stats)
    _seccion_resultados(doc, stats, figuras)
    _seccion_limitaciones(doc)

    doc.save(ruta)
    return ruta


if __name__ == "__main__":
    import argparse
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    import io_oleaje
    import validacion
    import ventanas
    from tablero_ventanas import generar_tablero, _faena_por_nombre

    ap = argparse.ArgumentParser(
        description="Genera figuras + informe docx de operatividad.")
    ap.add_argument("entrada", type=Path, help="Serie .nc/.mat/.csv")
    ap.add_argument("--faena", default="dragado")
    ap.add_argument("--proyecto", default="")
    ap.add_argument("--autor", default="")
    args = ap.parse_args()

    faena = _faena_por_nombre(args.faena)
    res = generar_tablero(args.entrada, faena=faena)

    ds = io_oleaje.cargar(args.entrada)
    try:
        stats = ventanas.estadisticas_operatividad(ds, faena)
        val = validacion.validar(ventanas.agregar_viento_derivado(ds))
    finally:
        ds.close()

    salida = res["destino"] / "informe_operatividad.docx"
    generar_informe(stats, salida, figuras=res["individuales"],
                    proyecto=args.proyecto, autor=args.autor,
                    validacion_items=val)
    print(f"Informe generado: {salida}")
