# BACKEND VIEW

Sistema local de monitoreo de postura y señales visibles de somnolencia para personas que usan la computadora durante períodos prolongados. Usa la cámara para comparar la postura con una referencia personal, muestra alertas visuales y sonoras y registra episodios para ayudar a revisar hábitos frente a la pantalla.

## Instalación en Windows

Para Windows, usa **Python 3.14 de 64 bits** con el archivo de dependencias del prototipo. Descomprime el ZIP en una carpeta donde puedas escribir y abre PowerShell en la carpeta que contiene `Main.py` y `requirements.txt`.

# En la powershell
#Crear el entorno virtual
py -3.14 -m venv pekka

#Activar el entorno
pekka\Scripts\activate.ps1

#Instalar las librerias neesarias 
.\pekka\Scripts\python.exe -m pip install -r requirements.txt

#Ejecutar el programa
.\pekka\Scripts\python.exe -m streamlit run Main.py --server.address 127.0.0.1


Abre [http://127.0.0.1:8501](http://127.0.0.1:8501). Los comandos invocan directamente el Python del entorno virtual y funcionan sin activar scripts de PowerShell.

El entorno virtual se crea en la computadora donde vas a ejecutar el proyecto. Si recibiste un entorno copiado desde otro equipo, conserva esa carpeta con otro nombre y crea un entorno nuevo con los comandos de arriba.

Si actualizaste desde una versión anterior, ejecuta de nuevo el comando de instalación con el mismo Python que usas para iniciar Streamlit. Así se instala `cv2-enumerate-cameras`. Si el paquete falta o no puede cargarse, el panel ofrece **Selección manual de cámara**. Puedes abrir la webcam con su índice y reinstalar las dependencias para habilitar los nombres.

## Manual breve de usuario

1. Desde la barra lateral, selecciona tu webcam por nombre en **Dispositivo de cámara**. Si hay nombres repetidos, la lista añade el modo de conexión (DSHOW o MSMF) y un índice si hace falta diferenciarlos. Pulsa **Actualizar lista de cámaras** después de conectar o desconectar un dispositivo. Si el equipo no puede leer los nombres de ninguna cámara, usa **Selección manual de cámara** y prueba con **0**, **1** o **2**.
2. Pulsa **Iniciar sesión**. Siéntate en tu posición habitual, mira al frente con los ojos abiertos y deja visibles los hombros y el rostro hasta completar la calibración.
3. Durante el monitoreo, el panel muestra el video, el nombre de la cámara activa, el estado del seguimiento y las alertas. Para cambiar de webcam, elige otra en la barra lateral y pulsa **Cambiar cámara**. El sistema vuelve a calibrar con la nueva cámara y conserva el historial de la misma sesión. Si la nueva cámara está ocupada, el panel muestra el error y sigue usando la anterior. **Recalibrar** actualiza la referencia dentro de la misma sesión. Úsalo si mueves la cámara o cambias la altura del asiento.
4. La alerta de cierre prolongado se activa tras **15 segundos continuos con ambos ojos cerrados**. La alerta de mala postura se activa tras **7 segundos continuos** fuera de la postura de referencia. Abrir los ojos, corregir la postura o perder la señal correspondiente reinicia ese contador. Los posibles cabeceos se muestran y se registran como un aviso aparte.
5. Pulsa **Finalizar sesión**. En **Estadísticas**, abre **Línea de tiempo**, selecciona la sesión y descarga su CSV. La otra pestaña permite ver el gráfico de incidencias y descargar el resumen general. SQLite y las copias de los resúmenes se guardan en `data/`.
6. Para cerrar el servidor, vuelve a la terminal y pulsa **Ctrl+C** después de finalizar la sesión.

Si la cámara está ocupada, cierra aplicaciones que la usen y revisa el acceso a cámara para aplicaciones de escritorio en la configuración de Windows. Si el audio falla, el panel sigue mostrando las alertas visuales.

### Tiempo y descansos

La barra lateral se retrae con la flecha superior y permite cambiar entre **Cámara**, **Estadísticas** y **Tiempo y descansos** durante la misma sesión. El apartado de tiempo muestra la duración total, el tiempo en pantalla estimado al descontar los descansos registrados y la cuenta regresiva del descanso actual. Los tiempos se mantienen hasta iniciar otra sesión dentro de la misma pestaña. El historial y las descargas de estadísticas se guardan como antes.

Configura cada cuántos minutos empieza un descanso automático y cuánto dura. También puedes iniciarlo o terminarlo manualmente. Los recordatorios de agua y estiramiento tienen intervalos independientes. El valor **0** desactiva el intervalo correspondiente. Configura **desayuno**, **almuerzo** y **cena** con horas exactas en formato de 24 horas, según la hora local del equipo. Deja en blanco las comidas que quieras desactivar. Cada comida puede avisar una vez al día durante la misma sesión y se omite si la sesión empieza después de su hora. Los avisos aparecen en cualquier sección durante una sesión activa. Al empezar un descanso o llegar la hora de una comida, aparece además una notificación breve en la esquina inferior derecha del panel. Con **Alertas sonoras** activadas, el inicio de un descanso reproduce uno de los dos audios de descanso, el aviso de agua usa su audio y las comidas usan un timbre breve. Cada sonido se reproduce una vez por aviso. **Entendido** descarta el aviso y corta su sonido si se está reproduciendo. Las alarmas de postura y somnolencia tienen prioridad. La cámara sigue monitoreando si cambias de sección o registras un descanso.

Al terminar un descanso o el tiempo de una comida, aparece **Es hora de volver a la computadora** y suena un timbre si activaste **Alertas sonoras**. El aviso permanece hasta que pulses **Ya regresé**. Si vuelves antes de que termine un descanso, pulsa **Ya regresé del descanso**. En **Duración de cada comida (min)** puedes ajustar los 30 minutos predeterminados. El conteo de cada comida empieza a su hora programada y se muestra en **Tiempo y descansos**.

### Prueba rápida de la demostración

- En **Tiempo y descansos**, programa un descanso automático cada **1 minuto**. En **Cámara**, inicia la sesión y calibra en tu posición de referencia.
- Baja los hombros y mantén el cambio durante 7 segundos para comprobar la alerta de postura. Vuelve a la posición de referencia. Sal del encuadre y comprueba los indicadores de seguimiento perdido.
- Pulsa **Recalibrar**, completa de nuevo la referencia y finaliza desde el panel. Comprueba que el historial muestre el episodio y su duración. Descarga el CSV y vuelve a iniciar una sesión para comprobar que la cámara se liberó.
- Para probar el manejo de errores, usa una cámara que esté ocupada, selecciona un índice inexistente o desconecta una cámara externa durante una sesión. El panel debe indicar el problema y permitir reintentar.

## Arquitectura y decisiones de diseño

| Módulo | Responsabilidad |
|---|---|
| `Main.py` y `src/ui/` | Streamlit muestra los controles, el último fotograma, las alertas y los reportes. El panel actualiza sus indicadores cada 250 ms. La imagen se envía como video JPEG continuo por una conexión local durante la sesión, con un objetivo de hasta 24 fotogramas por segundo. Ábrelo desde http://127.0.0.1:8501 en la PC conectada a la cámara. |
| `src/camera/` | OpenCV captura y transforma los fotogramas. MediaPipe usa los modelos incluidos en modo video para seguir los puntos de referencia del rostro y el cuerpo entre fotogramas. Cambiar de cámara reinicia ese seguimiento. La captura y el análisis se ejecutan en hilos separados. El detector toma el fotograma más reciente y evita acumular una cola de imágenes. |
| `src/camera/posture_detector.py` | Calibra altura de hombros y apertura ocular durante 30 fotogramas válidos. Aplica umbrales de duración con un reloj monotónico y reinicia la evidencia sostenida cuando pierde una señal. |
| `src/data/` | SQLite conserva sesiones y episodios. El seguimiento agrupa una señal continua en un solo episodio. El tiempo del episodio se mide desde que aparece la alerta. |
| `src/alerts/` | Pygame CE reproduce las alertas sonoras en la PC donde se ejecuta Python. Una falla del dispositivo de audio permite seguir con los avisos visuales. |

cv2-enumerate-cameras permite elegir un dispositivo por el nombre que reporta el sistema y abrirlo con su modo de captura. NumPy es la base de los arreglos de imagen que manejan los modelos y OpenCV. Pandas convierte las consultas de SQLite en tablas y CSV. Altair dibuja la línea de tiempo. PyArrow permite que Streamlit serialice los datos de las tablas y gráficos. La aplicación usa la webcam de la PC donde se ejecuta Python y mantiene los fotogramas en memoria. Guarda las horas y duraciones de los eventos, sin grabar fotos ni video. Las reglas estiman cambios respecto a una referencia personal y las medidas de duración representan el tiempo durante el que estuvo activa cada alerta. Dos tipos de señal pueden coincidir.

## Pruebas automatizadas

```powershell
.\pekka\Scripts\python.exe -m unittest discover -s tests -v
```

Las pruebas cubren la validación de cámara, el cierre de recursos, la persistencia, el cálculo del tiempo de alerta, la pérdida de seguimiento y el conteo de cabeceos. Usan fotogramas y dispositivos simulados para que se puedan ejecutar sin webcam.

## Autores

- Abdias Aminadab Argueta Argueta
- Anderson Oziel Cruz Medina
- Ailthon Aldahir Cruz Flores
- Albert Josue Gomez Membreño
- Robert Gabriel Perez Campos
- Maria Fernanda Pérez Benitez
- Gerson Javier Fuentes Márquez

Proyecto académico de Programación Computacional III.
