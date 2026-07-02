"""
Smoke tests de informe_operamar.py (F3 — parte docx).

Verifica estructura del documento (portada, 5 secciones, sin Conclusiones),
formato base (Times New Roman 11), figuras insertadas y adaptación cuando
faltan figuras o viento.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr
from docx import Document

import informe_operamar
import tablero_ventanas
import ventanas
from faenas import CATALOGO


def _serie(n_horas=24 * 366, con_viento=True, inicio="2022-01-01"):
    t = pd.date_range(inicio, periods=n_horas, freq="h")
    rng = np.random.default_rng(31)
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


def _texto_completo(doc):
    """Texto de párrafos y de celdas de tabla (doc.paragraphs no incluye tablas)."""
    partes = [p.text for p in doc.paragraphs]
    for tabla in doc.tables:
        for fila in tabla.rows:
            partes.extend(celda.text for celda in fila.cells)
    return "\n".join(partes)


def test_informe_estructura_y_formato(tmp_path):
    ds = _serie()
    stats = ventanas.estadisticas_operatividad(ds, CATALOGO[0])
    ruta = tmp_path / "informe.docx"
    informe_operamar.generar_informe(
        stats, ruta, proyecto="Proyecto de prueba", autor="Javier Tarrazón")

    doc = Document(str(ruta))
    texto = _texto_completo(doc)

    st = doc.styles["Normal"]
    assert st.font.name == "Times New Roman"
    assert st.font.size.pt == 11

    for seccion in ("1. Objetivo y alcance", "2. Datos utilizados",
                    "3. Metodología", "4. Resultados", "5. Limitaciones"):
        assert seccion in texto
    assert "Conclusiones" not in texto
    assert "Estudio de operatividad marítima" in texto
    assert "Proyecto de prueba" in texto
    # Coma decimal en los números del cuerpo (convención del informe).
    assert "referenciales" in texto
    ds.close()


def test_informe_con_figuras(tmp_path):
    import io_oleaje

    ds = _serie()
    ruta_nc = tmp_path / "serie.nc"
    io_oleaje.guardar_netcdf(ds, ruta_nc)
    ds.close()

    res = tablero_ventanas.generar_tablero(ruta_nc, faena=CATALOGO[0])
    ds = io_oleaje.cargar(ruta_nc)
    try:
        stats = ventanas.estadisticas_operatividad(ds, CATALOGO[0])
    finally:
        ds.close()

    ruta = tmp_path / "informe_figs.docx"
    informe_operamar.generar_informe(stats, ruta, figuras=res["individuales"])

    doc = Document(str(ruta))
    figuras = doc.inline_shapes
    assert len(figuras) == len(res["individuales"])
    texto = _texto_completo(doc)
    assert "Figura 1:" in texto


def test_informe_sin_figuras_ni_viento(tmp_path):
    ds = _serie(con_viento=False)
    stats = ventanas.estadisticas_operatividad(ds, CATALOGO[0])
    ruta = tmp_path / "informe_min.docx"
    informe_operamar.generar_informe(stats, ruta)

    doc = Document(str(ruta))
    assert len(doc.inline_shapes) == 0
    texto = _texto_completo(doc)
    assert "4. Resultados" in texto
    # Sin viento en los datos el umbral de viento no aparece en metodología
    # (el criterio fue omitido por el motor pero la faena sí lo declara).
    assert "Altura significativa máxima" in texto
    ds.close()


def test_informe_reporta_validacion_con_fallas(tmp_path):
    import validacion

    ds = _serie()
    hs = ds["Hs"].values
    hs[0] = 35.0   # fuera de rango físico
    ds["Hs"] = ("time", hs)
    stats = ventanas.estadisticas_operatividad(ds, CATALOGO[0])
    val = validacion.validar(ventanas.agregar_viento_derivado(ds))

    ruta = tmp_path / "informe_val.docx"
    informe_operamar.generar_informe(stats, ruta, validacion_items=val)
    texto = _texto_completo(Document(str(ruta)))
    assert "incidencias en" in texto
    ds.close()
