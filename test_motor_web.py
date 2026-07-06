"""Tests del puente web OperaMar (sin pywebview en runtime)."""

import json
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

import motor_web
from faenas import CATALOGO


def _serie_nc(tmp_path, n=48, con_viento=True):
    import pandas as pd
    t = pd.date_range("2022-01-01", periods=n, freq="h")
    rng = np.random.default_rng(3)
    datos = {
        "Hs": ("time", 0.5 + rng.random(n)),
        "Tp": ("time", 8.0 + rng.random(n)),
        "Dir": ("time", 360.0 * rng.random(n)),
    }
    if con_viento:
        datos["u10"] = ("time", rng.standard_normal(n))
        datos["v10"] = ("time", rng.standard_normal(n))
    ds = xr.Dataset(datos, coords={"time": t})
    ruta = tmp_path / "serie.nc"
    ds.to_netcdf(ruta)
    ds.close()
    return ruta


def test_listar_faenas():
    res = motor_web.listar_faenas()
    assert len(res["faenas"]) == len(CATALOGO)


def test_revision_datos_ventanas_exige_hs(tmp_path):
    nc = tmp_path / "sin_hs.nc"
    t = np.array(["2020-01-01"], dtype="datetime64[ns]")
    ds = xr.Dataset({"Tp": ("time", [10.0])}, coords={"time": t})
    ds.to_netcdf(nc)
    ds.close()
    res = motor_web.revision_datos_ventanas(str(nc))
    assert res["ok"] is False
    assert "Hs" in res["motivo"]


def test_revision_datos_ventanas_ok(tmp_path):
    nc = _serie_nc(tmp_path)
    res = motor_web.revision_datos_ventanas(str(nc))
    assert res["ok"] is True
    assert res["n_pasos"] == 48


def test_analizar_faenas(tmp_path):
    nc = _serie_nc(tmp_path, n=24 * 30)
    faenas = [CATALOGO[0].a_dict(), CATALOGO[3].a_dict()]
    res = motor_web.analizar_faenas(str(nc), faenas)
    assert res["ruta_datos"] == str(nc)
    assert len(res["resultados"]) == 2
    for nombre in (CATALOGO[0].nombre, CATALOGO[3].nombre):
        item = res["resultados"][nombre]
        assert "kpi" in item
        assert "multipanel" in item
        assert Path(item["multipanel"]).is_file()
        assert "previews" not in item


def test_exportar_excel_csv_informe(tmp_path):
    nc = _serie_nc(tmp_path, n=24 * 14)
    faena = CATALOGO[0].a_dict()
    motor_web.analizar_faenas(str(nc), [faena])

    xlsx = motor_web.exportar_excel_ventanas(str(nc), faena)
    assert xlsx["ruta"].endswith(".xlsx")

    csv = motor_web.exportar_csv_serie(str(nc), faena)
    assert csv["ruta"].endswith(".csv")

    doc = motor_web.exportar_informe_ventanas(
        str(nc), faena, proyecto="Proyecto test", autor="Javier")
    assert doc["ruta"].endswith(".docx")


def test_guardar_preferencias_roundtrip(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "_RUTA", tmp_path / "config.json")
    motor_web.guardar_preferencias({"era5_lat": "-36.0", "proyecto": "Puerto"})
    prefs = motor_web.obtener_preferencias()
    assert prefs["era5_lat"] == "-36.0"
    assert prefs["proyecto"] == "Puerto"


def test_api_listar_faenas_y_exports(tmp_path):
    webview = pytest.importorskip("webview")  # noqa: F841
    import api_web

    nc = _serie_nc(tmp_path, n=24 * 14)
    faena = CATALOGO[0].a_dict()
    api = api_web.Api()

    res = api.listar_faenas()
    assert res["ok"] is True
    assert len(res["faenas"]) >= 6

    rev = api.revision_datos_ventanas(str(nc))
    assert rev["ok"] is True

    analisis = motor_web.analizar_faenas(str(nc), [faena])
    assert analisis["resultados"]

    xlsx = api.exportar_excel_ventanas(str(nc), json.dumps(faena))
    assert xlsx["ok"] is True

    csv = api.exportar_csv_serie(str(nc), json.dumps(faena))
    assert csv["ok"] is True

    doc = api.exportar_informe(str(nc), json.dumps(faena), "P", "A")
    assert doc["ok"] is True

    assert not hasattr(api, "escribir_y_correr_swan")
    assert not hasattr(api, "despachar_avanzado")
