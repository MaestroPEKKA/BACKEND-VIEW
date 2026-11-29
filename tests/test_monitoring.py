import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from threading import Event
from time import sleep
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from src.camera.monitor_session import MonitorSession
from src.camera.posture_detector import PostureDetector
from src.data.episode_tracker import Episode
from src.data.storage import StorageManager
from src.ui.monitor_panel import estados_monitoreo
from src.utils.config import MAX_CALIB_FRAMES


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.ahora = 0.0
        self.detector = PostureDetector(eye_seconds=1.0, posture_seconds=1.5, clock=lambda: self.ahora)
        self.frame = np.zeros((100, 100, 3), dtype=np.uint8)
        self.pose = [SimpleNamespace(x=.5, y=.25, visibility=1.0) for _ in range(13)]
        self.pose[11].y = self.pose[12].y = .50
        self.face = [SimpleNamespace(x=.5, y=.5) for _ in range(468)]
        self.cambiar_apertura(.03)
        for _ in range(MAX_CALIB_FRAMES):
            self.analizar(.02)
        self.assertTrue(self.detector.calibrated)
        self.ahora = 10.0

    def cambiar_apertura(self, apertura, apertura_derecha=None):
        if apertura_derecha is None:
            apertura_derecha = apertura
        for indices, apertura in (
            (self.detector.LEFT_EYE, apertura), (self.detector.RIGHT_EYE, apertura_derecha)
        ):
            puntos = [(0.4, .5), (.46, .5-apertura), (.54, .5-apertura),
                      (.6, .5), (.54, .5+apertura), (.46, .5+apertura)]
            for indice, (x, y) in zip(indices, puntos):
                self.face[indice] = SimpleNamespace(x=x, y=y)

    def analizar(self, paso=.25, rostro=True):
        self.ahora += paso
        alertas, _, _ = self.detector.analizar_y_dibujar(
            self.frame, SimpleNamespace(pose_landmarks=[self.pose]),
            SimpleNamespace(face_landmarks=[self.face] if rostro else []),
        )
        return alertas

    def test_ojos_cerrados_requieren_tiempo_y_datos_continuos(self):
        self.cambiar_apertura(.004)
        for _ in range(4):
            self.assertEqual(self.analizar(), [])
        self.assertEqual(self.analizar(rostro=False), [])
        self.assertFalse(self.detector.rostro_visible)
        for _ in range(4):
            self.assertEqual(self.analizar(), [])
        self.assertEqual(self.analizar(), ["DORMIDO_SOMNOLENCIA_CRITICA"])
        self.assertEqual(self.analizar(paso=2.0), [])

    def test_postura_sostenida_y_recalibracion(self):
        self.pose[11].y = self.pose[12].y = .6
        for _ in range(6):
            self.assertEqual(self.analizar(), [])
        self.assertEqual(self.analizar(), ["ESPALDA_CURVA"])
        self.detector.recalibrar()
        self.assertEqual(self.analizar(), [])
        self.assertFalse(self.detector.calibrated)

    def test_alarma_a_los_15_segundos_con_ambos_ojos_cerrados(self):
        self.detector = PostureDetector(clock=lambda: self.ahora)
        for _ in range(MAX_CALIB_FRAMES):
            self.analizar()
        self.cambiar_apertura(.004, .03)
        for _ in range(61):
            self.assertEqual(self.analizar(), [])
        self.cambiar_apertura(.004)
        for _ in range(60):
            self.assertEqual(self.analizar(), [])
        self.cambiar_apertura(.03)
        self.assertEqual(self.analizar(), [])
        self.cambiar_apertura(.004)
        for _ in range(60):
            self.assertEqual(self.analizar(), [])
        self.assertEqual(self.analizar(), ["DORMIDO_SOMNOLENCIA_CRITICA"])

    def test_alarma_de_postura_a_los_7_segundos_continuos(self):
        self.detector = PostureDetector(clock=lambda: self.ahora)
        for _ in range(MAX_CALIB_FRAMES):
            self.analizar()
        self.pose[11].y = self.pose[12].y = .6
        for _ in range(28):
            self.assertEqual(self.analizar(), [])
        self.pose[11].y = self.pose[12].y = .5
        self.assertEqual(self.analizar(), [])
        self.pose[11].y = self.pose[12].y = .6
        for _ in range(28):
            self.assertEqual(self.analizar(), [])
        self.assertEqual(self.analizar(), ["ESPALDA_CURVA"])

    def test_indicador_distinto_para_senal_perdida(self):
        self.assertEqual(
            estados_monitoreo((), True, True, False, False),
            ("Conectada", "Postura sin datos", "Rostro no visible"),
        )


class SessionTests(unittest.TestCase):
    def test_cabeceo_registrado_en_resumen_y_detalle(self):
        with tempfile.TemporaryDirectory() as carpeta:
            db = StorageManager(Path(carpeta) / "prueba.db")
            sesion = db.iniciar_sesion()
            ahora = datetime.now()
            db.registrar_episodio(sesion, Episode("CABECEO_SOMNOLENCIA", ahora, ahora, 2.5))
            db.finalizar_sesion(sesion)
            historial = db.obtener_historial().iloc[0]
            self.assertEqual(historial.Episodios_Cabeceo, 1)
            self.assertEqual(historial.Episodios_Cierre_Ojos, 0)
            self.assertEqual(historial.Episodios_Somnolencia, 1)
            self.assertEqual(historial.Tiempo_Alerta_Somnolencia_Segundos, 2.5)
            self.assertEqual(db.obtener_episodios(sesion).iloc[0].tipo_alerta, "CABECEO_SOMNOLENCIA")

    def test_cierre_de_monitoreo_guarda_episodio_y_libera_camara(self):
        cap, pose, face = MagicMock(), MagicMock(), MagicMock()
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        cap.read.return_value = (True, frame)
        procesado = Event()

        def analizar(*_, **__):
            procesado.set()
            sleep(.01)
            return ["CABECEO_SOMNOLENCIA"], True, frame

        with tempfile.TemporaryDirectory() as carpeta, patch(
            "src.camera.monitor_session.MonitorSession._abrir_camara", return_value=cap
        ), patch(
            "src.camera.monitor_session.vision.PoseLandmarker.create_from_options", return_value=pose
        ), patch(
            "src.camera.monitor_session.vision.FaceLandmarker.create_from_options", return_value=face
        ), patch("src.camera.monitor_session.mp.Image"), patch("src.camera.monitor_session.PostureDetector") as detector:
            detector.return_value.analizar_y_dibujar.side_effect = analizar
            db = StorageManager(Path(carpeta) / "prueba.db")
            monitor = MonitorSession(db, 0, 1.0, 1.5, 0, False)
            monitor.iniciar()
            try:
                self.assertTrue(procesado.wait(3))
                self.assertEqual(monitor.estado().fase, "Activa")
            finally:
                monitor.detener()
                monitor._hilo.join(3)
            self.assertEqual(monitor.estado().fase, "Finalizada")
            self.assertEqual(monitor.estado().error, "")
            self.assertEqual(db.obtener_historial().iloc[0].Episodios_Cabeceo, 1)
            cap.release.assert_called_once()
            pose.close.assert_called_once()
            face.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
