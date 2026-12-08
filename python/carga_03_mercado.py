"""
HispaliScore · Carga 3 de 5 · Bloque de economía y mercado
"""
import re
import time
import unicodedata
import pandas as pd

from database import get_connection
from monitor import Monitor
from dashboard import generar_dashboard
from ayudas_carga import (DATASETS, preparar_sesion, vaciar, insertar, cargar_stg,
                          ejecutar_sql, registrar)


def sin_tildes(texto):
    """'Alcalá de Guadaíra' -> 'alcala de guadaira' (para comparar nombres)."""
    texto = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto.strip().lower())


# ============================================================
# 1. ZONA_IDEALISTA  (método directo: 61 zonas)
# ============================================================
# Zonas que no son un municipio: nombre escrito a mano y código INE de su municipio
ZONAS_ESPECIALES = {
    "sevilla-provincia":            ("Sevilla provincia", None),            # Municipio de Sevilla = 41091
    "montequinto":                  ("Montequinto", "41038"),               # Dos Hermanas
    "san-jose-de-la-rinconada":     ("San José de la Rinconada", "41081"),  # La Rinconada
    "bellavista-jardines-de-hercules": ("Bellavista - Jardines de Hércules", "41091"),
    "centro":                       ("Centro", "41091"),
    "cerro-amate":                  ("Cerro - Amate", "41091"),
    "la-palmera-los-bermejales":    ("La Palmera - Los Bermejales", "41091"),
    "los-remedios":                 ("Los Remedios", "41091"),
    "macarena":                     ("Macarena", "41091"),
    "nervion":                      ("Nervión", "41091"),
    "parque-alcosa":                ("Parque Alcosa", "41091"),
    "pino-montano":                 ("Pino Montano", "41091"),
    "prado-de-san-sebastian-felipe-ii-bueno-monreal":
                                    ("Prado de San Sebastián - Felipe II - Bueno Monreal", "41091"),
    "san-jeronimo":                 ("San Jerónimo", "41091"),
    "san-pablo":                    ("San Pablo", "41091"),
    "santa-clara":                  ("Santa Clara", "41091"),
    "santa-justa-miraflores-cruz-roja": ("Santa Justa - Miraflores - Cruz Roja", "41091"),
    "sevilla-este":                 ("Sevilla Este", "41091"),
    "torreblanca":                  ("Torreblanca", "41091"),
    "triana":                       ("Triana", "41091"),
}

def leer_idealista():
    return pd.read_csv(DATASETS / "series_multinivel/20_idealista_venta/"
                       "idealista_historico_venta_sevilla.csv",
                       sep=";", dtype=str, encoding="utf-8-sig")


def cargar_zona_idealista(conn, monitor, idealista):
    inicio = time.perf_counter()
    equivalencia = pd.read_csv(DATASETS / "z_auxiliares/equivalencia_codigos_municipio.csv",
                               sep=";", dtype=str, encoding="utf-8-sig")
    # "Alcalá de Guadaíra" -> "alcala-de-guadaira", que es como la nombra idealista
    municipios = {sin_tildes(n).replace(" ", "-"): (n, c)
                  for n, c in zip(equivalencia["municipio"], equivalencia["cod_ine"])}

    datos = []
    for nivel, zona in idealista[["nivel", "zona_idealista"]].drop_duplicates().values:
        nombre, cod_ine = ZONAS_ESPECIALES.get(zona) or municipios[zona]
        datos.append((zona, nivel, nombre, cod_ine))

    insertar(conn, "ZONA_IDEALISTA", ["id_zona_idealista", "nivel", "nombre", "cod_ine"], datos)
    registrar(monitor, conn, "ZONA_IDEALISTA", len(datos), inicio)


# ============================================================
# 2. PRECIO_IDEALISTA  (ELT: CSV -> STG_IDEALISTA -> PRECIO_IDEALISTA)
# ============================================================
def cargar_precio_idealista(conn, monitor, idealista):
    inicio = time.perf_counter()

    # Extract + Load: el CSV tal cual, a la tabla de paso
    cargar_stg(conn, "STG_IDEALISTA", idealista)

    # Transform: fecha a DATE, coma decimal a punto; los meses sin precio no pasan
    ejecutar_sql(conn, """
        INSERT INTO PRECIO_IDEALISTA (id_zona_idealista, mes, precio_m2, var_anual)
        SELECT zona_idealista,
               TO_DATE(fecha, 'YYYY-MM'),
               TO_NUMBER(REPLACE(precio_m2, ',', '.')),
               TO_NUMBER(REPLACE(var_anual_pct, ',', '.'))
        FROM STG_IDEALISTA
        WHERE precio_m2 IS NOT NULL
    """)

    # Control: original = cargadas + descartadas (meses sin precio)
    sin_precio = idealista["precio_m2"].isna().sum()
    registrar(monitor, conn, "PRECIO_IDEALISTA", len(idealista), inicio,
              descartadas=sin_precio, motivo=f"{sin_precio} meses sin precio")


# ============================================================
# 3. SERIE_ECONOMICA  (método directo: lista fija, Tabla 3.3)
# ============================================================
SERIES = [
    ("valor_tasado",        "Valor tasado de la vivienda libre (euros por metro cuadrado)", "MIVAU"),
    ("viv_iniciadas",       "Viviendas libres iniciadas",                                   "MIVAU"),
    ("poblacion_residente", "Población residente a 1 de enero",                             "INE"),
    ("hipotecas",           "Hipotecas constituidas sobre viviendas",                       "INE"),
    ("euribor_12m",         "Euríbor a 12 meses",                                           "Banco de España"),
    ("irs_20a",             "IRS a 20 años",                                                "Banco de España"),
]

def cargar_serie_economica(conn, monitor):
    inicio = time.perf_counter()
    insertar(conn, "SERIE_ECONOMICA", ["cod_serie", "nombre", "fuente"], SERIES)
    registrar(monitor, conn, "SERIE_ECONOMICA", len(SERIES), inicio)


# ============================================================
# 4. VALOR_SERIE  (ELT: 5 ficheros -> tablas STG_ -> VALOR_SERIE)
# ============================================================
def leer_poblacion():
    return pd.read_csv(DATASETS / "series_provinciales/25.3_poblacion_ine/"
                       "INE_56945_poblacion_1enero_total_1991-2025.csv",
                       sep=";", dtype=str, encoding="utf-8-sig")


def codigos_provincia():
    """Nombre de provincia (sin tildes) -> código INE, a partir del fichero de población."""
    codigos = {"total nacional": "00"}
    for p in leer_poblacion()["Provincias"].unique():
        if p == "Total Nacional":
            continue
        codigo, nombre = p[:2], p[3:]                  # "15 Coruña, A"
        codigos[sin_tildes(nombre)] = codigo
        m = re.match(r"^(.*), (.*)$", nombre)          # también "Coruña (A)", como el MIVAU
        if m:
            codigos[sin_tildes(f"{m.group(1)} ({m.group(2)})")] = codigo
    return codigos


def codigo_provincia(nombre, codigos):
    """Nombre del MIVAU -> código. Las comunidades autónomas devuelven None."""
    nombre = str(nombre).strip()
    return (codigos.get(sin_tildes(nombre))
            or codigos.get(sin_tildes(re.sub(r"\s*\(.*\)$", "", nombre))))  # "Madrid (Comunidad de)"


def texto(valor):
    return None if pd.isna(valor) else str(valor)


def leer_mivau():
    """Los dos Excel del MIVAU (una columna por periodo) -> una fila por provincia y periodo."""
    codigos = codigos_provincia()
    datos = []

    # Valor tasado: 8 hojas de 4 años; año en la fila 11 y trimestre (1º...4º) en la 13
    hojas = pd.read_excel(DATASETS / "series_provinciales/25.1_valor_tasado_mivau/"
                          "MIVAU_35101000_valor_tasado_vivienda_libre.xls",
                          header=None, sheet_name=None)
    for df in hojas.values():
        anios, trimestres = df.iloc[11].ffill(), df.iloc[13]
        for _, fila in df.iloc[14:].iterrows():
            cod = codigo_provincia(fila[1], codigos)
            if cod is None:
                continue                                # comunidad autónoma o nota
            for j in range(2, df.shape[1]):
                t = re.match(r"^\s*(\d)º", str(trimestres[j]))
                if t:                                   # fuera las columnas de variación
                    periodo = f"{str(anios[j])[-4:]}-T{t.group(1)}"
                    datos.append(("valor_tasado", cod, periodo, texto(fila[j])))

    # Viviendas iniciadas: una hoja; año en la fila 10
    df = pd.read_excel(DATASETS / "series_provinciales/25.2_viviendas_iniciadas_mivau/"
                       "MIVAU_32200500_viviendas_libres_iniciadas_anual.xls", header=None)
    anios = df.iloc[10]
    for _, fila in df.iloc[11:].iterrows():
        cod = codigo_provincia(fila[1], codigos)
        if cod is None:
            continue
        for j in range(2, df.shape[1]):
            if pd.notna(anios[j]):
                datos.append(("viv_iniciadas", cod, str(int(anios[j])), texto(fila[j])))

    return pd.DataFrame(datos, columns=["cod_serie", "cod_provincia", "periodo", "valor"])


def cargar_valor_serie(conn, monitor):
    inicio = time.perf_counter()
    mivau = leer_mivau()
    poblacion = leer_poblacion()
    hipotecas = pd.read_csv(DATASETS / "series_provinciales/25.4_hipotecas_ine/"
                            "INE_76317_hipotecas_viviendas_numero_2003-2026.csv",
                            sep=";", dtype=str, encoding="utf-8-sig")
    euribor = pd.read_csv(DATASETS / "series_nacionales/18_euribor_bde/"
                          "BDE_1901_euribor12m_irs20_mensual.csv",
                          sep=";", dtype=str, encoding="utf-8-sig")

    # Extract + Load: cada fichero a su tabla de paso
    cargar_stg(conn, "STG_MIVAU", mivau)
    cargar_stg(conn, "STG_POBLACION", poblacion)
    cargar_stg(conn, "STG_HIPOTECAS", hipotecas)
    cargar_stg(conn, "STG_EURIBOR", euribor)

    # Transform 1: valor tasado e iniciadas (fuera vacíos y "n.r", no representativo)
    ejecutar_sql(conn, """
        INSERT INTO VALOR_SERIE (cod_serie, cod_provincia, periodo, valor)
        SELECT cod_serie, cod_provincia, periodo, TO_NUMBER(valor)
        FROM STG_MIVAU
        WHERE valor IS NOT NULL AND valor <> 'n.r'
    """)

    # Transform 2: población ("1 de enero de 2025" -> "2025"; "Total Nacional" -> "00")
    ejecutar_sql(conn, """
        INSERT INTO VALOR_SERIE (cod_serie, cod_provincia, periodo, valor)
        SELECT 'poblacion_residente',
               CASE WHEN provincias = 'Total Nacional' THEN '00' ELSE SUBSTR(provincias, 1, 2) END,
               SUBSTR(periodo, -4),
               TO_NUMBER(REPLACE(total, '.', ''))
        FROM STG_POBLACION
    """)

    # Transform 3: hipotecas ("2026M08" -> "2026-08")
    ejecutar_sql(conn, """
        INSERT INTO VALOR_SERIE (cod_serie, cod_provincia, periodo, valor)
        SELECT 'hipotecas',
               CASE WHEN provincias = 'Total Nacional' THEN '00' ELSE SUBSTR(provincias, 1, 2) END,
               SUBSTR(periodo, 1, 4) || '-' || SUBSTR(periodo, 6, 2),
               TO_NUMBER(REPLACE(total, '.', ''))
        FROM STG_HIPOTECAS
    """)

    # Transform 4: euríbor e IRS (2 columnas -> 2 filas; "ENE 1999" -> "1999-01"; España = "00")
    ejecutar_sql(conn, """
        INSERT INTO VALOR_SERIE (cod_serie, cod_provincia, periodo, valor)
        SELECT cod_serie, '00',
               SUBSTR(mes, 5, 4) || '-' ||
               DECODE(SUBSTR(mes, 1, 3), 'ENE', '01', 'FEB', '02', 'MAR', '03', 'ABR', '04',
                                         'MAY', '05', 'JUN', '06', 'JUL', '07', 'AGO', '08',
                                         'SEP', '09', 'OCT', '10', 'NOV', '11', 'DIC', '12'),
               TO_NUMBER(REPLACE(valor, ',', '.'))
        FROM STG_EURIBOR
        UNPIVOT (valor FOR cod_serie IN (euribor_12_meses_pct AS 'euribor_12m',
                                         irs_20_anios_pct     AS 'irs_20a'))
    """)

    # Control: original = cargadas + descartadas
    original = len(mivau) + len(poblacion) + len(hipotecas) + 2 * len(euribor)
    huecos_mivau = (mivau["valor"].isna() | (mivau["valor"] == "n.r")).sum()
    sin_irs = euribor["irs_20_anios_pct"].isna().sum()
    registrar(monitor, conn, "VALOR_SERIE", original, inicio,
              descartadas=huecos_mivau + sin_irs,
              motivo=f"{huecos_mivau} vacíos o n.r del MIVAU, {sin_irs} meses sin IRS (antes de 2012)")


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================
def main():
    monitor = Monitor()
    conn = get_connection()
    preparar_sesion(conn)

    vaciar(conn, ["VALOR_SERIE", "SERIE_ECONOMICA", "PRECIO_IDEALISTA", "ZONA_IDEALISTA"])

    idealista = leer_idealista()
    cargar_zona_idealista(conn, monitor, idealista)
    cargar_precio_idealista(conn, monitor, idealista)
    cargar_serie_economica(conn, monitor)
    cargar_valor_serie(conn, monitor)

    monitor.finish()
    generar_dashboard(monitor)
    conn.close()


if __name__ == "__main__":
    main()