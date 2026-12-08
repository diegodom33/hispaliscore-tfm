"""
HispaliScore · Carga 2 de 5 · Bloque de entorno
"""
import datetime
import json
import re
import time
import zipfile
import oracledb
import pandas as pd
import geopandas as gpd
from shapely import wkt
from shapely.geometry import Point, LineString, Polygon

from database import get_connection
from monitor import Monitor
from dashboard import generar_dashboard
from ayudas_carga import (DATASETS, nombre_columna, preparar_sesion, vaciar, insertar,
                          cargar_stg, ejecutar_sql, consultar, registrar)

MAPAS = DATASETS / "capas_geograficas"


def dentro_de_la_provincia(gdf):
    """Control: todo en metros (EPSG:25830) y dentro de la provincia."""
    x_min, y_min, x_max, y_max = gdf.total_bounds
    assert 180000 < x_min and x_max < 360000 and 4070000 < y_min and y_max < 4240000, \
        "Fuera de la provincia: revisar el sistema de coordenadas"


def leer_secciones():
    """Mapa de secciones censales (para saber en qué municipio cae cada punto)."""
    gdf = gpd.read_file(MAPAS / "08_secciones_censales_ine/"
                        "INE_secciones_distritos_2025_sevilla_EPSG25830.geojson")
    gdf = gdf[gdf["TIPO"] == "SECCIONADO"].set_crs(25830, allow_override=True)
    return gdf[["CUSEC", "CUMUN", "geometry"]]


# ============================================================
# 1. ZONA_INUNDABLE  (método directo: mapas)
# ============================================================
def cargar_zona_inundable(conn, monitor):
    inicio = time.perf_counter()
    gdf = gpd.read_file(MAPAS / "15_zonas_inundables/zonas_inundables_T100_sevilla.geojson")
    gdf = gdf.to_crs(25830)                      # el fichero viene en grados (lat/lon)
    dentro_de_la_provincia(gdf)

    datos = [(str(f.ID_ZONA), f.RIO, f.periodo_retorno,
              wkt.dumps(f.geometry, rounding_precision=2, trim=True))
             for f in gdf.itertuples()]

    insertar(conn, "ZONA_INUNDABLE",
             ["id_zona_inundable", "rio", "periodo_retorno", "contorno"], datos,
             tipos={"contorno": oracledb.DB_TYPE_CLOB})
    registrar(monitor, conn, "ZONA_INUNDABLE", len(datos), inicio)


# ============================================================
# 2. CENTRO_SANITARIO  (método directo: el municipio sale de la sección censal)
# ============================================================
def cargar_centro_sanitario(conn, monitor):
    inicio = time.perf_counter()
    gdf = gpd.read_file(MAPAS / "05_salud_junta/salud_sevilla_ise_EPSG25830.geojson")
    dentro_de_la_provincia(gdf)

    # El fichero no trae código INE: se toma el de la sección en la que cae cada centro.
    # Si cae justo fuera del mapa (1 centro, a 46 m), se usa la sección más cercana.
    secciones = leer_secciones()
    gdf = gpd.sjoin_nearest(gdf.set_crs(25830, allow_override=True), secciones,
                            how="left", distance_col="distancia")

    datos = [(int(f.id_ise), f.Nombre, f.Tipo,
              round(f.geometry.x, 2), round(f.geometry.y, 2), f.CUMUN)
             for f in gdf.itertuples()]

    insertar(conn, "CENTRO_SANITARIO",
             ["id_ise", "nombre", "tipo", "coord_x", "coord_y", "cod_ine"], datos)
    fuera = (gdf["distancia"] > 0).sum()
    print(f"   Centros sanitarios fuera del mapa de secciones (sección más cercana): {fuera}")
    registrar(monitor, conn, "CENTRO_SANITARIO", len(datos), inicio)


# ============================================================
# 3. CENTRO_EDUCATIVO  (ELT: CSV -> STG_COLEGIOS -> CENTRO_EDUCATIVO + MERGE de correcciones)
# ============================================================
def leer_colegios():
    return pd.read_csv(MAPAS / "04_colegios_junta/da_centros_2024_25_sevilla.csv",
                       sep=";", dtype=str, encoding="utf-8-sig")


def cargar_centro_educativo(conn, monitor, colegios):
    inicio = time.perf_counter()

    # Extract + Load: el CSV de la Junta tal cual (89 columnas)
    cargar_stg(conn, "STG_COLEGIOS", colegios)

    # Correcciones de coordenadas (9 centros): de lat/lon a metros, a otra tabla de paso
    correcciones = pd.read_csv(DATASETS / "z_auxiliares/correcciones_coordenadas_colegios.csv",
                               sep=";", dtype=str, encoding="utf-8-sig")
    puntos = gpd.GeoSeries(gpd.points_from_xy(correcciones["lon_corr"].astype(float),
                                              correcciones["lat_corr"].astype(float)),
                           crs=4326).to_crs(25830)
    correcciones["coord_x"] = puntos.x.round(2).astype(str)
    correcciones["coord_y"] = puntos.y.round(2).astype(str)
    cargar_stg(conn, "STG_CORRECCIONES", correcciones[["codigo", "coord_x", "coord_y"]])

    # Transform 1: centros con las coordenadas UTM de la Junta (coma decimal -> punto)
    ejecutar_sql(conn, """
        INSERT INTO CENTRO_EDUCATIVO (codigo, nombre, coord_x, coord_y, cod_ine)
        SELECT codigo,
               TRIM(d_denomina || ' ' || d_especifica),
               ROUND(TO_NUMBER(REPLACE(n_coutmx, ',', '.')), 2),
               ROUND(TO_NUMBER(REPLACE(n_coutmy, ',', '.')), 2),
               cod_municipio
        FROM STG_COLEGIOS
    """)

    # Transform 2: MERGE con las coordenadas corregidas a mano (como 04_merge de clase)
    ejecutar_sql(conn, """
        MERGE INTO CENTRO_EDUCATIVO c
        USING STG_CORRECCIONES k
        ON (c.codigo = k.codigo)
        WHEN MATCHED THEN UPDATE SET
            c.coord_x = TO_NUMBER(k.coord_x),
            c.coord_y = TO_NUMBER(k.coord_y)
    """)

    # Control extra: ningún colegio fuera de la provincia tras corregir
    fuera = consultar(conn, """
        SELECT COUNT(*) FROM CENTRO_EDUCATIVO
        WHERE coord_x NOT BETWEEN 180000 AND 360000 OR coord_y NOT BETWEEN 4070000 AND 4240000
    """)
    print(f"   Colegios corregidos: {len(correcciones)} | fuera de la provincia: {fuera}")
    registrar(monitor, conn, "CENTRO_EDUCATIVO", len(colegios), inicio)


# ============================================================
# 4. CENTRO_ETAPA  (ELT: columnas S/N de STG_COLEGIOS -> filas)
# ============================================================
def cargar_centro_etapa(conn, monitor, colegios):
    inicio = time.perf_counter()

    # Las 67 columnas de etapa (pub_pri, priv_c_eso...): el nombre ya lleva el régimen
    etapas = [c for c in colegios.columns if c.startswith(("pub_", "priv_"))]
    lista = ",\n            ".join(f"{nombre_columna(c)} AS '{c}'" for c in etapas)

    # Transform: UNPIVOT convierte cada columna en una fila; solo pasan las marcadas con S
    ejecutar_sql(conn, f"""
        INSERT INTO CENTRO_ETAPA (codigo, etapa)
        SELECT codigo, etapa
        FROM STG_COLEGIOS
        UNPIVOT (valor FOR etapa IN (
            {lista}))
        WHERE valor = 'S'
    """)

    marcadas = (colegios[etapas] == "S").sum().sum()
    registrar(monitor, conn, "CENTRO_ETAPA", marcadas, inicio)


# ============================================================
# 5. SUBCATEGORIA_OSM  (método directo: lista fija aprobada, 32 subcategorías)
# ============================================================
SUBCATEGORIAS = {
    "restaurante": "ocio", "cafeteria": "ocio", "comida_rapida": "ocio", "bar": "ocio",
    "pub": "ocio_nocturno", "discoteca": "ocio_nocturno",
    "supermercado": "comercio", "tienda_barrio": "comercio", "panaderia": "comercio",
    "fruteria": "comercio", "mercado": "comercio",
    "farmacia": "salud",
    "zona_infantil": "infancia",
    "parada_bus": "transporte", "estacion_autobus": "transporte", "estacion_tren": "transporte",
    "apeadero": "transporte", "estacion_metro": "transporte", "parada_tranvia": "transporte",
    "embarcadero": "transporte",
    "parque": "zona_verde", "jardin": "zona_verde",
    "autovia": "via_ruido", "enlace_autovia": "via_ruido", "via_rapida": "via_ruido",
    "enlace_via_rapida": "via_ruido", "carretera_principal": "via_ruido", "via_tren": "via_ruido",
    "via_metro": "via_ruido", "via_tranvia": "via_ruido",
    "aeropuerto": "aeropuerto", "aerodromo": "aeropuerto",
}

def cargar_subcategoria_osm(conn, monitor):
    inicio = time.perf_counter()
    datos = list(SUBCATEGORIAS.items())
    insertar(conn, "SUBCATEGORIA_OSM", ["subcategoria", "categoria"], datos)
    registrar(monitor, conn, "SUBCATEGORIA_OSM", len(datos), inicio)


# ============================================================
# 6. ELEMENTO_OSM  (método directo: 11 JSON de Overpass)
# ============================================================
# Etiqueta de OSM -> subcategoría. Colegios y salud de OSM no se cargan (fuente: la Junta)
ETIQUETAS = {
    ("amenity", "restaurant"): "restaurante", ("amenity", "cafe"): "cafeteria",
    ("amenity", "fast_food"): "comida_rapida", ("amenity", "bar"): "bar",
    ("amenity", "pub"): "pub", ("amenity", "nightclub"): "discoteca",
    ("amenity", "pharmacy"): "farmacia", ("amenity", "marketplace"): "mercado",
    ("amenity", "bus_station"): "estacion_autobus", ("amenity", "ferry_terminal"): "embarcadero",
    ("shop", "supermarket"): "supermercado", ("shop", "convenience"): "tienda_barrio",
    ("shop", "bakery"): "panaderia", ("shop", "greengrocer"): "fruteria",
    ("leisure", "playground"): "zona_infantil", ("leisure", "park"): "parque",
    ("leisure", "garden"): "jardin", ("highway", "bus_stop"): "parada_bus",
    ("highway", "motorway"): "autovia", ("highway", "motorway_link"): "enlace_autovia",
    ("highway", "trunk"): "via_rapida", ("highway", "trunk_link"): "enlace_via_rapida",
    ("highway", "primary"): "carretera_principal", ("railway", "rail"): "via_tren",
    ("railway", "subway"): "via_metro", ("railway", "tram"): "via_tranvia",
    ("railway", "halt"): "apeadero", ("railway", "tram_stop"): "parada_tranvia",
    ("aeroway", "aerodrome"): "aerodromo",
}
NO_SE_USAN = ("school", "kindergarten", "clinic", "doctors", "hospital")
AEROPUERTOS = ("Aeropuerto internacional de Sevilla", "Base Aérea de Morón")


def subcategoria_osm(t):
    """Etiquetas de un elemento de OSM -> subcategoría (None si no se usa)."""
    if t.get("amenity") in NO_SE_USAN:
        return None
    for clave in ("amenity", "shop", "leisure", "highway", "railway", "aeroway"):
        valor = t.get(clave)
        if clave == "railway" and valor in ("station", "construction"):
            return "estacion_metro" if t.get("station") in ("subway", "light_rail") else "estacion_tren"
        if (clave, valor) in ETIQUETAS:
            sub = ETIQUETAS[(clave, valor)]
            if sub == "aerodromo" and t.get("name", "").startswith(AEROPUERTOS):
                return "aeropuerto"
            return sub
    return None


def geometria_osm(e, sub):
    """Punto, línea o polígono en lat/lon, según lo que traiga el elemento."""
    if "lat" in e:                                            # nodo
        return Point(e["lon"], e["lat"])
    if "geometry" in e:                                       # vías y parques: forma completa
        puntos = [(p["lon"], p["lat"]) for p in e["geometry"]]
        cerrado = len(puntos) >= 4 and puntos[0] == puntos[-1]
        if cerrado and SUBCATEGORIAS[sub] in ("zona_verde", "aeropuerto"):
            return Polygon(puntos)
        return LineString(puntos)
    if "center" in e:                                         # edificios: su centro
        return Point(e["center"]["lon"], e["center"]["lat"])
    b = e["bounds"]                                           # parques sin contorno cerrado
    return Point((b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2)


def cargar_elemento_osm(conn, monitor):
    inicio = time.perf_counter()
    elementos, descartes, original = {}, {}, 0

    for fichero in sorted((MAPAS / "03_osm").glob("raw_*.json")):
        for e in json.load(open(fichero, encoding="utf-8"))["elements"]:
            original += 1
            t, clave = e.get("tags", {}), (e["type"], e["id"])
            sub = subcategoria_osm(t)
            if clave in elementos:
                motivo = "repetido en otro fichero"
            elif not any(k in e for k in ("lat", "center", "geometry", "bounds")):
                motivo = "sin coordenadas"
            elif sub is None:
                motivo = "colegio o salud (fuente: la Junta)" if t.get("amenity") in NO_SE_USAN \
                         else "sin tipo reconocible"
            elif t.get("access") == "private" and sub in ("parque", "jardin"):
                motivo = "parque o jardín privado"
            else:
                estado = "en_obras" if t.get("railway") == "construction" else "en_servicio"
                elementos[clave] = (sub, estado, geometria_osm(e, sub))
                continue
            descartes[motivo] = descartes.get(motivo, 0) + 1

    # De lat/lon a metros (EPSG:25830), todas a la vez
    geometrias = gpd.GeoSeries([g for _, _, g in elementos.values()], crs=4326).to_crs(25830)
    dentro_de_la_provincia(geometrias)

    datos = [(tipo, osm_id, sub, estado, wkt.dumps(geom, rounding_precision=2, trim=True))
             for ((tipo, osm_id), (sub, estado, _)), geom in zip(elementos.items(), geometrias)]

    insertar(conn, "ELEMENTO_OSM",
             ["tipo_elemento", "osm_id", "subcategoria", "estado", "geometria"], datos,
             tipos={"geometria": oracledb.DB_TYPE_CLOB})
    registrar(monitor, conn, "ELEMENTO_OSM", original, inicio,
              descartadas=sum(descartes.values()),
              motivo=", ".join(f"{n} {m}" for m, n in descartes.items()))


# ============================================================
# 7. EDIFICIO  (método directo: 106 ZIP del Catastro, sin descomprimir)
# ============================================================
def fecha_catastro(texto):
    """'1975-01-01T00:00:00' -> fecha; '--01-01T00:00:00' (año desconocido) -> vacío."""
    t = str(texto)[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", t):
        return None
    anio, mes, dia = (int(x) for x in t.split("-"))
    return datetime.date(anio, mes, dia)


def leer_catastro(zp):
    """Edificios (building.gml) y plantas máximas de sus partes (buildingpart.gml) de un ZIP."""
    nombres = zipfile.ZipFile(zp).namelist()
    ruta = lambda final: f"zip://{zp}!" + next(n for n in nombres if n.endswith(final))
    edificios = gpd.read_file(ruta(".building.gml"),
                              columns=["reference", "beginning", "numberOfDwellings"])
    edificios = edificios.to_crs(25830)          # 42 municipios vienen en EPSG:25829
    partes = gpd.read_file(ruta(".buildingpart.gml"),
                           columns=["localId", "numberOfFloorsAboveGround"], ignore_geometry=True)
    partes["ref"] = partes["localId"].str.split("_part").str[0]      # "…TG41H_part2" -> "…TG41H"
    plantas = pd.to_numeric(partes["numberOfFloorsAboveGround"], errors="coerce") \
                .groupby(partes["ref"]).max()                         # altura = la parte más alta
    return edificios, plantas


def cargar_edificio(conn, monitor):
    inicio = time.perf_counter()
    equivalencia = pd.read_csv(DATASETS / "z_auxiliares/equivalencia_codigos_municipio.csv",
                               sep=";", dtype=str, encoding="utf-8-sig")
    ine = dict(zip(equivalencia["cod_catastro"], equivalencia["cod_ine"]))   # 41900 -> 41091

    zips = sorted((MAPAS / "02_catastro_edificios").glob("*.zip"))
    vistos, original, repetidos = set(), 0, 0
    for i, zp in enumerate(zips, 1):
        edificios, plantas = leer_catastro(zp)
        dentro_de_la_provincia(edificios)
        cod_ine = ine[zp.name[:5]]                 # "41900-SEVILLA.zip" -> código del Catastro

        datos = []
        for f in edificios.itertuples():
            original += 1
            if f.reference in vistos:              # mismo edificio en dos municipios (linde)
                repetidos += 1
                continue
            vistos.add(f.reference)
            p = plantas.get(f.reference)
            datos.append((f.reference, fecha_catastro(f.beginning),
                          None if pd.isna(f.numberOfDwellings) else int(f.numberOfDwellings),
                          None if pd.isna(p) else int(p),
                          wkt.dumps(f.geometry, rounding_precision=2, trim=True), cod_ine))

        insertar(conn, "EDIFICIO",
                 ["ref_catastral", "fecha_construccion", "num_viviendas", "num_plantas",
                  "huella", "cod_ine"], datos, tipos={"huella": oracledb.DB_TYPE_CLOB})
        print(f"   {i:>3}/{len(zips)} {zp.stem}: {len(datos)} edificios")

    registrar(monitor, conn, "EDIFICIO", original, inicio, descartadas=repetidos,
              motivo=f"{repetidos} repetidos en el límite entre municipios")


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================
def main():
    monitor = Monitor()
    conn = get_connection()
    preparar_sesion(conn)

    vaciar(conn, ["CENTRO_ETAPA", "CENTRO_EDUCATIVO", "CENTRO_SANITARIO", "ZONA_INUNDABLE",
                  "ELEMENTO_OSM", "SUBCATEGORIA_OSM", "EDIFICIO"])

    cargar_zona_inundable(conn, monitor)
    cargar_centro_sanitario(conn, monitor)
    colegios = leer_colegios()
    cargar_centro_educativo(conn, monitor, colegios)
    cargar_centro_etapa(conn, monitor, colegios)
    cargar_subcategoria_osm(conn, monitor)
    cargar_elemento_osm(conn, monitor)
    cargar_edificio(conn, monitor)

    monitor.finish()
    generar_dashboard(monitor)
    conn.close()


if __name__ == "__main__":
    main()