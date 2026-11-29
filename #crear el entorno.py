#crear el entorno

python -m venv pekka

#como activarlo desde la terminal de visual studio code
pekka\Scripts\activate.ps1

#descargar instacias
pip install opencv-python mediapipe numpy pandas matplotlib streamlit pygame

#crear requerimientos
pip freeze > requirements.txt

#descargar requerimientos en otra pc
pip install -r requirements.txt

# sino
.\pekka\Scripts\python.exe -m pip install -r requirements.txt

#cerrar el entorno
deactivate


#y se ejecuta en 
.\pekka\Scripts\python.exe -m streamlit run Main.py --server.address 127.0.0.1