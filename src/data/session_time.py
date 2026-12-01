"""Cronómetro de sesión y recordatorios por intervalo o por hora local."""
from dataclasses import dataclass
from datetime import datetime, time
from threading import Lock
from time import monotonic


@dataclass(frozen=True)
class ConfigTiempo:
    cada_pausa: int = 0
    duracion_pausa: int = 5
    cada_agua: int = 0
    cada_estiramiento: int = 0
    desayuno: time | None = None
    almuerzo: time | None = None
    cena: time | None = None
    duracion_comida: int = 30

    def recordatorios(self):
        return {
            "agua": self.cada_agua,
            "estiramiento": self.cada_estiramiento,
        }

    def comidas(self):
        return {"desayuno": self.desayuno, "almuerzo": self.almuerzo, "cena": self.cena}


@dataclass(frozen=True)
class EstadoTiempo:
    activo: bool
    sesion: float
    pantalla: float
    restante_pausa: float | None
    hasta_pausa: float | None
    avisos: tuple[str, ...]
    eventos: tuple[tuple[str, int], ...] = ()
    comidas_restantes: tuple[tuple[str, float], ...] = ()


class TiempoSesion:
    def __init__(self, config=ConfigTiempo(), clock=monotonic, *, hora_local=datetime.now):
        self._config = config
        self._clock = clock
        self._hora_local = hora_local
        self._lock = Lock()
        self._inicio = self._fin = None
        self._inicio_pausa = self._fin_pausa = None
        self._descansado = self._pantalla_ultima_pausa = 0
        self._recordatorios = {}
        self._comidas_avisadas = {}
        self._fin_comidas = {}
        self._avisos = set()
        self._versiones_aviso = {}
        self._sonidos_pendientes = {}

    def iniciar(self):
        with self._lock:
            if self._inicio is None:
                self._inicio = self._clock()
                self._programar_recordatorios(self._inicio, self._config.recordatorios())

    def configurar(self, config):
        with self._lock:
            ahora = self._clock()
            self._actualizar(ahora)
            anterior = self._config
            self._config = config
            if self._inicio is not None and self._fin is None:
                cambios = {clave: minutos for clave, minutos in config.recordatorios().items()
                           if anterior.recordatorios()[clave] != minutos}
                self._programar_recordatorios(ahora, cambios)
                horas_anteriores = anterior.comidas()
                for clave, hora in config.comidas().items():
                    if horas_anteriores[clave] != hora:
                        self._quitar_aviso(clave)
                if anterior.cada_pausa != config.cada_pausa:
                    self._pantalla_ultima_pausa = self._pantalla(ahora)

    def descansar(self):
        with self._lock:
            ahora = self._clock()
            self._actualizar(ahora)
            if self._inicio is not None and self._fin is None and self._inicio_pausa is None:
                self._abrir_pausa(ahora)

    def terminar_pausa(self):
        with self._lock:
            ahora = self._clock()
            self._actualizar(ahora)
            if self._inicio_pausa is not None:
                self._cerrar_pausa(ahora)

    def finalizar(self):
        with self._lock:
            if self._inicio is not None and self._fin is None:
                ahora = self._clock()
                self._actualizar(ahora)
                if self._inicio_pausa is not None:
                    self._cerrar_pausa(ahora)
                self._fin = ahora
                self._fin_comidas.clear()
                self._avisos.clear()
                self._sonidos_pendientes.clear()

    def confirmar(self, clave):
        with self._lock:
            self._quitar_aviso(clave)

    def tomar_aviso_sonoro(self):
        with self._lock:
            clave = next(iter(self._sonidos_pendientes), None)
            self._sonidos_pendientes.pop(clave, None)
            return clave

    def _avisar(self, clave, *, sonido=False):
        self._avisos.add(clave)
        self._versiones_aviso[clave] = self._versiones_aviso.get(clave, 0) + 1
        if sonido:
            self._sonidos_pendientes.setdefault(clave, None)

    def _quitar_aviso(self, clave):
        self._avisos.discard(clave)
        self._sonidos_pendientes.pop(clave, None)

    def estado(self):
        with self._lock:
            ahora = self._clock() if self._fin is None else self._fin
            self._actualizar(ahora)
            activo = self._inicio is not None and self._fin is None
            pantalla = self._pantalla(ahora)
            restante = self._fin_pausa - ahora if self._fin_pausa is not None else None
            hasta = None
            if activo and restante is None and self._config.cada_pausa:
                hasta = max(0, self._config.cada_pausa * 60 - (pantalla - self._pantalla_ultima_pausa))
            return EstadoTiempo(
                activo, ahora - self._inicio if self._inicio is not None else 0, pantalla,
                restante, hasta, tuple(sorted(self._avisos)),
                tuple((clave, version) for clave, version in self._versiones_aviso.items()
                      if clave in self._avisos),
                tuple((clave, fin - ahora) for clave, fin in self._fin_comidas.items()),
            )

    def _programar_recordatorios(self, ahora, cambios):
        for clave, minutos in cambios.items():
            self._quitar_aviso(clave)
            if minutos:
                self._recordatorios[clave] = ahora + minutos * 60
            else:
                self._recordatorios.pop(clave, None)

    def _actualizar(self, ahora):
        if self._inicio is None or self._fin is not None:
            return
        if self._fin_pausa is not None and ahora >= self._fin_pausa:
            self._cerrar_pausa(self._fin_pausa)
            self._avisar("pausa_terminada", sonido=True)
        cada_pausa = self._config.cada_pausa * 60
        if self._inicio_pausa is None and cada_pausa:
            if self._pantalla(ahora) - self._pantalla_ultima_pausa >= cada_pausa:
                self._abrir_pausa(ahora)
        for clave, siguiente in self._recordatorios.items():
            if ahora >= siguiente:
                intervalo = self._config.recordatorios()[clave] * 60
                saltos = int((ahora - siguiente) // intervalo) + 1
                self._recordatorios[clave] = siguiente + saltos * intervalo
                self._avisar(clave, sonido=clave == "agua")
        self._actualizar_comidas(ahora)

    def _actualizar_comidas(self, ahora):
        for clave, fin in tuple(self._fin_comidas.items()):
            if ahora >= fin:
                del self._fin_comidas[clave]
                self._quitar_aviso(clave)
                self._avisar(f"{clave}_terminado", sonido=True)

        local = self._hora_local()
        fecha = local.date()
        minuto = local.time().replace(second=0, microsecond=0)
        for clave, hora in self._config.comidas().items():
            if minuto == hora and self._comidas_avisadas.get(clave) != fecha:
                self._comidas_avisadas[clave] = fecha
                transcurrido = local.second + local.microsecond / 1_000_000
                self._fin_comidas[clave] = ahora + self._config.duracion_comida * 60 - transcurrido
                self._avisar(clave, sonido=True)

    def _pantalla(self, ahora):
        if self._inicio is None:
            return 0
        pausa_actual = ahora - self._inicio_pausa if self._inicio_pausa is not None else 0
        return max(0, ahora - self._inicio - self._descansado - pausa_actual)

    def _abrir_pausa(self, ahora):
        self._inicio_pausa = ahora
        self._fin_pausa = ahora + self._config.duracion_pausa * 60
        self._avisar("pausa", sonido=True)

    def _cerrar_pausa(self, ahora):
        self._descansado += ahora - self._inicio_pausa
        self._inicio_pausa = self._fin_pausa = None
        self._pantalla_ultima_pausa = self._pantalla(ahora)
        self._quitar_aviso("pausa")
