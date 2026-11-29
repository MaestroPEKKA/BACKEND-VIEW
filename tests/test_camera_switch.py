from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

from src.camera.camera_devices import CameraDevice, abrir_dispositivo, listar_camaras
from src.camera.camera_validator import CameraError
from src.camera.frame_capture import FrameCapture
from src.camera.monitor_session import MonitorSession
from src.data.storage import StorageManager


class CameraSwitchTests(unittest.TestCase):
    def test_selector_manual_funciona_sin_el_paquete_de_enumeracion(self):
        with patch.dict(sys.modules, {"cv2_enumerate_cameras": None}), patch(
            "src.camera.camera_devices.abrir_camara"
        ) as abrir:
            self.assertEqual(listar_camaras(), [])
            self.assertIs(abrir_dispositivo(1), abrir.return_value)
            self.assertEqual(abrir.call_args.args, (1,))

    def test_resuelve_el_indice_actual_y_conserva_el_backend(self):
        seleccion = CameraDevice(0, "Webcam", cv2.CAP_DSHOW, "usb/webcam")
        orden_actual = [
            CameraDevice(0, "Capturadora", cv2.CAP_DSHOW, "usb/capturadora"),
            CameraDevice(1, "Webcam", cv2.CAP_DSHOW, "USB/WEBCAM"),
        ]
        with patch("src.camera.camera_devices.listar_camaras", return_value=orden_actual), patch(
            "src.camera.camera_devices.abrir_camara"
        ) as abrir:
            self.assertIs(abrir_dispositivo(seleccion), abrir.return_value)
            abrir.assert_called_once_with(1, backend=cv2.CAP_DSHOW)

    def test_una_camara_desconectada_no_abre_otro_dispositivo_con_su_indice(self):
        seleccion = CameraDevice(0, "Webcam", cv2.CAP_DSHOW, "usb/webcam")
        otra = CameraDevice(0, "Capturadora", cv2.CAP_DSHOW, "usb/capturadora")
        with patch("src.camera.camera_devices.listar_camaras", return_value=[otra]), patch(
            "src.camera.camera_devices.abrir_camara"
        ) as abrir:
            with self.assertRaisesRegex(CameraError, "ya no aparece"):
                abrir_dispositivo(seleccion)
            abrir.assert_not_called()

    def esperar_estado(self, monitor, coincide):
        limite = monotonic() + 3
        while monotonic() < limite:
            estado = monitor.estado()
            if coincide(estado):
                return estado
            sleep(.01)
        self.fail(f"Estado inesperado: {monitor.estado().fase}")

    def probar_cambio(self, destino_entrega_video):
        frame = np.zeros((40, 60, 3), dtype=np.uint8)
        original, destino = MagicMock(), MagicMock()

        def leer():
            sleep(.01)
            return True, frame

        original.read.side_effect = leer
        if destino_entrega_video:
            destino.read.side_effect = leer
        else:
            destino.read.return_value = (False, None)

        origen = CameraDevice(0, "Capturadora", cv2.CAP_DSHOW)
        webcam = CameraDevice(1, "Webcam", cv2.CAP_DSHOW)
        modelos = {tipo: (MagicMock(), MagicMock()) for tipo in ("PoseLandmarker", "FaceLandmarker")}
        for par in modelos.values():
            for modelo in par:
                modelo.detect_for_video.return_value = SimpleNamespace(pose_landmarks=[], face_landmarks=[])
        with ExitStack() as contextos:
            carpeta = contextos.enter_context(TemporaryDirectory())
            contextos.enter_context(patch("src.camera.monitor_session.mp.Image"))
            contextos.enter_context(patch(
                "src.camera.monitor_session.abrir_dispositivo", side_effect=[original, destino]
            ))
            for clase in ("PoseLandmarker", "FaceLandmarker"):
                contextos.enter_context(patch(
                    f"src.camera.monitor_session.vision.{clase}.create_from_options", side_effect=modelos[clase]
                ))

            db = StorageManager(Path(carpeta) / "prueba.db")
            monitor = MonitorSession(db, origen, 1.0, 1.5, 0, False)
            monitor.iniciar()
            try:
                inicial = self.esperar_estado(monitor, lambda e: e.fase == "Activa")
                with patch.object(monitor.detector, "recalibrar", wraps=monitor.detector.recalibrar) as recalibrar:
                    monitor.cambiar_camara(webcam)
                    actual = self.esperar_estado(
                        monitor, lambda e: e.fase == "Activa" and (e.camara != inicial.camara or e.aviso_camara)
                    )
                    self.assertEqual(actual.sesion_id, inicial.sesion_id)
                    if destino_entrega_video:
                        self.assertIn("Webcam", actual.camara)
                        original.release.assert_called_once()
                        recalibrar.assert_called_once()
                        for viejo, nuevo in modelos.values():
                            viejo.close.assert_called_once()
                            nuevo.close.assert_not_called()
                    else:
                        self.assertIn("Capturadora", actual.camara)
                        self.assertIn("Sigue activa", actual.aviso_camara)
                        original.release.assert_not_called()
                        destino.release.assert_called_once()
                        recalibrar.assert_not_called()
            finally:
                monitor.detener()
                monitor._hilo.join(3)
            self.assertEqual(len(db.obtener_historial()), 1)
            original.release.assert_called_once()
            destino.release.assert_called_once()

    def test_cambio_a_la_webcam_recalibra_y_conserva_la_sesion(self):
        self.probar_cambio(destino_entrega_video=True)

    def test_cambio_fallido_conserva_la_camara_anterior(self):
        self.probar_cambio(destino_entrega_video=False)

    def test_bloqueo_del_controlador_reserva_camara_hasta_que_se_libere(self):
        frame = np.zeros((40, 60, 3), dtype=np.uint8)
        bloqueada, desbloquear = Event(), Event()
        cap = MagicMock()

        def leer():
            if not bloqueada.is_set():
                bloqueada.set()
                return True, frame
            desbloquear.wait(5)
            return True, frame

        cap.read.side_effect = leer
        cerrar_original = FrameCapture.cerrar

        def cerrar_rapido(captura, timeout=0.05):
            return cerrar_original(captura, timeout=timeout)

        modelo = MagicMock()
        modelo.detect_for_video.return_value = SimpleNamespace(pose_landmarks=[], face_landmarks=[])
        with TemporaryDirectory() as carpeta, patch.object(FrameCapture, "cerrar", cerrar_rapido), patch(
            "src.camera.monitor_session._MAXIMO_SIN_IMAGEN", 0.3
        ), patch("src.camera.monitor_session.mp.Image"), patch(
            "src.camera.monitor_session.abrir_dispositivo", return_value=cap
        ), patch.object(MonitorSession, "_cargar_modelos", return_value=(modelo, modelo)):
            db = StorageManager(Path(carpeta) / "prueba.db")
            monitor = MonitorSession(db, 0, 15, 7, 0, False)
            monitor.iniciar()
            try:
                estado = self.esperar_estado(monitor, lambda e: e.fase == "Finalizada")
                self.assertIn("sigue ocupado", estado.error)
                self.assertEqual(len(db.obtener_historial()), 1)
                otra = MonitorSession(db, 0, 15, 7, 0, False)
                otra.iniciar()
                otra._hilo.join(2)
                self.assertIn("otro monitoreo", otra.estado().error)
                cap.release.assert_not_called()
            finally:
                desbloquear.set()
                monitor.detener()
                monitor._hilo.join(3)
            cap.release.assert_called_once()
            self.assertFalse(monitor._hilo.is_alive())


if __name__ == "__main__":
    unittest.main()
