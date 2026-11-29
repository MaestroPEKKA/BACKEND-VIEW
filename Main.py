"""Panel local de BACKEND VIEW."""
from base64 import b64encode
from pathlib import Path
import sqlite3

import altair as alt
import pandas as pd
import streamlit as st

from src.camera.camera_devices import etiquetas_dispositivos, listar_camaras
from src.camera.monitor_session import MonitorSession
from src.data.session_time import ConfigTiempo
from src.data.storage import StorageManager
from src.ui.monitor_panel import SIGNALS, mostrar_panel
from src.ui.ocean_theme import aplicar_tema, mostrar_cabecera, mostrar_marca, mostrar_video
from src.ui.session_time_panel import configurar_tiempos, mostrar_recordatorios, mostrar_tiempos
from src.utils.config import (
    CAMERA_INDEX, EYE_CLOSURE_SECONDS, MAX_CALIB_FRAMES, POSTURE_SECONDS, PANEL_INTERVAL_SECONDS,
)

PROJECT = Path(__file__).resolve().parent


@st.cache_resource
def get_storage():
    return StorageManager(PROJECT / "data" / "backend_view.db")


def mostrar_historial(db):
    st.header("Historial de sesiones")
    historial = db.obtener_historial()
    if historial.empty:
        st.info("Finaliza una sesión para ver su historial y descargar el reporte.")
        return

    metricas = st.columns(4)
    metricas[0].metric("Sesiones", len(historial))
    metricas[1].metric("Cambios de postura", int(historial.Episodios_Espalda_Curva.sum()))
    metricas[2].metric("Cierres de ojos", int(historial.Episodios_Cierre_Ojos.sum()))
    metricas[3].metric("Posibles cabeceos", int(historial.Episodios_Cabeceo.sum()))

    incidencias, detalle = st.tabs(["Incidencias por sesión", "Línea de tiempo"])
    with incidencias:
        columnas = {
            "Episodios_Espalda_Curva": "Postura",
            "Episodios_Cierre_Ojos": "Cierre de ojos",
            "Episodios_Cabeceo": "Cabeceo",
        }
        grafico = historial.set_index(historial.Sesion_ID.astype(str))[list(columnas)]
        st.bar_chart(grafico.rename(columns=columnas).rename_axis("Sesión"))
        st.download_button(
            "Descargar resumen de todas las sesiones",
            historial.to_csv(index=False).encode("utf-8-sig"),
            file_name="historial_general_ergo.csv",
            mime="text/csv",
        )

    with detalle:
        sesiones = historial.sort_values("Sesion_ID", ascending=False).set_index("Sesion_ID")
        opciones = list(sesiones.index)
        seleccion_previa = st.session_state.get("sesion_historial")
        sesion_id = st.selectbox(
            "Sesión finalizada", opciones, index=opciones.index(seleccion_previa) if seleccion_previa in opciones else 0,
            format_func=lambda id_: f"Sesión #{id_} · {sesiones.loc[id_, 'Inicio'][:19]}",
        )
        st.session_state.sesion_historial = sesion_id
        duracion = sesiones.loc[sesion_id, "Duracion_Total_Segundos"]
        st.caption(f"Duración de la sesión · {duracion} s")
        episodios = db.obtener_episodios(int(sesion_id))
        linea = episodios[["inicio", "fin", "tipo_alerta", "duracion_segundos"]].rename(columns={
            "inicio": "Inicio",
            "fin": "Fin",
            "tipo_alerta": "Señal",
            "duracion_segundos": "Duración (s)",
        })
        linea["Señal"] = linea["Señal"].map(lambda tipo: SIGNALS.get(tipo, tipo))
        if linea.empty:
            st.info("No hay episodios medidos para esta sesión.")
        else:
            if len(linea) > 500:
                st.caption("El gráfico muestra los últimos 500 episodios. La tabla y el CSV incluyen toda la sesión.")
            datos_grafico = linea.tail(500).copy()
            for columna in ("Inicio", "Fin"):
                datos_grafico[columna] = pd.to_datetime(datos_grafico[columna], format="ISO8601")
            tramos = alt.Chart(datos_grafico).mark_bar(size=16).encode(
                x=alt.X("Inicio:T", title="Hora"),
                x2="Fin:T",
                y=alt.Y("Señal:N", title=None),
                color=alt.Color("Señal:N", legend=None),
                tooltip=["Señal:N", "Inicio:T", "Fin:T", alt.Tooltip("Duración (s):Q", format=".2f")],
            )
            st.altair_chart(tramos, use_container_width=True)
            st.dataframe(linea, hide_index=True, use_container_width=True)
        st.download_button(
            "Descargar episodios de esta sesión",
            linea.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"episodios_sesion_{sesion_id}.csv",
            mime="text/csv",
        )


@st.fragment(run_every=PANEL_INTERVAL_SECONDS)
def actualizar_sesion(monitor, seccion):
    estado = monitor.estado()
    if estado.fase == "Finalizada":
        st.rerun()

    if estado.aviso_audio:
        st.warning(estado.aviso_audio)
    tiempo = monitor.tiempo.estado()
    mostrar_recordatorios(monitor.tiempo, tiempo)
    if seccion == "Cámara":
        mostrar_sesion(monitor, estado)
    elif seccion == "Tiempo y descansos":
        mostrar_tiempos(monitor.tiempo, tiempo)


def mostrar_sesion(monitor, estado):
    cerrar, recalibrar, disponible = st.columns([1, 1, 2])
    if cerrar.button(
        "Finalizar sesión", disabled=estado.fase == "Cerrando sesión",
        type="primary", key="finalizar_sesion",
    ):
        monitor.detener()
    if recalibrar.button("Recalibrar", disabled=estado.fase != "Activa"):
        monitor.recalibrar()
    if estado.sesion_id:
        disponible.caption(f"Sesión #{estado.sesion_id} · {estado.fase}")

    url = estado.url_vista
    if not url and estado.jpeg:
        url = "data:image/jpeg;base64," + b64encode(estado.jpeg).decode("ascii")
    mostrar_video(url, espera="Esperando la imagen de la cámara…")

    if estado.fase != "Activa":
        st.info(f"{estado.fase}…")
        return

    if estado.camara:
        st.caption(f"Cámara activa · {estado.camara}")
    if estado.aviso_camara:
        st.warning(estado.aviso_camara)
    mostrar_panel(
        estado.alertas, estado.calibrado, True, estado.postura_visible, estado.rostro_visible
    )
    if not estado.calibrado:
        st.progress(
            estado.calibrados / MAX_CALIB_FRAMES,
            text="Mantén visibles el rostro y los hombros. Mira al frente con los ojos abiertos.",
        )
    elif estado.alertas:
        st.warning(" · ".join(SIGNALS[tipo] for tipo in estado.alertas))


def seleccionar_camara():
    refrescar = st.button("Actualizar lista de cámaras")
    if refrescar or "camaras_disponibles" not in st.session_state:
        st.session_state.camaras_disponibles = listar_camaras()

    dispositivos = st.session_state.camaras_disponibles
    if not dispositivos:
        st.caption("El equipo no pudo leer los nombres de las cámaras.")
        with st.expander("Selección manual de cámara", expanded=True):
            indice = st.number_input(
                "Índice de cámara", min_value=0,
                value=st.session_state.get("indice_preferido", CAMERA_INDEX), step=1,
                help="Empieza con 0. Prueba 1 o 2 si se muestra la captura de otro dispositivo.",
                key="indice_camara_manual",
            )
        st.session_state.indice_preferido = indice
        return indice

    camaras = {dispositivo.clave: dispositivo for dispositivo in dispositivos}
    etiquetas = etiquetas_dispositivos(dispositivos)
    opciones = list(camaras)
    previa = st.session_state.get("camara_preferida")
    indice = opciones.index(previa) if previa in camaras else (0 if len(camaras) == 1 else None)
    clave = st.selectbox(
        "Dispositivo de cámara", opciones, index=indice,
        placeholder="Selecciona una cámara por su nombre",
        format_func=etiquetas.__getitem__,
        key="camara_elegida",
    )
    st.session_state.camara_preferida = clave
    return camaras.get(clave)


def controles_camara(db, monitor, activo):
    camara = seleccionar_camara()
    if activo and st.button("Cambiar cámara", disabled=camara is None):
        monitor.cambiar_camara(camara)
    st.caption(f"Ojos cerrados · {EYE_CLOSURE_SECONDS} s continuos")
    st.caption(f"Mala postura · {POSTURE_SECONDS} s continuos")
    audio = st.checkbox("Alertas sonoras", value=st.session_state.get("audio_preferido", True),
                        disabled=activo, key="audio_camara")
    st.session_state.audio_preferido = audio
    if st.button("Iniciar sesión", type="primary", disabled=activo or camara is None):
        config = st.session_state.get("config_tiempo", ConfigTiempo())
        monitor = MonitorSession(
            db, camara, EYE_CLOSURE_SECONDS, POSTURE_SECONDS, config.cada_pausa, audio, config_tiempo=config
        )
        st.session_state.monitor = monitor
        st.session_state.recordatorios_emergentes = {}
        monitor.iniciar()
        st.rerun()


def main():
    st.set_page_config(page_title="BACKEND VIEW", layout="wide", initial_sidebar_state="expanded")
    aplicar_tema()

    try:
        db = get_storage()
    except (OSError, sqlite3.Error) as exc:
        st.error(f"No se pudo abrir la base de datos local: {exc}")
        return

    monitor = st.session_state.get("monitor")
    estado = monitor.estado() if monitor else None
    activo = estado is not None and estado.fase != "Finalizada"
    with st.sidebar:
        mostrar_marca()
        seccion = st.radio(
            "Secciones", ("Cámara", "Estadísticas", "Tiempo y descansos"),
            label_visibility="collapsed",
        )

    mostrar_cabecera(seccion)

    if seccion == "Cámara":
        with st.container(key="camera_layout"):
            vista, ajustes = st.columns([1.8, 1], gap="medium")
            with ajustes, st.container(key="camera_controls"):
                st.subheader("Control de cámara")
                controles_camara(db, monitor, activo)
            with vista, st.container(key="camera_preview"):
                st.subheader("Visualización de cámara")
                if activo:
                    actualizar_sesion(monitor, seccion)
                else:
                    mostrar_video()
                    if estado and estado.error:
                        st.error(estado.error)
                    elif estado and estado.sesion_id:
                        st.success(f"Sesión #{estado.sesion_id} finalizada.")
        return

    if seccion == "Estadísticas":
        with st.container(key="statistics_panel"):
            if activo:
                actualizar_sesion(monitor, seccion)
            mostrar_historial(db)
    else:
        with st.container(key="time_panel"):
            if activo:
                actualizar_sesion(monitor, seccion)
            else:
                mostrar_tiempos(estado=monitor.tiempo.estado() if monitor else None)
        configurar_tiempos(monitor if activo else None)


if __name__ == "__main__":
    main()
