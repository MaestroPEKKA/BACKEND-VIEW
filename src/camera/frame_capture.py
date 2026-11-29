"""Lee la cámara continuamente y comparte un único fotograma con el detector."""
from threading import Condition, Event, Thread
from time import monotonic

import cv2

from src.camera.camera_validator import CameraError, leer_fotograma

_INTERVALO_VIDEO = 1 / 24


def dibujar_marcas(frame, marcas):
    for centro, radio, color in marcas:
        cv2.circle(frame, centro, radio, color, -1)


class FrameCapture:
    def __init__(self, abrir_camara, stream=None):
        self._abrir_camara = abrir_camara
        self.stream = stream
        self._cambio = Condition()
        self._detener = Event()
        self._fotograma = None
        self._secuencia = -1
        self._error = None
        self.marcas = ()
        self._hilo = Thread(target=self._capturar, name="backend-view-capture", daemon=True)
        self._hilo.start()

    def siguiente(self, anterior):
        with self._cambio:
            self._cambio.wait_for(
                lambda: self._secuencia != anterior or self._error is not None, timeout=0.15
            )
            if self._error:
                raise self._error
            return self._fotograma if self._secuencia != anterior else None

    @property
    def viva(self):
        return self._hilo.is_alive()

    def cerrar(self, timeout=3):
        self._detener.set()
        self._hilo.join(timeout=timeout)
        return not self.viva

    def _capturar(self):
        cap = None
        previa = 0
        try:
            cap = self._abrir_camara()
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            while not self._detener.is_set():
                frame = leer_fotograma(cap)
                ahora = monotonic()
                if self._detener.is_set():
                    break
                if frame.shape[1] > 640:
                    altura = max(1, int(frame.shape[0] * 640 / frame.shape[1]))
                    frame = cv2.resize(frame, (640, altura), interpolation=cv2.INTER_AREA)
                frame = cv2.flip(frame, 1)
                with self._cambio:
                    self._secuencia += 1
                    self._fotograma = (self._secuencia, ahora, frame)
                    self._cambio.notify_all()
                stream = self.stream
                if stream and ahora >= previa:
                    vista = frame.copy()
                    dibujar_marcas(vista, self.marcas)
                    ok, jpeg = cv2.imencode(".jpg", vista, [cv2.IMWRITE_JPEG_QUALITY, 72])
                    if ok:
                        stream.publicar(jpeg.tobytes())
                    previa = max(previa + _INTERVALO_VIDEO, ahora)
                if self._detener.wait(0.001):
                    break
        except Exception as exc:
            with self._cambio:
                self._error = CameraError(str(exc))
                self._cambio.notify_all()
        finally:
            try:
                if cap is not None:
                    cap.release()
            finally:
                with self._cambio:
                    self._fotograma = None
                    self._cambio.notify_all()
