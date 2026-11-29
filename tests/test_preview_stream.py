"""Comprueba la salida de clientes MJPEG sin depender de una webcam."""
import socket
import unittest
from urllib.parse import urlparse
from urllib.request import urlopen

from src.camera.preview_stream import PreviewStream


class PreviewStreamTests(unittest.TestCase):
    def test_cerrar_termina_cliente_en_espera_y_puerto(self):
        vista = PreviewStream()
        try:
            with urlopen(vista.url, timeout=2) as cliente:
                vista.publicar(b"fotograma")
                self.assertEqual(cliente.readline(), b"--frame\r\n")
                self.assertEqual(cliente.readline(), b"Content-Type: image/jpeg\r\n")
                self.assertEqual(cliente.readline(), b"Content-Length: 9\r\n")
                self.assertEqual(cliente.readline(), b"\r\n")
                self.assertEqual(cliente.read(11), b"fotograma\r\n")
                vista.cerrar()
                self.assertEqual(cliente.read(), b"")
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", urlparse(vista.url).port), timeout=1)
        finally:
            vista.cerrar()

    def test_cerrar_termina_conexion_con_peticion_incompleta(self):
        vista = PreviewStream()
        try:
            with socket.create_connection(("127.0.0.1", urlparse(vista.url).port), timeout=2) as conexion:
                conexion.sendall(b"GET /")
                vista.cerrar()
                try:
                    restante = conexion.recv(1)
                except ConnectionResetError:
                    restante = b""
                self.assertEqual(restante, b"")
        finally:
            vista.cerrar()
