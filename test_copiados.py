"""
Smoke tests de los módulos copiados del Tablero Oleaje (F0).

No prueban lógica nueva (eso es test_ventanas.py): solo verifican que la copia
podada importa, carga datos, valida y evalúa productos sin dependencias SWAN.
Sin red: nada toca el CDS.
"""

import numpy as np
import pandas as pd
import pytest
import xarray as xr


def _dataset_sintetico(n_horas=48, con_viento=True):
    """Serie horaria sintética con Hs/Tp/Dir (+ viento) en rangos físicos."""
    t = pd.date_range("2023-01-01", periods=n_horas, freq="h")
    rng = np.random.default_rng(7)
    datos = {
        "Hs": ("time", 1.0 + 0.5 * rng.random(n_horas)),
        "Tp": ("time", 8.0 + 2.0 * rng.random(n_horas)),
        "Dir": ("time", 360.0 * rng.random(n_horas)),
    }
    if con_viento:
        datos["u10"] = ("time", 5.0 * rng.standard_normal(n_horas))
        datos["v10"] = ("time", 5.0 * rng.standard_normal(n_horas))
    return xr.Dataset(datos, coords={"time": t})


# ------------------------------------------------------------------ io_oleaje
def test_construir_dataset_y_roundtrip_netcdf(tmp_path):
    import io_oleaje

    df = pd.DataFrame({
        "anio": [2023] * 4, "mes": [1] * 4, "dia": [1] * 4,
        "hora": [0, 1, 2, 3],
        "Hs": [1.0, 1.2, 1.1, 0.9],
        "Tp": [9.0, 9.5, 10.0, 8.5],
        "Dir": [220.0, 225.0, 230.0, 215.0],
    })
    ds = io_oleaje.construir_dataset(df)
    assert list(ds.data_vars) == ["Hs", "Tp", "Dir"]
    assert ds.sizes["time"] == 4
    assert ds["Hs"].attrs["units"] == "m"

    ruta = tmp_path / "serie.nc"
    io_oleaje.guardar_netcdf(ds, ruta)
    ds2 = io_oleaje.cargar(ruta)
    try:
        assert ds.equals(ds2.load())
    finally:
        ds2.close()


def test_atributos_incluyen_viento():
    import io_oleaje

    for v in ("u10", "v10", "Vel_v", "Dir_v"):
        assert v in io_oleaje.ATRIBUTOS_VARIABLES
        assert io_oleaje.ATRIBUTOS_VARIABLES[v]["units"] in ("m/s", "deg")


# ------------------------------------------------------------------ validacion
def test_validar_serie_limpia_pasa_todo():
    import validacion

    ds = _dataset_sintetico()
    ds["Vel_v"] = np.sqrt(ds["u10"] ** 2 + ds["v10"] ** 2)
    resultados = validacion.validar(ds)
    aplicables = [r for r in resultados if r["aplicable"]]
    assert aplicables, "ningún chequeo aplicó"
    assert all(r["n_falla"] == 0 for r in aplicables)


def test_chequeo_viento_detecta_fuera_de_rango():
    import validacion

    ds = _dataset_sintetico()
    vel = np.sqrt(ds["u10"] ** 2 + ds["v10"] ** 2).values
    vel[0] = 75.0          # irreal (> 60 m/s)
    vel[1] = np.nan        # faltante
    ds["Vel_v"] = ("time", vel)
    r = next(x for x in validacion.validar(ds)
             if x["nombre"] == "Viento en rango plausible")
    assert r["aplicable"]
    assert r["n_falla"] == 2


def test_chequeo_viento_no_aplica_sin_viento():
    import validacion

    ds = _dataset_sintetico(con_viento=False)
    r = next(x for x in validacion.validar(ds)
             if x["nombre"] == "Viento en rango plausible")
    assert not r["aplicable"]


# ------------------------------------------------------------------ productos
def test_evaluar_productos_sin_particion():
    import productos

    ds = _dataset_sintetico()
    items = productos.evaluar(ds)
    nombres = [it["nombre"] for it in items]
    assert "Serie temporal de Hs" in " / ".join(nombres) or any(
        "Serie" in n for n in nombres)
    # La partición sea/swell fue podada junto con productos_particion.
    assert not any("Partición" in n for n in nombres)


# ------------------------------------------------------------------ io_era5
def _nc_timeseries_sintetico(ruta, con_viento=True):
    """Estructura típica del dataset timeseries (punto único, mwp en vez de pp1d)."""
    t = np.array(["2024-01-01T00", "2024-01-01T01", "2024-01-01T02"],
                 dtype="datetime64[ns]")
    datos = {
        "swh": ("valid_time", [1.5, 1.6, 1.4]),
        "mwp": ("valid_time", [8.0, 8.2, 7.9]),
        "mwd": ("valid_time", [200.0, 205.0, 198.0]),
    }
    if con_viento:
        datos["u10"] = ("valid_time", [2.0, 2.1, 1.8])
        datos["v10"] = ("valid_time", [-1.0, -0.9, -1.2])
    ds = xr.Dataset(datos, coords={"valid_time": t})
    ds.to_netcdf(ruta)


def _nc_pp1d_sintetico(ruta):
    """Estructura típica del flujo mensual (pp1d = período peak)."""
    t = np.array(["2024-01-01T00", "2024-01-01T01", "2024-01-01T02"],
                 dtype="datetime64[ns]")
    ds = xr.Dataset({
        "swh": ("time", [1.5, 1.6, 1.4]),
        "pp1d": ("time", [10.0, 10.5, 9.8]),
        "mwd": ("time", [200.0, 205.0, 198.0]),
    }, coords={"time": t})
    ds.to_netcdf(ruta)


def test_io_era5_funciones_puras():
    import io_era5

    lat, lon = io_era5.validar_coord_era5(-36.97, -73.16)
    assert lat == pytest.approx(-36.97)
    with pytest.raises(ValueError):
        io_era5.validar_coord_era5(-95.0, 0.0)
    io_era5.validar_rango_fechas("2020-01-01", "2020-12-31")
    with pytest.raises(ValueError):
        io_era5.validar_rango_fechas("2020-12-31", "2020-01-01")
    # La poda eliminó por completo el espectro 2D.
    assert not hasattr(io_era5, "descargar_espectro")


def test_peticion_timeseries_incluye_variables():
    import io_era5

    pet = io_era5._peticion_timeseries(-36.97, -73.16, "2024-01-01", "2024-01-31")
    assert pet["data_format"] == "netcdf"
    assert pet["location"] == {"latitude": -36.97, "longitude": -73.16}
    assert pet["date"] == "2024-01-01/2024-01-31"
    assert "mean_wave_period" in pet["variable"]
    assert "peak_wave_period" not in pet["variable"]
    assert "10m_u_component_of_wind" in pet["variable"]


def test_oleaje_timeseries_utilizable_detecta_nan():
    import io_era5

    t = np.array(["2024-01-01", "2024-01-02"], dtype="datetime64[ns]")
    ds = xr.Dataset({
        "Hs": ("time", [np.nan, np.nan]),
        "Tp": ("time", [np.nan, np.nan]),
        "Dir": ("time", [np.nan, np.nan]),
    }, coords={"time": t})
    assert not io_era5._oleaje_timeseries_utilizable(ds)


def test_parsear_timeseries_mwp_a_tp(tmp_path):
    import io_era5
    import io_oleaje
    import validacion

    ruta = tmp_path / "ts.nc"
    _nc_timeseries_sintetico(ruta)
    ds = io_era5._parsear_timeseries_nc(
        ruta, -36.97, -73.16, "2024-01-01", "2024-01-31")
    assert {"Hs", "Tp", "Dir", "u10", "v10"} <= set(ds.data_vars)
    assert ds.sizes["time"] == 3
    assert float(ds["Tp"].isel(time=0)) == pytest.approx(8.0 * io_era5.FACTOR_TM_A_TP)
    assert "mwp" in ds["Tp"].attrs["origen"]
    # mwd de ECMWF ya es procedencia (convención meteorológica): se conserva.
    assert float(ds["Dir"].isel(time=0)) == pytest.approx(200.0)
    assert ds["Hs"].attrs["units"] == "m"

    ruta_limpia = tmp_path / "limpia.nc"
    ds.to_netcdf(ruta_limpia)
    ds2 = io_oleaje.cargar(ruta_limpia)
    try:
        validacion.validar(ds2)
    finally:
        ds2.close()


def test_origen_periodo_tp_pp1d_y_mwp(tmp_path):
    import io_era5

    ruta_pp1d = tmp_path / "pp1d.nc"
    _nc_pp1d_sintetico(ruta_pp1d)
    ds_pp = io_era5._parsear_serie_nc(ruta_pp1d, -36.97, -73.16)
    assert float(ds_pp["Tp"].isel(time=0)) == pytest.approx(10.0)
    assert "pp1d" in ds_pp["Tp"].attrs["origen"]

    ruta_mwp = tmp_path / "mwp.nc"
    _nc_timeseries_sintetico(ruta_mwp)
    ds_mwp = io_era5._parsear_timeseries_nc(ruta_mwp, -36.97, -73.16)
    assert float(ds_mwp["Tp"].isel(time=0)) == pytest.approx(8.0 * io_era5.FACTOR_TM_A_TP)
    assert "mwp" in ds_mwp["Tp"].attrs["origen"]


def test_cache_sin_marca_convencion_se_descarta(tmp_path):
    """Una caché sin dir_convencion='procedencia' (Dir posiblemente invertida)
    se considera sucia y se re-descarga; con la marca, se acepta."""
    import io_era5

    t = np.array(["2024-01-01", "2024-01-02"], dtype="datetime64[ns]")
    base = xr.Dataset({"Hs": ("time", [1.0, 1.2])}, coords={"time": t})

    vieja = tmp_path / "vieja.nc"
    base.to_netcdf(vieja)
    assert not io_era5._serie_cache_limpia(vieja)

    nueva = tmp_path / "nueva.nc"
    marcada = base.copy()
    marcada.attrs["dir_convencion"] = "procedencia"
    marcada.to_netcdf(nueva)
    assert io_era5._serie_cache_limpia(nueva)


# ------------------------------------------------------------------ seguridad
def test_confinamiento_rutas(tmp_path):
    import seguridad

    with pytest.raises(ValueError):
        seguridad.confina_usuario(r"C:\Windows\System32\algo.txt", etiqueta="x")


# ------------------------------------------------------------------ motor_web
def test_motor_web_importa_sin_swan():
    import motor_web

    assert not hasattr(motor_web, "correr_swan_carpeta")
    assert not hasattr(motor_web, "generar_batimetria")
    info = motor_web.info_aplicacion()
    assert info["version"]


def test_revision_datos_con_nc(tmp_path):
    import io_oleaje
    import motor_web

    ds = _dataset_sintetico()
    # revision_datos confina al home del usuario: usar carpeta bajo el repo.
    ruta = tmp_path / "serie.nc"
    io_oleaje.guardar_netcdf(ds, ruta)
    res = motor_web.revision_datos(str(ruta))
    assert res["n_pasos"] == 48
    assert res["ok"] is True


# ------------------------------------------------------------------ api_web
def test_api_web_endpoints_ventanas(tmp_path):
    webview = pytest.importorskip("webview")  # noqa: F841
    import json
    import api_web
    import motor_web
    from faenas import CATALOGO

    ds = _dataset_sintetico(n_horas=24 * 14)
    ruta = tmp_path / "serie.nc"
    import io_oleaje
    io_oleaje.guardar_netcdf(ds, ruta)
    ds.close()

    api = api_web.Api()
    assert api.listar_faenas()["ok"] is True
    assert api.revision_datos_ventanas(str(ruta))["ok"] is True
    faena = CATALOGO[0].a_dict()
    motor_web.analizar_faenas(str(ruta), [faena])
    assert api.exportar_excel_ventanas(str(ruta), json.dumps(faena))["ok"] is True
    assert not hasattr(api, "calcular_malla")
