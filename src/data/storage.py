"""SQLite como fuente de datos para sesiones, alertas, episodios y CSV."""
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

import pandas as pd


class StorageManager:
    def __init__(self, db_path="data/backend_view.db"):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._inicializar_db()

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.db_path, timeout=10)) as conn, conn:
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn

    def _inicializar_db(self):
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS sesiones (
                id INTEGER PRIMARY KEY AUTOINCREMENT, inicio TIMESTAMP,
                fin TIMESTAMP, duracion_total_segundos INTEGER)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS alertas (
                id INTEGER PRIMARY KEY AUTOINCREMENT, sesion_id INTEGER,
                tipo_alerta TEXT, timestamp TIMESTAMP, detalle TEXT,
                FOREIGN KEY(sesion_id) REFERENCES sesiones(id))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS episodios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sesion_id INTEGER NOT NULL, tipo_alerta TEXT NOT NULL,
                inicio TIMESTAMP NOT NULL, fin TIMESTAMP NOT NULL,
                duracion_segundos REAL NOT NULL CHECK(duracion_segundos >= 0),
                FOREIGN KEY(sesion_id) REFERENCES sesiones(id))""")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_episodios_sesion ON episodios(sesion_id)")

    def iniciar_sesion(self):
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO sesiones (inicio) VALUES (?)", (datetime.now().isoformat(sep=" "),)
            )
            return cur.lastrowid

    def finalizar_sesion(self, sesion_id):
        if not sesion_id:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT inicio, fin FROM sesiones WHERE id=?", (sesion_id,)).fetchone()
            if row is None:
                return None
            if row[1] is None:
                ahora = datetime.now()
                inicio = datetime.fromisoformat(row[0])
                conn.execute(
                    """UPDATE sesiones SET fin=?, duracion_total_segundos=?
                       WHERE id=? AND fin IS NULL""",
                    (ahora.isoformat(sep=" "), max(0, int((ahora - inicio).total_seconds())), sesion_id),
                )
        return self.exportar_historial_detallado(sesion_id)

    def registrar_alerta(self, sesion_id, tipo_alerta, detalle=""):
        if sesion_id:
            with self._connect() as conn:
                conn.execute(
                    """INSERT INTO alertas (sesion_id, tipo_alerta, timestamp, detalle)
                       VALUES (?, ?, ?, ?)""",
                    (sesion_id, tipo_alerta, datetime.now().isoformat(sep=" "), detalle),
                )

    def registrar_episodio(self, sesion_id, episodio):
        if sesion_id:
            with self._connect() as conn:
                conn.execute(
                    """INSERT INTO episodios (sesion_id, tipo_alerta, inicio, fin, duracion_segundos)
                       VALUES (?, ?, ?, ?, ?)""",
                    (sesion_id, episodio.tipo, episodio.inicio.isoformat(sep=" "),
                     episodio.fin.isoformat(sep=" "), round(episodio.duracion_segundos, 3)),
                )

    def obtener_episodios(self, sesion_id=None):
        with self._connect() as conn:
            if sesion_id is None:
                return pd.read_sql_query("SELECT * FROM episodios ORDER BY id DESC", conn)
            return pd.read_sql_query(
                "SELECT * FROM episodios WHERE sesion_id=? ORDER BY inicio, id",
                conn, params=(sesion_id,),
            )

    def obtener_sesiones(self):
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM sesiones ORDER BY id DESC", conn)

    def obtener_historial(self):
        with self._connect() as conn:
            return pd.read_sql_query("""
                SELECT s.id AS Sesion_ID, s.inicio AS Inicio, s.fin AS Fin,
                    COALESCE(s.duracion_total_segundos, 0) AS Duracion_Total_Segundos,
                    COUNT(CASE WHEN e.tipo_alerta = 'ESPALDA_CURVA' THEN 1 END) AS Episodios_Espalda_Curva,
                    COUNT(CASE WHEN e.tipo_alerta IN (
                        'DORMIDO_SOMNOLENCIA_CRITICA', 'CABECEO_SOMNOLENCIA'
                    ) THEN 1 END) AS Episodios_Somnolencia,
                    ROUND(COALESCE(SUM(CASE WHEN e.tipo_alerta IN (
                        'DORMIDO_SOMNOLENCIA_CRITICA', 'CABECEO_SOMNOLENCIA'
                    ) THEN e.duracion_segundos ELSE 0 END), 0), 3)
                        AS Tiempo_Alerta_Somnolencia_Segundos,
                    COUNT(e.id) AS Total_Episodios,
                    COUNT(CASE WHEN e.tipo_alerta = 'DORMIDO_SOMNOLENCIA_CRITICA' THEN 1 END)
                        AS Episodios_Cierre_Ojos,
                    COUNT(CASE WHEN e.tipo_alerta = 'CABECEO_SOMNOLENCIA' THEN 1 END)
                        AS Episodios_Cabeceo
                FROM sesiones s LEFT JOIN episodios e ON s.id = e.sesion_id
                WHERE s.fin IS NOT NULL
                GROUP BY s.id
                ORDER BY s.id
            """, conn)

    def _guardar_csv(self, datos, nombre):
        archivo = Path(self.db_path).parent / nombre
        with NamedTemporaryFile(dir=archivo.parent, suffix=".tmp", delete=False) as temporal:
            ruta_temporal = Path(temporal.name)
        try:
            datos.to_csv(ruta_temporal, index=False, encoding="utf-8-sig")
            ruta_temporal.replace(archivo)
        finally:
            ruta_temporal.unlink(missing_ok=True)
        return str(archivo)

    def exportar_historial_detallado(self, sesion_id):
        historial = self.obtener_historial()
        sesion = historial[historial.Sesion_ID == sesion_id]
        if sesion.empty:
            return None
        archivo = self._guardar_csv(sesion, f"historial_sesion_{sesion_id}.csv")
        self._guardar_csv(historial, "historial_general_ergo.csv")
        return archivo

    def exportar_sesiones_a_csv(self):
        return self._guardar_csv(self.obtener_sesiones(), "todas_las_sesiones.csv")

    def exportar_alertas_a_csv(self):
        with self._connect() as conn:
            alertas = pd.read_sql_query("SELECT * FROM alertas", conn)
        return self._guardar_csv(alertas, "todas_las_alertas.csv")

    def exportar_episodios_a_csv(self):
        return self._guardar_csv(self.obtener_episodios(), "todos_los_episodios.csv")

    def obtener_resumen_alertas(self):
        with self._connect() as conn:
            datos = pd.read_sql_query(
                "SELECT tipo_alerta, COUNT(*) AS total FROM alertas GROUP BY tipo_alerta", conn
            )
        return None if datos.empty else datos.set_index("tipo_alerta")["total"]
