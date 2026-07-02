"""
Tests de regresión de los fixes de la auditoría QA (2026-07-02).

Cada test referencia el hallazgo del reporte que cubre (A2, A3, M1, M3, M4,
M5, B2). A1 es JavaScript y se verifica manualmente en la GUI.
"""

import numpy as np
import pandas as pd
import pytest
import xarray as xr

import io_oleaje
import motor_web
import ventanas
from faenas import CATALOGO, Faena


def _nc_desde_df(tmp_path, df, nombre="serie.nc"):
    ds = io_oleaje.construir_dataset(df)
    ruta = tmp_path / nombre
    ds.to_netcdf(ruta)
    ds.close()
    return ruta


def _df_horario(n=48, inicio="2022-01-01"):
    t = pd.date_range(inicio, periods=n, freq="h")
    rng = np.random.default_rng(5)
    return pd.DataFrame({
        "anio": t.year, "mes": t.month, "dia": t.day, "hora": t.hour,
        "Hs": 0.5 + rng.random(n),
        "Tp": 8.0 + rng.random(n),
        "Dir": 360.0 * rng.random(n),
    })


# ------------------------------------------------------------------ A2
def test_cargar_ordena_serie_desordenada(tmp_path):
    """A2: un archivo con filas desordenadas queda ordenado al cargar."""
    df = _df_horario().sample(frac=1.0, random_state=1)   # barajado
    ruta = _nc_desde_df(tmp_path, df)
    ds = io_oleaje.cargar(ruta)
    try:
        t = ds["time"].values
        assert np.all(t[:-1] < t[1:])
        assert ventanas.paso_horas(ds) == 1.0
    finally:
        ds.close()


def test_cargar_elimina_timestamps_duplicados(tmp_path):
    """A2: instantes duplicados se eliminan conservando el primero."""
    df = _df_horario(n=24)
    df_dup = pd.concat([df, df.iloc[[5, 10]]], ignore_index=True)
    ruta = _nc_desde_df(tmp_path, df_dup)
    ds = io_oleaje.cargar(ruta)
    try:
        assert ds.sizes["time"] == 24
    finally:
        ds.close()


def test_paso_horas_rechaza_duplicados_masivos():
    """A2: dt <= 0 (duplicados dominantes) lanza ValueError claro."""
    t = pd.DatetimeIndex(["2022-01-01 00:00"] * 5 + ["2022-01-01 01:00"])
    ds = xr.Dataset({"Hs": ("time", np.ones(6))}, coords={"time": t})
    with pytest.raises(ValueError, match="paso temporal"):
        ventanas.paso_horas(ds)


# ------------------------------------------------------------------ A3
@pytest.mark.parametrize("kwargs", [
    {"hs_max": None},
    {"hs_max": float("nan")},
    {"hs_max": "no-numero"},
    {"hs_max": 2.0, "duracion_min_h": None},
    {"hs_max": 2.0, "tp_max": float("nan")},
    {"hs_max": 2.0, "viento_max": "x"},
])
def test_faena_rechaza_valores_invalidos_con_valueerror(kwargs):
    """A3: None/NaN/texto desde la UI → ValueError con mensaje, no TypeError."""
    with pytest.raises(ValueError):
        Faena(nombre="test", **kwargs)


def test_faena_rechaza_nombre_vacio():
    with pytest.raises(ValueError, match="nombre"):
        Faena(nombre="  ", hs_max=1.0)


def test_faena_convierte_strings_numericos():
    """A3: la validación convierte '2.0' (texto) en número."""
    f = Faena(nombre="test", hs_max="2.0", duracion_min_h="4")
    assert f.hs_max == 2.0
    assert f.duracion_min_h == 4.0


# ------------------------------------------------------------------ M1
def test_analizar_faenas_nombres_duplicados_no_se_pisan(tmp_path):
    """M1: dos faenas con el mismo nombre producen dos resultados."""
    ruta = _nc_desde_df(tmp_path, _df_horario(n=24 * 30))
    f1 = CATALOGO[0].a_dict()
    f2 = CATALOGO[0].a_dict()          # mismo nombre a propósito
    f2["hs_max"] = 0.6
    res = motor_web.analizar_faenas(str(ruta), [f1, f2])
    assert len(res["resultados"]) == 2
    nombres = sorted(res["resultados"])
    assert nombres[0] != nombres[1]


# ------------------------------------------------------------------ M3
def test_exportar_rechaza_ruta_salida_fuera_del_usuario(tmp_path):
    """M3: ruta_salida fuera del home/salidas lanza ValueError."""
    ruta = _nc_desde_df(tmp_path, _df_horario(n=24 * 14))
    faena = CATALOGO[0].a_dict()
    with pytest.raises(ValueError, match="fuera"):
        motor_web.exportar_excel_ventanas(
            str(ruta), faena, ruta_salida=r"C:\Windows\Temp\x.xlsx")


# ------------------------------------------------------------------ M4
def test_fechas_era5_rechaza_futuras_y_pre_1940():
    """M4: fechas futuras o anteriores a 1940 fallan temprano y claro."""
    import io_era5

    with pytest.raises(ValueError, match="futura"):
        io_era5.validar_rango_fechas("2020-01-01", "2100-01-01")
    with pytest.raises(ValueError, match="1940"):
        io_era5.validar_rango_fechas("1930-01-01", "1950-01-01")
    io_era5.validar_rango_fechas("1985-01-01", "2024-12-31")   # rango válido


# ------------------------------------------------------------------ M5
def test_export_rechaza_si_hay_tarea_en_curso():
    """M5: los exports sincrónicos se niegan mientras corre una tarea."""
    webview = pytest.importorskip("webview")  # noqa: F841
    import api_web

    api = api_web.Api()
    api._busy = True
    res = api.exportar_excel_ventanas("x.nc", "{}")
    assert res["ok"] is False
    assert "tarea en curso" in res["error"]


# ------------------------------------------------------------------ B2
def test_revision_ventanas_sin_productos_legacy(tmp_path):
    """B2: la revisión del wizard no evalúa ni menciona productos del Tablero."""
    ruta = _nc_desde_df(tmp_path, _df_horario())
    res = motor_web.revision_datos_ventanas(str(ruta))
    assert res["ok"] is True
    assert res["productos"] == []
    assert "Rosa de oleaje" not in res["reporte"]
    assert "JONSWAP" not in res["reporte"]
    assert "Paso temporal" in res["reporte"]


def test_revision_ventanas_avisa_sin_viento(tmp_path):
    ruta = _nc_desde_df(tmp_path, _df_horario())
    res = motor_web.revision_datos_ventanas(str(ruta))
    assert "criterios de viento" in res["reporte"]
