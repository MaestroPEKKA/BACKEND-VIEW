"""Configuración y lectura de los tiempos y recordatorios de la sesión."""
from datetime import time
from math import ceil

import streamlit as st

from src.data.session_time import ConfigTiempo, EstadoTiempo


_AVISOS = {
    "pausa": "Tu descanso está en curso. Puedes apartarte de la pantalla.",
    "agua": "Recordatorio para tomar agua.",
    "estiramiento": "Recordatorio para levantarte o estirarte un momento.",
    "desayuno": "Es hora del desayuno.",
    "almuerzo": "Es hora del almuerzo.",
    "cena": "Es hora de la cena.",
}

_REGRESOS = {
    "pausa_terminada": "Terminó tu descanso. Es hora de volver a la computadora.",
    "desayuno_terminado": "Terminó tu desayuno. Es hora de volver a la computadora.",
    "almuerzo_terminado": "Terminó tu almuerzo. Es hora de volver a la computadora.",
    "cena_terminado": "Terminó tu cena. Es hora de volver a la computadora.",
}

_EMERGENTES = {
    "pausa": "¿Qué tal un descanso?",
    "desayuno": "Es hora de comer · Desayuno",
    "almuerzo": "Es hora de comer · Almuerzo",
    "cena": "Es hora de comer · Cena",
    **_REGRESOS,
}


def mostrar_recordatorios(tiempo, estado):
    mostrados = st.session_state.setdefault("recordatorios_emergentes", {})
    for clave, version in estado.eventos:
        if clave in _EMERGENTES and mostrados.get(clave) != version:
            st.toast(_EMERGENTES[clave])
            mostrados[clave] = version

    for clave in estado.avisos:
        mensaje, accion = st.columns([4, 1], vertical_alignment="center")
        regreso = clave in _REGRESOS
        if regreso:
            mensaje.warning(_REGRESOS[clave])
        else:
            mensaje.info(_AVISOS[clave])
        accion.button(
            "Ya regresé" if regreso else "Entendido",
            key=f"aviso_{clave}", on_click=tiempo.confirmar, args=(clave,),
        )


def mostrar_tiempos(tiempo=None, estado=None):
    estado = estado or EstadoTiempo(False, 0, 0, None, None, ())
    sesion, pantalla, descanso = st.columns(3)
    sesion.metric("Tiempo de sesión", _hhmmss(estado.sesion))
    pantalla.metric("Tiempo en pantalla estimado", _hhmmss(estado.pantalla))
    descanso.metric("Descanso restante", _hhmmss(ceil(estado.restante_pausa)) if estado.restante_pausa is not None else "—")
    st.caption("Estimación de la sesión sin los descansos registrados. No mide el uso de otras aplicaciones.")
    if not estado.activo:
        st.caption("Inicia una sesión en Cámara para usar el cronómetro y recibir los recordatorios.")
        return
    if estado.hasta_pausa is not None:
        st.caption(f"Próximo descanso programado en {_hhmmss(ceil(estado.hasta_pausa))}.")
    for comida, restante in estado.comidas_restantes:
        st.caption(f"{comida.capitalize()} · tiempo restante {_hhmmss(ceil(restante))}.")
    if estado.restante_pausa is None:
        st.button("Iniciar descanso ahora", on_click=tiempo.descansar)
    else:
        st.button("Ya regresé del descanso", on_click=tiempo.terminar_pausa)


def configurar_tiempos(monitor):
    config = st.session_state.get("config_tiempo", ConfigTiempo())
    with st.form("config_tiempo_form"):
        pausas, recordatorios = st.columns(2)
        with pausas:
            st.subheader("Descansos")
            cada_pausa = st.number_input("Descanso automático cada (min)", 0, 480, config.cada_pausa)
            duracion = st.number_input("Duración del descanso (min)", 1, 120, config.duracion_pausa)
        with recordatorios:
            st.subheader("Recordatorios")
            agua = st.number_input("Tomar agua cada (min)", 0, 720, config.cada_agua)
            estiramiento = st.number_input("Estirarse cada (min)", 0, 720, config.cada_estiramiento)
        st.caption("Usa 0 para desactivar un intervalo.")
        st.subheader("Horarios de comida")
        duracion_comida = st.number_input("Duración de cada comida (min)", 1, 120, config.duracion_comida)
        campos = []
        for columna, (comida, hora) in zip(st.columns(3), config.comidas().items()):
            clave = f"hora_{comida}"
            if clave not in st.session_state:
                st.session_state[clave] = hora.strftime("%H:%M") if hora else ""
            campos.append(
                columna.text_input(comida.capitalize(), placeholder="HH:MM", max_chars=5, key=clave)
            )
        st.caption(
            "Hora local del equipo (HH:MM). Deja en blanco las comidas que quieras desactivar. "
            "La duración se aplica a las próximas comidas programadas. "
            "Al terminar cada comida se te pedirá confirmar tu regreso."
        )
        if st.form_submit_button("Guardar configuración"):
            try:
                desayuno, almuerzo, cena = (_leer_hora(campo) for campo in campos)
            except ValueError:
                st.error("Escribe una hora válida en formato de 24 horas, por ejemplo 12:37.")
                return
            nueva = ConfigTiempo(
                cada_pausa, duracion, agua, estiramiento, desayuno, almuerzo, cena,
                duracion_comida=duracion_comida,
            )
            st.session_state.config_tiempo = nueva
            if monitor:
                monitor.tiempo.configurar(nueva)
            st.success("Configuración guardada.")


def _leer_hora(texto):
    texto = texto.strip()
    if not texto:
        return None
    hora = time.fromisoformat(texto)
    if hora.strftime("%H:%M") != texto:
        raise ValueError("La hora debe tener el formato HH:MM")
    return hora


def _hhmmss(segundos):
    minutos, segundos = divmod(int(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas:02}:{minutos:02}:{segundos:02}"
