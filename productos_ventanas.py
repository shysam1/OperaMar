"""
Productos (cálculos + paneles) del tablero de ventanas operacionales.

Cada producto declara qué variables del Dataset necesita, cómo prepara los
datos para dibujar y cómo se renderiza. El pipeline inspecciona el Dataset y,
mediante evaluar(), decide qué productos puede generar. Los insumos estadísticos
provienen de ventanas.estadisticas_operatividad() — no se recalcula operatividad
en las figuras.

Estructura de un producto:
    nombre      -> texto descriptivo
    requiere    -> variables necesarias en ds.data_vars
    aplicable   -> opcional, función (ctx) -> bool
    motivo_inaplicable -> texto si aplicable() es False
    calcular    -> función ctx -> dict de resultados
    dibujar     -> función (ax, resultados) -> None
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter

import ventanas
from ventanas import UMBRAL_FALTANTE_PCT

VERDE = "#2da44e"
ROJO = "#cf222e"
AZUL = "#1f6feb"
NARANJA = "#bf8700"

_MESES = ("Ene", "Feb", "Mar", "Abr", "May", "Jun",
          "Jul", "Ago", "Sep", "Oct", "Nov", "Dic")

# Rango de Hs para la curva de sensibilidad (m).
_HS_SENSIBILIDAD = np.arange(0.5, 4.05, 0.25)


@FuncFormatter
def _formato_fecha_es(x, _pos):
    """Ticks de fecha con meses en español (el locale del SO no es confiable)."""
    d = mdates.num2date(x)
    etiqueta = _MESES[d.month - 1]
    return f"{etiqueta}\n{d.year}" if d.month == 1 else etiqueta


def _ultimo_anio_completo(t_local):
    """Último año calendario con los 12 meses presentes en la serie."""
    t = pd.DatetimeIndex(t_local)
    presentes = set(zip(t.year, t.month))
    for anio in sorted(t.year.unique(), reverse=True):
        if all((anio, m) in presentes for m in range(1, 13)):
            return int(anio)
    return int(t.year[-1])


# --- 1. Heatmap operatividad mes×año ---------------------------------------
def _calc_heatmap(ctx):
    stats = ctx["stats"]
    matriz = stats["matriz_util"].copy()
    faltante = stats["matriz_faltante"]
    prom_anual = matriz.mean(axis=1)
    return {
        "matriz": matriz,
        "faltante": faltante,
        "prom_anual": prom_anual,
        "faena": stats["faena"]["nombre"],
    }


def _dib_heatmap(ax, r):
    matriz = r["matriz"]
    datos = matriz.values.astype(float)
    prom = r["prom_anual"].values.reshape(-1, 1)
    bloque = np.hstack([datos, prom])
    n_anios, n_cols = bloque.shape

    cmap = plt.cm.RdYlGn
    norm = mcolors.Normalize(vmin=0, vmax=100)
    im = ax.imshow(bloque, aspect="auto", cmap=cmap, norm=norm, origin="upper")

    etiquetas_x = list(_MESES) + ["Prom."]
    ax.set_xticks(range(n_cols))
    ax.set_xticklabels(etiquetas_x, rotation=45, ha="right")
    ax.set_yticks(range(n_anios))
    ax.set_yticklabels(matriz.index.astype(int))

    falt = r["faltante"]
    for i in range(matriz.shape[0]):
        for j in range(matriz.shape[1]):
            val = matriz.iloc[i, j]
            if pd.isna(val):
                texto = "—"
            else:
                marcas = ""
                if not pd.isna(falt.iloc[i, j]) and falt.iloc[i, j] > UMBRAL_FALTANTE_PCT:
                    marcas = "*"
                texto = f"{val:.0f}{marcas}"
            ax.text(j, i, texto, ha="center", va="center", fontsize=7,
                    color="black" if (pd.isna(val) or val > 50) else "white")
        p = r["prom_anual"].iloc[i]
        if not pd.isna(p):
            ax.text(n_cols - 1, i, f"{p:.0f}", ha="center", va="center",
                    fontsize=7, color="black" if p > 50 else "white")

    ax.set_title(f"Operatividad útil mes×año — {r['faena']}")
    ax.set_xlabel("Mes")
    ax.set_ylabel("Año")
    cbar = ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label("Operatividad útil [%]")


# --- 2. Climatología mensual -----------------------------------------------
def _calc_clima(ctx):
    clima = ctx["stats"]["clima_mensual"]
    return {
        "mes": clima.index.values,
        "media": clima["util_media"].values,
        "p10": clima["util_p10"].values,
        "p90": clima["util_p90"].values,
        "faena": ctx["stats"]["faena"]["nombre"],
    }


def _dib_clima(ax, r):
    x = r["mes"]
    ax.bar(x, r["media"], color=AZUL, alpha=0.85, label="Media", zorder=2)
    ax.fill_between(x, r["p10"], r["p90"], color=NARANJA, alpha=0.35,
                    label="P10–P90 interanual", zorder=3)
    ax.set_title(f"Climatología mensual de operatividad útil — {r['faena']}")
    ax.set_xlabel("Mes")
    ax.set_ylabel("Operatividad útil [%]")
    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(_MESES, rotation=45, ha="right")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="y")


# --- 3. Distribución de duración de ventanas -------------------------------
def _aplicable_duracion(ctx):
    validas = ctx["stats"]["ventanas"]
    validas = validas[validas["valida"]] if not validas.empty else validas
    return not validas.empty


def _calc_duracion(ctx):
    validas = ctx["stats"]["ventanas"]
    validas = validas[validas["valida"]]
    return {
        "duraciones": validas["duracion_h"].values,
        "duracion_min_h": ctx["faena"].duracion_min_h,
        "faena": ctx["stats"]["faena"]["nombre"],
    }


def _dib_duracion(ax, r):
    dur = r["duraciones"]
    bins = max(8, min(30, int(np.sqrt(dur.size)) + 1))
    conteo, bordes, _ = ax.hist(dur, bins=bins, color=AZUL, alpha=0.75,
                                edgecolor="white", linewidth=0.4, label="Frecuencia")
    ax.axvline(r["duracion_min_h"], color=NARANJA, ls="--", lw=1.5,
               label=f"Mínimo faena ({r['duracion_min_h']:.0f} h)")

    ax2 = ax.twinx()
    ordenado = np.sort(dur)
    acum = np.arange(1, ordenado.size + 1) / ordenado.size * 100
    ax2.plot(ordenado, acum, color=ROJO, lw=1.5, label="Acumulada")
    ax2.set_ylabel("Frecuencia acumulada [%]")
    ax2.set_ylim(0, 100)

    ax.set_title(f"Distribución de duración de ventanas — {r['faena']}")
    ax.set_xlabel("Duración [h]")
    ax.set_ylabel("N° de ventanas")
    lineas1, etiquetas1 = ax.get_legend_handles_labels()
    lineas2, etiquetas2 = ax2.get_legend_handles_labels()
    ax.legend(lineas1 + lineas2, etiquetas1 + etiquetas2, fontsize=7, loc="center right")
    ax.grid(alpha=0.3, axis="y")


# --- 4. Espera entre ventanas ----------------------------------------------
def _aplicable_espera(ctx):
    return not ctx["stats"]["esperas"].empty


def _calc_espera(ctx):
    esperas = ctx["stats"]["esperas"]
    por_mes = [esperas[esperas.index.month == m].values for m in range(1, 13)]
    return {
        "por_mes": por_mes,
        "faena": ctx["stats"]["faena"]["nombre"],
    }


def _dib_espera(ax, r):
    datos = [v for v in r["por_mes"] if v.size > 0]
    posiciones = [m for m, v in enumerate(r["por_mes"], start=1) if v.size > 0]
    if datos:
        ax.boxplot(datos, positions=posiciones, widths=0.6,
                   patch_artist=True,
                   boxprops={"facecolor": AZUL, "alpha": 0.6},
                   medianprops={"color": ROJO, "linewidth": 1.5})
    ax.set_title(f"Espera entre ventanas válidas — {r['faena']}")
    ax.set_xlabel("Mes de inicio de la espera")
    ax.set_ylabel("Espera [h]")
    ax.set_xticks(range(1, 13))
    ax.set_xticklabels(_MESES, rotation=45, ha="right")
    ax.grid(alpha=0.3, axis="y")


# --- 5. Serie anual marcada ------------------------------------------------
def _calc_serie_anual(ctx):
    stats = ctx["stats"]
    ds = ctx["ds"]
    anio = ctx.get("anio") or _ultimo_anio_completo(stats["t_local"])
    t_local = stats["t_local"]
    mascara = stats["mascara_operable"]
    seleccion = np.asarray(t_local.year) == anio

    hs = ds["Hs"].values[seleccion]
    t_sel = t_local[seleccion]
    m_sel = mascara[seleccion]
    tiene_viento = "Vel_v" in ds or ("u10" in ds and "v10" in ds)
    vel = None
    if tiene_viento:
        if "Vel_v" not in ds:
            ds_v = ventanas.agregar_viento_derivado(ds)
            vel = ds_v["Vel_v"].values[seleccion]
        else:
            vel = ds["Vel_v"].values[seleccion]

    faena = ctx["faena"]
    return {
        "t": t_sel,
        "hs": hs,
        "vel": vel,
        "mascara": m_sel,
        "anio": anio,
        "hs_max": faena.hs_max,
        "viento_max": faena.viento_max,
        "faena": stats["faena"]["nombre"],
    }


def _fondo_operable(ax, t, mascara):
    """Sombrea intervalos operables (verde) y no operables (rojo)."""
    if t.size == 0:
        return
    cambios = np.where(np.diff(mascara.astype(int)) != 0)[0] + 1
    cortes = np.concatenate(([0], cambios, [t.size]))
    for i in range(len(cortes) - 1):
        i0, i1 = cortes[i], cortes[i + 1]
        color = VERDE if mascara[i0] else ROJO
        ax.axvspan(t[i0], t[min(i1, t.size - 1)], color=color, alpha=0.12, lw=0)


def _dib_serie_anual(ax, r):
    t, hs, m = r["t"], r["hs"], r["mascara"]
    _fondo_operable(ax, t, m)
    ax.plot(t, hs, color=AZUL, lw=0.6, label="Hs")
    ax.axhline(r["hs_max"], color=NARANJA, ls="--", lw=1,
               label=f"Hs máx = {r['hs_max']:.1f} m")
    ax.set_ylabel("Hs [m]")
    ax.set_title(f"Serie {r['anio']} — {r['faena']}")
    ax.grid(alpha=0.3)

    if r["vel"] is not None:
        ax2 = ax.twinx()
        ax2.plot(t, r["vel"], color="#6e7781", lw=0.6, alpha=0.85, label="Vel_v")
        if r["viento_max"] is not None:
            ax2.axhline(r["viento_max"], color=ROJO, ls=":", lw=1,
                        label=f"Viento máx = {r['viento_max']:.0f} m/s")
        ax2.set_ylabel("Vel_v [m/s]")
        lineas1, et1 = ax.get_legend_handles_labels()
        lineas2, et2 = ax2.get_legend_handles_labels()
        ax.legend(lineas1 + lineas2, et1 + et2, fontsize=7, loc="upper right")
    else:
        ax.legend(fontsize=7, loc="upper right")

    ax.set_xlabel("Fecha (hora local)")
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
    ax.xaxis.set_major_formatter(_formato_fecha_es)


# --- 6. Sensibilidad al umbral Hs ------------------------------------------
def _aplicable_sensibilidad(ctx):
    meses = set(pd.DatetimeIndex(ctx["stats"]["t_local"]).month)
    return bool(meses & {12, 1, 2}) and bool(meses & {6, 7, 8})


def _calc_sensibilidad(ctx):
    ds, faena = ctx["ds"], ctx["faena"]
    verano = ventanas.sensibilidad_hs(ds, faena, _HS_SENSIBILIDAD, meses=(12, 1, 2))
    invierno = ventanas.sensibilidad_hs(ds, faena, _HS_SENSIBILIDAD, meses=(6, 7, 8))
    return {
        "hs": [p["hs_max"] for p in verano],
        "verano": [p["operatividad_pct"] for p in verano],
        "invierno": [p["operatividad_pct"] for p in invierno],
        "hs_ref": faena.hs_max,
        "faena": ctx["stats"]["faena"]["nombre"],
    }


def _dib_sensibilidad(ax, r):
    ax.plot(r["hs"], r["verano"], "o-", color=NARANJA, ms=4, lw=1.5,
            label="Verano (DEF)")
    ax.plot(r["hs"], r["invierno"], "s-", color=AZUL, ms=4, lw=1.5,
            label="Invierno (JJA)")
    ax.axvline(r["hs_ref"], color="#6e7781", ls="--", lw=1,
               label=f"Hs máx faena = {r['hs_ref']:.1f} m")
    ax.set_title(f"Sensibilidad a Hs máx — {r['faena']}")
    ax.set_xlabel("Hs máx [m]")
    ax.set_ylabel("Operatividad bruta [%]")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)


# --- 7. Diagnóstico de restricciones ----------------------------------------
_ETIQUETAS_CRITERIO = {
    "Hs": "Hs",
    "Tp": "Tp",
    "Dir": "Dirección",
    "viento": "Viento",
    "noche": "Horario nocturno",
}


def _calc_diagnostico(ctx):
    diag = ctx["stats"]["diagnostico"]
    n = ctx["stats"]["n_pasos"]
    criterios = diag.get("criterios", {})
    omitidos = set(diag.get("criterios_omitidos", []))
    etiquetas, valores = [], []
    for clave, etiqueta in _ETIQUETAS_CRITERIO.items():
        if clave in omitidos:
            continue
        if clave not in criterios:
            continue
        etiquetas.append(etiqueta)
        valores.append(100.0 * criterios[clave] / n)
    return {
        "etiquetas": etiquetas,
        "porcentajes": valores,
        "faena": ctx["stats"]["faena"]["nombre"],
    }


def _dib_diagnostico(ax, r):
    if not r["etiquetas"]:
        ax.text(0.5, 0.5, "Sin horas bloqueadas por criterios",
                ha="center", va="center", transform=ax.transAxes)
        ax.set_axis_off()
        return
    y = np.arange(len(r["etiquetas"]))
    ax.barh(y, r["porcentajes"], color=ROJO, alpha=0.75)
    ax.set_yticks(y)
    ax.set_yticklabels(r["etiquetas"])
    ax.set_xlabel("% del total de horas bloqueadas por criterio")
    ax.set_title(f"Diagnóstico de restricciones — {r['faena']}")
    ax.grid(alpha=0.3, axis="x")
    for i, pct in enumerate(r["porcentajes"]):
        ax.text(pct + 0.3, i, f"{pct:.1f}%", va="center", fontsize=8)


# Registro central. El orden define el orden en el tablero multipanel.
PRODUCTOS = [
    {"nombre": "Heatmap operatividad mes×año", "requiere": ["Hs"],
     "calcular": _calc_heatmap, "dibujar": _dib_heatmap},
    {"nombre": "Climatología mensual", "requiere": ["Hs"],
     "calcular": _calc_clima, "dibujar": _dib_clima},
    {"nombre": "Distribución de duración de ventanas", "requiere": ["Hs"],
     "aplicable": _aplicable_duracion,
     "motivo_inaplicable": "no hay ventanas válidas en la serie",
     "calcular": _calc_duracion, "dibujar": _dib_duracion},
    {"nombre": "Espera entre ventanas", "requiere": ["Hs"],
     "aplicable": _aplicable_espera,
     "motivo_inaplicable": "menos de dos ventanas válidas (sin esperas)",
     "calcular": _calc_espera, "dibujar": _dib_espera},
    {"nombre": "Serie anual marcada", "requiere": ["Hs"],
     "calcular": _calc_serie_anual, "dibujar": _dib_serie_anual},
    {"nombre": "Sensibilidad al umbral Hs", "requiere": ["Hs"],
     "aplicable": _aplicable_sensibilidad,
     "motivo_inaplicable": "la serie no cubre verano (DEF) e invierno (JJA)",
     "calcular": _calc_sensibilidad, "dibujar": _dib_sensibilidad},
    {"nombre": "Diagnóstico de restricciones", "requiere": ["Hs"],
     "calcular": _calc_diagnostico, "dibujar": _dib_diagnostico},
]


def evaluar(ds, faena, stats=None, anio=None):
    """
    Inspecciona el Dataset y devuelve, por cada producto, si está disponible.

    stats: resultado de ventanas.estadisticas_operatividad(); si es None se
    calcula aquí (una sola vez para todo el tablero).
    """
    if stats is None:
        stats = ventanas.estadisticas_operatividad(ds, faena)
    ctx = {"ds": ds, "faena": faena, "stats": stats, "anio": anio}

    informe = []
    for p in PRODUCTOS:
        faltan = [v for v in p["requiere"] if v not in ds.data_vars]
        aplicable_fn = p.get("aplicable")
        motivo = p.get("motivo_inaplicable", "datos insuficientes")
        if not faltan and aplicable_fn is not None and not aplicable_fn(ctx):
            faltan = [motivo]
        disponible = (not faltan) and (p.get("calcular") is not None)
        resultado = None
        if disponible:
            try:
                resultado = p["calcular"](ctx)
            except (ValueError, ZeroDivisionError, FloatingPointError):
                disponible = False
                faltan = [motivo]
        informe.append({
            "nombre": p["nombre"],
            "disponible": disponible,
            "faltan": faltan,
            "dibujar": p["dibujar"],
            "resultado": resultado,
        })
    return informe
