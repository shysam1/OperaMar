"""
Smoke tests de productos_ventanas y tablero_ventanas (F2).

Verifica que cada producto calcula y dibuja sin excepción, con y sin viento,
y que el orquestador arma el multipanel en ambos casos.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
import xarray as xr

import productos_ventanas
import tablero_ventanas
from faenas import CATALOGO, Faena


def _serie(n_horas=24 * 366, con_viento=True, inicio="2022-01-01"):
    """Serie horaria sintética con variación estacional simple."""
    t = pd.date_range(inicio, periods=n_horas, freq="h")
    rng = np.random.default_rng(11)
    mes = t.month.values
    # Invierno (JJA) con más oleaje que verano (DEF).
    factor = np.where(np.isin(mes, [6, 7, 8]), 1.8, 0.9)
    hs = np.clip(0.3 + factor * rng.random(n_horas), 0.1, 4.0)
    tp = 8.0 + 2.0 * rng.random(n_horas)
    dire = 360.0 * rng.random(n_horas)
    datos = {
        "Hs": ("time", hs),
        "Tp": ("time", tp),
        "Dir": ("time", dire),
    }
    if con_viento:
        datos["u10"] = ("time", 3.0 * rng.standard_normal(n_horas))
        datos["v10"] = ("time", 3.0 * rng.standard_normal(n_horas))
    return xr.Dataset(datos, coords={"time": t})


def _dibujar_todos(informe):
    """Dibuja cada producto disponible en un Axes temporal."""
    for item in informe:
        if not item["disponible"]:
            continue
        fig, ax = plt.subplots()
        try:
            item["dibujar"](ax, item["resultado"])
        finally:
            plt.close(fig)


@pytest.mark.parametrize("con_viento", [True, False])
def test_evaluar_y_dibujar_productos(con_viento):
    ds = _serie(con_viento=con_viento)
    faena = CATALOGO[0]  # dragado TSHD
    informe = productos_ventanas.evaluar(ds, faena)
    disponibles = [it for it in informe if it["disponible"]]
    assert len(disponibles) >= 5
    nombres = {it["nombre"] for it in disponibles}
    assert "Heatmap operatividad mes×año" in nombres
    assert "Sensibilidad al umbral Hs" in nombres
    assert "Diagnóstico de restricciones" in nombres
    _dibujar_todos(informe)
    ds.close()


def test_serie_anual_sin_viento_no_falla():
    ds = _serie(con_viento=False)
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=4.0)
    informe = productos_ventanas.evaluar(ds, faena)
    item = next(it for it in informe if it["nombre"] == "Serie anual marcada")
    assert item["disponible"]
    assert item["resultado"]["vel"] is None
    fig, ax = plt.subplots()
    try:
        item["dibujar"](ax, item["resultado"])
    finally:
        plt.close(fig)
    ds.close()


def test_generar_tablero_multipanel(tmp_path, con_viento=True):
    import io_oleaje

    ds = _serie(con_viento=con_viento)
    ruta = tmp_path / "serie.nc"
    io_oleaje.guardar_netcdf(ds, ruta)
    ds.close()

    res = tablero_ventanas.generar_tablero(ruta, faena=CATALOGO[3])
    assert res["multipanel"].exists()
    assert len(res["individuales"]) >= 5
    for png in res["individuales"].values():
        assert png.exists()
        assert png.stat().st_size > 500


def test_generar_tablero_sin_viento(tmp_path):
    test_generar_tablero_multipanel(tmp_path, con_viento=False)


def test_nombres_png_individuales():
    stems = tablero_ventanas._nombres_archivo()
    assert len(stems) == 7
    assert all(isinstance(v, str) for v in stems.values())


@pytest.mark.skipif(
    not Path(
        r"C:\Users\123ja\OneDrive\Escritorio\Proyectos"
        r"\Herramientas computacionales\Tablero Oleaje"
        r"\salidas\ERA5_-35p58_-72p66_20240728_20250729_serie\era5_serie.nc"
    ).exists(),
    reason="era5_serie.nc del Tablero no disponible en esta máquina",
)
def test_era5_real_genera_siete_png(tmp_path):
    """Aceptación F2: 7 PNG desde el .nc real del Tablero (solo dato de prueba)."""
    era5 = Path(
        r"C:\Users\123ja\OneDrive\Escritorio\Proyectos"
        r"\Herramientas computacionales\Tablero Oleaje"
        r"\salidas\ERA5_-35p58_-72p66_20240728_20250729_serie\era5_serie.nc"
    )
    res = tablero_ventanas.generar_tablero(
        era5, faena="dragado",
        ruta_png=tmp_path / "tablero_test.png",
    )
    assert res["multipanel"].exists()
    assert len(res["individuales"]) == 7
