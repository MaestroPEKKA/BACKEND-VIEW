"""Vista previa local. Cada lector recibe el JPEG disponible más reciente."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import token_urlsafe
from socket import SHUT_RDWR
from sys import exc_info
from threading import BoundedSemaphore, Condition, Lock, Thread


class _ServidorVista(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, handler):
        self._cupos = BoundedSemaphore(8)
        self._lock = Lock()
        self._conexiones = set()
        super().__init__(("127.0.0.1", 0), handler)

    def process_request(self, request, client_address):
        if not self._cupos.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self._lock:
            self._conexiones.add(request)
        try:
            request.settimeout(3)
            super().process_request(request, client_address)
        except BaseException:
            self._retirar(request)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._retirar(request)

    def _retirar(self, request):
        with self._lock:
            self._conexiones.discard(request)
        self._cupos.release()

    def handle_error(self, request, client_address):
        if not isinstance(exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)

    def server_close(self):
        with self._lock:
            for conexion in self._conexiones:
                try:
                    conexion.shutdown(SHUT_RDWR)
                except OSError:
                    pass
        super().server_close()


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

        self._servidor = _ServidorVista(Handler)
        self.url = f"http://127.0.0.1:{self._servidor.server_port}{ruta}"
        self._hilo = Thread(target=self._servidor.serve_forever, args=(0.05,), daemon=True)
        try:
            self._hilo.start()
        except BaseException:
            self._servidor.server_close()
            raise

    def publicar(self, jpeg):
        with self._cambio:
            if self._cerrado:
                return
            self._jpeg = jpeg
            self._secuencia += 1
            self._cambio.notify_all()

    def cerrar(self):
        with self._cambio:
            if self._cerrado:
                return
            self._cerrado = True
            self._jpeg = None
            self._cambio.notify_all()
        self._servidor.shutdown()
        self._servidor.server_close()
        self._hilo.join()
