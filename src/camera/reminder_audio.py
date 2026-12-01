"""Reproduce los recordatorios sin competir con la alarma de cámara."""
from random import choice

from pygame import mixer


_ARCHIVOS = {
    "pausa": ("Descanzo_1.mp3", "Descanzo_2.mp3"),
    "agua": ("Agua_1.mp3",),
    "desayuno": ("Comida.wav",),
    "almuerzo": ("Comida.wav",),
    "cena": ("Comida.wav",),
    "pausa_terminada": ("Regreso.wav",),
    "desayuno_terminado": ("Regreso.wav",),
    "almuerzo_terminado": ("Regreso.wav",),
    "cena_terminado": ("Regreso.wav",),
}


class AudioRecordatorios:
    def __init__(self, carpeta):
        self._carpeta = carpeta
        self._canal = mixer.Channel(0)
        self._sonidos = {}
        self._activo = None

    def actualizar(self, tiempo, alarma_activa):
        estado = tiempo.estado()
        if self._activo is not None and (alarma_activa or self._activo not in estado.avisos):
            self._canal.stop()
            self._activo = None
        if alarma_activa or self._canal.get_busy():
            return

        clave = tiempo.tomar_aviso_sonoro()
        if clave is not None:
            nombre = choice(_ARCHIVOS[clave])
            if nombre not in self._sonidos:
                self._sonidos[nombre] = mixer.Sound(str(self._carpeta / nombre))
            self._canal.play(self._sonidos[nombre])
            self._activo = clave
