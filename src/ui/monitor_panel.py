"""Presenta el estado de cámara y seguimiento sin modificar la detección."""
import streamlit as st


SIGNALS = {
    "ESPALDA_CURVA": "Cambio sostenido de postura",
    "DORMIDO_SOMNOLENCIA_CRITICA": "Cierre prolongado de ojos",
    "CABECEO_SOMNOLENCIA": "Posible cabeceo",
}


def estados_monitoreo(alertas, calibrado, camara_conectada, postura_visible=True, rostro_visible=True):
    if not camara_conectada:
        return ("Inactiva", "Sin datos", "Sin datos")
    postura = "Calibrando" if not calibrado else "Sin alerta"
    rostro = "Calibrando" if not calibrado else "Sin alerta"
    if not postura_visible:
        postura = "Postura sin datos"
    elif "ESPALDA_CURVA" in alertas:
        postura = "Alerta de postura"
    if not rostro_visible:
        rostro = "Rostro no visible"
    elif "DORMIDO_SOMNOLENCIA_CRITICA" in alertas:
        rostro = "Cierre prolongado de ojos"
    elif "CABECEO_SOMNOLENCIA" in alertas:
        rostro = "Posible cabeceo"
    return ("Conectada", postura, rostro)


def mostrar_panel(alertas=(), calibrado=False, camara_conectada=False,
                  postura_visible=False, rostro_visible=False):
    estados = estados_monitoreo(alertas, calibrado, camara_conectada, postura_visible, rostro_visible)
    for columna, etiqueta, estado in zip(st.columns(3), ("Cámara", "Postura", "Somnolencia"), estados):
        columna.metric(etiqueta, estado)
