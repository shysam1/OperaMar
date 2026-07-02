"""
API Python expuesta a la interfaz web vía pywebview.

Copiado del Tablero Oleaje (commit c28af27) y podado: sin SWAN, sin mallas,
sin batimetría. Los endpoints de faenas/ventanas se agregan en F4 (PLAN.md).
"""

import json
import queue
import threading
from pathlib import Path

import webview

import io_era5
import motor_web
import sistema

_NO_DISPONIBLE = {"ok": False,
                  "error": "Función no disponible en OperaMar."}


class Api:
    """Puente JS ↔ motor de OperaMar."""

    def __init__(self):
        self._window = None
        self._busy = False
        self._lock = threading.Lock()
        self._eventos = queue.Queue()

    def set_window(self, window):
        self._window = window

    # ------------------------------------------------------------------ eventos
    def _emit(self, event, data):
        """Encola evento para el hilo GUI (poll_eventos desde JS)."""
        self._eventos.put({"event": event, "data": data})

    def poll_eventos(self):
        """Drena la cola de eventos hacia la UI (llamar periódicamente desde JS)."""
        enviados = 0
        while self._window:
            try:
                item = self._eventos.get_nowait()
            except queue.Empty:
                break
            payload = json.dumps(item, ensure_ascii=False)
            try:
                self._window.evaluate_js(f"window.dispatchPyEvent({payload})")
                enviados += 1
            except Exception:
                self._eventos.put(item)
                break
        return {"ok": True, "n": enviados}

    def _parse_json(self, val, etiqueta="payload"):
        if isinstance(val, dict):
            return val
        try:
            return json.loads(val)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ValueError(f"{etiqueta} JSON inválido.") from exc

    def _error_tarea(self, exc):
        """Mensaje seguro para la UI (sin rutas ni trazas internas)."""
        if isinstance(exc, ValueError):
            return str(exc)
        return exc.__class__.__name__

    def _run_task(self, task_id, func):
        with self._lock:
            if self._busy:
                return {"ok": False, "error": "Ya hay una tarea en curso."}
            self._busy = True

        def worker():
            try:
                result = func()
                self._emit("task_done", {"id": task_id, "ok": True, "result": result})
            except Exception as exc:
                self._emit("task_done", {
                    "id": task_id, "ok": False,
                    "error": self._error_tarea(exc),
                })
            finally:
                with self._lock:
                    self._busy = False

        self._emit("task_start", {"id": task_id})
        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def _ventana(self):
        return self._window or webview.active_window()

    # ------------------------------------------------------------------ diálogos
    def elegir_archivo(self, tipo="oleaje"):
        win = self._ventana()
        if not win:
            return None
        mapa = {
            "oleaje": ("Datos de oleaje (*.mat;*.csv;*.nc)",),
            "serie": ("Serie (*.nc;*.mat;*.csv)",),
        }
        tipos = mapa.get(tipo, mapa["oleaje"]) + ("Todos (*.*)",)
        r = win.create_file_dialog(webview.OPEN_DIALOG, file_types=tipos)
        if r:
            motor_web.guardar_config_carpeta("ultima_carpeta_datos", Path(r[0]).parent)
            return r[0]
        return None

    def elegir_carpeta(self, tipo="datos"):
        win = self._ventana()
        if not win:
            return None
        inicial = motor_web.obtener_config_carpeta("ultima_carpeta_datos")
        r = win.create_file_dialog(webview.FOLDER_DIALOG, directory=inicial or None)
        if r:
            motor_web.guardar_config_carpeta("ultima_carpeta_datos", r[0])
            return r[0]
        return None

    def abrir_en_explorador(self, ruta):
        try:
            p = motor_web._ruta_usuario(ruta, "Ruta", debe_existir=True)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        try:
            if p.is_file():
                sistema.abrir_carpeta(p.parent)
            else:
                sistema.abrir_carpeta(p)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def abrir_url_externa(self, url):
        """Abre un enlace HTTPS en el navegador del sistema."""
        url = (url or "").strip()
        if not url.startswith("https://"):
            return {"ok": False, "error": "Solo se permiten URLs https."}
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def ruta_existe(self, ruta):
        try:
            p = motor_web._ruta_usuario(ruta, "Ruta", debe_existir=False)
            return p.exists()
        except ValueError:
            return False

    # ------------------------------------------------------------------ datos
    def revision_datos(self, ruta):
        return motor_web.revision_datos(ruta)

    def estado_cds_credenciales(self):
        return {"ok": True, **io_era5.estado_credenciales_cds()}

    def guardar_cds_credenciales(self, url, key=""):
        try:
            datos = io_era5.guardar_credenciales_cds(url, key or None)
            return {"ok": True, **datos}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    def probar_cds_credenciales(self, url="", key=""):
        try:
            datos = io_era5.probar_credenciales_cds(
                url or None, key or None)
            return {"ok": True, **datos}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    def descargar_era5(self, lat, lon, inicio, fin, viento=True, espectro=False):
        if not io_era5.leer_credenciales_cds():
            return {"ok": False, "error": "Faltan credenciales ERA5"}
        try:
            motor_web._validar_era5(lat, lon, inicio, fin)
        except ValueError as e:
            return {"ok": False, "error": str(e)}

        def log(msg):
            self._emit("log", {"msg": msg})

        def trabajo():
            return motor_web.descargar_era5(
                lat, lon, inicio, fin, con_viento=bool(viento), log_fn=log)

        return self._run_task("era5", trabajo)

    def generar_tablero_oleaje(self, ruta):
        try:
            motor_web._ruta_usuario(ruta, "Archivo", debe_existir=True)
        except ValueError as e:
            return {"ok": False, "error": str(e)}

        def trabajo():
            out = motor_web.generar_tablero_oleaje(ruta, abrir=False)
            return {"ruta": out, "preview": motor_web.preview_archivo(out)}

        return self._run_task("tablero_oleaje", trabajo)

    def comparar_series(self, ruta_a, ruta_b):
        try:
            return {"ok": True, **motor_web.comparar_series(ruta_a, ruta_b)}
        except (ValueError, TypeError) as e:
            return {"ok": False, "error": str(e)}

    def revision_con_referencia(self, ruta, ruta_ref=""):
        res = motor_web.revision_datos(ruta)
        if ruta_ref:
            try:
                res["comparacion"] = motor_web.comparar_series(ruta, ruta_ref)
            except ValueError as e:
                res["comparacion"] = {"error": str(e)}
        return res

    def listar_recientes(self):
        return {"ok": True, "items": motor_web.listar_recientes()}

    def listar_cache_era5(self):
        return {"ok": True, "items": motor_web.listar_cache_era5()}

    def eliminar_cache_era5(self, carpeta):
        try:
            return motor_web.eliminar_cache_era5(carpeta)
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    def guardar_preferencias(self, prefs_json):
        try:
            prefs = self._parse_json(prefs_json, "preferencias")
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        motor_web.guardar_preferencias(prefs)
        return {"ok": True}

    def obtener_preferencias(self):
        return {"ok": True, "prefs": motor_web.obtener_preferencias()}

    def preview_archivo(self, ruta):
        try:
            img = motor_web.preview_archivo(ruta)
            return {"ok": True, "img": img}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    def info_aplicacion(self):
        return {"ok": True, **motor_web.info_aplicacion()}

    def guardar_sesion_wizard(self, wizard, step, ctx_json):
        try:
            ctx = self._parse_json(ctx_json, "contexto wizard")
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        motor_web.guardar_sesion_wizard(wizard, int(step), ctx)
        return {"ok": True}

    def cargar_sesion_wizard(self):
        ses = motor_web.cargar_sesion_wizard()
        return {"ok": True, "sesion": ses}

    def limpiar_sesion_wizard(self):
        motor_web.limpiar_sesion_wizard()
        return {"ok": True}

    def abrir_archivo(self, ruta):
        try:
            p = motor_web._ruta_usuario(ruta, "Archivo", debe_existir=True)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        try:
            sistema.abrir_archivo(p)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    # ------------------------------------------------------------------ extremos
    def derivar_borde(self, ruta_serie, modo, tr=100):
        try:
            return {"ok": True, **motor_web.derivar_borde(ruta_serie, modo, int(tr))}
        except (ValueError, TypeError) as e:
            return {"ok": False, "error": str(e)}

    def estado_cache_era5_borde(self, lat, lon, inicio, fin):
        try:
            return {"ok": True, **motor_web.estado_cache_era5_borde(
                lat, lon, inicio, fin)}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    def derivar_borde_era5(self, lat, lon, inicio, fin, modo, tr=100,
                           descargar_si_falta=False):
        """
        Deriva Hs/Tp/Dir de diseño desde ERA5 en el punto. Si no hay caché y
        descargar_si_falta, lanza tarea en background (descarga + derivación).
        """
        try:
            motor_web._validar_era5(lat, lon, inicio, fin)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if descargar_si_falta:
            st = motor_web.estado_cache_era5_borde(lat, lon, inicio, fin)
            if not st["en_cache"]:
                if not io_era5.leer_credenciales_cds():
                    return {"ok": False, "error": "Faltan credenciales ERA5"}

                def log(msg):
                    self._emit("log", {"msg": msg})

                def trabajo():
                    motor_web.descargar_era5(
                        lat, lon, inicio, fin, con_viento=True, log_fn=log)
                    return motor_web.derivar_borde_era5(
                        lat, lon, inicio, fin, modo, int(tr))

                return self._run_task("borde_era5", trabajo)
        try:
            return {"ok": True, **motor_web.derivar_borde_era5(
                lat, lon, inicio, fin, modo, int(tr))}
        except ValueError as e:
            return {"ok": False, "error": str(e)}

    # ------------------------------------------------------------------ stubs
    # La UI heredada del Tablero aún referencia estos endpoints (wizards SWAN);
    # se eliminan junto con esa UI en la fase F4 del PLAN.md.
    def calcular_malla(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def preview_malla(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def preview_malla_anidada(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def preview_batimetria(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def validar_bot_malla(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def generar_batimetria(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def listar_plantillas_malla(self, *a, **k):
        return {"ok": True, "plantillas": []}

    def evaluar_resolucion_malla(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def checklist_correr_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def abrir_logs_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def validar_nido(self, *a, **k):
        return {"errores": ["No disponible en OperaMar."], "avisos": []}

    def validar_correr_swan(self, *a, **k):
        return {"errores": ["No disponible en OperaMar."], "avisos": []}

    def escribir_y_correr_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def generar_mapas_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def punto_espectral(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def info_carpeta_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def generar_producto_ver(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def despachar_avanzado(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def correr_swan_existente(self, *a, **k):
        return dict(_NO_DISPONIBLE)

    def cancelar_swan(self, *a, **k):
        return dict(_NO_DISPONIBLE)


def ruta_ui():
    return Path(__file__).resolve().parent / "ui" / "index.html"
