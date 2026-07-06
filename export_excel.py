"""
Exportación Excel y CSV de resultados de operatividad (OperaMar F3).

Recibe el dict de ventanas.estadisticas_operatividad() sin recalcular nada.
El libro xlsx usa openpyxl con fuente Calibri 11 en todas las celdas.
La serie horaria completa va solo al CSV (exportar_csv).
"""

from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import ventanas
from ventanas import UMBRAL_FALTANTE_PCT

_FUENTE = Font(name="Calibri", size=11)
_FMT_FECHA = "dd-mm-yyyy hh:mm"
_FMT_PCT = "0.0"
_FMT_NUM = "0.0"

_MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun",
          "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")

_DISCLAIMER = (
    "Los umbrales de la faena son valores referenciales típicos de la práctica; "
    "dependen del equipo y del procedimiento del contratista. Deben validarse "
    "para cada proyecto."
)

_NOTA_TP_DESDE_MWP = (
    "Período peak estimado desde el período medio de ERA5 (factor 1,2)."
)

_ETIQUETAS_KPI = {
    "operatividad_bruta_pct": "Operatividad bruta [%]",
    "operatividad_util_pct": "Operatividad útil [%]",
    "n_ventanas_validas": "N° ventanas válidas",
    "ventanas_por_anio": "Ventanas por año",
    "duracion_media_h": "Duración media de ventana [h]",
    "duracion_mediana_h": "Duración mediana de ventana [h]",
    "duracion_max_h": "Duración máxima de ventana [h]",
    "espera_mediana_h": "Espera mediana entre ventanas [h]",
    "espera_p90_h": "Espera P90 entre ventanas [h]",
    "datos_faltantes_pct": "Datos faltantes [%]",
}

_HOJAS = ("Resumen", "Operatividad", "Climatología", "Ventanas", "Esperas")

_COLUMNAS_CSV = ("time_local", "Hs", "Tp", "Dir", "Vel_v", "Dir_v", "operable")


def _celda(ws, fila, col, valor, negrita=False, formato=None, alinear=None):
    """Escribe una celda con Calibri 11 y formato opcional."""
    c = ws.cell(row=fila, column=col, value=valor)
    c.font = Font(name="Calibri", size=11, bold=negrita)
    if formato:
        c.number_format = formato
    if alinear:
        c.alignment = Alignment(horizontal=alinear, vertical="center")
    return c


def _ancho_columnas(ws, min_ancho=10):
    """Ajusta el ancho de columnas según el contenido."""
    for col in ws.columns:
        letra = get_column_letter(col[0].column)
        largo = max((len(str(c.value)) for c in col if c.value is not None), default=0)
        ws.column_dimensions[letra].width = max(min_ancho, min(largo + 2, 40))


def _formatear_valor(valor, decimales=1):
    """Formatea números finitos; NaN/None quedan vacíos."""
    if valor is None or (isinstance(valor, float) and not np.isfinite(valor)):
        return None
    if isinstance(valor, (int, np.integer)):
        return int(valor)
    if isinstance(valor, (float, np.floating)):
        return round(float(valor), decimales)
    return valor


def _texto_faena(faena):
    """Lista de pares (etiqueta, valor) con la configuración de la faena."""
    filas = [("Faena", faena.get("nombre", ""))]
    filas.append(("Hs máx [m]", _formatear_valor(faena.get("hs_max"), 2)))
    if faena.get("tp_max") is not None:
        filas.append(("Tp máx [s]", _formatear_valor(faena["tp_max"], 1)))
    if faena.get("viento_max") is not None:
        filas.append(("Viento máx [m/s]", _formatear_valor(faena["viento_max"], 1)))
    filas.append(("Duración mínima ventana [h]",
                  _formatear_valor(faena.get("duracion_min_h"), 1)))
    if faena.get("solo_diurno"):
        filas.append(("Solo horario diurno", "Sí"))
    sectores = faena.get("sectores_dir_bloqueados")
    if sectores:
        texto = "; ".join(f"{a:.0f}°–{b:.0f}°" for a, b in sectores)
        filas.append(("Sectores de oleaje bloqueados", texto))
    if faena.get("descripcion"):
        filas.append(("Descripción", faena["descripcion"]))
    return filas


def _hoja_resumen(ws, stats):
    ws.title = "Resumen"
    fila = 1
    _celda(ws, fila, 1, "OperaMar — Resumen de operatividad", negrita=True)
    fila += 2

    _celda(ws, fila, 1, "Configuración de faena", negrita=True)
    fila += 1
    for etiqueta, valor in _texto_faena(stats["faena"]):
        _celda(ws, fila, 1, etiqueta, negrita=True)
        _celda(ws, fila, 2, valor)
        fila += 1

    if "mwp" in stats.get("tp_origen", ""):
        fila += 1
        _celda(ws, fila, 1, _NOTA_TP_DESDE_MWP)

    fila += 1
    _celda(ws, fila, 1, _DISCLAIMER)
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=3)
    fila += 2

    t0, t1 = stats["periodo"]
    _celda(ws, fila, 1, "Período analizado", negrita=True)
    _celda(ws, fila, 2, pd.Timestamp(t0), formato=_FMT_FECHA)
    _celda(ws, fila, 3, pd.Timestamp(t1), formato=_FMT_FECHA)
    fila += 1
    _celda(ws, fila, 1, "Zona horaria", negrita=True)
    _celda(ws, fila, 2, stats.get("zona_horaria", ""))
    fila += 1
    _celda(ws, fila, 1, "Paso temporal [h]", negrita=True)
    _celda(ws, fila, 2, _formatear_valor(stats.get("dt_h"), 2))
    fila += 1
    _celda(ws, fila, 1, "N° pasos de tiempo", negrita=True)
    _celda(ws, fila, 2, stats.get("n_pasos"))
    fila += 2

    _celda(ws, fila, 1, "Indicadores clave (KPI)", negrita=True)
    fila += 1
    kpi = stats.get("kpi", {})
    for clave, etiqueta in _ETIQUETAS_KPI.items():
        if clave not in kpi:
            continue
        valor = kpi[clave]
        fmt = _FMT_PCT if clave.endswith("_pct") else _FMT_NUM
        _celda(ws, fila, 1, etiqueta, negrita=True)
        _celda(ws, fila, 2, _formatear_valor(valor), formato=fmt)
        fila += 1

    _ancho_columnas(ws)


def _hoja_operatividad(ws, stats):
    ws.title = "Operatividad"
    matriz = stats["matriz_util"]
    faltante = stats["matriz_faltante"]

    _celda(ws, 1, 1, "Operatividad útil [%] — mes × año", negrita=True)
    _celda(ws, 2, 1, "Año", negrita=True, alinear="center")
    for j, mes in enumerate(_MESES, start=2):
        _celda(ws, 2, j, mes, negrita=True, alinear="center")

    fila_datos_ini = 3
    celdas_marcadas = []

    for i, anio in enumerate(matriz.index, start=fila_datos_ini):
        _celda(ws, i, 1, int(anio), alinear="center")
        for j, mes in enumerate(range(1, 13), start=2):
            val = matriz.loc[anio, mes]
            fal = faltante.loc[anio, mes] if anio in faltante.index else np.nan
            marcar = (not pd.isna(fal) and fal > UMBRAL_FALTANTE_PCT)
            if pd.isna(val):
                texto = None
            else:
                texto = _formatear_valor(val)
                if marcar:
                    celdas_marcadas.append((i, j))
            _celda(ws, i, j, texto, formato=_FMT_PCT, alinear="center")

    if len(matriz.index) > 0:
        fila_fin = fila_datos_ini + len(matriz.index) - 1
        rango = f"B{fila_datos_ini}:M{fila_fin}"
        regla = ColorScaleRule(
            start_type="num", start_value=0, start_color="F8696B",
            mid_type="num", mid_value=50, mid_color="FFEB84",
            end_type="num", end_value=100, end_color="63BE7B",
        )
        ws.conditional_formatting.add(rango, regla)

    relleno = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    for fila, col in celdas_marcadas:
        c = ws.cell(row=fila, column=col)
        c.fill = relleno
        if c.value is not None:
            c.value = f"{c.value}*"

    nota = (
        f"* Mes con datos faltantes > {UMBRAL_FALTANTE_PCT:.0f} % "
        "(respecto al calendario)."
    )
    _celda(ws, len(matriz.index) + fila_datos_ini + 1, 1, nota)
    _ancho_columnas(ws)


def _hoja_climatologia(ws, stats):
    ws.title = "Climatología"
    clima = stats["clima_mensual"]
    columnas = [
        ("Mes", None),
        ("Bruta media [%]", "bruta_media"),
        ("Bruta P10 [%]", "bruta_p10"),
        ("Bruta P90 [%]", "bruta_p90"),
        ("Útil media [%]", "util_media"),
        ("Útil P10 [%]", "util_p10"),
        ("Útil P90 [%]", "util_p90"),
    ]
    for j, (titulo, _) in enumerate(columnas, start=1):
        _celda(ws, 1, j, titulo, negrita=True, alinear="center")

    for i, mes in enumerate(clima.index, start=2):
        _celda(ws, i, 1, _MESES[int(mes) - 1], alinear="center")
        for j, (_, col) in enumerate(columnas[1:], start=2):
            _celda(ws, i, j, _formatear_valor(clima.loc[mes, col]),
                   formato=_FMT_PCT, alinear="center")
    _ancho_columnas(ws)


def _hoja_ventanas(ws, stats):
    ws.title = "Ventanas"
    ventanas = stats["ventanas"]
    validas = ventanas[ventanas["valida"]] if not ventanas.empty else ventanas

    encabezados = ("Inicio (local)", "Fin (local)", "Duración [h]")
    for j, titulo in enumerate(encabezados, start=1):
        _celda(ws, 1, j, titulo, negrita=True, alinear="center")

    if validas.empty:
        _celda(ws, 2, 1, "Sin ventanas válidas en el período.")
        _ancho_columnas(ws)
        return

    for i, (_, fila) in enumerate(validas.iterrows(), start=2):
        _celda(ws, i, 1, pd.Timestamp(fila["inicio"]), formato=_FMT_FECHA)
        _celda(ws, i, 2, pd.Timestamp(fila["fin"]), formato=_FMT_FECHA)
        _celda(ws, i, 3, _formatear_valor(fila["duracion_h"]), formato=_FMT_NUM)
    _ancho_columnas(ws)


def _hoja_esperas(ws, stats):
    ws.title = "Esperas"
    mensual = stats["espera_mensual"]
    esperas = stats["esperas"]

    _celda(ws, 1, 1, "Resumen mensual (mes de inicio de la espera)", negrita=True)
    fila = 3
    for j, titulo in enumerate(("Mes", "Mediana [h]", "P90 [h]"), start=1):
        _celda(ws, fila, j, titulo, negrita=True, alinear="center")
    fila += 1
    for mes in range(1, 13):
        _celda(ws, fila, 1, _MESES[mes - 1], alinear="center")
        _celda(ws, fila, 2, _formatear_valor(mensual.loc[mes, "mediana"]),
               formato=_FMT_NUM, alinear="center")
        _celda(ws, fila, 3, _formatear_valor(mensual.loc[mes, "p90"]),
               formato=_FMT_NUM, alinear="center")
        fila += 1

    fila += 2
    _celda(ws, fila, 1, "Detalle de esperas entre ventanas válidas", negrita=True)
    fila += 2
    _celda(ws, fila, 1, "Inicio espera (local)", negrita=True, alinear="center")
    _celda(ws, fila, 2, "Espera [h]", negrita=True, alinear="center")
    fila += 1

    if esperas.empty:
        _celda(ws, fila, 1, "Sin esperas registradas (menos de dos ventanas válidas).")
        _ancho_columnas(ws)
        return

    for instante, horas in esperas.items():
        _celda(ws, fila, 1, pd.Timestamp(instante), formato=_FMT_FECHA)
        _celda(ws, fila, 2, _formatear_valor(horas), formato=_FMT_NUM)
        fila += 1
    _ancho_columnas(ws)


def exportar_excel(stats, ruta):
    """
    Escribe el libro xlsx con las 5 hojas desde estadisticas_operatividad().

    stats: dict devuelto por ventanas.estadisticas_operatividad().
    ruta: Path o str del archivo .xlsx de salida.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    wb.remove(wb.active)

    _hoja_resumen(wb.create_sheet("Resumen"), stats)
    _hoja_operatividad(wb.create_sheet("Operatividad"), stats)
    _hoja_climatologia(wb.create_sheet("Climatología"), stats)
    _hoja_ventanas(wb.create_sheet("Ventanas"), stats)
    _hoja_esperas(wb.create_sheet("Esperas"), stats)

    wb.save(ruta)
    return ruta


def exportar_csv(ds, stats, ruta):
    """
    Exporta la serie horaria completa a CSV.

    Columnas: time_local, Hs, Tp, Dir, Vel_v, Dir_v, operable (las que existan
    en el Dataset). operable proviene de stats['mascara_operable'].
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    ds = ventanas.agregar_viento_derivado(ds)
    t_local = stats["t_local"]
    mascara = stats["mascara_operable"]

    datos = {"time_local": pd.DatetimeIndex(t_local)}
    mapa_vars = {
        "Hs": "Hs", "Tp": "Tp", "Dir": "Dir",
        "Vel_v": "Vel_v", "Dir_v": "Dir_v",
    }
    for col, var in mapa_vars.items():
        if var in ds:
            datos[col] = np.asarray(ds[var].values)

    datos["operable"] = np.asarray(mascara, dtype=int)
    columnas = [c for c in _COLUMNAS_CSV if c in datos]
    df = pd.DataFrame({c: datos[c] for c in columnas})
    df.to_csv(ruta, index=False, date_format="%d-%m-%Y %H:%M")
    return ruta


def exportar(stats, ruta_xlsx, ds=None, ruta_csv=None):
    """
    Atajo: escribe xlsx y, si se entrega ds, también el CSV horario.
    """
    ruta_xlsx = exportar_excel(stats, ruta_xlsx)
    ruta_csv_out = None
    if ds is not None and ruta_csv is not None:
        ruta_csv_out = exportar_csv(ds, stats, ruta_csv)
    return {"xlsx": ruta_xlsx, "csv": ruta_csv_out}
