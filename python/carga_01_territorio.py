"""
HispaliScore · Carga 1 de 5 · Bloque de territorio y población
"""
import re
import time
import oracledb
import pandas as pd
import geopandas as gpd
from shapely import wkt

from database import get_connection
from monitor import Monitor
from dashboard import generar_dashboard
from ayudas_carga import (DATASETS, filas, preparar_sesion, vaciar, crear_stg, insertar,
                          cargar_stg, ejecutar_sql, consultar, registrar)


# ============================================================
# 1. PROVINCIA  (método directo)
# ============================================================
def cargar_provincia(conn, monitor):
    inicio = time.perf_counter()
    df = pd.read_csv(DATASETS / "series_provinciales/25.3_poblacion_ine/"
                     "INE_56945_poblacion_1enero_total_1991-2025.csv",
                     sep=";", dtype=str, encoding="utf-8-sig")

    datos = []
    for p in df["Provincias"].drop_duplicates():      # "41 Sevilla"
        if p == "Total Nacional":
            datos.append(("00", "España"))
        else:
            datos.append((p[:2], p[3:]))               # ("41", "Sevilla")

    insertar(conn, "PROVINCIA", ["cod_provincia", "nombre"], datos)
    registrar(monitor, conn, "PROVINCIA", len(datos), inicio)


# ============================================================
# 2. MUNICIPIO  (ELT: CSV -> STG_MUNICIPIO -> MUNICIPIO)
# ============================================================
def cargar_municipio(conn, monitor):
    inicio = time.perf_counter()
    df = pd.read_csv(DATASETS / "z_auxiliares/equivalencia_codigos_municipio.csv",
                     sep=";", dtype=str, encoding="utf-8-sig")

    # Extract + Load: el CSV tal cual, a la tabla de paso
    crear_stg(conn, "STG_MUNICIPIO", list(df.columns))
    insertar(conn, "STG_MUNICIPIO", list(df.columns), filas(df))

    # Transform: limpieza en SQL y paso a la tabla final
    ejecutar_sql(conn, """
        INSERT INTO MUNICIPIO (cod_ine, cod_catastro, nombre, cod_provincia)
        SELECT LPAD(TRIM(cod_ine), 5, '0'),
               LPAD(TRIM(cod_catastro), 5, '0'),
               TRIM(municipio),
               SUBSTR(LPAD(TRIM(cod_ine), 5, '0'), 1, 2)
        FROM STG_MUNICIPIO
    """)
    registrar(monitor, conn, "MUNICIPIO", len(df), inicio)


# ============================================================
# 3. SECCION_CENSAL  (método directo: mapas)
# ============================================================
def cargar_seccion(conn, monitor):
    inicio = time.perf_counter()
    gdf = gpd.read_file(DATASETS / "capas_geograficas/08_secciones_censales_ine/"
                        "INE_secciones_distritos_2025_sevilla_EPSG25830.geojson")
    gdf = gdf[gdf["TIPO"] == "SECCIONADO"]            # fuera los 217 distritos

    # Control: el fichero no declara su sistema de coordenadas.
    # Se comprueba que están en metros (EPSG:25830) y dentro de la provincia.
    x_min, y_min, x_max, y_max = gdf.total_bounds
    assert 180000 < x_min and x_max < 360000 and 4070000 < y_min and y_max < 4240000, \
        "Las secciones no caen dentro de la provincia: revisar el sistema de coordenadas"

    # Contorno en formato WKT, redondeado al centímetro
    datos = [(f.CUSEC, wkt.dumps(f.geometry, rounding_precision=2, trim=True), f.CUMUN)
             for f in gdf.itertuples()]

    insertar(conn, "SECCION_CENSAL", ["cod_seccion", "contorno", "cod_ine"], datos,
             tipos={"contorno": oracledb.DB_TYPE_CLOB})
    registrar(monitor, conn, "SECCION_CENSAL", len(datos), inicio)


# ============================================================
# 4. INDICADOR_SOCIOECONOMICO  (método directo: lista fija, Tabla 3.2)
# ============================================================
INDICADORES = [
    ("renta_neta_persona",     "Renta neta media por persona"),
    ("pct_ingresos_desempleo", "Porcentaje de ingresos por prestaciones por desempleo"),
    ("pct_menores_18",         "Porcentaje de población menor de 18 años"),
    ("pct_mayores_65",         "Porcentaje de población de 65 y más años"),
    ("num_viv_turisticas",     "Número de viviendas turísticas"),
    ("plazas_viv_turisticas",  "Plazas en viviendas turísticas"),
    ("pct_viv_turisticas",     "Porcentaje de viviendas turísticas sobre el total de viviendas"),
    ("num_compraventas",       "Número de compraventas de vivienda"),
    ("poblacion_padron",       "Población empadronada a 1 de enero"),
]

def cargar_indicador(conn, monitor):
    inicio = time.perf_counter()
    insertar(conn, "INDICADOR_SOCIOECONOMICO", ["cod_indicador", "nombre"], INDICADORES)
    registrar(monitor, conn, "INDICADOR_SOCIOECONOMICO", len(INDICADORES), inicio)


# ============================================================
# 5. VALOR_INDICADOR  (ELT: renta y turismo por sección)
# ============================================================
RENTA = {
    "renta_neta_persona":     "INE_31205_renta_neta_media_persona_sevilla.csv",
    "pct_ingresos_desempleo": "INE_31206_pct_ingresos_desempleo_sevilla.csv",
    "pct_menores_18":         "INE_31213_pct_menores_18_sevilla.csv",
    "pct_mayores_65":         "INE_31213_pct_mayores_65_sevilla.csv",
}

def leer_renta():
    """Junta los 4 ficheros de renta en una sola tabla (con el código del indicador)."""
    partes = []
    for cod, fichero in RENTA.items():
        df = pd.read_csv(DATASETS / "series_multinivel/06_renta_demografia_ine" / fichero,
                         sep=";", dtype=str, encoding="utf-8-sig")
        df.columns = ["municipios", "distritos", "secciones", "indicador", "periodo", "total"]
        df["cod_indicador"] = cod
        partes.append(df)
    return pd.concat(partes, ignore_index=True)


def cargar_valor_indicador(conn, monitor):
    inicio = time.perf_counter()
    renta = leer_renta()
    turismo = pd.read_csv(DATASETS / "series_inframunicipales_sevilla/16_viviendas_turisticas_ine/"
                          "INE_VT_tabla5_secciones_sevilla_2026M05.csv",
                          sep=";", dtype=str, encoding="utf-8-sig")

    # Extract + Load: los ficheros tal cual, a tablas de paso
    cargar_stg(conn, "STG_RENTA", renta)
    cargar_stg(conn, "STG_TURISMO", turismo)

    # Transform 1: renta por sección. Solo secciones del mapa 2025 y con dato
    # (el INE marca "sin dato" con celda vacía o con un punto)
    ejecutar_sql(conn, """
        INSERT INTO VALOR_INDICADOR (cod_seccion, cod_indicador, periodo, valor)
        SELECT s.cod_seccion, r.cod_indicador, r.periodo,
               TO_NUMBER(REPLACE(REPLACE(r.total, '.', ''), ',', '.'))
        FROM STG_RENTA r
        JOIN SECCION_CENSAL s ON s.cod_seccion = SUBSTR(r.secciones, 1, 10)
        WHERE r.total IS NOT NULL AND r.total <> '.'
    """)

    # Transform 2: viviendas turísticas. 3 columnas -> 3 filas; los vacíos no pasan
    ejecutar_sql(conn, """
        INSERT INTO VALOR_INDICADOR (cod_seccion, cod_indicador, periodo, valor)
        SELECT cusec, cod_indicador,
               SUBSTR(periodo, 1, 4) || '-' || SUBSTR(periodo, 6, 2),
               TO_NUMBER(valor)
        FROM STG_TURISMO
        UNPIVOT (valor FOR cod_indicador IN (
            vivienda_turistica            AS 'num_viv_turisticas',
            plazas                        AS 'plazas_viv_turisticas',
            porcentaje_vivienda_turistica AS 'pct_viv_turisticas'))
    """)

    # Control: original = cargadas + descartadas (sin dato o sección antigua)
    columnas_vt = ["vivienda turistica", "plazas", "porcentaje vivienda turistica"]
    secciones = renta[renta["secciones"].notna()]
    original = len(secciones) + 3 * len(turismo)
    sin_dato = (secciones["total"].isna() | (secciones["total"] == ".")).sum() \
               + turismo[columnas_vt].isna().sum().sum()
    antiguas = consultar(conn, """
        SELECT COUNT(*) FROM STG_RENTA
        WHERE secciones IS NOT NULL AND total IS NOT NULL AND total <> '.'
          AND SUBSTR(secciones, 1, 10) NOT IN (SELECT cod_seccion FROM SECCION_CENSAL)
    """)
    registrar(monitor, conn, "VALOR_INDICADOR", original, inicio,
              descartadas=sin_dato + antiguas,
              motivo=f"{sin_dato} sin dato, {antiguas} de secciones antiguas")


# ============================================================
# 6. VALOR_MUNICIPAL  (ELT: renta, padrón y compraventas por municipio)
# ============================================================
def leer_compraventas():
    """Excel del MIVAU (una columna por trimestre) -> una fila por municipio y trimestre."""
    df = pd.read_csv(DATASETS / "series_municipales_sevilla/09_compraventas_mivau/"
                     "MIVAU_34010210_transacciones_total_sevilla.csv",
                     sep=";", dtype=str, encoding="utf-8-sig", header=None)
    df = df.iloc[4:]                     # fuera las 3 filas de cabecera y la de la provincia
    equivalencia = pd.read_csv(DATASETS / "z_auxiliares/equivalencia_codigos_municipio.csv",
                               sep=";", dtype=str, encoding="utf-8-sig")
    codigo = dict(zip(equivalencia["municipio"], equivalencia["cod_ine"]))

    datos = []
    for _, fila in df.iterrows():
        nombre = fila[1].strip()
        # "Algaba (La)" -> "La Algaba" (el MIVAU no trae código INE, solo el nombre)
        oficial = re.sub(r"^(.*) \((El|La|Los|Las)\)$", r"\2 \1", nombre)
        oficial = oficial.replace("La Lantejuela", "Lantejuela")
        for j in range(3, df.shape[1]):                       # una columna por trimestre
            periodo = f"{2004 + (j - 3) // 4}-T{(j - 3) % 4 + 1}"
            datos.append((codigo[oficial], nombre, periodo, fila[j]))
    return pd.DataFrame(datos, columns=["cod_ine", "municipio", "periodo", "valor"])


def cargar_valor_municipal(conn, monitor):
    inicio = time.perf_counter()
    padron = pd.read_csv(DATASETS / "series_municipales_sevilla/23_padron_ine/"
                         "INE_2895_cifras_oficiales_poblacion_sevilla_total_2004-2025.csv",
                         sep=";", dtype=str, encoding="utf-8-sig")
    compraventas = leer_compraventas()

    # Extract + Load (STG_RENTA ya está cargada en el paso anterior)
    cargar_stg(conn, "STG_PADRON", padron)
    cargar_stg(conn, "STG_COMPRAVENTAS", compraventas)

    # Transform 1: renta por municipio (filas sin distrito ni sección)
    ejecutar_sql(conn, """
        INSERT INTO VALOR_MUNICIPAL (cod_ine, cod_indicador, periodo, valor)
        SELECT SUBSTR(municipios, 1, 5), cod_indicador, periodo,
               TO_NUMBER(REPLACE(REPLACE(total, '.', ''), ',', '.'))
        FROM STG_RENTA
        WHERE distritos IS NULL AND secciones IS NULL
          AND total IS NOT NULL AND total <> '.'
    """)

    # Transform 2: padrón (el JOIN deja fuera la fila del total provincial)
    ejecutar_sql(conn, """
        INSERT INTO VALOR_MUNICIPAL (cod_ine, cod_indicador, periodo, valor)
        SELECT m.cod_ine, 'poblacion_padron', p.periodo, TO_NUMBER(REPLACE(p.total, '.', ''))
        FROM STG_PADRON p
        JOIN MUNICIPIO m ON m.cod_ine = SUBSTR(p.municipios, 1, 5)
        WHERE p.total IS NOT NULL
    """)

    # Transform 3: compraventas (El Palmar de Troya no existe hasta 2018)
    ejecutar_sql(conn, """
        INSERT INTO VALOR_MUNICIPAL (cod_ine, cod_indicador, periodo, valor)
        SELECT cod_ine, 'num_compraventas', periodo, TO_NUMBER(TRIM(valor))
        FROM STG_COMPRAVENTAS
        WHERE valor IS NOT NULL
          AND NOT (cod_ine = '41904' AND periodo < '2018')
    """)

    # Control: original = cargadas + descartadas (sin dato o El Palmar antes de 2018)
    renta = leer_renta()
    renta_mun = renta[renta["distritos"].isna() & renta["secciones"].isna()]
    padron_mun = padron[padron["Municipios"].str.match(r"^\d{5} ")]
    original = len(renta_mun) + len(padron_mun) + len(compraventas)
    sin_dato = (renta_mun["total"].isna() | (renta_mun["total"] == ".")).sum() \
               + padron_mun["Total"].isna().sum() + compraventas["valor"].isna().sum()
    palmar = ((compraventas["cod_ine"] == "41904") & (compraventas["periodo"] < "2018")
              & compraventas["valor"].notna()).sum()
    registrar(monitor, conn, "VALOR_MUNICIPAL", original, inicio,
              descartadas=sin_dato + palmar,
              motivo=f"{sin_dato} sin dato, {palmar} de El Palmar antes de 2018")


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================
def main():
    monitor = Monitor()
    conn = get_connection()
    preparar_sesion(conn)

    vaciar(conn, ["VALOR_MUNICIPAL", "VALOR_INDICADOR", "INDICADOR_SOCIOECONOMICO",
                  "SECCION_CENSAL", "MUNICIPIO", "PROVINCIA"])

    cargar_provincia(conn, monitor)
    cargar_municipio(conn, monitor)
    cargar_seccion(conn, monitor)
    cargar_indicador(conn, monitor)
    cargar_valor_indicador(conn, monitor)
    cargar_valor_municipal(conn, monitor)

    monitor.finish()
    generar_dashboard(monitor)
    conn.close()


if __name__ == "__main__":
    main()