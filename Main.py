"""Panel local de BACKEND VIEW."""
from base64 import b64encode
from pathlib import Path
import sqlite3

import altair as alt
import pandas as pd
import streamlit as st

from src.camera.camera_devices import listar_camaras
from src.camera.monitor_session import MonitorSession
from src.data.storage import StorageManager
from src.ui.monitor_panel import SIGNALS, mostrar_panel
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
def mostrar_sesion(monitor):
    estado = monitor.estado()
    if estado.fase == "Finalizada":
        st.rerun()

    cerrar, recalibrar, disponible = st.columns([1, 1, 2])
    if cerrar.button("Finalizar sesión", disabled=estado.fase == "Cerrando sesión", type="primary"):
        monitor.detener()
    if recalibrar.button("Recalibrar", disabled=estado.fase != "Activa"):
        monitor.recalibrar()
    if estado.sesion_id:
        disponible.caption(f"Sesión #{estado.sesion_id} · {estado.fase}")

    if estado.url_vista:
        st.html(
            f'<img src="{estado.url_vista}" alt="Vista previa de la cámara" '
            'width="640" style="display:block;max-width:100%;height:auto;">'
        )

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
    if estado.aviso_audio:
        st.warning(estado.aviso_audio)
    if estado.aviso_pausa > st.session_state.get("pausas_vistas", 0):
        st.info("Es momento de hacer una pausa. Aparta la vista de la pantalla y cambia de posición.")
        if st.button("Entendido", key="confirmar_pausa"):
            st.session_state.pausas_vistas = estado.aviso_pausa
    if not estado.calibrado:
        st.progress(
            estado.calibrados / MAX_CALIB_FRAMES,
            text="Mantén visibles el rostro y los hombros. Mira al frente con los ojos abiertos.",
        )
    elif estado.alertas:
        st.warning(" · ".join(SIGNALS[tipo] for tipo in estado.alertas))
    if not estado.url_vista:
        if estado.jpeg:
            jpeg = b64encode(estado.jpeg).decode("ascii")
            st.html(
                f'<img src="data:image/jpeg;base64,{jpeg}" alt="Vista previa de la cámara" '
                'width="640" style="display:block;max-width:100%;height:auto;">'
            )
        else:
            st.caption("Esperando la imagen de la cámara…")


def seleccionar_camara():
    refrescar = st.button("Actualizar lista de cámaras")
    if refrescar or "camaras_disponibles" not in st.session_state:
        st.session_state.camaras_disponibles = listar_camaras()

    camaras = {dispositivo.clave: dispositivo for dispositivo in st.session_state.camaras_disponibles}
    if not camaras:
        st.caption("No hay cámaras disponibles por nombre. Puedes elegir el índice manual.")
    opciones = [*camaras, "manual"]
    clave = st.selectbox(
        "Cámara", opciones, index=0 if len(camaras) <= 1 else None,
        placeholder="Selecciona la webcam de tu computadora",
        format_func=lambda opcion: "Ingresar índice manual" if opcion == "manual" else camaras[opcion].etiqueta,
        key="camara_elegida",
    )
    if clave == "manual":
        return st.number_input(
            "Índice de cámara", min_value=0, value=CAMERA_INDEX, step=1,
            help="Empieza con 0. Prueba 1 o 2 si se muestra la captura de otro dispositivo.",
        )
    return camaras.get(clave)


def main():
    st.set_page_config(page_title="BACKEND VIEW", layout="wide")
    st.title("BACKEND VIEW")
    st.caption("Monitoreo de postura y señales visibles de somnolencia con tu cámara.")

    try:
        db = get_storage()
    except (OSError, sqlite3.Error) as exc:
        st.error(f"No se pudo abrir la base de datos local: {exc}")
        return

    monitor = st.session_state.get("monitor")
    estado = monitor.estado() if monitor else None
    activo = estado is not None and estado.fase != "Finalizada"
    with st.sidebar:
        st.header("Configuración de sesión")
        camara = seleccionar_camara()
        if activo and st.button("Cambiar cámara", disabled=camara is None):
            monitor.cambiar_camara(camara)
        st.caption(f"Ojos cerrados · {EYE_CLOSURE_SECONDS} s continuos")
        st.caption(f"Mala postura · {POSTURE_SECONDS} s continuos")
        pausa = st.number_input(
            "Recordatorio de pausa cada (min)", min_value=0, max_value=180, value=0, step=1,
            disabled=activo, help="Usa 0 para desactivar los recordatorios.",
        )
        audio = st.checkbox("Alertas sonoras", value=True, disabled=activo)
        if st.button("Iniciar sesión", type="primary", disabled=activo or camara is None):
            monitor = MonitorSession(db, camara, EYE_CLOSURE_SECONDS, POSTURE_SECONDS, pausa, audio)
            st.session_state.monitor = monitor
            st.session_state.pausas_vistas = 0
            monitor.iniciar()
            st.rerun()

    if activo:
        mostrar_sesion(monitor)
    else:
        if estado and estado.error:
            st.error(estado.error)
        elif estado and estado.sesion_id:
            st.success(f"Sesión #{estado.sesion_id} finalizada.")
        else:
            st.info("Inicia una sesión para activar el monitoreo.")
        mostrar_historial(db)


if __name__ == "__main__":
    main()
