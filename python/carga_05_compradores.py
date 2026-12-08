"""
HispaliScore · Carga 5 de 5 · Bloque de compradores sintéticos
"""
import time
import numpy as np
import pandas as pd

from database import get_connection
from monitor import Monitor
from dashboard import generar_dashboard
from ayudas_carga import preparar_sesion, vaciar, insertar, registrar

SEMILLA = 42                 # el mismo sorteo en cada ejecución (como generador_muestra.py)
N_HOGARES = 10000

# Tamaño del hogar: proporciones calculadas por el usuario (4 = «4 o más»)
MIEMBROS = {1: 0.248625022, 2: 0.280590891, 3: 0.210669228, 4: 0.260114859}
# Unidades de consumo (escala OCDE: 1.er adulto 1; 2.º adulto 0,5; cada niño 0,3)
UNIDADES_CONSUMO = {1: 1.0, 2: 1.5, 3: 1.8, 4: 2.1}
HABITACIONES_MIN = {1: 1, 2: 2, 3: 2, 4: 3}
VARIACION_INGRESOS = 0.30    # no todos los vecinos ganan lo mismo (alrededor de ±30 %)
ANIOS_AHORRO = (0.1, 1.2)    # ahorro = ingresos × años (Encuesta Financiera de las Familias)
PCT_FIJA = 0.641             # hipotecas sobre viviendas a tipo fijo (INE, agosto de 2026)
PLAZO_MEDIO = 26             # plazo medio de las hipotecas (INE, agosto de 2026)
PCT_MISMO_MUNICIPIO = 0.80   # busca vivienda en el municipio donde vive


# ============================================================
# LECTURA DE LOS DATOS DE PARTIDA (ya cargados en Oracle)
# ============================================================
def leer(conn, sql, columnas):
    cursor = conn.cursor()
    cursor.execute(sql)
    return pd.DataFrame(cursor.fetchall(), columns=columnas).set_index(columnas[0])


def leer_municipios(conn):
    """Una fila por municipio: población, renta por persona, % de casas y nº de anuncios."""
    poblacion = leer(conn, """
        SELECT cod_ine, valor FROM VALOR_MUNICIPAL
        WHERE cod_indicador = 'poblacion_padron' AND periodo = '2025'""",
        ["cod_ine", "poblacion"])
    renta = leer(conn, """
        SELECT v.cod_ine, v.valor FROM VALOR_MUNICIPAL v
        WHERE v.cod_indicador = 'renta_neta_persona'
          AND v.periodo = (SELECT MAX(w.periodo) FROM VALOR_MUNICIPAL w
                           WHERE w.cod_ine = v.cod_ine AND w.cod_indicador = v.cod_indicador)""",
        ["cod_ine", "renta_persona"])                  # 2024 (o el último año con dato)
    viviendas = leer(conn, """
        SELECT cod_ine,
               SUM(CASE WHEN num_viviendas = 1 THEN 1 ELSE 0 END),
               SUM(num_viviendas)
        FROM EDIFICIO WHERE num_viviendas > 0
        GROUP BY cod_ine""",
        ["cod_ine", "viv_en_casas", "viv_total"])
    anuncios = leer(conn, """
        SELECT SUBSTR(cod_seccion, 1, 5), COUNT(*) FROM ANUNCIO
        GROUP BY SUBSTR(cod_seccion, 1, 5)""",
        ["cod_ine", "anuncios"])

    m = poblacion.join(renta, how="left").join(viviendas, how="left").join(anuncios, how="left")
    m["pct_casa"] = (m["viv_en_casas"] / m["viv_total"]).fillna(0.5)
    m["anuncios"] = m["anuncios"].fillna(0)
    assert m["renta_persona"].notna().all(), "Hay municipios sin renta"
    return m.astype({"poblacion": float, "renta_persona": float, "anuncios": float})


# ============================================================
# GENERACIÓN DE LOS HOGARES (Python, con semilla fija)
# ============================================================
def generar_hogares(m):
    azar = np.random.default_rng(SEMILLA)
    codigos = m.index.to_numpy()

    # Municipio donde vive: en proporción a sus habitantes
    vive = azar.choice(codigos, size=N_HOGARES, p=m["poblacion"] / m["poblacion"].sum())

    # Miembros del hogar
    tamanos = list(MIEMBROS)
    miembros = azar.choice(tamanos, size=N_HOGARES, p=list(MIEMBROS.values()))

    # Ingresos: renta por persona × unidades de consumo × ajuste × variación al azar.
    # El ajuste hace que, en conjunto, la renta por persona siga siendo la del INE.
    media_miembros = sum(t * p for t, p in MIEMBROS.items())
    media_unidades = sum(UNIDADES_CONSUMO[t] * p for t, p in MIEMBROS.items())
    ajuste = media_miembros / media_unidades
    unidades = np.array([UNIDADES_CONSUMO[t] for t in miembros])
    variacion = azar.lognormal(-VARIACION_INGRESOS ** 2 / 2, VARIACION_INGRESOS, N_HOGARES)  # media 1
    ingresos = m.loc[vive, "renta_persona"].to_numpy() * unidades * ajuste * variacion

    # Ahorro: entre 0,1 y 1,2 años de ingresos
    ahorro = ingresos * azar.uniform(*ANIOS_AHORRO, N_HOGARES)

    # Hipoteca: fija o variable y plazo alrededor de 26 años (siempre entre 5 y 40)
    hipoteca = np.where(azar.random(N_HOGARES) < PCT_FIJA, "FIJA", "VARIABLE")
    plazo = np.clip(np.round(azar.normal(PLAZO_MEDIO, 4, N_HOGARES)), 5, 40).astype(int)

    # Qué busca: CASA con la probabilidad de las viviendas en casas de su municipio
    busca_tipo = np.where(azar.random(N_HOGARES) < m.loc[vive, "pct_casa"].to_numpy(), "CASA", "PISO")
    habitaciones = np.array([HABITACIONES_MIN[t] for t in miembros])

    # Dónde busca: el 80 %, en su municipio; el resto, en otro (más probable si tiene más anuncios)
    busca_en = vive.copy()
    otros = np.flatnonzero(azar.random(N_HOGARES) >= PCT_MISMO_MUNICIPIO)
    pesos = m["anuncios"].to_numpy()
    for i in otros:
        p = np.where(codigos == vive[i], 0, pesos)
        busca_en[i] = azar.choice(codigos, p=p / p.sum())

    return pd.DataFrame({
        "id_comprador": np.arange(1, N_HOGARES + 1),
        "cod_ine_residencia": vive, "cod_ine_busqueda": busca_en,
        "miembros_hogar": miembros, "ingresos_netos_anuales": ingresos.round(2),
        "ahorro_disponible": ahorro.round(2), "tipo_hipoteca": hipoteca,
        "plazo_anios": plazo, "tipo_buscado": busca_tipo, "habitaciones_min": habitaciones,
    })


def controles(h, m):
    """Los hogares generados se parecen a las fuentes."""
    renta_gen = h["ingresos_netos_anuales"].sum() / h["miembros_hogar"].sum()
    renta_real = (m["renta_persona"] * m["poblacion"]).sum() / m["poblacion"].sum()
    print(f"   Renta por persona: generada {renta_gen:,.0f} € | INE (media provincial) {renta_real:,.0f} €")
    u = h[h["cod_ine_residencia"] == "41095"]
    print(f"   Utrera: {len(u)} hogares | renta por persona generada "
          f"{u['ingresos_netos_anuales'].sum() / u['miembros_hogar'].sum():,.0f} € "
          f"(INE {m.loc['41095', 'renta_persona']:,.0f} €)")
    print("   Miembros (%):", (h["miembros_hogar"].value_counts(normalize=True).sort_index()
                              * 100).round(1).to_dict())
    print(f"   Hipoteca fija: {(h['tipo_hipoteca'] == 'FIJA').mean() * 100:.1f} % | "
          f"plazo medio: {h['plazo_anios'].mean():.1f} años | "
          f"buscan CASA: {(h['tipo_buscado'] == 'CASA').mean() * 100:.1f} % | "
          f"buscan en su municipio: {(h['cod_ine_residencia'] == h['cod_ine_busqueda']).mean() * 100:.1f} %")


# ============================================================
# 1. COMPRADOR_SINTETICO  (método directo: hogares generados en Python)
# ============================================================
def cargar_comprador_sintetico(conn, monitor):
    inicio = time.perf_counter()
    m = leer_municipios(conn)
    hogares = generar_hogares(m)
    controles(hogares, m)

    columnas = list(hogares.columns)
    datos = [[v.item() if hasattr(v, "item") else v for v in fila]      # tipos de Python
             for fila in hogares.itertuples(index=False)]
    insertar(conn, "COMPRADOR_SINTETICO", columnas, datos)
    registrar(monitor, conn, "COMPRADOR_SINTETICO", N_HOGARES, inicio)


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================
def main():
    monitor = Monitor()
    conn = get_connection()
    preparar_sesion(conn)

    vaciar(conn, ["COMPRADOR_SINTETICO"])
    cargar_comprador_sintetico(conn, monitor)

    monitor.finish()
    generar_dashboard(monitor)
    conn.close()


if __name__ == "__main__":
    main()
