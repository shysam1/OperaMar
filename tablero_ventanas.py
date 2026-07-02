"""
Orquestador del tablero de ventanas operacionales.

Punto de entrada del pipeline de figuras. Recibe un Dataset y una Faena,
calcula estadísticas de operatividad una sola vez, evalúa qué productos puede
generar y arma un PNG multipanel más un PNG por cada figura disponible.

Uso directo:
    python tablero_ventanas.py ruta\\era5_serie.nc --faena dragado
Uso como función:
    from tablero_ventanas import generar_tablero
    generar_tablero("era5_serie.nc", faena)
"""

from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import io_oleaje
import rutas
import ventanas
import productos_ventanas
from faenas import CATALOGO, Faena, desde_dict


_DPI_INDIVIDUAL = 160
_DPI_MULTIPANEL = 200

# Alias cortos para elegir faena desde CLI.
_ALIAS_FAENA = {
    "dragado": 0,
    "retro": 1,
    "grua": 2,
    "buceo": 3,
    "tremie": 4,
    "tuberia": 5,
}


def _faena_por_nombre(nombre):
    """Busca una faena del catálogo por nombre o alias."""
    clave = nombre.strip().lower()
    if clave in _ALIAS_FAENA:
        return CATALOGO[_ALIAS_FAENA[clave]]
    for f in CATALOGO:
        if f.nombre.lower() == clave or clave in f.nombre.lower():
            return f
    raise ValueError(
        f"Faena no encontrada: {nombre!r}. "
        f"Opciones: {', '.join(f.nombre for f in CATALOGO)}")


def _slug(nombre):
    """Nombre de archivo seguro a partir del nombre de la faena."""
    s = re.sub(r"[^\w\s-]", "", nombre.lower())
    return re.sub(r"[\s_]+", "_", s).strip("_") or "faena"


def _destino_salidas(ruta_entrada, faena):
    """Carpeta de salida: salidas/<fuente>/<faena_slug>/."""
    ruta_entrada = Path(ruta_entrada)
    try:
        if ruta_entrada.resolve().is_relative_to(rutas.RAIZ_SALIDAS.resolve()):
            base = ruta_entrada.parent
        else:
            base = rutas.carpeta_salida(ruta_entrada.stem)
    except ValueError:
        base = rutas.carpeta_salida(ruta_entrada.stem)
    destino = base / _slug(faena.nombre)
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def _nombres_archivo():
    """Mapeo producto → stem de archivo PNG individual."""
    return {
        "Heatmap operatividad mes×año": "01_heatmap_operatividad",
        "Climatología mensual": "02_climatologia_mensual",
        "Distribución de duración de ventanas": "03_duracion_ventanas",
        "Espera entre ventanas": "04_espera_ventanas",
        "Serie anual marcada": "05_serie_anual",
        "Sensibilidad al umbral Hs": "06_sensibilidad_hs",
        "Diagnóstico de restricciones": "07_diagnostico_restricciones",
    }


def _construir_multipanel(disponibles, faena, periodo, omitidos=None):
    """Arma la figura multipanel con los productos disponibles."""
    n = len(disponibles)
    cols = 3 if n >= 3 else max(n, 1)
    filas = int(np.ceil(n / cols))
    fig = plt.figure(figsize=(cols * 5.2, filas * 4.2))

    for i, item in enumerate(disponibles):
        ax = fig.add_subplot(filas, cols, i + 1)
        item["dibujar"](ax, item["resultado"])

    t0 = pd.Timestamp(periodo[0]).strftime("%Y-%m")
    t1 = pd.Timestamp(periodo[1]).strftime("%Y-%m")
    fig.suptitle(
        f"OperaMar — {faena.nombre}   ({t0} a {t1}, hora local)",
        fontsize=14, fontweight="bold",
    )
    if omitidos:
        notas = "; ".join(
            f"{it['nombre']}: {', '.join(it.get('faltan') or [])}"
            for it in omitidos[:6])
        if len(omitidos) > 6:
            notas += f" (+{len(omitidos) - 6} más)"
        fig.text(0.5, 0.01, f"Paneles omitidos — {notas}",
                 ha="center", va="bottom", fontsize=8, color="#555")
    fig.tight_layout(rect=[0, 0.04 if omitidos else 0, 1, 0.96])
    return fig


def _guardar_individuales(disponibles, destino):
    """Guarda cada panel como PNG suelto a 160 dpi."""
    stems = _nombres_archivo()
    generados = {}
    for item in disponibles:
        stem = stems.get(item["nombre"], item["nombre"][:30].lower().replace(" ", "_"))
        fig, ax = plt.subplots(figsize=(6.5, 4.5))
        try:
            item["dibujar"](ax, item["resultado"])
            fig.tight_layout()
            ruta = destino / f"{stem}.png"
            fig.savefig(ruta, dpi=_DPI_INDIVIDUAL, bbox_inches="tight")
            generados[item["nombre"]] = ruta
        finally:
            plt.close(fig)
    return generados


def generar_tablero(ruta_entrada, faena=None, ruta_png=None, anio=None,
                    cargar_fn=None):
    """
    Ejecuta el pipeline de figuras y devuelve dict con rutas generadas.

    faena: instancia Faena, dict serializable o nombre/alias del catálogo.
    """
    ruta_entrada = Path(ruta_entrada)
    if faena is None:
        faena = CATALOGO[0]
    elif isinstance(faena, dict):
        faena = desde_dict(faena)
    elif isinstance(faena, str):
        faena = _faena_por_nombre(faena)

    cargar = cargar_fn or io_oleaje.cargar
    ds = cargar(ruta_entrada)
    try:
        stats = ventanas.estadisticas_operatividad(ds, faena)
        informe = productos_ventanas.evaluar(ds, faena, stats=stats, anio=anio)
        disponibles = [it for it in informe if it["disponible"]]
        omitidos = [it for it in informe if not it["disponible"]]

        if not disponibles:
            raise ValueError(
                "No se pudo generar ningún panel: el archivo no tiene datos "
                "suficientes para la faena indicada.")

        destino = _destino_salidas(ruta_entrada, faena)
        pngs = _guardar_individuales(disponibles, destino)

        fig = _construir_multipanel(
            disponibles, faena, stats["periodo"], omitidos=omitidos or None)
        ruta_multipanel = Path(ruta_png) if ruta_png else (
            destino / f"tablero_{_slug(faena.nombre)}.png")
        fig.savefig(ruta_multipanel, dpi=_DPI_MULTIPANEL, bbox_inches="tight")
        plt.close(fig)

        return {
            "multipanel": ruta_multipanel,
            "individuales": pngs,
            "destino": destino,
            "disponibles": [it["nombre"] for it in disponibles],
            "omitidos": omitidos,
            "kpi": stats["kpi"],
        }
    finally:
        ds.close()


if __name__ == "__main__":
    import argparse

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(
        description="Genera tablero de ventanas operacionales desde serie ERA5/oleaje.")
    ap.add_argument("entrada", type=Path,
                    help="Archivo .nc (o .mat/.csv) con serie temporal")
    ap.add_argument("--faena", default="dragado",
                    help="Nombre o alias de faena del catálogo (default: dragado)")
    ap.add_argument("--anio", type=int, default=None,
                    help="Año para la serie anual marcada (default: último completo)")
    args = ap.parse_args()

    res = generar_tablero(args.entrada, faena=args.faena, anio=args.anio)
    print(f"Multipanel: {res['multipanel']}")
    print(f"Paneles generados ({len(res['individuales'])}):")
    for nombre, ruta in res["individuales"].items():
        print(f"  {nombre}: {ruta}")
    if res["omitidos"]:
        print("Omitidos:")
        for it in res["omitidos"]:
            print(f"  {it['nombre']}: {', '.join(it['faltan'])}")
