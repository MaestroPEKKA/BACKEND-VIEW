import unittest
from datetime import datetime, time

from src.data.session_time import ConfigTiempo, TiempoSesion


class TiempoSesionTests(unittest.TestCase):
    def setUp(self):
        self.ahora = 10
        self.reloj_local = datetime(2026, 11, 28, 7)

    def tiempo(self, **config):
        return TiempoSesion(
            ConfigTiempo(**config), clock=lambda: self.ahora, hora_local=lambda: self.reloj_local
        )

    def test_cronometro_automatico_descuenta_el_descanso_y_reanuda(self):
        tiempo = self.tiempo(cada_pausa=1, duracion_pausa=2)
        tiempo.iniciar()
        self.ahora = 69
        self.assertEqual(tiempo.estado().hasta_pausa, 1)
        self.ahora = 70
        estado = tiempo.estado()
        self.assertEqual(estado.restante_pausa, 120)
        self.assertIn("pausa", estado.avisos)
        self.ahora = 90
        self.assertEqual(tiempo.estado().pantalla, 60)
        self.ahora = 196
        estado = tiempo.estado()
        self.assertIsNone(estado.restante_pausa)
        self.assertEqual((estado.sesion, estado.pantalla), (186, 66))
        self.assertEqual(estado.hasta_pausa, 54)
        self.assertEqual(estado.avisos, ("pausa_terminada",))
        self.assertEqual(tiempo.tomar_aviso_sonoro(), "pausa_terminada")
        self.assertIsNone(tiempo.tomar_aviso_sonoro())
        self.assertEqual(tiempo.estado().avisos, ("pausa_terminada",))
        tiempo.confirmar("pausa_terminada")
        self.assertEqual(tiempo.estado().avisos, ())

    def test_descanso_manual_y_cierre_de_sesion_fijan_los_tiempos(self):
        tiempo = self.tiempo()
        tiempo.iniciar()
        self.ahora = 30
        tiempo.descansar()
        self.ahora = 46
        tiempo.terminar_pausa()
        self.ahora = 56
        tiempo.descansar()
        self.ahora = 61
        tiempo.finalizar()
        self.ahora = 1000
        estado = tiempo.estado()
        self.assertFalse(estado.activo)
        self.assertIsNone(estado.restante_pausa)
        self.assertEqual((estado.sesion, estado.pantalla), (51, 30))
        self.assertEqual(estado.avisos, ())

    def test_recordatorios_independientes_y_intervalo_desactivado(self):
        tiempo = self.tiempo(cada_agua=1, cada_estiramiento=2)
        tiempo.iniciar()
        self.ahora = 70
        self.assertEqual(tiempo.estado().avisos, ("agua",))
        tiempo.confirmar("agua")
        self.ahora = 129
        self.assertEqual(tiempo.estado().avisos, ())
        self.ahora = 130
        self.assertEqual(tiempo.estado().avisos, ("agua", "estiramiento"))
        tiempo.configurar(ConfigTiempo(cada_estiramiento=2))
        self.assertEqual(tiempo.estado().avisos, ("estiramiento",))
        self.ahora = 190
        self.assertEqual(tiempo.estado().avisos, ("estiramiento",))

    def test_comidas_siguen_la_hora_local_y_se_repiten_al_dia_siguiente(self):
        tiempo = self.tiempo(desayuno=time(7, 13), almuerzo=time(12, 37), cena=time(19, 4))
        tiempo.iniciar()
        for comida, hora, minuto in (("desayuno", 7, 13), ("almuerzo", 12, 37), ("cena", 19, 4)):
            self.reloj_local = datetime(2026, 11, 28, hora, minuto - 1, 59)
            self.assertEqual(tiempo.estado().avisos, ())
            self.reloj_local = datetime(2026, 11, 28, hora, minuto, 0)
            self.assertEqual(tiempo.estado().avisos, (comida,))
            tiempo.confirmar(comida)
            self.reloj_local = self.reloj_local.replace(second=20)
            self.assertEqual(tiempo.estado().avisos, ())
        self.reloj_local = datetime(2026, 11, 29, 7, 13)
        self.assertEqual(tiempo.estado().avisos, ("desayuno",))

    def test_comidas_pasadas_y_desactivacion(self):
        tiempo = self.tiempo(desayuno=time(6), almuerzo=time(12, 17))
        tiempo.iniciar()
        self.assertEqual(tiempo.estado().avisos, ())
        self.reloj_local = datetime(2026, 11, 28, 12, 17)
        self.assertEqual(tiempo.estado().avisos, ("almuerzo",))
        tiempo.configurar(ConfigTiempo(cena=time(12, 18)))
        self.assertEqual(tiempo.estado().avisos, ())
        self.reloj_local = self.reloj_local.replace(minute=18)
        self.assertEqual(tiempo.estado().avisos, ("cena",))
        tiempo.finalizar()
        self.assertEqual(tiempo.estado().avisos, ())

    def test_regreso_de_cada_comida_despues_de_su_duracion(self):
        for comida, hora in (("desayuno", 7), ("almuerzo", 12), ("cena", 19)):
            with self.subTest(comida=comida):
                self.ahora = 10
                self.reloj_local = datetime(2026, 11, 28, hora, 0, 5)
                tiempo = self.tiempo(duracion_comida=2, **{comida: time(hora)})
                tiempo.iniciar()
                self.assertEqual(tiempo.estado().comidas_restantes, ((comida, 115),))
                tiempo.confirmar(comida)
                self.ahora = 124
                self.assertEqual(tiempo.estado().avisos, ())
                self.ahora = 125
                estado = tiempo.estado()
                regreso = f"{comida}_terminado"
                self.assertEqual(estado.comidas_restantes, ())
                self.assertEqual(estado.avisos, (regreso,))
                self.assertEqual(tiempo.tomar_aviso_sonoro(), regreso)
                self.ahora = 500
                self.assertEqual(tiempo.estado().eventos, estado.eventos)
                self.assertIsNone(tiempo.tomar_aviso_sonoro())
                tiempo.confirmar(regreso)
                self.assertEqual(tiempo.estado().avisos, ())

    def test_regresos_simultaneos_se_confirman_por_separado(self):
        self.reloj_local = datetime(2026, 11, 28, 12)
        tiempo = self.tiempo(almuerzo=time(12), duracion_comida=1, duracion_pausa=1)
        tiempo.iniciar()
        tiempo.descansar()
        self.ahora = 70
        self.assertEqual(tiempo.estado().avisos, ("almuerzo_terminado", "pausa_terminada"))
        tiempo.confirmar("almuerzo_terminado")
        self.assertEqual(tiempo.estado().avisos, ("pausa_terminada",))
        tiempo.finalizar()
        self.assertEqual(tiempo.estado().avisos, ())
        self.assertIsNone(tiempo.tomar_aviso_sonoro())


if __name__ == "__main__":
    unittest.main()
