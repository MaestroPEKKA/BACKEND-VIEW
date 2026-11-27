"""Vista previa local. Cada lector recibe el JPEG disponible más reciente."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import token_urlsafe
from threading import Condition, Thread


class PreviewStream:
    def __init__(self):
        self._cambio = Condition()
        self._jpeg = None
        self._secuencia = 0
        self._cerrado = False
        ruta = "/" + token_urlsafe(24)
        stream = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != ruta:
                    self.send_error(404)
                    return
                self.connection.settimeout(3)
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                secuencia = -1
                try:
                    while True:
                        with stream._cambio:
                            stream._cambio.wait_for(
                                lambda: stream._cerrado or (
                                    stream._jpeg is not None and secuencia != stream._secuencia
                                )
                            )
                            if stream._cerrado:
                                return
                            secuencia, jpeg = stream._secuencia, stream._jpeg
                        cabecera = (
                            f"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n"
                        ).encode("ascii")
                        self.wfile.write(cabecera + jpeg + b"\r\n")
                except OSError:
                    pass

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._servidor.server_port}{ruta}"
        self._hilo = Thread(target=self._servidor.serve_forever, args=(0.05,), daemon=True)
        self._hilo.start()

    def publicar(self, jpeg):
        with self._cambio:
            self._jpeg = jpeg
            self._secuencia += 1
            self._cambio.notify_all()

    def cerrar(self):
        with self._cambio:
            self._cerrado = True
            self._jpeg = None
            self._cambio.notify_all()
        self._servidor.shutdown()
        self._servidor.server_close()
        self._hilo.join()
