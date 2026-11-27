"""Calibración y detección de señales a partir de landmarks de MediaPipe."""
from math import hypot, isfinite
from time import monotonic

from src.camera.frame_capture import dibujar_marcas

from src.utils.config import (
    CABECEO_RATIO_FACTOR,
    DROP_THRESHOLD_RATIO,
    EAR_MULTIPLIER_THRESHOLD,
    EYE_CLOSURE_SECONDS,
    HEAD_DROP_SECONDS,
    MAX_CALIB_FRAMES,
    MAX_FRAME_GAP_SECONDS,
    POSTURE_SECONDS,
)


class PostureDetector:
    LEFT_EYE = (33, 160, 158, 133, 153, 144)
    RIGHT_EYE = (363, 385, 387, 263, 373, 380)

    def __init__(
        self,
        eye_seconds=EYE_CLOSURE_SECONDS,
        posture_seconds=POSTURE_SECONDS,
        clock=monotonic,
    ):
        self.eye_seconds = eye_seconds
        self.posture_seconds = posture_seconds
        self.clock = clock
        self.recalibrar()

    def recalibrar(self):
        self.calibrated = False
        self.marcas = ()
        self.postura_visible = False
        self.rostro_visible = False
        self.calib_frames_count = 0
        self.base_shoulder_height = 0.0
        self._umbrales_ojos = (0.0, 0.0)
        self._aperturas_totales = [0.0, 0.0]
        self._desde = {}
        self._ultimo_fotograma = None

    @staticmethod
    def _visible(landmark):
        return (
            isfinite(landmark.x) and isfinite(landmark.y)
            and 0 <= landmark.x <= 1 and 0 <= landmark.y <= 1
            and getattr(landmark, "visibility", 1.0) >= 0.5
        )

    @staticmethod
    def _ear(landmarks, indices, width, height):
        points = [(landmarks[i].x * width, landmarks[i].y * height) for i in indices]
        if not all(isfinite(x) and isfinite(y) and 0 <= x <= width and 0 <= y <= height
                   for x, y in points):
            return None

        def distance(i, j):
            return hypot(points[i][0] - points[j][0], points[i][1] - points[j][1])

        horizontal = distance(0, 3)
        if horizontal < 1:
            return None
        return (distance(1, 5) + distance(2, 4)) / (2 * horizontal)

    def _sostenida(self, tipo, condicion, segundos, ahora):
        if not condicion:
            self._desde.pop(tipo, None)
            return False
        return ahora - self._desde.setdefault(tipo, ahora) >= segundos

    def analizar_y_dibujar(self, frame, pose_result, face_result, *, dibujar=True):
        ahora = self.clock()
        if (self._ultimo_fotograma is not None
                and ahora - self._ultimo_fotograma > MAX_FRAME_GAP_SECONDS):
            self._desde.clear()
        self._ultimo_fotograma = ahora

        height, width = frame.shape[:2]
        pose = pose_result.pose_landmarks[0] if pose_result and pose_result.pose_landmarks else []
        face = face_result.face_landmarks[0] if face_result and face_result.face_landmarks else []
        self.postura_visible = len(pose) > 12 and all(self._visible(pose[i]) for i in (11, 12))
        aperturas = [self._ear(face, indices, width, height)
                     for indices in (self.LEFT_EYE, self.RIGHT_EYE)] if len(face) > 387 else []
        self.rostro_visible = bool(aperturas) and all(valor is not None for valor in aperturas)
        hombros = (pose[11].y + pose[12].y) / 2 if self.postura_visible else None

        if not self.calibrated and hombros is not None and self.rostro_visible:
            self.calib_frames_count += 1
            self.base_shoulder_height += (hombros - self.base_shoulder_height) / self.calib_frames_count
            for indice, apertura in enumerate(aperturas):
                self._aperturas_totales[indice] += apertura
            if self.calib_frames_count == MAX_CALIB_FRAMES:
                self._umbrales_ojos = tuple(
                    total / MAX_CALIB_FRAMES * EAR_MULTIPLIER_THRESHOLD
                    for total in self._aperturas_totales
                )
                self.calibrated = True

        alertas = []
        if self.calibrated:
            nariz_visible = self.postura_visible and self.rostro_visible and self._visible(pose[0])
            ojos_cerrados = self.rostro_visible and all(
                apertura < umbral for apertura, umbral in zip(aperturas, self._umbrales_ojos)
            )
            condiciones = (
                ("ESPALDA_CURVA",
                 hombros is not None and hombros > self.base_shoulder_height / DROP_THRESHOLD_RATIO,
                 self.posture_seconds),
                ("DORMIDO_SOMNOLENCIA_CRITICA",
                 ojos_cerrados, self.eye_seconds),
                ("CABECEO_SOMNOLENCIA",
                 nariz_visible and hombros - pose[0].y < CABECEO_RATIO_FACTOR, HEAD_DROP_SECONDS),
            )
            alertas = [tipo for tipo, condicion, segundos in condiciones
                       if self._sostenida(tipo, condicion, segundos, ahora)]

        marcas = []
        if self.postura_visible:
            for indice in (0, 11, 12):
                punto = pose[indice]
                if self._visible(punto):
                    marcas.append(((int(punto.x * width), int(punto.y * height)), 4, (70, 255, 80)))
        if self.rostro_visible:
            for indice in self.LEFT_EYE + self.RIGHT_EYE:
                punto = face[indice]
                marcas.append(((int(punto.x * width), int(punto.y * height)), 2, (255, 190, 60)))
        self.marcas = tuple(marcas)
        if dibujar:
            dibujar_marcas(frame, self.marcas)
        return alertas, self.calibrated, frame
