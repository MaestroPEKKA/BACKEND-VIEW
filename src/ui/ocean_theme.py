"""Presentación inspirada en Océano para los controles nativos de Streamlit."""
from html import escape
from pathlib import Path

import streamlit as st


_SECCIONES = {
    "Cámara": ("Monitoreo <span>en vivo</span>", "Selecciona una cámara para iniciar el análisis de postura y somnolencia."),
    "Estadísticas": ("Estadísticas <span>de sesiones</span>", "Consulta el historial de episodios y descarga los datos de tus sesiones."),
    "Tiempo y descansos": ("Tiempo <span>y descansos</span>", "Consulta tus tiempos y configura las pausas y los recordatorios."),
}


def aplicar_tema():
    st.html(Path(__file__).with_suffix(".css"))


def mostrar_marca():
    st.html(
        '<div class="ocean-brand"><span class="ocean-mark" aria-hidden="true"></span>'
        '<div>BACKEND <strong>VIEW</strong></div></div>'
    )


def mostrar_cabecera(seccion):
    titulo, texto = _SECCIONES[seccion]
    st.html(
        f'<header class="ocean-hero"><div><h1>{titulo}</h1><p>{texto}</p></div>'
        '<div class="ocean-orbit" aria-hidden="true"></div></header>'
    )


def mostrar_video(url="", espera="Inicia una sesión desde Control de cámara."):
    if url:
        contenido = f'<img src="{escape(url, quote=True)}" alt="Vista previa de la cámara">'
    else:
        contenido = (
            '<div class="ocean-camera-empty"><strong>Cámara en espera</strong>'
            f'<span>{escape(espera)}</span></div>'
        )
    st.html(f'<div class="ocean-camera">{contenido}</div>')
