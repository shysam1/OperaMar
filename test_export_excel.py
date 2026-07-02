"""
Smoke tests de export_excel.py (F3 — parte Excel).

Verifica generación del xlsx (5 hojas, Calibri 11, formato condicional) y del
CSV horario con columna operable consistente con la máscara del motor.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from openpyxl import load_workbook

import export_excel
import ventanas
from faenas import CATALOGO


def _serie(n_horas=24 * 366, con_viento=True, inicio="2022-01-01"):
    t = pd.date_range(inicio, periods=n_horas, freq="h")
    rng = np.random.default_rng(21)
    mes = t.month.values
    factor = np.where(np.isin(mes, [6, 7, 8]), 1.8, 0.9)
    hs = np.clip(0.3 + factor * rng.random(n_horas), 0.1, 4.0)
    datos = {
        "Hs": ("time", hs),
        "Tp": ("time", 8.0 + 2.0 * rng.random(n_horas)),
        "Dir": ("time", 360.0 * rng.random(n_horas)),
    }
    if con_viento:
        datos["u10"] = ("time", 3.0 * rng.standard_normal(n_horas))
        datos["v10"] = ("time", 3.0 * rng.standard_normal(n_horas))
    return xr.Dataset(datos, coords={"time": t})


def _stats(ds, faena=None):
    faena = faena or CATALOGO[0]
    return ventanas.estadisticas_operatividad(ds, faena)


def _fuente_es_calibri_11(celda):
    return celda.font.name == "Calibri" and celda.font.size == 11


def test_exportar_excel_cinco_hojas_y_calibri(tmp_path):
    ds = _serie()
    stats = _stats(ds)
    ruta = tmp_path / "operatividad.xlsx"
    export_excel.exportar_excel(stats, ruta)

    assert ruta.exists()
    wb = load_workbook(ruta)
    try:
        assert wb.sheetnames == list(export_excel._HOJAS)

        ws_resumen = wb["Resumen"]
        assert _fuente_es_calibri_11(ws_resumen["A1"])
        assert _fuente_es_calibri_11(ws_resumen["B5"])

        ws_op = wb["Operatividad"]
        assert len(ws_op.conditional_formatting) >= 1
        assert _fuente_es_calibri_11(ws_op["B3"])

        ws_clima = wb["Climatología"]
        assert ws_clima["A2"].value == "Ene"
        assert _fuente_es_calibri_11(ws_clima["B2"])

        ws_vent = wb["Ventanas"]
        assert ws_vent["A1"].value == "Inicio (local)"

        ws_esp = wb["Esperas"]
        assert "Mediana" in str(ws_esp["B3"].value)
    finally:
        wb.close()
    ds.close()


def test_exportar_csv_columnas_y_operable(tmp_path):
    ds = _serie(con_viento=True)
    stats = _stats(ds)
    ruta = tmp_path / "serie.csv"
    export_excel.exportar_csv(ds, stats, ruta)

    df = pd.read_csv(ruta, parse_dates=["time_local"], dayfirst=True)
    assert list(df.columns) == [
        "time_local", "Hs", "Tp", "Dir", "Vel_v", "Dir_v", "operable"]
    assert len(df) == stats["n_pasos"]
    assert list(df["operable"].astype(bool)) == list(stats["mascara_operable"])
    ds.close()


def test_exportar_csv_sin_viento(tmp_path):
    ds = _serie(con_viento=False)
    stats = _stats(ds)
    ruta = tmp_path / "serie_sin_viento.csv"
    export_excel.exportar_csv(ds, stats, ruta)

    df = pd.read_csv(ruta)
    assert "Vel_v" not in df.columns
    assert "Dir_v" not in df.columns
    assert "operable" in df.columns
    assert list(df["operable"].astype(bool)) == list(stats["mascara_operable"])
    ds.close()


def test_exportar_atajo_xlsx_y_csv(tmp_path):
    ds = _serie()
    stats = _stats(ds)
    res = export_excel.exportar(
        stats,
        tmp_path / "informe.xlsx",
        ds=ds,
        ruta_csv=tmp_path / "informe.csv",
    )
    assert res["xlsx"].exists()
    assert res["csv"].exists()
    ds.close()


@pytest.mark.skipif(
    not Path(
        r"C:\Users\123ja\OneDrive\Escritorio\Proyectos"
        r"\Herramientas computacionales\Tablero Oleaje"
        r"\salidas\ERA5_-35p58_-72p66_20240728_20250729_serie\era5_serie.nc"
    ).exists(),
    reason="era5_serie.nc del Tablero no disponible",
)
def test_era5_real_genera_xlsx(tmp_path):
    import io_oleaje

    era5 = Path(
        r"C:\Users\123ja\OneDrive\Escritorio\Proyectos"
        r"\Herramientas computacionales\Tablero Oleaje"
        r"\salidas\ERA5_-35p58_-72p66_20240728_20250729_serie\era5_serie.nc"
    )
    ds = io_oleaje.cargar(era5)
    try:
        stats = ventanas.estadisticas_operatividad(ds, CATALOGO[0])
        ruta = tmp_path / "dragado.xlsx"
        export_excel.exportar_excel(stats, ruta)
        wb = load_workbook(ruta)
        try:
            assert len(wb.sheetnames) == 5
            assert wb["Resumen"]["A1"].font.name == "Calibri"
        finally:
            wb.close()
    finally:
        ds.close()
