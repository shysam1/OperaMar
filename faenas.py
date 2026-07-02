"""
Modelo de faena marítima y catálogo de faenas típicas.

Una Faena define los umbrales ambientales bajo los cuales se puede trabajar y
la duración mínima de la ventana de trabajo. Los valores del catálogo son
REFERENCIALES (típicos de la práctica): dependen del equipo y del procedimiento
del contratista, y son editables en la UI. La app debe declararlo siempre
(disclaimer en UI e informe).

Convenciones (PLAN.md §5): direcciones de PROCEDENCIA (0=N, 90=E); sectores
bloqueados como tuplas (desde°, hasta°) medidas en sentido horario, pudiendo
cruzar el norte, p. ej. (315, 45) bloquea 315→360 y 0→45.
"""

import math
from dataclasses import dataclass, field, asdict


def _numero_positivo(valor, etiqueta):
    """Convierte a float positivo finito; ValueError con mensaje claro si no."""
    if valor is None:
        raise ValueError(f"{etiqueta}: falta el valor.")
    try:
        x = float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{etiqueta}: {valor!r} no es un número.") from None
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"{etiqueta}: debe ser un número positivo.")
    return x


def _angulo_valido(valor, etiqueta):
    """Convierte a float finito en [0, 360]; ValueError con mensaje claro si no."""
    try:
        x = float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{etiqueta}: {valor!r} no es un número.") from None
    if not math.isfinite(x) or not (0 <= x <= 360):
        raise ValueError(f"{etiqueta}: debe estar entre 0 y 360 grados.")
    return x


@dataclass
class Faena:
    """Umbrales operacionales de una faena marítima."""

    nombre: str
    hs_max: float                      # altura significativa máxima [m]
    duracion_min_h: float = 1.0        # duración mínima de ventana [h]
    tp_max: float | None = None        # periodo peak máximo [s] (None = sin límite)
    viento_max: float | None = None    # velocidad de viento máxima a 10 m [m/s]
    # Sectores de procedencia bloqueados [(desde°, hasta°), ...]; None = ninguno.
    sectores_dir_bloqueados: list[tuple[float, float]] | None = None
    solo_diurno: bool = False          # restringir a horario diurno local
    descripcion: str = ""

    def __post_init__(self):
        # Los valores pueden venir de la UI como None/NaN/texto: se validan
        # y convierten aquí para fallar con mensaje claro, no con TypeError.
        self.nombre = str(self.nombre or "").strip()
        if not self.nombre:
            raise ValueError("La faena necesita un nombre.")
        self.hs_max = _numero_positivo(self.hs_max, "Hs máx [m]")
        self.duracion_min_h = _numero_positivo(
            self.duracion_min_h, "Duración mínima de ventana [h]")
        if self.tp_max is not None:
            self.tp_max = _numero_positivo(self.tp_max, "Tp máx [s]")
        if self.viento_max is not None:
            self.viento_max = _numero_positivo(
                self.viento_max, "Viento máx [m/s]")
        if self.sectores_dir_bloqueados:
            sectores = []
            for sector in self.sectores_dir_bloqueados:
                try:
                    desde, hasta = sector
                except (TypeError, ValueError):
                    raise ValueError(
                        f"Sector bloqueado {sector!r}: usa el formato "
                        "desde°,hasta° (p. ej. 315,45).") from None
                sectores.append((
                    _angulo_valido(desde, "Sector bloqueado (desde)"),
                    _angulo_valido(hasta, "Sector bloqueado (hasta)"),
                ))
            self.sectores_dir_bloqueados = sectores

    def a_dict(self):
        """Representación serializable (para la UI y el informe)."""
        return asdict(self)


# Horario diurno local para faenas con solo_diurno (hora de inicio incluida,
# hora de fin excluida). Configurable si un contratista trabaja otro horario.
HORA_DIURNA_INICIO = 8
HORA_DIURNA_FIN = 20

# Catálogo de faenas típicas de obras marítimas. Valores referenciales.
CATALOGO = [
    Faena(
        nombre="Dragado (TSHD)",
        hs_max=2.0, viento_max=15.0, duracion_min_h=6.0,
        descripcion="Draga de succión por arrastre; tolera más oleaje que "
                    "equipos estacionarios."),
    Faena(
        nombre="Dragado retroexcavadora",
        hs_max=1.0, viento_max=12.0, duracion_min_h=6.0,
        descripcion="Draga mecánica sobre pontón anclado; sensible al oleaje."),
    Faena(
        nombre="Izaje con grúa flotante",
        hs_max=0.8, tp_max=8.0, viento_max=10.0, duracion_min_h=4.0,
        descripcion="Montaje de elementos con grúa sobre barcaza; limitado por "
                    "oleaje de periodo largo y por viento."),
    Faena(
        nombre="Buceo / trabajos submarinos",
        hs_max=1.2, viento_max=12.0, duracion_min_h=4.0, solo_diurno=True,
        descripcion="Inspección e instalación con buzos; solo horario diurno."),
    Faena(
        nombre="Hormigonado tremie",
        hs_max=1.0, viento_max=12.0, duracion_min_h=8.0,
        descripcion="Hormigonado bajo agua; requiere continuidad prolongada."),
    Faena(
        nombre="Tendido de tubería / emisario",
        hs_max=1.2, viento_max=12.0, duracion_min_h=12.0,
        descripcion="Lanzamiento o fondeo de tramos; ventanas largas."),
]


def listar_catalogo():
    """Catálogo como lista de dicts serializables (endpoint de la UI)."""
    return [f.a_dict() for f in CATALOGO]


def desde_dict(datos):
    """Construye una Faena desde un dict de la UI (sectores como listas)."""
    datos = dict(datos)
    sectores = datos.get("sectores_dir_bloqueados")
    if sectores:
        datos["sectores_dir_bloqueados"] = [
            (float(a), float(b)) for a, b in sectores]
    return Faena(**datos)
