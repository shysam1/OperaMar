"""
Motor de ventanas operacionales (corazón de OperaMar).

Dado un Dataset de oleaje/viento (time, Hs, Tp, Dir, u10, v10) y una Faena,
calcula la máscara de horas operables, detecta ventanas de trabajo (rachas
operables continuas con duración >= mínimo de la faena) y entrega la
estadística de operatividad: matrices mes×año, climatología mensual,
duraciones, tiempos de espera y diagnóstico de restricciones.

Convenciones fijadas en PLAN.md §4.3 y §5 (no cambiar sin actualizar el plan):
- Direcciones de PROCEDENCIA (0=N, 90=E), tanto oleaje como viento.
- Todo el análisis en hora local America/Santiago (los datos ERA5 vienen UTC).
- NaN en cualquier variable requerida por la faena ⇒ hora NO operable; además
  se contabiliza aparte como dato faltante.
- Ventana válida = racha operable continua con duración >= duracion_min_h.
  Una racha de 10 h con mínimo 6 h es UNA ventana de 10 h.
- La ventana se asigna al mes de su INICIO; las horas operables se agregan al
  mes en que realmente ocurren.
- El paso temporal se lee de los datos (moda de las diferencias); las rachas se
  cortan donde hay un hueco temporal (paso mayor al nominal).
"""

from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from faenas import HORA_DIURNA_FIN, HORA_DIURNA_INICIO

ZONA_LOCAL = "America/Santiago"

# Umbral de datos faltantes por mes sobre el cual se marca el mes (asterisco
# en heatmap, nota en informe).
UMBRAL_FALTANTE_PCT = 5.0


# ----------------------------------------------------------------- derivadas
def agregar_viento_derivado(ds):
    """
    Agrega Vel_v [m/s] y Dir_v [° procedencia] desde u10/v10 (si existen).

    Dir_v = (degrees(arctan2(-u10, -v10))) % 360: viento DESDE el norte
    (u10=0, v10<0) da 0°; desde el oeste (u10>0, v10=0) da 270°.
    """
    if "u10" not in ds or "v10" not in ds:
        return ds
    u10 = ds["u10"]
    v10 = ds["v10"]
    ds = ds.assign(
        Vel_v=np.sqrt(u10 ** 2 + v10 ** 2),
        Dir_v=(np.degrees(np.arctan2(-u10, -v10))) % 360.0,
    )
    ds["Vel_v"].attrs = {"long_name": "Velocidad del viento a 10 m", "units": "m/s"}
    ds["Dir_v"].attrs = {"long_name": "Dirección de procedencia del viento",
                         "units": "deg"}
    return ds


def tiempo_local(ds, zona=ZONA_LOCAL):
    """
    DatetimeIndex del eje temporal convertido de UTC a hora local (naive).

    ERA5 entrega tiempos UTC sin zona; aquí se localizan como UTC y se
    convierten. En el cambio de hora chileno el eje local puede repetir o
    saltar una hora: por eso las rachas se detectan por posición, no por
    timestamp.
    """
    t = pd.DatetimeIndex(ds["time"].values)
    return t.tz_localize("UTC").tz_convert(ZoneInfo(zona)).tz_localize(None)


def paso_horas(ds):
    """Paso de muestreo nominal [h]: moda de las diferencias del eje temporal."""
    t = pd.DatetimeIndex(ds["time"].values)
    if len(t) < 2:
        raise ValueError("La serie necesita al menos 2 pasos de tiempo.")
    dif = pd.Series(t[1:] - t[:-1])
    paso = dif.mode()[0]
    if paso <= pd.Timedelta(0):
        raise ValueError(
            "El paso temporal de la serie no es válido: hay instantes "
            "duplicados o desordenados. Revisa el archivo de datos.")
    return paso / pd.Timedelta(hours=1)


# ----------------------------------------------------------------- criterios
def _dir_en_sector(direccion, desde, hasta):
    """
    True donde la dirección (° procedencia) cae dentro del sector [desde, hasta),
    medido en sentido horario. Si desde > hasta el sector cruza el norte:
    (315, 45) cubre 315→360 y 0→45. desde == hasta ⇒ sector vacío.
    """
    d = np.asarray(direccion, dtype=float) % 360.0
    desde = float(desde) % 360.0
    hasta = float(hasta) % 360.0
    if desde == hasta:
        return np.zeros(d.shape, dtype=bool)
    if desde < hasta:
        return (d >= desde) & (d < hasta)
    return (d >= desde) | (d < hasta)


def mascara_operable(ds, faena, t_local=None):
    """
    Máscara booleana de horas operables para la faena + diagnóstico.

    NaN en una variable requerida ⇒ no operable (y cuenta como faltante).
    Criterios cuya variable no está en los datos se OMITEN (registro
    adaptativo) y quedan listados en el diagnóstico.

    Devuelve (mascara ndarray bool, diagnostico dict):
      - "criterios": {nombre: horas bloqueadas por ese criterio (sin faltantes)}
      - "criterios_omitidos": [nombres sin datos para evaluar]
      - "n_faltante": horas con algún dato requerido NaN
      - "faltante": ndarray bool (para estadística mensual)
    """
    n = int(ds.sizes.get("time", 0))
    if n == 0:
        raise ValueError("La serie no tiene pasos de tiempo.")
    if "Hs" not in ds:
        raise ValueError("La serie debe incluir Hs para evaluar la faena.")
    if t_local is None:
        t_local = tiempo_local(ds)

    # cumple[criterio] = True donde el criterio se satisface (NaN ⇒ False).
    cumple = {}
    faltante = np.zeros(n, dtype=bool)
    omitidos = []

    hs = ds["Hs"].values.astype(float)
    faltante |= np.isnan(hs)
    cumple["Hs"] = hs <= faena.hs_max          # NaN <= x es False

    if faena.tp_max is not None:
        if "Tp" in ds:
            tp = ds["Tp"].values.astype(float)
            faltante |= np.isnan(tp)
            cumple["Tp"] = tp <= faena.tp_max
        else:
            omitidos.append("Tp")

    if faena.sectores_dir_bloqueados:
        if "Dir" in ds:
            d = ds["Dir"].values.astype(float)
            faltante |= np.isnan(d)
            bloqueado = np.zeros(n, dtype=bool)
            for desde, hasta in faena.sectores_dir_bloqueados:
                bloqueado |= _dir_en_sector(d, desde, hasta)
            cumple["Dir"] = ~bloqueado & ~np.isnan(d)
        else:
            omitidos.append("Dir")

    if faena.viento_max is not None:
        if "Vel_v" in ds:
            vel = ds["Vel_v"].values.astype(float)
            faltante |= np.isnan(vel)
            cumple["viento"] = vel <= faena.viento_max
        else:
            omitidos.append("viento")

    if faena.solo_diurno:
        hora = np.asarray(t_local.hour)
        cumple["noche"] = (hora >= HORA_DIURNA_INICIO) & (hora < HORA_DIURNA_FIN)

    mascara = np.ones(n, dtype=bool)
    for c in cumple.values():
        mascara &= c

    # Horas bloqueadas atribuibles a cada criterio (excluyendo faltantes;
    # una hora puede sumar a varios criterios a la vez).
    no_operable_con_dato = ~mascara & ~faltante
    criterios = {nombre: int(np.sum(no_operable_con_dato & ~c))
                 for nombre, c in cumple.items()}

    return mascara, {
        "criterios": criterios,
        "criterios_omitidos": omitidos,
        "n_faltante": int(faltante.sum()),
        "faltante": faltante,
    }


# ------------------------------------------------------------------- rachas
def _rachas(mascara, cortes=None):
    """
    Rachas de True consecutivos: lista de (i_inicio, i_fin_exclusivo).

    'cortes' (ndarray bool, largo n-1) marca posiciones donde la serie tiene un
    hueco temporal entre i e i+1: la racha se corta ahí aunque ambos pasos sean
    operables.
    """
    m = np.asarray(mascara, dtype=bool)
    n = m.size
    if n == 0:
        return []
    quiebre = np.zeros(n - 1, dtype=bool) if cortes is None else np.asarray(cortes)
    rachas = []
    inicio = None
    for i in range(n):
        if m[i] and inicio is None:
            inicio = i
        if inicio is not None:
            fin_de_racha = (
                i == n - 1 or not m[i + 1] or (i < n - 1 and quiebre[i]))
            if fin_de_racha:
                rachas.append((inicio, i + 1))
                inicio = None
    return rachas


def detectar_ventanas(mascara, ds, faena, t_local=None):
    """
    Ventanas de trabajo: DataFrame [inicio, fin, duracion_h, valida].

    - inicio: primer paso operable de la racha (hora local).
    - fin: término real de la ventana (último paso + un paso; fin exclusivo).
    - valida: duracion_h >= faena.duracion_min_h.
    Las rachas se cortan en los huecos temporales de la serie.
    """
    if t_local is None:
        t_local = tiempo_local(ds)
    dt_h = paso_horas(ds)

    # Huecos: diferencia entre pasos consecutivos mayor que el paso nominal
    # (con 1 min de tolerancia numérica).
    t_utc = pd.DatetimeIndex(ds["time"].values)
    dif_h = (t_utc[1:] - t_utc[:-1]) / pd.Timedelta(hours=1)
    cortes = np.asarray(dif_h > dt_h + 1 / 60.0)

    filas = []
    for i0, i1 in _rachas(mascara, cortes):
        n_pasos = i1 - i0
        duracion = n_pasos * dt_h
        filas.append({
            "inicio": t_local[i0],
            "fin": t_local[i1 - 1] + pd.Timedelta(hours=dt_h),
            "duracion_h": duracion,
            "valida": duracion >= faena.duracion_min_h,
        })
    return pd.DataFrame(filas, columns=["inicio", "fin", "duracion_h", "valida"])


# -------------------------------------------------------------- estadística
def _horas_calendario(anio, mes, dt_h):
    """Pasos teóricos de un mes calendario según el paso de la serie."""
    dias = pd.Period(f"{anio}-{mes:02d}").days_in_month
    return dias * 24.0 / dt_h


def _matriz_mensual(valores, t_local, dt_h, como_pct=True):
    """
    Suma 'valores' (0/1 por paso) por mes×año → DataFrame años (filas) ×
    meses 1–12 (columnas). Si como_pct, normaliza por los pasos PRESENTES del
    mes; meses sin datos quedan NaN.
    """
    s = pd.Series(np.asarray(valores, dtype=float),
                  index=pd.DatetimeIndex(t_local))
    grupos = s.groupby([s.index.year, s.index.month])
    suma = grupos.sum()
    conteo = grupos.count()
    tabla = (100.0 * suma / conteo) if como_pct else suma
    m = tabla.unstack(level=1)
    m.index.name = "anio"
    m.columns.name = "mes"
    return m.reindex(columns=range(1, 13))


def estadisticas_operatividad(ds, faena):
    """
    Análisis completo de una faena sobre la serie. Devuelve un dict con:

    - "faena": configuración usada (dict)
    - "dt_h", "n_pasos", "periodo": metadatos de la serie (hora local)
    - "mascara_operable", "t_local": arrays base (para figuras)
    - "diagnostico": bloqueos por criterio, criterios omitidos, faltantes
    - "ventanas": DataFrame de todas las rachas (columna 'valida')
    - "matriz_bruta", "matriz_util": % operatividad mes×año (años × meses 1-12)
    - "matriz_faltante": % de datos faltantes mes×año vs horas calendario
    - "clima_mensual": DataFrame mes 1-12 × [bruta_media, bruta_p10, bruta_p90,
      util_media, util_p10, util_p90] (variabilidad interanual)
    - "ventanas_por_mes": nº medio de ventanas válidas por mes climatológico
    - "esperas": Series de tiempos de espera [h] entre ventanas válidas,
      indexada por el instante en que empieza la espera
    - "espera_mensual": mediana y P90 de espera por mes climatológico
    - "kpi": escalares de resumen (operatividad bruta/útil anual, nº ventanas
      por año, duración media/mediana/máx, espera mediana/P90, % faltante)
    """
    ds = agregar_viento_derivado(ds)
    t_local = tiempo_local(ds)
    dt_h = paso_horas(ds)

    mascara, diag = mascara_operable(ds, faena, t_local=t_local)
    ventanas = detectar_ventanas(mascara, ds, faena, t_local=t_local)
    validas = ventanas[ventanas["valida"]] if not ventanas.empty else ventanas

    # Máscara útil: pasos dentro de ventanas válidas. Se reconstruye por
    # posición usando las mismas rachas que detectar_ventanas.
    util = np.zeros(mascara.size, dtype=bool)
    t_utc = pd.DatetimeIndex(ds["time"].values)
    dif_h = (t_utc[1:] - t_utc[:-1]) / pd.Timedelta(hours=1)
    cortes = np.asarray(dif_h > dt_h + 1 / 60.0)
    for i0, i1 in _rachas(mascara, cortes):
        if (i1 - i0) * dt_h >= faena.duracion_min_h:
            util[i0:i1] = True

    matriz_bruta = _matriz_mensual(mascara, t_local, dt_h)
    matriz_util = _matriz_mensual(util, t_local, dt_h)

    # Faltantes vs calendario: pasos con dato válido presentes en el mes
    # (cuenta tanto NaN como filas ausentes de la serie).
    presentes_ok = _matriz_mensual(~diag["faltante"], t_local, dt_h,
                                   como_pct=False)
    matriz_faltante = presentes_ok.copy()
    for anio in matriz_faltante.index:
        for mes in matriz_faltante.columns:
            esperado = _horas_calendario(int(anio), int(mes), dt_h)
            ok = presentes_ok.loc[anio, mes]
            ok = 0.0 if pd.isna(ok) else float(ok)
            matriz_faltante.loc[anio, mes] = 100.0 * (1.0 - ok / esperado)
    # Meses totalmente fuera del rango de la serie no se reportan.
    fuera = presentes_ok.isna()
    matriz_faltante[fuera] = np.nan

    # Climatología mensual con variabilidad interanual.
    clima = pd.DataFrame(index=range(1, 13))
    clima.index.name = "mes"
    for etiqueta, m in (("bruta", matriz_bruta), ("util", matriz_util)):
        clima[f"{etiqueta}_media"] = m.mean(axis=0)
        clima[f"{etiqueta}_p10"] = m.quantile(0.10, axis=0)
        clima[f"{etiqueta}_p90"] = m.quantile(0.90, axis=0)

    # Ventanas válidas por mes climatológico (promedio entre años).
    if not validas.empty:
        inicio = pd.DatetimeIndex(validas["inicio"])
        por_mes_anio = validas.groupby([inicio.year, inicio.month]).size()
        ventanas_por_mes = por_mes_anio.groupby(level=1).mean().reindex(
            range(1, 13))
    else:
        ventanas_por_mes = pd.Series(np.nan, index=range(1, 13))
    ventanas_por_mes.index.name = "mes"

    # Esperas entre ventanas válidas consecutivas.
    if len(validas) >= 2:
        fin = pd.DatetimeIndex(validas["fin"])[:-1]
        inicio_sig = pd.DatetimeIndex(validas["inicio"])[1:]
        horas = (inicio_sig - fin) / pd.Timedelta(hours=1)
        esperas = pd.Series(np.asarray(horas, dtype=float), index=fin)
    else:
        esperas = pd.Series(dtype=float)
    if not esperas.empty:
        espera_mensual = pd.DataFrame({
            "mediana": esperas.groupby(esperas.index.month).median(),
            "p90": esperas.groupby(esperas.index.month).quantile(0.90),
        }).reindex(range(1, 13))
    else:
        espera_mensual = pd.DataFrame(
            np.nan, index=range(1, 13), columns=["mediana", "p90"])
    espera_mensual.index.name = "mes"

    n = mascara.size
    anios_con_dato = max(len(np.unique(t_local.year)), 1)
    dur = validas["duracion_h"] if not validas.empty else pd.Series(dtype=float)
    kpi = {
        "operatividad_bruta_pct": float(100.0 * mascara.sum() / n),
        "operatividad_util_pct": float(100.0 * util.sum() / n),
        "n_ventanas_validas": int(len(validas)),
        "ventanas_por_anio": float(len(validas) / anios_con_dato),
        "duracion_media_h": float(dur.mean()) if not dur.empty else np.nan,
        "duracion_mediana_h": float(dur.median()) if not dur.empty else np.nan,
        "duracion_max_h": float(dur.max()) if not dur.empty else np.nan,
        "espera_mediana_h": float(esperas.median()) if not esperas.empty else np.nan,
        "espera_p90_h": float(esperas.quantile(0.90)) if not esperas.empty else np.nan,
        "datos_faltantes_pct": float(100.0 * diag["n_faltante"] / n),
    }

    tp_origen = ""
    if "Tp" in ds:
        tp_origen = ds["Tp"].attrs.get("origen", "")

    return {
        "faena": faena.a_dict(),
        "dt_h": dt_h,
        "n_pasos": n,
        "periodo": (t_local[0], t_local[-1]),
        "zona_horaria": ZONA_LOCAL,
        "tp_origen": tp_origen,
        "mascara_operable": mascara,
        "mascara_util": util,
        "t_local": t_local,
        "diagnostico": {k: v for k, v in diag.items() if k != "faltante"},
        "ventanas": ventanas,
        "matriz_bruta": matriz_bruta,
        "matriz_util": matriz_util,
        "matriz_faltante": matriz_faltante,
        "clima_mensual": clima,
        "ventanas_por_mes": ventanas_por_mes,
        "esperas": esperas,
        "espera_mensual": espera_mensual,
        "kpi": kpi,
    }


def sensibilidad_hs(ds, faena, valores_hs, meses=None):
    """
    Curva de sensibilidad: % de operatividad bruta al variar hs_max, con los
    demás criterios fijos. 'meses' (p. ej. (12, 1, 2) para verano) filtra la
    estadística a esos meses; None usa la serie completa.

    Devuelve lista de dicts {"hs_max": x, "operatividad_pct": y}.
    """
    import dataclasses

    ds = agregar_viento_derivado(ds)
    t_local = tiempo_local(ds)
    seleccion = (np.isin(np.asarray(t_local.month), list(meses))
                 if meses else np.ones(len(t_local), dtype=bool))
    if not seleccion.any():
        raise ValueError("La selección de meses no deja ningún paso de tiempo.")
    curva = []
    for hs in valores_hs:
        f = dataclasses.replace(faena, hs_max=float(hs))
        mascara, _ = mascara_operable(ds, f, t_local=t_local)
        pct = 100.0 * mascara[seleccion].sum() / seleccion.sum()
        curva.append({"hs_max": float(hs), "operatividad_pct": float(pct)})
    return curva
