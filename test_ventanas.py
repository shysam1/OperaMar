"""
Tests del motor de ventanas operacionales (F1) con verdades calculadas a mano.

Cada test construye una serie sintética cuya respuesta correcta se conoce por
construcción: rachas contadas a dedo, conversiones horarias verificadas contra
el huso America/Santiago (UTC-3 en verano, UTC-4 en invierno) y casos borde de
la especificación de PLAN.md §4.3.
"""

import numpy as np
import pandas as pd
import pytest

import ventanas
from faenas import CATALOGO, Faena, desde_dict, listar_catalogo


def _serie(hs, inicio_utc="2023-06-15 00:00", **extras):
    """Dataset horario UTC con Hs dado (ndarray) y variables extra opcionales."""
    import xarray as xr

    hs = np.asarray(hs, dtype=float)
    t = pd.date_range(inicio_utc, periods=hs.size, freq="h")
    datos = {"Hs": ("time", hs)}
    for nombre, valores in extras.items():
        datos[nombre] = ("time", np.asarray(valores, dtype=float))
    return xr.Dataset(datos, coords={"time": t})


# ------------------------------------------------------------ viento derivado
def test_viento_cardinales():
    """Viento DESDE N/S/W/E → Dir_v = 0/180/270/90 (procedencia)."""
    ds = _serie(np.ones(4),
                u10=[0.0, 0.0, 10.0, -10.0],
                v10=[-10.0, 10.0, 0.0, 0.0])
    ds = ventanas.agregar_viento_derivado(ds)
    assert np.allclose(ds["Vel_v"].values, 10.0)
    assert np.allclose(ds["Dir_v"].values, [0.0, 180.0, 270.0, 90.0])


# ------------------------------------------------------- ventanas y duración
def test_ventanas_conocidas_bruta_util_y_espera():
    """
    240 h con tres rachas operables construidas a dedo: 12 h, 4 h y 6 h.
    Con mínimo 6 h: 2 ventanas válidas; bruta 22/240; útil 18/240; una espera
    de 78 h entre el fin de la primera ventana válida y el inicio de la última.
    """
    hs = np.full(240, 3.0)
    hs[10:22] = 1.0      # racha de 12 h
    hs[50:54] = 1.0      # racha de 4 h (no alcanza el mínimo)
    hs[100:106] = 1.0    # racha de 6 h (== mínimo, cuenta)
    ds = _serie(hs)
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=6.0)

    res = ventanas.estadisticas_operatividad(ds, faena)
    v = res["ventanas"]
    assert len(v) == 3
    assert sorted(v["duracion_h"]) == [4.0, 6.0, 12.0]
    assert int(v["valida"].sum()) == 2
    assert res["kpi"]["n_ventanas_validas"] == 2
    assert res["kpi"]["operatividad_bruta_pct"] == pytest.approx(100 * 22 / 240)
    assert res["kpi"]["operatividad_util_pct"] == pytest.approx(100 * 18 / 240)
    # Espera: fin de la ventana de 12 h (paso 22) → inicio de la de 6 h (paso 100).
    assert len(res["esperas"]) == 1
    assert res["esperas"].iloc[0] == pytest.approx(78.0)


def test_racha_igual_al_minimo_cuenta_y_menor_no():
    hs = np.full(48, 3.0)
    hs[5:11] = 1.0     # 6 h == mínimo → válida
    hs[20:25] = 1.0    # 5 h < mínimo → no válida
    ds = _serie(hs)
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=6.0)
    mascara, _ = ventanas.mascara_operable(ds, faena)
    v = ventanas.detectar_ventanas(mascara, ds, faena)
    assert list(v["duracion_h"]) == [6.0, 5.0]
    assert list(v["valida"]) == [True, False]


def test_racha_de_10h_es_una_ventana_no_floor():
    """Racha de 10 h con mínimo 6 h = UNA ventana de 10 h (no 1.67 ni 2)."""
    hs = np.full(48, 3.0)
    hs[10:20] = 1.0
    ds = _serie(hs)
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=6.0)
    v = ventanas.detectar_ventanas(
        ventanas.mascara_operable(ds, faena)[0], ds, faena)
    assert len(v) == 1
    assert v["duracion_h"].iloc[0] == 10.0


# --------------------------------------------------------------- NaN y datos
def test_nan_no_operable_y_corta_racha():
    hs = np.full(24, 1.0)          # todo operable...
    hs[10] = np.nan                # ...salvo un NaN que parte la racha
    ds = _serie(hs)
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=1.0)
    mascara, diag = ventanas.mascara_operable(ds, faena)
    assert not mascara[10]
    assert diag["n_faltante"] == 1
    v = ventanas.detectar_ventanas(mascara, ds, faena)
    assert list(v["duracion_h"]) == [10.0, 13.0]


def test_diagnostico_atribuye_criterios_sin_contar_faltantes():
    """A: bloquea Hs; B: bloquea viento; C: ambos; D: operable; E: faltante."""
    ds = _serie([3.0, 1.0, 3.0, 1.0, np.nan],
                u10=[5.0, 15.0, 15.0, 5.0, 5.0],
                v10=[0.0, 0.0, 0.0, 0.0, 0.0])
    ds = ventanas.agregar_viento_derivado(ds)
    faena = Faena(nombre="test", hs_max=2.0, viento_max=10.0, duracion_min_h=1.0)
    mascara, diag = ventanas.mascara_operable(ds, faena)
    assert list(mascara) == [False, False, False, True, False]
    assert diag["criterios"]["Hs"] == 2        # A y C
    assert diag["criterios"]["viento"] == 2    # B y C
    assert diag["n_faltante"] == 1             # E no suma a ningún criterio


def test_criterio_viento_se_omite_si_no_hay_datos_de_viento():
    ds = _serie(np.ones(6))
    faena = Faena(nombre="test", hs_max=2.0, viento_max=10.0, duracion_min_h=1.0)
    mascara, diag = ventanas.mascara_operable(ds, faena)
    assert mascara.all()
    assert "viento" in diag["criterios_omitidos"]


# ------------------------------------------------------------------ sectores
def test_sector_direccional_que_cruza_el_norte():
    """(315, 45) bloquea 315→360 y 0→45; borde 'hasta' excluido."""
    ds = _serie(np.ones(6),
                Dir=[0.0, 44.9, 45.0, 180.0, 315.0, 314.9])
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=1.0,
                  sectores_dir_bloqueados=[(315.0, 45.0)])
    mascara, _ = ventanas.mascara_operable(ds, faena)
    assert list(mascara) == [False, False, True, True, False, True]


# --------------------------------------------------------- horario y zona TZ
def test_solo_diurno_respeta_dst_verano():
    """Enero (verano, UTC-3): diurno local [8, 20) ⇔ UTC [11, 23)."""
    ds = _serie(np.ones(24), inicio_utc="2023-01-10 00:00")
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=1.0,
                  solo_diurno=True)
    mascara, _ = ventanas.mascara_operable(ds, faena)
    assert mascara.sum() == 12
    assert not mascara[10]   # UTC 10:00 → local 07:00 (noche)
    assert mascara[11]       # UTC 11:00 → local 08:00 (diurno, inicio incluido)
    assert mascara[22]       # UTC 22:00 → local 19:00 (diurno)
    assert not mascara[23]   # UTC 23:00 → local 20:00 (fin excluido)


def test_solo_diurno_respeta_dst_invierno():
    """Julio (invierno, UTC-4): diurno local [8, 20) ⇔ UTC [12, 24)."""
    ds = _serie(np.ones(24), inicio_utc="2023-07-10 00:00")
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=1.0,
                  solo_diurno=True)
    mascara, _ = ventanas.mascara_operable(ds, faena)
    assert mascara.sum() == 12
    assert not mascara[11]   # UTC 11:00 → local 07:00 (noche)
    assert mascara[12]       # UTC 12:00 → local 08:00 (diurno)
    assert mascara[23]       # UTC 23:00 → local 19:00 (diurno)


# ------------------------------------------------------- huecos y mes cruzado
def test_hueco_temporal_corta_la_racha():
    """6 h operables + hueco de 4 h + 6 h operables = 2 ventanas, no una de 12."""
    import xarray as xr

    t1 = pd.date_range("2023-06-15 00:00", periods=6, freq="h")
    t2 = pd.date_range("2023-06-15 09:00", periods=6, freq="h")
    t = t1.append(t2)
    ds = xr.Dataset({"Hs": ("time", np.ones(12))}, coords={"time": t})
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=6.0)
    mascara, _ = ventanas.mascara_operable(ds, faena)
    v = ventanas.detectar_ventanas(mascara, ds, faena)
    assert list(v["duracion_h"]) == [6.0, 6.0]
    assert list(v["valida"]) == [True, True]


def test_ventana_que_cruza_el_mes():
    """
    Ventana local 31-ene 22:00 → 01-feb 04:00 (6 h): se asigna a ENERO
    (mes de inicio), pero sus horas se reparten 2 en enero y 4 en febrero.
    Serie local: 31-ene 00:00 → 02-feb 23:00 (72 h; enero UTC-3).
    """
    hs = np.full(72, 3.0)
    hs[22:28] = 1.0   # posiciones 22..27 = local 31-ene 22:00 … 01-feb 03:00
    ds = _serie(hs, inicio_utc="2023-01-31 03:00")   # local 31-ene 00:00
    faena = Faena(nombre="test", hs_max=2.0, duracion_min_h=6.0)
    res = ventanas.estadisticas_operatividad(ds, faena)

    t_local = res["t_local"]
    assert t_local[0] == pd.Timestamp("2023-01-31 00:00")

    # Conteo de ventanas: 1 en enero (mes del inicio), ninguna en febrero.
    assert res["ventanas_por_mes"][1] == pytest.approx(1.0)
    assert np.isnan(res["ventanas_por_mes"][2])

    # Horas operables al mes real: enero 2/24 presentes, febrero 4/48.
    assert res["matriz_bruta"].loc[2023, 1] == pytest.approx(100 * 2 / 24)
    assert res["matriz_bruta"].loc[2023, 2] == pytest.approx(100 * 4 / 48)

    # Faltantes vs calendario: enero tiene solo 1 de 31 días con datos.
    assert res["matriz_faltante"].loc[2023, 1] == pytest.approx(
        100 * (1 - 24 / (31 * 24)))


# --------------------------------------------------------------- sensibilidad
def test_sensibilidad_hs_es_no_decreciente():
    rng = np.random.default_rng(3)
    ds = _serie(0.5 + 3.0 * rng.random(24 * 30))
    faena = Faena(nombre="test", hs_max=1.0, duracion_min_h=1.0)
    curva = ventanas.sensibilidad_hs(ds, faena, [0.5, 1.0, 1.5, 2.0, 3.0, 4.0])
    pcts = [p["operatividad_pct"] for p in curva]
    assert all(b >= a for a, b in zip(pcts, pcts[1:]))
    assert pcts[-1] == pytest.approx(100.0)   # hs_max=4 > todo el rango generado


# -------------------------------------------------------------------- faenas
def test_catalogo_y_roundtrip_dict():
    items = listar_catalogo()
    assert len(items) == len(CATALOGO) == 6
    for d in items:
        f = desde_dict(d)
        assert f.hs_max > 0 and f.duracion_min_h > 0


def test_faena_valida_parametros():
    with pytest.raises(ValueError):
        Faena(nombre="mala", hs_max=-1.0)
    with pytest.raises(ValueError):
        Faena(nombre="mala", hs_max=1.0, duracion_min_h=0)
    with pytest.raises(ValueError):
        Faena(nombre="mala", hs_max=1.0,
              sectores_dir_bloqueados=[(370.0, 45.0)])
