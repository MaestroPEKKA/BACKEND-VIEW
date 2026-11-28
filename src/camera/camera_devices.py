"""Nombres e índices de los dispositivos de captura locales."""
from collections import Counter
from dataclasses import dataclass
import logging
import sys

import cv2

from src.camera.camera_validator import CameraError, abrir_camara
from src.utils.config import USE_DIRECT_SHOW

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraDevice:
    indice: int
    nombre: str
    backend: int
    ruta: str = ""

    @property
    def clave(self):
        identidad = self.ruta.casefold() if self.ruta else (self.indice, self.nombre)
        return self.backend, identidad

    @property
    def etiqueta(self):
        return self.nombre


def listar_camaras():
    try:
        from cv2_enumerate_cameras import enumerate_cameras, supported_backends
    except (ImportError, OSError) as exc:
        _LOG.info("No se pudo cargar la enumeración de cámaras: %s", exc)
        return []

    backends = (cv2.CAP_DSHOW, cv2.CAP_MSMF) if sys.platform == "win32" else supported_backends
    dispositivos = {}
    for backend in backends:
        if not cv2.videoio_registry.hasBackend(backend):
            continue
        try:
            for info in enumerate_cameras(backend):
                dispositivo = CameraDevice(info.index, info.name or f"Cámara {info.index}", info.backend, info.path or "")
                dispositivos.setdefault(dispositivo.clave, dispositivo)
        except (OSError, RuntimeError, cv2.error):
            continue
    return list(dispositivos.values())


def etiquetas_dispositivos(dispositivos):
    nombres = Counter(dispositivo.nombre for dispositivo in dispositivos)
    nombres_backend = Counter((dispositivo.nombre, dispositivo.backend) for dispositivo in dispositivos)
    etiquetas = {}
    for dispositivo in dispositivos:
        nombre = dispositivo.nombre
        if nombres[nombre] > 1:
            backend = cv2.videoio_registry.getBackendName(dispositivo.backend)
            nombre = f"{nombre} · {backend}"
            if nombres_backend[dispositivo.nombre, dispositivo.backend] > 1:
                nombre = f"{nombre} · índice {dispositivo.indice}"
        etiquetas[dispositivo.clave] = nombre
    return etiquetas


def abrir_dispositivo(seleccion):
    if isinstance(seleccion, CameraDevice):
        # Los índices pueden cambiar si alguien conecta o desconecta un dispositivo.
        for actual in listar_camaras():
            if actual.clave == seleccion.clave:
                try:
                    return abrir_camara(actual.indice, backend=actual.backend)
                except (CameraError, cv2.error) as exc:
                    raise CameraError(
                        f"No se pudo abrir «{seleccion.nombre}». Comprueba que esté conectada y libre."
                    ) from exc
        raise CameraError(f"«{seleccion.nombre}» ya no aparece. Actualiza la lista de cámaras.")

    if USE_DIRECT_SHOW and sys.platform == "win32":
        try:
            return abrir_camara(seleccion, directshow=True)
        except CameraError:
            pass
    return abrir_camara(seleccion, directshow=False)


def etiqueta_camara(seleccion):
    return seleccion.etiqueta if isinstance(seleccion, CameraDevice) else f"Cámara {seleccion} (índice manual)"
