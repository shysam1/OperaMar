"""
Descarga de oleaje y viento por coordenada desde ERA5 (Copernicus CDS).

Producto: serie temporal de parámetros integrados (Hs/Tp/Dir + viento u10/v10)
devuelta como Dataset de xarray compatible con el resto del pipeline.

La parte de red (cdsapi) está separada de los parsers, que son funciones puras
sobre archivos .nc y se testean sin conexión.

Copiado del Tablero Oleaje (commit c28af27) y podado: sin espectro 2D.
"""

import shutil
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import xarray as xr

import rutas

_CDS_URL_DEFAULT = "https://cds.climate.copernicus.eu/api"


def ruta_cdsapirc():
    """Ruta del archivo de credenciales CDS en el perfil del usuario."""
    return Path.home() / ".cdsapirc"


def _parsear_cdsapirc(texto):
    """Lee url/key del formato plano que usa cdsapi."""
    url = None
    key = None
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        if ":" not in linea:
            continue
        nombre, valor = linea.split(":", 1)
        nombre = nombre.strip().lower()
        valor = valor.strip().strip("'\"")
        if nombre == "url":
            url = valor
        elif nombre == "key":
            key = valor
    return url, key


def leer_credenciales_cds():
    """Devuelve {'url', 'key'} o None si no hay archivo legible."""
    ruta = ruta_cdsapirc()
    if not ruta.is_file():
        return None
    try:
        url, key = _parsear_cdsapirc(ruta.read_text(encoding="utf-8"))
    except OSError:
        return None
    if not key:
        return None
    return {"url": url or _CDS_URL_DEFAULT, "key": key}


def enmascarar_clave_cds(key):
    """Muestra UID y solo los últimos caracteres de la API key."""
    if not key:
        return ""
    if ":" not in key:
        return "****"
    uid, secreto = key.split(":", 1)
    if len(secreto) <= 4:
        return f"{uid}:****"
    return f"{uid}:…{secreto[-4:]}"


def estado_credenciales_cds():
    """Estado para la UI (sin exponer la clave completa)."""
    cred = leer_credenciales_cds()
    ruta = ruta_cdsapirc()
    if not cred:
        return {
            "configurado": False,
            "ruta": str(ruta),
            "url": _CDS_URL_DEFAULT,
            "key_enmascarada": "",
            "uid": "",
        }
    uid = cred["key"].split(":", 1)[0] if ":" in cred["key"] else ""
    return {
        "configurado": True,
        "ruta": str(ruta),
        "url": cred["url"],
        "key_enmascarada": enmascarar_clave_cds(cred["key"]),
        "uid": uid,
    }


def _validar_formato_clave_cds(key):
    key = (key or "").strip()
    if not key or ":" not in key:
        raise ValueError(
            "La clave debe tener formato UID:API-KEY (cópiala desde tu perfil CDS).")
    uid, api = key.split(":", 1)
    uid = uid.strip()
    api = api.strip()
    if not uid.isdigit() or not api:
        raise ValueError(
            "La clave debe ser UID:API-KEY, con UID numérico y la API key del perfil.")
    return uid, api


def _normalizar_url_cds(url):
    from seguridad import validar_url_cds
    url = (url or _CDS_URL_DEFAULT).strip()
    if not url:
        url = _CDS_URL_DEFAULT
    return validar_url_cds(url)


def guardar_credenciales_cds(url, key=None):
    """
    Escribe ~/.cdsapirc. Si key es None o vacío y ya hay credenciales, conserva
    la clave anterior (útil al cambiar solo la URL).
    """
    url = _normalizar_url_cds(url)
    prev = leer_credenciales_cds()
    key_nueva = (key or "").strip()
    if key_nueva:
        uid, api = _validar_formato_clave_cds(key_nueva)
        key_final = f"{uid}:{api}"
    elif prev:
        key_final = prev["key"]
    else:
        raise ValueError("Indica la clave UID:API-KEY de tu cuenta CDS.")

    contenido = f"url: {url}\nkey: {key_final}\n"
    destino = ruta_cdsapirc()
    destino.write_text(contenido, encoding="utf-8")
    try:
        destino.chmod(0o600)
    except OSError:
        pass
    return {
        "mensaje": "Credenciales guardadas.",
        **estado_credenciales_cds(),
    }


def probar_credenciales_cds(url=None, key=None, *, timeout=25):
    """
    Comprueba formato y que el CDS acepte la clave (GET /v2/tasks, sin descarga).
    Si url/key son None, usa el archivo ~/.cdsapirc.
    """
    prev = leer_credenciales_cds()
    url_final = _normalizar_url_cds(url or (prev or {}).get("url"))
    key_raw = (key or "").strip() or (prev or {}).get("key")
    if not key_raw:
        raise ValueError("Indica la clave UID:API-KEY para probar la conexión.")
    uid, api = _validar_formato_clave_cds(key_raw)
    key_final = f"{uid}:{api}"
    endpoint = f"{url_final}/v2/tasks?limit=1"
    req = urllib.request.Request(
        endpoint,
        headers={"PRIVATE-TOKEN": key_final},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if 200 <= resp.status < 300:
                return {"mensaje": "El CDS aceptó tus credenciales."}
            raise ValueError(f"Respuesta inesperada del CDS ({resp.status}).")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError(
                "El CDS rechazó la clave. Revisa UID:API-KEY y que aceptaste "
                "los términos del dataset ERA5 en tu cuenta."
            ) from exc
        raise ValueError(
            f"Error del CDS al probar la conexión ({exc.code})."
        ) from exc
    except urllib.error.URLError as exc:
        raise ValueError(
            f"No se pudo contactar al CDS: {exc.reason}"
        ) from exc


def _cliente():
    """
    Devuelve un cdsapi.Client. Si faltan las credenciales ~/.cdsapirc, lanza un
    RuntimeError con el paso a paso para configurarlas (no intenta descargar).
    """
    hogar = ruta_cdsapirc()
    if not leer_credenciales_cds():
        raise RuntimeError(
            "Faltan credenciales del Copernicus CDS.\n"
            "1) Crea una cuenta gratis en https://cds.climate.copernicus.eu\n"
            "2) Acepta los términos del dataset ERA5 en tu perfil.\n"
            "3) En la app: barra lateral → «Credenciales ERA5», o crea el archivo:\n"
            f"     {hogar}\n"
            "     url: https://cds.climate.copernicus.eu/api\n"
            "     key: <UID>:<API-KEY>")
    import cdsapi
    return cdsapi.Client()


# Identificador del CDS del producto (descarga por área, tramos mensuales).
_DATASET_SERIE = "reanalysis-era5-single-levels"

# Dataset de serie temporal en un punto (una petición para rangos largos).
_DATASET_TIMESERIES = "reanalysis-era5-single-levels-timeseries"

_VARS_SERIE = ["significant_height_of_combined_wind_waves_and_swell",
               "peak_wave_period", "mean_wave_direction"]
_VARS_TIMESERIES_OLAJE = ["significant_height_of_combined_wind_waves_and_swell",
                          "mean_wave_period", "mean_wave_direction"]
_VARS_VIENTO = ["10m_u_component_of_wind", "10m_v_component_of_wind"]

# El CDS suele rechazar peticiones ERA5 horarias NetCDF muy largas (403 cost limits).
_MAX_DIAS_UNA_PETICION = 31
_MIN_DIAS_SUBDIVISION = 7          # no partir tramos más pequeños que esto
# Peticiones simultáneas al CDS (2 es conservador; >2 suele empeorar la cola).
_MAX_TRAMOS_PARALELO = 2


# ERA5 comienza en 1940; los últimos ~5 días aún no están consolidados.
_ERA5_FECHA_MINIMA = np.datetime64("1940-01-01")


def validar_rango_fechas(inicio, fin):
    """
    Comprueba que inicio/fin sean fechas parseables, fin >= inicio y que el
    rango exista en ERA5 (desde 1940, sin fechas futuras).
    Devuelve (inicio, fin) como cadenas normalizadas.
    """
    s0, s1 = str(inicio).strip(), str(fin).strip()
    if not s0 or not s1:
        raise ValueError("Faltan fechas de inicio/fin.")
    try:
        t0 = np.datetime64(s0)
        t1 = np.datetime64(s1)
    except ValueError:
        raise ValueError(
            "Fechas de inicio/fin no válidas (usa AAAA-MM-DD).") from None
    if np.isnat(t0) or np.isnat(t1):
        raise ValueError("Fechas de inicio/fin no válidas (usa AAAA-MM-DD).")
    if t1 < t0:
        raise ValueError("La fecha fin debe ser igual o posterior a inicio.")
    if t0 < _ERA5_FECHA_MINIMA:
        raise ValueError("ERA5 comienza en 1940: usa un inicio desde 1940-01-01.")
    hoy = np.datetime64("today")
    if t1 > hoy:
        raise ValueError(
            "La fecha fin no puede ser futura (ERA5 publica con unos días "
            "de retraso).")
    return s0, s1


def _dias_rango(inicio, fin):
    """Número de días naturales en [inicio, fin] (ambos inclusive)."""
    s0, s1 = validar_rango_fechas(inicio, fin)
    return int((np.datetime64(s1) - np.datetime64(s0)) / np.timedelta64(1, "D")) + 1


def _particiones_por_dias(inicio, fin, max_dias):
    """Parte [inicio, fin] en bloques consecutivos de hasta `max_dias` días."""
    s0, s1 = validar_rango_fechas(inicio, fin)
    if _dias_rango(s0, s1) <= max_dias:
        return [(s0, s1)]
    partes = []
    cursor = np.datetime64(s0)
    fin_np = np.datetime64(s1)
    while cursor <= fin_np:
        tramo_fin = min(cursor + np.timedelta64(max_dias - 1, "D"), fin_np)
        partes.append((str(cursor)[:10], str(tramo_fin)[:10]))
        cursor = tramo_fin + np.timedelta64(1, "D")
    return partes


def _particiones_descarga(inicio, fin, max_dias=_MAX_DIAS_UNA_PETICION):
    """
    Parte [inicio, fin] en tramos de como máximo `max_dias` días, cortando por
    fin de mes natural cuando el rango es largo (recomendación del CDS).
    """
    s0, s1 = validar_rango_fechas(inicio, fin)
    if _dias_rango(s0, s1) <= max_dias:
        return [(s0, s1)]

    import pandas as pd
    t0, t1 = pd.Timestamp(s0), pd.Timestamp(s1)
    partes = []
    cursor = t0
    while cursor <= t1:
        fin_mes = cursor + pd.offsets.MonthEnd(0)
        tramo_fin = min(fin_mes, t1)
        partes.append((cursor.strftime("%Y-%m-%d"), tramo_fin.strftime("%Y-%m-%d")))
        cursor = tramo_fin + pd.Timedelta(days=1)
    return partes


def _es_error_tamaño_cds(exc):
    msg = str(exc).lower()
    return ("cost limits" in msg or "too large" in msg
            or "request is too large" in msg)


def _ruta_chunk(carpeta, inicio, fin):
    s0, s1 = validar_rango_fechas(inicio, fin)
    d0 = str(np.datetime64(s0))[:10].replace("-", "")
    d1 = str(np.datetime64(s1))[:10].replace("-", "")
    return carpeta / "chunks" / f"tramo_{d0}_{d1}.nc"


def _log_con_rebloqueo(log_fn, lock):
    """Envoltorio thread-safe para mensajes de progreso en descargas paralelas."""
    if not log_fn:
        return None
    def _emitir(mensaje):
        with lock:
            log_fn(mensaje)
    return _emitir


def _descargar_tramos_serie(lat, lon, tramos, incluir_viento, carpeta, log_fn=None):
    """
    Descarga varios tramos; hasta `_MAX_TRAMOS_PARALELO` peticiones CDS a la vez.
    Cada petición usa su propio cliente cdsapi (thread-safe). Devuelve datasets
    en el mismo orden cronológico que `tramos`.
    """
    n = len(tramos)
    if n == 0:
        raise ValueError("No hay tramos para descargar.")
    if n == 1:
        t0, t1 = tramos[0]
        if log_fn:
            log_fn(f"Tramo 1/1: {t0} → {t1}")
        return [_obtener_tramo_serie(
            lat, lon, t0, t1, incluir_viento, carpeta, log_fn)]

    lock = threading.Lock()
    log_seguro = _log_con_rebloqueo(log_fn, lock)
    if log_fn:
        log_fn(f"Descargando hasta {_MAX_TRAMOS_PARALELO} tramos en paralelo…")

    partes = [None] * n

    def _tarea(idx, t0, t1):
        if log_seguro:
            log_seguro(f"Tramo {idx + 1}/{n}: {t0} → {t1}")
        return _obtener_tramo_serie(
            lat, lon, t0, t1, incluir_viento, carpeta, log_seguro)

    with ThreadPoolExecutor(max_workers=_MAX_TRAMOS_PARALELO) as pool:
        fut_a_idx = {
            pool.submit(_tarea, idx, t0, t1): idx
            for idx, (t0, t1) in enumerate(tramos)
        }
        for fut in as_completed(fut_a_idx):
            partes[fut_a_idx[fut]] = fut.result()
    return partes


def _concatenar_series(partes):
    """Une tramos temporales, ordena y elimina instantes duplicados."""
    if not partes:
        raise ValueError("No hay tramos para concatenar.")
    if len(partes) == 1:
        return partes[0]
    ds = xr.concat(partes, dim="time").sortby("time")
    t = ds["time"].values
    _, idx = np.unique(t, return_index=True)
    if len(idx) < t.size:
        ds = ds.isel(time=np.sort(idx))
    return ds


def _obtener_tramo_serie(lat, lon, inicio, fin, incluir_viento, carpeta, log_fn=None):
    """
    Descarga (o reutiliza caché de) un tramo corto; devuelve Dataset en memoria.
    Si el CDS rechaza el tamaño, subdivide el tramo y concatena.
    """
    chunk = _ruta_chunk(carpeta, inicio, fin)
    if _serie_cache_limpia(chunk):
        if log_fn:
            log_fn(f"  Tramo {inicio} → {fin}: caché local.")
        with xr.open_dataset(chunk) as raw:
            return raw.load()

    crudo = chunk.with_name(chunk.stem + "_cruda.nc")
    chunk.parent.mkdir(parents=True, exist_ok=True)
    try:
        try:
            _retrieve_atomico(
                _DATASET_SERIE,
                _peticion_serie(lat, lon, inicio, fin, incluir_viento),
                crudo, log_fn=log_fn)
        except Exception as exc:
            if (_es_error_tamaño_cds(exc)
                    and _dias_rango(inicio, fin) > _MIN_DIAS_SUBDIVISION):
                mitad = max(_MIN_DIAS_SUBDIVISION, _dias_rango(inicio, fin) // 2)
                sub = _particiones_por_dias(inicio, fin, max_dias=mitad)
                if len(sub) > 1:
                    if log_fn:
                        log_fn(f"  CDS rechazó el tramo; subdividiendo en {len(sub)} partes…")
                    return _concatenar_series([
                        _obtener_tramo_serie(lat, lon, a, b, incluir_viento,
                                             carpeta, log_fn)
                        for a, b in sub
                    ])
            raise
        if log_fn:
            log_fn("  Procesando NetCDF del tramo…")
        ds = _parsear_serie_nc(crudo, lat, lon, inicio, fin)
        chunk.parent.mkdir(parents=True, exist_ok=True)
        _escribir_nc_atomico(ds, chunk)
        return ds
    finally:
        if crudo.exists():
            crudo.unlink()


def _rango_fechas(inicio, fin):
    """Listas de años/meses/días/horas (3-horario) que cubren [inicio, fin]."""
    inicio, fin = validar_rango_fechas(inicio, fin)
    fechas = np.arange(np.datetime64(inicio), np.datetime64(fin) + 1,
                       dtype="datetime64[D]")
    anios = sorted({str(f)[0:4] for f in fechas})
    meses = sorted({str(f)[5:7] for f in fechas})
    dias = sorted({str(f)[8:10] for f in fechas})
    horas = [f"{h:02d}:00" for h in range(0, 24, 3)]
    return anios, meses, dias, horas


def _peticion_serie(lat, lon, inicio, fin, incluir_viento=False, delta=1.0):
    """Diccionario de petición CDS para la serie de parámetros integrados.

    delta=1° asegura varias celdas de la grilla de olas (0.5°) cerca de costa,
    para poder elegir un punto marino si el más cercano es tierra (swh NaN).
    """
    anios, meses, dias, horas = _rango_fechas(inicio, fin)
    variables = list(_VARS_SERIE) + (list(_VARS_VIENTO) if incluir_viento else [])
    return {
        "product_type": "reanalysis",
        "variable": variables,
        "year": anios, "month": meses, "day": dias, "time": horas,
        "area": [lat + delta, lon - delta, lat - delta, lon + delta],   # N,W,S,E
        "format": "netcdf",
    }


# Nombres cortos del .nc de ERA5 → variables canónicas del pipeline.
_RENOMBRE_SERIE = {"swh": "Hs", "pp1d": "Tp", "mwd": "Dir",
                   "u10": "u10", "v10": "v10"}
# Timeseries entrega período medio (mwp), no pico (pp1d); se mapea igual a Tp.
_RENOMBRE_TIMESERIES = {"swh": "Hs", "mwp": "Tp", "pp1d": "Tp", "mwd": "Dir",
                        "u10": "u10", "v10": "v10"}

# Relación empírica Tp_peak ≈ 1,1–1,3 · Tm en oleaje tipo JONSWAP (aproximada).
FACTOR_TM_A_TP = 1.2

_ATRIBUTOS = {
    "Hs": {"long_name": "Altura significativa", "units": "m"},
    "Tp": {"long_name": "Período de pico", "units": "s"},
    "Dir": {"long_name": "Dirección media (náutica, procedencia)", "units": "deg"},
}


def _abrir_descarga_cds(ruta):
    """
    Abre una descarga del CDS y devuelve la lista de Datasets que contiene.

    El CDS nuevo entrega un ZIP con un .nc por 'stream' (olas, atmósfera); el
    antiguo, un .nc plano. Devuelve uno o más Datasets ya cargados en memoria,
    sin dejar handles abiertos ni temporales en disco.
    """
    ruta = Path(ruta)
    if zipfile.is_zipfile(ruta):
        tmp = Path(tempfile.mkdtemp())
        try:
            datasets = []
            with zipfile.ZipFile(ruta) as z:
                for nombre in z.namelist():
                    if not nombre.endswith(".nc"):
                        continue
                    destino_m = (tmp / nombre).resolve()
                    tmp_res = tmp.resolve()
                    if not destino_m.is_relative_to(tmp_res):
                        raise ValueError(f"Entrada ZIP sospechosa: {nombre!r}")
                    z.extract(nombre, tmp)
                    with xr.open_dataset(destino_m) as ds:
                        datasets.append(ds.load())
            if not datasets:
                raise ValueError("El ZIP del CDS no contiene ningún .nc.")
            return datasets
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    with xr.open_dataset(ruta) as ds:
        return [ds.load()]


_COORDS_EXTRA = ["latitude", "longitude", "number", "expver"]


def validar_coord_era5(lat, lon):
    """Comprueba lat/lon antes de pedir al CDS. Devuelve (lat, lon) como float."""
    lat = float(lat)
    lon = float(lon)
    if not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Latitud fuera de rango: {lat}")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Longitud fuera de rango: {lon}")
    return lat, lon


def _longitud_para_grilla(lon, longitudes):
    """Alinea la longitud del usuario con la convención del grid ERA5 (0–360 o −180–180)."""
    lon = float(lon)
    lons = np.asarray(longitudes, float)
    if lons.size == 0:
        return lon
    if float(lons.min()) >= 0 and lon < 0:
        return lon % 360.0
    if float(lons.max()) <= 180 and lon >= 180:
        return lon - 360.0
    return lon


def _peticion_timeseries(lat, lon, inicio, fin, incluir_viento=True,
                         solo_viento=False):
    """Petición CDS para serie horaria en un punto (dataset timeseries)."""
    s0, s1 = validar_rango_fechas(inicio, fin)
    lat, lon = validar_coord_era5(lat, lon)
    if solo_viento:
        variables = list(_VARS_VIENTO)
    else:
        variables = list(_VARS_TIMESERIES_OLAJE)
        if incluir_viento:
            variables += list(_VARS_VIENTO)
    return {
        "variable": variables,
        "location": {"latitude": lat, "longitude": lon},
        "date": f"{s0}/{s1}",
        "data_format": "netcdf",
    }


def _seleccionar_punto_valido(parte, lat, lon):
    """
    Selecciona el punto de la grilla más cercano a (lat, lon) con datos útiles.

    En costa el vecino más cercano puede ser tierra (swh=NaN en toda la serie);
    si hay varias celdas en la descarga, se prefiere la marina más próxima.
    """
    if "latitude" not in parte.dims or "longitude" not in parte.dims:
        return parte
    nlat = int(parte.sizes.get("latitude", 1))
    nlon = int(parte.sizes.get("longitude", 1))
    lon_ref = _longitud_para_grilla(lon, parte["longitude"].values)
    if nlat == 1 and nlon == 1:
        return parte.sel(latitude=lat, longitude=lon_ref, method="nearest")

    ref = next((v for v in ("swh", "mwp", "mwd", "u10", "v10")
                if v in parte.data_vars), None)
    if ref is None:
        return parte.sel(latitude=lat, longitude=lon_ref, method="nearest")

    campo = parte[ref]
    tname = "valid_time" if "valid_time" in campo.dims else "time"
    if tname in campo.dims and campo.sizes.get(tname, 0) > 0:
        muestra = campo.isel({tname: 0})
    else:
        muestra = campo
    while muestra.ndim > 2:
        muestra = muestra.isel({muestra.dims[0]: 0})

    lats = np.asarray(parte["latitude"].values, float)
    lons = np.asarray(parte["longitude"].values, float)
    lon_grid = lons.copy()
    if lon_grid.size and float(lon_grid.min()) >= 0 and lon_ref < 0:
        lon_grid = np.where(lon_grid > 180, lon_grid - 360, lon_grid)

    mejor_idx = None
    mejor_d = None
    vals = np.asarray(muestra.values, float)
    for i in range(vals.shape[0] if vals.ndim >= 1 else 1):
        for j in range(vals.shape[1] if vals.ndim >= 2 else 1):
            v = vals[i, j] if vals.ndim >= 2 else vals[i]
            if np.isnan(v):
                continue
            la = lats[i] if lats.ndim else float(lats)
            lo = lon_grid[j] if lon_grid.ndim else float(lon_grid)
            d = (la - lat) ** 2 + (lo - lon_ref) ** 2
            if mejor_d is None or d < mejor_d:
                mejor_d = d
                mejor_idx = (i, j)
    if mejor_idx is not None:
        return parte.isel(latitude=mejor_idx[0], longitude=mejor_idx[1])
    return parte.sel(latitude=lat, longitude=lon_ref, method="nearest")


def _dataset_punto(parte, lat, lon):
    """Reduce un stream CDS a serie 1D en el punto más cercano (si aplica)."""
    if "latitude" in parte.dims and "longitude" in parte.dims:
        return _seleccionar_punto_valido(parte, lat, lon)
    return parte


def _finalizar_serie_parseada(bruto, renombre, lat, lon, inicio=None, fin=None):
    """Renombra variables ERA5 al contrato Hs/Tp/Dir (+ viento) del pipeline."""
    if "valid_time" in bruto.variables:
        bruto = bruto.rename({"valid_time": "time"})
    presentes = {k: v for k, v in renombre.items() if k in bruto.data_vars}
    if "swh" not in presentes:
        raise ValueError("La descarga ERA5 no incluye altura de ola (swh).")
    if "mwd" not in presentes:
        raise ValueError("La descarga ERA5 no incluye dirección de ola (mwd).")
    if "pp1d" not in presentes and "mwp" not in presentes:
        raise ValueError(
            "La descarga ERA5 no incluye período de ola (pp1d ni mwp).")
    # Si coexisten pp1d y mwp, priorizar pico (flujo mensual).
    if "pp1d" in presentes and "mwp" in presentes:
        presentes = {k: v for k, v in presentes.items() if k != "mwp"}
    var_periodo = "pp1d" if "pp1d" in presentes else "mwp"
    ds = bruto[list(presentes)].rename(presentes)
    # ECMWF mwd ya viene en convención meteorológica (procedencia: 0=desde el
    # N, 90=desde el E) — Bidlot, "Ocean wave model output parameters" §3.4.
    # No sumar 180°: eso invertía la dirección (bug heredado del Tablero).
    for v, attrs in _ATRIBUTOS.items():
        if v in ds.data_vars:
            ds[v].attrs.update(attrs)
    if var_periodo == "mwp":
        ds["Tp"] = ds["Tp"] * FACTOR_TM_A_TP
        ds["Tp"].attrs["origen"] = "mwp*1.2 (medio→peak aprox, ERA5)"
    else:
        ds["Tp"].attrs["origen"] = "pp1d (peak, ERA5)"
    # Marca de convención: las cachés parseadas ANTES del fix de la Dir guardan
    # la dirección invertida 180°; sin esta marca se consideran inutilizables
    # y se re-descargan/re-parsean (ver _serie_cache_limpia).
    ds.attrs["dir_convencion"] = "procedencia"
    ds.attrs["fuente"] = f"ERA5 ({lat:.3f}, {lon:.3f})"
    if inicio is not None and fin is not None:
        s0, s1 = validar_rango_fechas(inicio, fin)
        ds.attrs["periodo"] = f"{s0} — {s1}"
    return ds


def _parsear_viento_nc(ruta, lat, lon):
    """Extrae u10/v10 de una descarga timeseries (solo atmósfera)."""
    lat, lon = validar_coord_era5(lat, lon)
    partes = []
    for parte in _abrir_descarga_cds(ruta):
        punto = _dataset_punto(parte, lat, lon)
        partes.append(punto.drop_vars(_COORDS_EXTRA, errors="ignore"))
    bruto = xr.merge(partes, compat="override")
    if "valid_time" in bruto.variables:
        bruto = bruto.rename({"valid_time": "time"})
    presentes = {k: v for k, v in _RENOMBRE_TIMESERIES.items()
                 if k in bruto.data_vars and k in ("u10", "v10")}
    if not presentes:
        raise ValueError("La descarga ERA5 no incluye viento (u10/v10).")
    ds = bruto[list(presentes)].rename(presentes)
    return ds


def _parsear_timeseries_nc(ruta, lat, lon, inicio=None, fin=None):
    """
    Parsea la descarga del dataset timeseries (punto único, horario).
    Olas y atmósfera pueden venir en streams distintos dentro de un ZIP.
    """
    lat, lon = validar_coord_era5(lat, lon)
    partes = []
    for parte in _abrir_descarga_cds(ruta):
        punto = _dataset_punto(parte, lat, lon)
        partes.append(punto.drop_vars(_COORDS_EXTRA, errors="ignore"))
    bruto = xr.merge(partes, compat="override")
    return _finalizar_serie_parseada(
        bruto, _RENOMBRE_TIMESERIES, lat, lon, inicio, fin)


def _parsear_serie_nc(ruta, lat, lon, inicio=None, fin=None):
    """
    Abre la descarga de ERA5 (un .nc plano o un .zip con un .nc por 'stream') y
    devuelve un Dataset(time) con Hs/Tp/Dir (+ viento) en el punto más cercano.

    El CDS nuevo separa olas y atmósfera en .nc distintos —con grillas distintas—,
    así que se selecciona el punto en cada uno antes de unirlos. La coordenada
    temporal moderna es 'valid_time'; se renombra a 'time' para el resto del pipeline.
    """
    lat, lon = validar_coord_era5(lat, lon)
    partes = []
    for parte in _abrir_descarga_cds(ruta):
        punto = _dataset_punto(parte, lat, lon)
        partes.append(punto.drop_vars(_COORDS_EXTRA, errors="ignore"))
    bruto = xr.merge(partes, compat="override")
    return _finalizar_serie_parseada(
        bruto, _RENOMBRE_SERIE, lat, lon, inicio, fin)


def _nombre_fuente(lat, lon, sufijo, inicio=None, fin=None):
    """
    Identificador de carpeta bajo salidas/.

    Si se indican fechas, el nombre incluye el rango para no mezclar descargas
    distintas del mismo punto.
    """
    stem = f"ERA5_{lat:+.4f}_{lon:+.4f}".replace(".", "p")
    if inicio is not None and fin is not None:
        s0, s1 = validar_rango_fechas(inicio, fin)
        d0 = str(np.datetime64(s0))[:10].replace("-", "")
        d1 = str(np.datetime64(s1))[:10].replace("-", "")
        stem += f"_{d0}_{d1}"
    return f"{stem}_{sufijo}"


def ruta_cache_serie(lat, lon, inicio, fin):
    """Carpeta y .nc parseado de la serie ERA5 para un punto y rango."""
    carpeta = rutas.carpeta_salida(_nombre_fuente(lat, lon, "serie", inicio, fin))
    return carpeta, carpeta / "era5_serie.nc"


def _cache_utilizable(ruta):
    """
    True si el .nc cacheado existe, no está vacío y se puede abrir. Una descarga
    interrumpida puede dejar un .nc de 0 bytes o truncado; confiar en él daría un
    error críptico aguas abajo (o datos a medias), así que se re-descarga.
    """
    try:
        if not ruta.exists() or ruta.stat().st_size == 0:
            return False
        _abrir_descarga_cds(ruta)          # abre el .nc plano o el .zip del CDS nuevo
        return True
    except Exception:
        return False


def _retrieve_atomico(dataset, peticion, destino, log_fn=None):
    """
    Descarga a un archivo temporal y lo renombra al terminar. Así una descarga
    interrumpida nunca deja en su sitio un .nc a medio escribir que luego parezca
    una cache válida.
    """
    tmp = destino.with_name(destino.name + ".part")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    pulso_stop = threading.Event()

    def _latido_cds():
        while not pulso_stop.wait(300):
            log_fn("  Aún en cola del CDS…")

    try:
        if log_fn:
            log_fn("En cola del CDS; esperando respuesta del servidor…")
            threading.Thread(target=_latido_cds, daemon=True).start()
        _cliente().retrieve(dataset, peticion, str(tmp))
        if not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError(
                "El CDS no entregó datos (archivo vacío). "
                "Revisa credenciales y términos del dataset ERA5.")
        tmp.replace(destino)
        if log_fn:
            log_fn(f"Descarga recibida ({destino.stat().st_size // 1024} KiB).")
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise
    finally:
        pulso_stop.set()


def _serie_cache_limpia(ruta):
    """
    True si el .nc cacheado ya es la serie PARSEADA del pipeline (abrible, con
    'Hs' y con la convención de dirección vigente). El CDS entrega una descarga
    cruda (zip/multi-stream) que el resto del pipeline (io_oleaje.cargar) no sabe
    leer; por eso se cachea la serie ya limpia. Las cachés sin la marca
    'dir_convencion' son de versiones con la Dir invertida 180° y se descartan.
    """
    try:
        if not ruta.exists() or ruta.stat().st_size == 0:
            return False
        with xr.open_dataset(ruta) as ds:
            return ("Hs" in ds.data_vars
                    and ds.attrs.get("dir_convencion") == "procedencia")
    except Exception:
        return False


def _escribir_nc_atomico(ds, destino):
    """Escribe `ds` a `destino` vía un .part + replace (nunca deja un .nc a medias)."""
    tmp = destino.with_name(destino.name + ".part")
    ds.to_netcdf(tmp)
    tmp.replace(destino)


def _error_variables_oleaje_timeseries(exc):
    """True si el CDS rechazó variables de oleaje en el dataset timeseries."""
    msg = str(exc).lower()
    claves = ("variable", "not found", "invalid", "unavailable", "not available")
    oleaje = ("wave", "swell", "mwp", "mwd", "swh", "mean_wave", "significant_height")
    return any(k in msg for k in claves) and any(o in msg for o in oleaje)


def _fraccion_nan(ds, variables):
    """Fracción de NaN entre las variables indicadas (0 = limpio, 1 = todo NaN)."""
    if not variables:
        return 0.0
    total = 0
    nans = 0
    for v in variables:
        if v not in ds:
            return 1.0
        arr = np.asarray(ds[v].values, float)
        total += arr.size
        nans += int(np.isnan(arr).sum())
    return nans / total if total else 1.0


def _oleaje_timeseries_utilizable(ds, umbral_nan=0.95):
    """False si el oleaje del timeseries es inutilizable (p. ej. celda de tierra)."""
    return _fraccion_nan(ds, ("Hs", "Tp", "Dir")) < umbral_nan


def _completar_oleaje_mensual(lat, lon, inicio, fin, carpeta, log_fn=None):
    """Descarga solo oleaje (pp1d) por tramos mensuales y devuelve Hs/Tp/Dir."""
    tramos = _particiones_descarga(inicio, fin)
    if len(tramos) > 1 and log_fn:
        nd = _dias_rango(inicio, fin)
        log_fn(f"Oleaje mensual: {nd} días → {len(tramos)} peticiones al CDS…")
    partes = _descargar_tramos_serie(
        lat, lon, tramos, incluir_viento=False, carpeta=carpeta, log_fn=log_fn)
    return _concatenar_series(partes)[["Hs", "Tp", "Dir"]]


def _ensamblar_hibrido(ds_ola, ds_viento, incluir_viento=True):
    """Une oleaje (mensual, 3 h) con viento timeseries alineado al mismo eje."""
    if incluir_viento and ds_viento is not None and ds_viento.sizes.get("time", 0) > 0:
        ds_viento = ds_viento.sel(time=ds_ola.time, method="nearest")
        return xr.merge([ds_ola, ds_viento], compat="override").sortby("time")
    return ds_ola.sortby("time")


def _descargar_hibrido_timeseries(lat, lon, inicio, fin, carpeta,
                                   incluir_viento=True, ds_viento=None,
                                   log_fn=None):
    """
    Viento vía timeseries (rápido) + oleaje vía tramos mensuales (pp1d).
    Se usa solo si el CDS no acepta las variables de ola en timeseries.
    """
    if log_fn:
        log_fn("Híbrido: viento timeseries + oleaje mensual (pp1d)…")
    if ds_viento is None and incluir_viento:
        crudo_viento = carpeta / "timeseries_viento_cruda.nc"
        try:
            _retrieve_atomico(
                _DATASET_TIMESERIES,
                _peticion_timeseries(lat, lon, inicio, fin, solo_viento=True),
                crudo_viento, log_fn=log_fn)
            ds_viento = _parsear_viento_nc(crudo_viento, lat, lon)
        finally:
            if crudo_viento.exists():
                crudo_viento.unlink()
    elif ds_viento is not None and incluir_viento:
        ds_viento = ds_viento[["u10", "v10"]]
    else:
        ds_viento = None

    ds_ola = _completar_oleaje_mensual(lat, lon, inicio, fin, carpeta, log_fn)
    return _ensamblar_hibrido(ds_ola, ds_viento, incluir_viento)


def descargar_serie_timeseries(lat, lon, inicio, fin, incluir_viento=True,
                               log_fn=None):
    """
    Descarga la serie ERA5 horaria en UNA petición al dataset timeseries del CDS.

    Variables: Hs, Tp (desde mean_wave_period del CDS), Dir, u10, v10.
    El resultado cumple el mismo contrato que descargar_serie() (parseado,
    cacheado en era5_serie.nc). Si el CDS rechaza las variables de oleaje en
    timeseries, recurre a viento timeseries + oleaje mensual.
    """
    lat, lon = validar_coord_era5(lat, lon)
    carpeta, destino = ruta_cache_serie(lat, lon, inicio, fin)
    if _serie_cache_limpia(destino):
        if log_fn:
            log_fn(f"Usando caché: {destino}")
        return xr.open_dataset(destino)

    crudo = carpeta / "timeseries_cruda.nc"
    carpeta.mkdir(parents=True, exist_ok=True)
    try:
        peticion = _peticion_timeseries(lat, lon, inicio, fin, incluir_viento)
        if log_fn:
            s0, s1 = validar_rango_fechas(inicio, fin)
            log_fn(f"Timeseries CDS: {s0} → {s1} (1 petición)…")
        try:
            _retrieve_atomico(
                _DATASET_TIMESERIES, peticion, crudo, log_fn=log_fn)
        except Exception as exc:
            if _error_variables_oleaje_timeseries(exc):
                ds = _descargar_hibrido_timeseries(
                    lat, lon, inicio, fin, carpeta,
                    incluir_viento=incluir_viento, log_fn=log_fn)
                _escribir_nc_atomico(ds, destino)
                if log_fn:
                    log_fn(f"Serie híbrida: {int(ds.sizes.get('time', 0))} pasos "
                           f"→ {destino.name}.")
                return ds
            raise
        if log_fn:
            log_fn("Procesando NetCDF timeseries…")
        ds = _parsear_timeseries_nc(crudo, lat, lon, inicio, fin)
        if not _oleaje_timeseries_utilizable(ds):
            if log_fn:
                log_fn("Oleaje timeseries sin datos útiles (grilla 0.5° en costa); "
                       "complementando con tramos mensuales…")
            ds_viento = ds[["u10", "v10"]] if incluir_viento else None
            ds = _descargar_hibrido_timeseries(
                lat, lon, inicio, fin, carpeta,
                incluir_viento=incluir_viento, ds_viento=ds_viento, log_fn=log_fn)
        _escribir_nc_atomico(ds, destino)
        if log_fn:
            log_fn(f"Serie completa: {int(ds.sizes.get('time', 0))} pasos "
                   f"→ {destino.name}.")
        return ds
    finally:
        if crudo.exists():
            crudo.unlink()


def descargar_serie(lat, lon, inicio, fin, incluir_viento=True, log_fn=None):
    """
    Descarga la serie ERA5 de Hs/Tp/Dir (opcional viento) para un punto y rango,
    la cachea ya PARSEADA como .nc limpio en salidas/ (Hs/Tp/Dir/time en un punto)
    y devuelve ese Dataset, listo para io_oleaje.cargar y el tablero de curvas.

    Rangos largos se parten en tramos mensuales (límite del CDS), se descargan
    de a dos en paralelo como máximo y se concatenan.
    """
    lat, lon = validar_coord_era5(lat, lon)
    carpeta, destino = ruta_cache_serie(lat, lon, inicio, fin)
    if _serie_cache_limpia(destino):
        if log_fn:
            log_fn(f"Usando caché: {destino}")
        return xr.open_dataset(destino)

    # Caché antigua: un único .nc crudo del CDS en la ruta final (pre-tramos).
    if destino.exists() and not (carpeta / "chunks").is_dir():
        try:
            if log_fn:
                log_fn("Parseando descarga cruda en caché…")
            ds = _parsear_serie_nc(destino, lat, lon, inicio, fin)
            if "Hs" in ds.data_vars:
                _escribir_nc_atomico(ds, destino)
                if log_fn:
                    log_fn("Caché convertida a serie limpia.")
                return ds
        except Exception:
            pass

    tramos = _particiones_descarga(inicio, fin)
    nd = _dias_rango(inicio, fin)
    if len(tramos) > 1 and log_fn:
        log_fn(f"Periodo de {nd} días → {len(tramos)} peticiones al CDS "
               f"(máx. {_MAX_DIAS_UNA_PETICION} días por petición).")

    partes = _descargar_tramos_serie(
        lat, lon, tramos, incluir_viento, carpeta, log_fn)

    ds = _concatenar_series(partes)
    _escribir_nc_atomico(ds, destino)
    if log_fn:
        log_fn(f"Serie completa: {int(ds.sizes.get('time', 0))} pasos → {destino.name}.")
    return ds
