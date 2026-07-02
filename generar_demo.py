"""
Genera la demo de portafolio OperaMar (F5).

Punto de referencia: Coronel / Bahía de San Vicente (-36.97, -73.16).
Faenas: dragado TSHD y buceo diurno.
Entregables por faena: tablero PNG, Excel, CSV e informe Word.

Si existe el caché ERA5 de 40 años (1985-2024) en salidas/, lo usa.
Si no, recurre a la serie corta del Tablero Oleaje (demo provisional).
"""

from __future__ import annotations

import sys
from pathlib import Path

import io_era5
import io_oleaje
import validacion
import ventanas
from export_excel import exportar_csv, exportar_excel
from faenas import CATALOGO
from informe_operamar import generar_informe
from tablero_ventanas import _nombres_archivo, _slug, generar_tablero

DEMO_LAT = -36.97
DEMO_LON = -73.16
DEMO_INICIO = "1985-01-01"
DEMO_FIN = "2024-12-31"
PROYECTO = "Bahía de San Vicente / Coronel"
AUTOR = "Javier Tarrazón"
FAENAS = (CATALOGO[0], CATALOGO[3])  # Dragado TSHD, Buceo diurno

TABLERO_ERA5_CORTO = Path(
    r"C:\Users\123ja\OneDrive\Escritorio\Proyectos"
    r"\Herramientas computacionales\Tablero Oleaje"
    r"\salidas\ERA5_-35p58_-72p66_20240728_20250729_serie\era5_serie.nc"
)


def _resolver_entrada() -> tuple[Path, str]:
    """Devuelve (ruta_nc, tipo_demo) con tipo 'completa' o 'provisional'."""
    _, cache_40 = io_era5.ruta_cache_serie(
        DEMO_LAT, DEMO_LON, DEMO_INICIO, DEMO_FIN)
    if io_era5._serie_cache_limpia(cache_40):
        return cache_40, "completa"

    if TABLERO_ERA5_CORTO.is_file():
        return TABLERO_ERA5_CORTO, "provisional"

    raise FileNotFoundError(
        "No hay serie ERA5 para la demo. Opciones:\n"
        f"  1) Descargar 40 años en OperaMar ({DEMO_LAT}, {DEMO_LON}, "
        f"{DEMO_INICIO} → {DEMO_FIN})\n"
        f"  2) Copiar era5_serie.nc del Tablero a:\n     {TABLERO_ERA5_CORTO}"
    )


def _figuras_desde_destino(dest: Path) -> dict[str, Path]:
    figuras = {}
    for nombre, stem in _nombres_archivo().items():
        png = dest / f"{stem}.png"
        if png.is_file():
            figuras[nombre] = png
    return figuras


def generar_demo() -> dict:
    entrada, tipo = _resolver_entrada()
    resultados = {"tipo": tipo, "entrada": str(entrada), "faenas": []}

    print(f"Demo OperaMar ({tipo})")
    print(f"  Entrada: {entrada}")
    print(f"  Proyecto: {PROYECTO}")
    print(f"  Autor: {AUTOR}")
    print()

    for faena in FAENAS:
        print(f"--- {faena.nombre} ---")
        tab = generar_tablero(entrada, faena=faena)
        dest = tab["destino"]
        print(f"  Tablero: {tab['multipanel']}")

        ds = io_oleaje.cargar(entrada)
        try:
            stats = ventanas.estadisticas_operatividad(ds, faena)
            val = validacion.validar(ventanas.agregar_viento_derivado(ds))

            xlsx = dest / "operatividad.xlsx"
            exportar_excel(stats, xlsx)
            print(f"  Excel: {xlsx}")

            csv = dest / "serie_horaria.csv"
            exportar_csv(ds, stats, csv)
            print(f"  CSV: {csv}")

            docx = dest / f"informe_{_slug(faena.nombre)}.docx"
            generar_informe(
                stats, docx,
                figuras=_figuras_desde_destino(dest),
                proyecto=PROYECTO,
                autor=AUTOR,
                punto=(DEMO_LAT, DEMO_LON),
                validacion_items=val,
            )
            print(f"  Informe: {docx}")
        finally:
            ds.close()

        resultados["faenas"].append({
            "nombre": faena.nombre,
            "destino": str(dest),
            "kpi": tab["kpi"],
        })
        print()

    if tipo == "provisional":
        print("NOTA: demo provisional con serie corta (~1 año).")
        print("Regenerar con 40 años cuando exista el caché:")
        print("  python generar_demo.py")
        print(f"  (esperado: {io_era5.ruta_cache_serie(DEMO_LAT, DEMO_LON, DEMO_INICIO, DEMO_FIN)[1]})")

    return resultados


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    generar_demo()
