import unittest
from datetime import datetime, time
from pathlib import Path
from unittest.mock import patch

from src.camera.reminder_audio import AudioRecordatorios
from src.data.session_time import ConfigTiempo, TiempoSesion


class AudioRecordatoriosTests(unittest.TestCase):
    def test_reproduce_una_vez_y_respeta_la_prioridad_de_la_alarma(self):
        hora_local = datetime(2026, 11, 28, 12, 30)
        tiempo = TiempoSesion(ConfigTiempo(almuerzo=time(12, 30)), hora_local=lambda: hora_local)
        tiempo.iniciar()
        with patch("src.camera.reminder_audio.mixer") as mixer:
            canal = mixer.Channel.return_value
            canal.get_busy.return_value = False
            audio = AudioRecordatorios(Path("src/alerts"))
            audio.actualizar(tiempo, alarma_activa=True)
            canal.play.assert_not_called()
            audio.actualizar(tiempo, alarma_activa=False)
            mixer.Sound.assert_called_once_with(str(Path("src/alerts/Comida.wav")))
            canal.play.assert_called_once()
            audio.actualizar(tiempo, alarma_activa=False)
            canal.play.assert_called_once()
            tiempo.confirmar("almuerzo")
            audio.actualizar(tiempo, alarma_activa=False)
            canal.stop.assert_called_once()

    def test_agua_vuelve_a_sonar_en_el_siguiente_intervalo(self):
        ahora = [0]
        tiempo = TiempoSesion(ConfigTiempo(cada_agua=1), clock=lambda: ahora[0])
        tiempo.iniciar()
        for segundo in (60, 120):
            ahora[0] = segundo
            self.assertIn("agua", tiempo.estado().avisos)
            self.assertEqual(tiempo.tomar_aviso_sonoro(), "agua")
            self.assertIsNone(tiempo.tomar_aviso_sonoro())

    def test_descanso_confirmado_no_queda_pendiente(self):
        tiempo = TiempoSesion()
        tiempo.iniciar()
        tiempo.descansar()
        self.assertEqual(tiempo.tomar_aviso_sonoro(), "pausa")
        tiempo.terminar_pausa()
        tiempo.descansar()
        tiempo.confirmar("pausa")
        self.assertIsNone(tiempo.tomar_aviso_sonoro())
