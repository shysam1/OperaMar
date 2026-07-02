"""
Lógica de negocio de la GUI web de OperaMar (sin GUI).

Funciones puras / IO reutilizadas por api_web.py.
Copiado del Tablero Oleaje (commit c28af27) y podado: sin SWAN, sin mallas,
sin batimetría, sin espectro 2D. Los endpoints de faenas/ventanas se agregan
en la fase F4 del PLAN.md.
"""

import base64
import io
from contextlib import redirect_stdout
from pathlib import Path

import borde_oleaje
import config
import io_era5
import io_oleaje
import productos
import rutas
import seguridad
import sistema
import tablero_oleaje
import validacion

_VERSION_APP = "0.1.0"
_MAX_RECIENTES = 12


def _abrir(ruta):
    try:
        sistema.abrir_archivo(ruta)
    except Exception:
        pass


def _imagen_a_base64(ruta, max_bytes=8_000_000):
    """Lee un PNG/JPG y devuelve data-URL o None si no existe (de previews.py)."""
    p = Path(ruta)
    if not p.is_file() or p.stat().st_size > max_bytes:
        return None
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _validar_era5(lat, lon, inicio, fin):
    lat, lon = io_era5.validar_coord_era5(lat, lon)
    io_era5.validar_rango_fechas(inicio, fin)
    return lat, lon


def _ruta_usuario(ruta, etiqueta="ruta", debe_existir=False):
    """Ruta absoluta confinada al home del usuario o salidas/."""
    return seguridad.confina_usuario(ruta, etiqueta=etiqueta, debe_existir=debe_existir)


def _estado_validacion(r):
    if not r["aplicable"]:
        return "na"
    if r["n_falla"] == 0:
        return "ok"
    return "warn"


def revision_datos(ruta):
    """Carga, valida y evalúa productos. Devuelve dict serializable."""
    lineas = []
    vacio = {
        "ok": False, "reporte": "", "motivo": "",
        "variables": [], "n_pasos": 0,
        "validacion": [], "productos": [], "comparacion": None,
    }
    if not ruta or not str(ruta).strip():
        vacio.update({"reporte": "No se indicó archivo.",
                      "motivo": "Selecciona un archivo de datos."})
        return vacio
    p = None
    try:
        p = _ruta_usuario(ruta, "Archivo", debe_existir=True)
    except ValueError as e:
        vacio.update({"reporte": str(e),
                      "motivo": "Ruta no permitida o inexistente."})
        return vacio
    ds = None
    try:
        ds = io_oleaje.cargar(p)
        variables = list(ds.data_vars)
        n = int(ds.sizes.get("time", 0))
        lineas.append(f"Variables presentes: {', '.join(variables) or '(ninguna)'}")
        lineas.append(f"Pasos de tiempo: {n}\n")
        lineas.append("Validación física:")
        val_items = []
        for r in validacion.validar(ds):
            est = _estado_validacion(r)
            val_items.append({
                "nombre": r["nombre"], "estado": est,
                "detalle": r.get("detalle", ""),
                "n_falla": r.get("n_falla", 0),
                "n_total": r.get("n_total", 0),
            })
            if not r["aplicable"]:
                lineas.append(f"  [n/a] {r['nombre']}: {r['detalle']}")
            elif r["n_falla"] == 0:
                lineas.append(f"  [ok ] {r['nombre']}")
            else:
                lineas.append(
                    f"  [!! ] {r['nombre']}: {r['n_falla']}/{r['n_total']}")
        lineas.append("\nProductos que se podrán generar:")
        hay_producto = False
        prod_items = []
        for it in productos.evaluar(ds):
            motivo = it.get("motivo") or (
                f"faltan: {', '.join(it['faltan'])}" if it.get("faltan") else "")
            prod_items.append({
                "nombre": it["nombre"],
                "disponible": it["disponible"],
                "faltan": it.get("faltan") or [],
                "motivo": motivo,
            })
            if it["disponible"]:
                hay_producto = True
                lineas.append(f"  ✓ {it['nombre']}")
            else:
                lineas.append(f"  ✗ {it['nombre']} ({motivo})")
        return {
            "ok": hay_producto,
            "reporte": "\n".join(lineas),
            "motivo": ("" if hay_producto else
                       "Los datos no permiten generar ningún producto."),
            "variables": variables,
            "n_pasos": n,
            "validacion": val_items,
            "productos": prod_items,
            "comparacion": None,
        }
    except Exception as e:
        lineas.append(f"Error al analizar el archivo:\n{e}")
        return {
            "ok": False,
            "reporte": "\n".join(lineas),
            "motivo": "No se pudieron cargar los datos.",
            "variables": [], "n_pasos": 0,
            "validacion": [], "productos": [], "comparacion": None,
        }
    finally:
        if ds is not None:
            ds.close()


def descargar_era5(lat, lon, inicio, fin, con_viento=True, log_fn=None):
    lat, lon = _validar_era5(lat, lon, inicio, fin)

    def _log(msg):
        if log_fn:
            log_fn(msg)

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        _log(f"Coordenada ({lat:.3f}, {lon:.3f}), rango {inicio} → {fin}.")
        _, nc = io_era5.ruta_cache_serie(lat, lon, inicio, fin)
        if io_era5._serie_cache_limpia(nc):
            _log("Serie ya en caché local; no se pide al CDS.")
        else:
            _log("Solicitando al Copernicus CDS (cola del servidor; "
                 "puede tardar varios minutos)…")
        ds = io_era5.descargar_serie(lat, lon, inicio, fin,
                                     incluir_viento=con_viento, log_fn=_log)
        log = [f"Serie ERA5 descargada: {ds.sizes.get('time', 0)} pasos."]
        ds.close()
    return {"ruta": str(nc), "log": buffer.getvalue() + "\n".join(log)}


def derivar_borde(ruta_serie, modo, tr):
    p = _ruta_usuario(ruta_serie, "Archivo de serie", debe_existir=True)
    ds = io_oleaje.cargar(p)
    try:
        borde = borde_oleaje.condicion_borde(ds, modo, int(tr))
    finally:
        ds.close()
    return {
        "hs": borde.get("hs"),
        "per": borde.get("per"),
        "dir": borde.get("dir"),
        "dd": borde.get("dd", 20.0),
        "descripcion": borde.get("descripcion", ""),
        "ruta_serie": str(p),
    }


def estado_cache_era5_borde(lat, lon, inicio, fin):
    """Indica si ya hay era5_serie.nc parseado para el punto y rango."""
    lat, lon = _validar_era5(lat, lon, inicio, fin)
    _, nc = io_era5.ruta_cache_serie(lat, lon, inicio, fin)
    return {"ruta": str(nc), "en_cache": io_era5._serie_cache_limpia(nc)}


def derivar_borde_era5(lat, lon, inicio, fin, modo, tr):
    """
    Deriva Hs/Tp/Dir de diseño desde la caché ERA5 del punto.
    Lanza ValueError si no hay serie descargada (usar descargar_era5 antes).
    """
    st = estado_cache_era5_borde(lat, lon, inicio, fin)
    if not st["en_cache"]:
        raise ValueError(
            "No hay serie ERA5 en caché para ese punto y rango de fechas.")
    return derivar_borde(st["ruta"], modo, int(tr))


def generar_tablero_oleaje(ruta, abrir=True):
    p = _ruta_usuario(ruta, "Archivo de oleaje", debe_existir=True)
    out = tablero_oleaje.generar_tablero(str(p), cargar_fn=io_oleaje.cargar)
    out = str(out)
    registrar_producto(out, "tablero_oleaje")
    if abrir:
        _abrir(out)
    return out


def comparar_series(ruta_a, ruta_b):
    """Compara Hs de dos series en el periodo común (p. ej. ERA5 vs boya)."""
    pa = _ruta_usuario(ruta_a, "Serie A", debe_existir=True)
    pb = _ruta_usuario(ruta_b, "Serie B", debe_existir=True)
    dsa = dsb = None
    try:
        dsa = io_oleaje.cargar(pa)
        dsb = io_oleaje.cargar(pb)
        if "Hs" not in dsa or "Hs" not in dsb:
            raise ValueError("Ambas series deben incluir la variable Hs.")
        import pandas as pd
        a = dsa[["Hs"]].to_dataframe().reset_index()
        b = dsb[["Hs"]].to_dataframe().reset_index()
        m = pd.merge(a, b, on="time", suffixes=("_a", "_b"))
        if m.empty:
            raise ValueError("No hay pasos temporales en común entre las dos series.")
        diff = m["Hs_a"] - m["Hs_b"]
        return {
            "n": int(len(m)),
            "bias": float(diff.mean()),
            "rmse": float((diff ** 2).mean() ** 0.5),
            "corr": float(m["Hs_a"].corr(m["Hs_b"])) if len(m) > 2 else None,
            "hs_a_media": float(m["Hs_a"].mean()),
            "hs_b_media": float(m["Hs_b"].mean()),
        }
    finally:
        if dsa is not None:
            dsa.close()
        if dsb is not None:
            dsb.close()


def guardar_config_carpeta(clave, ruta):
    config.guardar(clave, str(ruta))


def obtener_config_carpeta(clave, default=""):
    return config.obtener(clave) or default


def guardar_preferencias(prefs):
    """Persiste preferencias de UI (coords ERA5, etc.)."""
    if not isinstance(prefs, dict):
        return
    actuales = config.obtener("preferencias_ui") or {}
    actuales.update(prefs)
    config.guardar("preferencias_ui", actuales)


def obtener_preferencias():
    return config.obtener("preferencias_ui") or {}


def registrar_producto(ruta, tipo):
    """Añade un producto generado al historial reciente."""
    try:
        p = Path(ruta)
        if not p.is_file():
            return
        p = p.resolve()
        recientes = config.obtener("productos_recientes") or []
        recientes = [x for x in recientes if x.get("ruta") != str(p)]
        recientes.insert(0, {
            "ruta": str(p),
            "tipo": tipo,
            "nombre": p.name,
            "carpeta": str(p.parent),
        })
        config.guardar("productos_recientes", recientes[:_MAX_RECIENTES])
    except Exception:
        pass


def listar_recientes():
    recientes = config.obtener("productos_recientes") or []
    out = []
    for item in recientes:
        p = Path(item.get("ruta", ""))
        if not p.is_file():
            continue
        thumb = _imagen_a_base64(p) if p.suffix.lower() == ".png" else None
        out.append({**item, "existe": True, "thumb": thumb})
    return out


def listar_cache_era5():
    """Lista descargas ERA5 bajo salidas/ con tamaño en disco."""
    raiz = rutas.RAIZ_SALIDAS
    if not raiz.is_dir():
        return []
    entradas = []
    for carpeta in sorted(raiz.glob("ERA5_*"), key=lambda p: p.stat().st_mtime, reverse=True):
        if not carpeta.is_dir():
            continue
        nc = carpeta / "era5_serie.nc"
        total = sum(f.stat().st_size for f in carpeta.rglob("*") if f.is_file())
        entradas.append({
            "carpeta": str(carpeta),
            "nombre": carpeta.name,
            "tiene_serie": nc.is_file(),
            "bytes": total,
            "mb": round(total / (1024 * 1024), 1),
        })
    return entradas


def eliminar_cache_era5(carpeta):
    import shutil
    p = _ruta_usuario(carpeta, "Caché ERA5", debe_existir=True)
    if not p.is_dir():
        raise ValueError("No es una carpeta válida.")
    if "ERA5_" not in p.name:
        raise ValueError("Solo se pueden borrar carpetas ERA5_* bajo salidas/.")
    if not p.resolve().is_relative_to(rutas.RAIZ_SALIDAS.resolve()):
        raise ValueError("La carpeta no está bajo salidas/.")
    shutil.rmtree(p)
    return {"ok": True}


def preview_archivo(ruta):
    p = _ruta_usuario(ruta, "Archivo", debe_existir=True)
    if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif"):
        return None
    return _imagen_a_base64(p)


def info_aplicacion():
    import sys
    return {
        "version": _VERSION_APP,
        "python": sys.version.split()[0],
        "salidas": str(rutas.RAIZ_SALIDAS.resolve()),
        "repo": str(Path(__file__).resolve().parent),
    }


def guardar_sesion_wizard(wizard, step, ctx):
    config.guardar("wizard_sesion", {
        "wizard": wizard, "step": step, "ctx": ctx,
    })


def cargar_sesion_wizard():
    return config.obtener("wizard_sesion")


def limpiar_sesion_wizard():
    config.guardar("wizard_sesion", None)


# ---------------------------------------------------------- ventanas (F4 UI)
def listar_faenas():
    """Catálogo de faenas referenciales para la UI."""
    from faenas import listar_catalogo
    return {"faenas": listar_catalogo()}


def revision_datos_ventanas(ruta):
    """
    Revisión de datos para el wizard OperaMar: variables presentes, paso
    temporal, huecos y validación física. No evalúa los productos legacy del
    Tablero (irrelevantes aquí y costosos con series largas).
    """
    import numpy as np
    import ventanas

    vacio = {
        "ok": False, "reporte": "", "motivo": "",
        "variables": [], "n_pasos": 0,
        "validacion": [], "productos": [], "comparacion": None,
    }
    if not ruta or not str(ruta).strip():
        vacio.update({"reporte": "No se indicó archivo.",
                      "motivo": "Selecciona un archivo de datos."})
        return vacio
    try:
        p = _ruta_usuario(ruta, "Archivo", debe_existir=True)
    except ValueError as e:
        vacio.update({"reporte": str(e),
                      "motivo": "Ruta no permitida o inexistente."})
        return vacio

    ds = None
    lineas = []
    try:
        ds = ventanas.agregar_viento_derivado(io_oleaje.cargar(p))
        variables = list(ds.data_vars)
        n = int(ds.sizes.get("time", 0))
        lineas.append(f"Variables presentes: {', '.join(variables) or '(ninguna)'}")
        lineas.append(f"Pasos de tiempo: {n}")
        if n >= 2:
            lineas.append(f"Paso temporal: {ventanas.paso_horas(ds):g} h")
        for v in ("Hs", "Tp", "Dir", "Vel_v"):
            if v in ds:
                pct_nan = float(np.isnan(ds[v].values).mean() * 100.0)
                if pct_nan > 0:
                    lineas.append(f"  {v}: {pct_nan:.1f}% de datos faltantes")
        if "Vel_v" not in ds:
            lineas.append("Sin viento en los datos: los criterios de viento "
                          "de las faenas se omitirán.")
        lineas.append("\nValidación física:")
        val_items = []
        for r in validacion.validar(ds):
            est = _estado_validacion(r)
            val_items.append({
                "nombre": r["nombre"], "estado": est,
                "detalle": r.get("detalle", ""),
                "n_falla": r.get("n_falla", 0),
                "n_total": r.get("n_total", 0),
            })
            if not r["aplicable"]:
                lineas.append(f"  [n/a] {r['nombre']}: {r['detalle']}")
            elif r["n_falla"] == 0:
                lineas.append(f"  [ok ] {r['nombre']}")
            else:
                lineas.append(
                    f"  [!! ] {r['nombre']}: {r['n_falla']}/{r['n_total']}")

        tiene_hs = "Hs" in variables
        ok = tiene_hs and n >= 2
        motivo = ""
        if not tiene_hs:
            motivo = "La serie debe incluir la variable Hs."
        elif n < 2:
            motivo = "La serie necesita al menos 2 pasos de tiempo."
        return {
            "ok": ok,
            "reporte": "\n".join(lineas),
            "motivo": motivo,
            "variables": variables,
            "n_pasos": n,
            "validacion": val_items,
            "productos": [],
            "comparacion": None,
        }
    except Exception as e:
        lineas.append(f"Error al analizar el archivo:\n{e}")
        vacio.update({"reporte": "\n".join(lineas),
                      "motivo": "No se pudieron cargar los datos."})
        return vacio
    finally:
        if ds is not None:
            ds.close()


def _faena_y_stats(ruta, faena_dict):
    """Carga serie + estadísticas para una faena (sin cerrar el Dataset)."""
    from faenas import desde_dict
    import ventanas

    p = _ruta_usuario(ruta, "Archivo de datos", debe_existir=True)
    faena = desde_dict(faena_dict)
    ds = io_oleaje.cargar(p)
    stats = ventanas.estadisticas_operatividad(ds, faena)
    return p, faena, ds, stats


def analizar_faenas(ruta, faenas_list, log_fn=None):
    """
    Ejecuta estadísticas + tablero de figuras por cada faena seleccionada.
    Devuelve KPIs, rutas de PNG y vistas previas en base64.
    """
    from faenas import desde_dict
    import tablero_ventanas

    if not faenas_list:
        raise ValueError("Selecciona al menos una faena.")
    p = _ruta_usuario(ruta, "Archivo de datos", debe_existir=True)
    resultados = {}
    total = len(faenas_list)
    for i, raw in enumerate(faenas_list):
        faena = desde_dict(raw) if isinstance(raw, dict) else raw
        # Nombres únicos: dos faenas con igual nombre se sufijan para no
        # sobrescribir resultados (afecta también a la carpeta de salidas).
        base, k = faena.nombre, 1
        while faena.nombre in resultados:
            k += 1
            faena.nombre = f"{base} ({k})"
        if log_fn:
            log_fn(f"Analizando faena {i + 1}/{total}: {faena.nombre}")
        tab = tablero_ventanas.generar_tablero(str(p), faena=faena)
        previews = {}
        mp = _imagen_a_base64(tab["multipanel"])
        if mp:
            previews["multipanel"] = mp
        individuales = {}
        for nombre, ruta_png in tab["individuales"].items():
            ruta_png = str(ruta_png)
            individuales[nombre] = ruta_png
            prev = _imagen_a_base64(ruta_png)
            if prev:
                previews[nombre] = prev
        resultados[faena.nombre] = {
            "faena": faena.a_dict(),
            "kpi": tab["kpi"],
            "destino": str(tab["destino"]),
            "multipanel": str(tab["multipanel"]),
            "individuales": individuales,
            "previews": previews,
            "disponibles": tab.get("disponibles", []),
        }
    return {"ruta_datos": str(p), "resultados": resultados}


def exportar_excel_ventanas(ruta, faena_dict, ruta_salida=None):
    """Libro xlsx de operatividad para una faena."""
    import export_excel
    import tablero_ventanas

    p, faena, ds, stats = _faena_y_stats(ruta, faena_dict)
    try:
        dest = (_ruta_usuario(ruta_salida, "Ruta de salida") if ruta_salida else
                tablero_ventanas._destino_salidas(p, faena) / "operatividad.xlsx")
        export_excel.exportar_excel(stats, dest)
        registrar_producto(str(dest), "excel_operamar")
        return {"ruta": str(dest)}
    finally:
        ds.close()


def exportar_csv_serie(ruta, faena_dict, ruta_salida=None):
    """CSV horario con flag operable."""
    import export_excel
    import tablero_ventanas

    p, faena, ds, stats = _faena_y_stats(ruta, faena_dict)
    try:
        dest = (_ruta_usuario(ruta_salida, "Ruta de salida") if ruta_salida else
                tablero_ventanas._destino_salidas(p, faena) / "serie_horaria.csv")
        export_excel.exportar_csv(ds, stats, dest)
        return {"ruta": str(dest)}
    finally:
        ds.close()


def exportar_informe_ventanas(ruta, faena_dict, proyecto="", autor="",
                                ruta_salida=None):
    """Informe .docx con figuras ya generadas en la carpeta de la faena."""
    from informe_operamar import generar_informe
    import tablero_ventanas
    import ventanas

    p, faena, ds, stats = _faena_y_stats(ruta, faena_dict)
    try:
        dest = tablero_ventanas._destino_salidas(p, faena)
        figuras = {}
        for nombre, stem in tablero_ventanas._nombres_archivo().items():
            png = dest / f"{stem}.png"
            if png.is_file():
                figuras[nombre] = png
        slug = tablero_ventanas._slug(faena.nombre)
        out = (_ruta_usuario(ruta_salida, "Ruta de salida") if ruta_salida
               else dest / f"informe_{slug}.docx")
        # Validar con el viento derivado para que el chequeo de Vel_v aplique
        # (mismo criterio que el CLI de informe_operamar).
        val = validacion.validar(ventanas.agregar_viento_derivado(ds))
        ruta_doc = generar_informe(
            stats, out, figuras=figuras,
            proyecto=proyecto or "", autor=autor or "",
            validacion_items=val,
        )
        registrar_producto(str(ruta_doc), "informe_operamar")
        return {"ruta": str(ruta_doc)}
    finally:
        ds.close()
