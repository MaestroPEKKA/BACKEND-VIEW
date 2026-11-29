"""Captura local en segundo plano. La interfaz consulta solo el último fotograma."""
from dataclasses import dataclass, replace
import logging
from pathlib import Path
import random
from threading import Event, Lock, Thread
from time import monotonic

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision
from pygame import error as mixer_error, mixer

from src.camera.camera_devices import abrir_dispositivo, etiqueta_camara
from src.camera.camera_validator import CameraError
from src.camera.frame_capture import FrameCapture
from src.camera.posture_detector import PostureDetector
from src.camera.preview_stream import PreviewStream
from src.camera.reminder_audio import AudioRecordatorios
from src.data.episode_tracker import EpisodeTracker
from src.data.session_time import ConfigTiempo, TiempoSesion
from src.utils.config import PANEL_INTERVAL_SECONDS
from src.utils.resource_manager import cerrar_recursos, cerrar_sesion_con_episodios

_CAMARA_EN_USO = Lock()
_LOG = logging.getLogger(__name__)
_SRC = Path(__file__).resolve().parents[1]
_MAXIMO_SIN_PANEL = 15
_MAXIMO_SIN_IMAGEN = 8
_AUDIO = {
    "DORMIDO_SOMNOLENCIA_CRITICA": "weakup",
    "ESPALDA_CURVA": "advertencia",
}


@dataclass(frozen=True)
class MonitorStatus:
    fase: str = "Abriendo cámara"
    sesion_id: int | None = None
    jpeg: bytes | None = None
    url_vista: str = ""
    alertas: tuple = ()
    calibrados: int = 0
    calibrado: bool = False
    postura_visible: bool = False
    rostro_visible: bool = False
    error: str = ""
    aviso_audio: str = ""
    camara: str = ""
    aviso_camara: str = ""


class MonitorSession:
    def __init__(self, db, indice, segundos_ojos, segundos_postura, pausa_minutos, audio, *, config_tiempo=None):
        self.db = db
        self.indice = indice
        self.detector = PostureDetector(segundos_ojos, segundos_postura)
        self.tiempo = TiempoSesion(config_tiempo or ConfigTiempo(cada_pausa=pausa_minutos))
        self.audio = audio
        self._estado = MonitorStatus()
        self._ultimo_panel = monotonic()
        self._lock = Lock()
        self._detener = Event()
        self._recalibrar = Event()
        self._camara_pendiente = None
        self._hilo = Thread(target=self._ejecutar, name="backend-view-camera", daemon=True)

    def iniciar(self):
        self._hilo.start()

    def detener(self):
        self._detener.set()

    def recalibrar(self):
        self._recalibrar.set()

    def cambiar_camara(self, seleccion):
        with self._lock:
            if self._estado.fase != "Activa" or seleccion == self.indice or self._detener.is_set():
                return
            self._camara_pendiente = seleccion
            self._estado = replace(self._estado, fase="Cambiando cámara", aviso_camara="")

    def _tomar_cambio(self):
        with self._lock:
            seleccion = self._camara_pendiente
            self._camara_pendiente = None
            return seleccion

    def estado(self):
        with self._lock:
            self._ultimo_panel = monotonic()
            return self._estado

    def _publicar(self, **cambios):
        with self._lock:
            self._estado = replace(self._estado, **cambios)

    def _panel_cerrado(self, ahora):
        with self._lock:
            return ahora - self._ultimo_panel >= _MAXIMO_SIN_PANEL

    def _abrir_camara(self):
        return abrir_dispositivo(self.indice)

    def _esperar_imagen(self, captura):
        limite = monotonic() + _MAXIMO_SIN_IMAGEN
        while not self._detener.is_set() and monotonic() < limite:
            if captura.siguiente(-1) is not None:
                return True
        if not self._detener.is_set():
            raise CameraError("La cámara tardó demasiado en enviar una imagen.")
        return False

    @staticmethod
    def _cargar_modelos():
        pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(_SRC / "camera" / "pose_landmarker.task")),
            running_mode=vision.RunningMode.VIDEO,
        ))
        try:
            face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(_SRC / "camera" / "face_landmarker.task")),
                running_mode=vision.RunningMode.VIDEO,
            ))
        except Exception:
            cerrar_recursos(modelos=(pose,), cerrar_ventanas=False)
            raise
        return pose, face

    def _probar_nueva_camara(self, seleccion, pendientes):
        nueva = FrameCapture(lambda: abrir_dispositivo(seleccion))
        try:
            if not self._esperar_imagen(nueva):
                if not nueva.cerrar():
                    pendientes.append(nueva)
                return None
            pose, face = self._cargar_modelos()
        except Exception as exc:
            if not nueva.cerrar():
                pendientes.append(nueva)
            self._publicar(fase="Activa", aviso_camara=(
                f"No se pudo cambiar a {etiqueta_camara(seleccion)}. "
                f"Sigue activa la cámara anterior. {exc}"
            ))
            return None
        return nueva, pose, face

    def _ejecutar(self):
        if not _CAMARA_EN_USO.acquire(blocking=False):
            self._publicar(fase="Finalizada", error="Ya hay otro monitoreo abierto en esta aplicación.")
            return

        captura = stream = pose = face = sesion_id = None
        audio_disponible = False
        sonidos = None
        tipo_anterior = None
        tracker = EpisodeTracker()
        pendientes = []
        error = ""
        try:
            captura = FrameCapture(self._abrir_camara)
            if not self._esperar_imagen(captura):
                return
            self._publicar(fase="Cargando modelos")
            pose, face = self._cargar_modelos()
            if self._detener.is_set():
                return
            try:
                stream = PreviewStream()
                captura.stream = stream
            except OSError:
                _LOG.warning("Se usará la vista previa integrada", exc_info=True)
            if self.audio:
                try:
                    mixer.init()
                    audio_disponible = True
                    sonidos = AudioRecordatorios(_SRC / "alerts")
                except Exception:
                    _LOG.warning("No se pudo iniciar el audio", exc_info=True)
                    self._publicar(aviso_audio="Audio no disponible. Las alertas visuales siguen activas.")

            sesion_id = self.db.iniciar_sesion()
            self.tiempo.iniciar()
            self._publicar(
                fase="Activa", sesion_id=sesion_id, camara=etiqueta_camara(self.indice),
                url_vista=stream.url if stream else "",
            )
            inicio = monotonic()
            siguiente_vista = ultima_imagen = inicio
            ultimo_timestamp = -1
            secuencia = -1
            while not self._detener.is_set():
                ahora = monotonic()
                if self._panel_cerrado(ahora):
                    break
                seleccion = self._tomar_cambio()
                if seleccion is not None:
                    pendientes[:] = [anterior for anterior in pendientes if anterior.viva]
                    if pendientes:
                        self._publicar(
                            fase="Activa", aviso_camara="Espera a que el sistema libere la cámara anterior."
                        )
                        continue
                    if audio_disponible:
                        try:
                            mixer.music.stop()
                        except Exception:
                            _LOG.warning("No se pudo detener la alerta durante el cambio", exc_info=True)
                        tipo_anterior = None
                    cambio = self._probar_nueva_camara(seleccion, pendientes)
                    if cambio:
                        modelos_anteriores = (pose, face)
                        nueva, pose, face = cambio
                        if not captura.cerrar():
                            _LOG.warning("La cámara anterior tarda en detenerse")
                            pendientes.append(captura)
                        if stream:
                            stream.publicar(None)
                        captura = nueva
                        captura.stream = stream
                        secuencia = -1
                        errores = cerrar_recursos(modelos=modelos_anteriores, cerrar_ventanas=False)
                        if errores:
                            _LOG.warning("Problemas al liberar los recursos de la cámara anterior: %s", errores)
                        for episodio in tracker.finalizar_todos():
                            self.db.registrar_episodio(sesion_id, episodio)
                        self.detector.recalibrar()
                        self.indice = seleccion
                        ahora = siguiente_vista = ultima_imagen = monotonic()
                        self._publicar(
                            fase="Activa", camara=etiqueta_camara(seleccion), jpeg=None,
                            alertas=(), calibrados=0, calibrado=False,
                            postura_visible=False, rostro_visible=False,
                        )
                    if self._detener.is_set():
                        break

                if self._recalibrar.is_set():
                    self._recalibrar.clear()
                    self.detector.recalibrar()

                muestra = captura.siguiente(secuencia)
                if self._detener.is_set():
                    break
                if muestra is None:
                    if monotonic() - ultima_imagen >= _MAXIMO_SIN_IMAGEN:
                        raise CameraError("La cámara dejó de enviar imágenes. Revisa la conexión.")
                    continue
                secuencia, capturado, frame = muestra
                ultima_imagen = capturado
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                imagen = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                timestamp = max(ultimo_timestamp + 1, int((capturado - inicio) * 1000))
                ultimo_timestamp = timestamp
                alertas, calibrado, frame = self.detector.analizar_y_dibujar(
                    frame, pose.detect_for_video(imagen, timestamp), face.detect_for_video(imagen, timestamp),
                    dibujar=stream is None,
                )
                captura.marcas = self.detector.marcas

                iniciados, terminados = tracker.actualizar(alertas)
                for episodio in terminados:
                    self.db.registrar_episodio(sesion_id, episodio)
                for alerta in iniciados:
                    self.db.registrar_alerta(sesion_id, alerta, "Inicio de episodio")

                if audio_disponible:
                    tipo = next((base for alerta, base in _AUDIO.items() if alerta in alertas), None)
                    if tipo != tipo_anterior:
                        try:
                            mixer.music.stop()
                            if tipo:
                                nombre = f"{tipo}{random.choice(('', '2', '3'))}.mp3"
                                mixer.music.load(str(_SRC / "alerts" / nombre))
                                mixer.music.play(loops=-1)
                            tipo_anterior = tipo
                        except Exception:
                            _LOG.warning("No se pudo reproducir la alerta", exc_info=True)
                            self._publicar(aviso_audio="Falló el sonido de alerta. Revisa la salida de audio.")
                            mixer.quit()
                            audio_disponible = False

                if audio_disponible and sonidos is not None:
                    try:
                        sonidos.actualizar(self.tiempo, alarma_activa=tipo_anterior is not None)
                    except (OSError, mixer_error):
                        _LOG.warning("No se pudo reproducir el recordatorio", exc_info=True)
                        self._publicar(aviso_audio="Falló un sonido de recordatorio. El aviso visual sigue activo.")

                if ahora >= siguiente_vista:
                    jpeg = None
                    if stream is None:
                        ok, imagen_jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                        jpeg = imagen_jpeg.tobytes() if ok else None
                    self._publicar(
                        jpeg=jpeg,
                        alertas=tuple(alertas),
                        calibrados=self.detector.calib_frames_count,
                        calibrado=calibrado,
                        postura_visible=self.detector.postura_visible,
                        rostro_visible=self.detector.rostro_visible,
                    )
                    siguiente_vista = ahora + PANEL_INTERVAL_SECONDS

        except CameraError as exc:
            error = str(exc)
        except Exception as exc:
            _LOG.exception("Falló el monitoreo")
            error = f"No se pudo continuar el monitoreo: {exc}"
        finally:
            self.tiempo.finalizar()
            self._publicar(fase="Cerrando sesión")
            try:
                errores = []
                if captura and not captura.cerrar():
                    pendientes.append(captura)
                if stream:
                    try:
                        stream.cerrar()
                    except Exception as exc:
                        errores.append(f"vista previa: {exc}")
                errores += cerrar_recursos(
                    detener_audio=mixer.quit if audio_disponible else None,
                    modelos=(pose, face), cerrar_ventanas=False
                )
                errores += cerrar_sesion_con_episodios(self.db, sesion_id, tracker)
                if errores:
                    _LOG.error("Problemas al cerrar la sesión: %s", errores)
                    error = " ".join(filter(None, (error, "Hubo un error al cerrar o exportar la sesión. Revisa la terminal.")))
            finally:
                if any(anterior.viva for anterior in pendientes):
                    _LOG.warning("El controlador de cámara todavía no ha devuelto el control")
                    self._publicar(
                        fase="Finalizada", jpeg=None, url_vista="",
                        error=f"{error} El controlador de cámara sigue ocupado. Desconecta la cámara o reinicia la aplicación.".strip(),
                    )
                    for anterior in pendientes:
                        anterior.cerrar(timeout=None)
                _CAMARA_EN_USO.release()
                self._publicar(fase="Finalizada", error=error, jpeg=None, url_vista="")
