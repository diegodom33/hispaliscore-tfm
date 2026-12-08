"""
HispaliScore · Funciones comunes de la carga (las usan los 5 programas).
"""
import re
import time
import unicodedata
from pathlib import Path

DATASETS = Path(r"C:\Users\usuario\Desktop\TFM_vivienda\datasets")


def filas(df):
    """Convierte una tabla de pandas en filas para Oracle (los vacíos pasan a NULL)."""
    return df.astype(object).where(df.notna(), None).values.tolist()


def nombre_columna(texto):
    """'porcentaje vivienda turística' -> 'porcentaje_vivienda_turistica' (válido en Oracle)."""
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", "_", texto.strip()).strip("_").lower()


def preparar_sesion(conn):
    """Punto decimal en TO_NUMBER y escritura sin paralelismo (evita bloqueos entre procesos)."""
    cursor = conn.cursor()
    cursor.execute("ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,'")
    cursor.execute("ALTER SESSION DISABLE PARALLEL DML")


def vaciar(conn, tablas):
    """Vacía las tablas antes de cargarlas (primero las que apuntan a otras)."""
    cursor = conn.cursor()
    for tabla in tablas:
        cursor.execute(f"DELETE FROM {tabla}")
    conn.commit()


def crear_stg(conn, tabla, columnas):
    """Crea la tabla de paso STG_: todas las columnas como texto (dato en bruto)."""
    cursor = conn.cursor()
    cursor.execute(f"DROP TABLE IF EXISTS {tabla}")
    lista = ", ".join(f"{c} VARCHAR2(4000)" for c in columnas)
    cursor.execute(f"CREATE TABLE {tabla} ({lista})")


def insertar(conn, tabla, columnas, datos, tipos=None, lote=10000):
    """Bulk insert con executemany, por lotes (como insert_py.py de clase)."""
    cursor = conn.cursor()
    if tipos:
        cursor.setinputsizes(*[tipos.get(c) for c in columnas])
    huecos = ", ".join(f":{i + 1}" for i in range(len(columnas)))
    sql = f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({huecos})"
    for i in range(0, len(datos), lote):
        cursor.executemany(sql, datos[i:i + lote])
    conn.commit()


def cargar_stg(conn, tabla, df):
    """Extract + Load del ELT: el fichero tal cual, a una tabla de paso STG_."""
    df = df.rename(columns=nombre_columna)
    crear_stg(conn, tabla, list(df.columns))
    insertar(conn, tabla, list(df.columns), filas(df))


def ejecutar_sql(conn, sql):
    """Ejecuta una sentencia SQL (la T del ELT) y la confirma."""
    cursor = conn.cursor()
    cursor.execute(sql)
    conn.commit()


def consultar(conn, sql):
    """Devuelve el primer valor de una consulta (por ejemplo, un COUNT)."""
    cursor = conn.cursor()
    cursor.execute(sql)
    return cursor.fetchone()[0]


def registrar(monitor, conn, tabla, filas_origen, inicio, descartadas=0, motivo=""):
    """Control: original = cargadas + descartadas. Lo anota en el monitor."""
    cargadas = consultar(conn, f"SELECT COUNT(*) FROM {tabla}")
    estado = "OK" if cargadas + descartadas == filas_origen else "WARNING"
    tiempo = time.perf_counter() - inicio
    detalle = f"Original: {filas_origen} | Cargadas: {cargadas}"
    if descartadas:
        detalle += f" | Descartadas: {descartadas} ({motivo})"
    monitor.add(tabla, estado, detalle, tiempo, cargadas)
    print(f"{tabla:<25} {detalle} | {estado} | {tiempo:.1f} s")