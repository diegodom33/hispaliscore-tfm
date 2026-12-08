"""
HispaliScore · Carga 4 de 5 · Bloque de anuncios
"""
import json
import time
import zipfile
import numpy as np
import oracledb
import pandas as pd
import geopandas as gpd
import shapely
from shapely import STRtree

from database import get_connection
from monitor import Monitor
from dashboard import generar_dashboard
from ayudas_carga import (DATASETS, preparar_sesion, vaciar, insertar, crear_stg,
                          ejecutar_sql, consultar, registrar)

FOTOCASA = DATASETS / "anuncios_fotocasa/01_fotocasa/original"
MAPAS = DATASETS / "capas_geograficas"
SITUACIONES = {"isOccupied": "ocupado", "isAuctioned": "subasta",
               "isRentedWithTenants": "alquilado", "isBareOwnership": "nuda_propiedad"}


def texto(valor):
    """Todo a texto para la tabla de paso (dato en bruto); los vacíos pasan a NULL."""
    return None if valor is None or (isinstance(valor, float) and pd.isna(valor)) else str(valor)


# ============================================================
# LECTURA DE LOS 385 JSON DE FOTOCASA
# ============================================================
def leer_anuncios():
    """Una fila por anuncio con los campos que se usan, tal y como vienen en el JSON."""
    anuncios, caracteristicas, original, repetidos = [], {}, 0, 0
    for pagina in sorted(FOTOCASA.glob("*/pagina_*.json")):
        d = json.load(open(pagina, encoding="utf-8"))
        # realEstates e items traen los mismos anuncios en el mismo orden
        for r, it in zip(d["realEstates"], d["items"]):
            original += 1
            if r["id"] in caracteristicas:                 # el mismo anuncio en dos páginas
                repetidos += 1
                continue
            calle = (it["address"].get("street") or {})
            nombre, numero = calle.get("name"), calle.get("number")
            anuncios.append({
                "id_anuncio": r["id"],
                "fecha_captura": d["fecha_captura"],
                "fecha_publicacion": it.get("publicationDate"),
                "tipo": r["buildingSubtype"],
                "precio": texto(r.get("rawPrice")),
                "rebaja": texto(r.get("reducedPrice")),   # texto: "5.000 €"
                "obra_nueva": texto(r.get("isNewConstruction")),
                "calle": f"{nombre}, {numero}" if nombre and numero else nombre,
                "barrio": r["address"].get("neighborhood"),
                "distrito": r["address"].get("district"),
                "municipio_fotocasa": r["address"].get("municipality"),
                "lon": r["coordinates"]["longitude"],
                "lat": r["coordinates"]["latitude"],
                "exacta": texto(it["address"].get("isExact")),
                "descripcion": r.get("description"),
                "anunciante": r["clientType"],
                "url": "https://www.fotocasa.es" + r["detail"]["es-ES"],
                **{nombre_sit: texto(r.get(campo)) for campo, nombre_sit in SITUACIONES.items()},
            })
            caracteristicas[r["id"]] = r.get("features", [])
    print(f"   Anuncios leídos: {original} | repetidos en otra página: {repetidos}")
    return pd.DataFrame(anuncios), caracteristicas, original


# ============================================================
# CRUCES ESPACIALES (Python): sección, edificio, zona inundable y zona de idealista
# ============================================================
def a_metros(df):
    """Lat/lon de Fotocasa -> metros (EPSG:25830), con el control de la provincia."""
    puntos = gpd.GeoDataFrame(df[["id_anuncio"]],
                              geometry=gpd.points_from_xy(df["lon"], df["lat"]),
                              crs=4326).to_crs(25830).set_index("id_anuncio")
    x_min, y_min, x_max, y_max = puntos.total_bounds
    assert 180000 < x_min and x_max < 360000 and 4070000 < y_min and y_max < 4240000, \
        "Fuera de la provincia: revisar el sistema de coordenadas"
    return puntos


def cruzar_secciones(puntos):
    """Sección en la que cae cada anuncio; los que caen justo fuera, la más cercana (<= 2 km)."""
    secciones = gpd.read_file(MAPAS / "08_secciones_censales_ine/"
                              "INE_secciones_distritos_2025_sevilla_EPSG25830.geojson")
    secciones = secciones[secciones["TIPO"] == "SECCIONADO"].set_crs(25830, allow_override=True)
    cruce = gpd.sjoin_nearest(puntos, secciones[["CUSEC", "CUMUN", "geometry"]],
                              how="left", max_distance=2000, distance_col="distancia")
    cruce = cruce[~cruce.index.duplicated()]          # en el borde exacto de dos secciones
    fuera = (cruce["distancia"] > 0).sum()
    print(f"   Anuncios fuera del mapa de secciones (sección más cercana): {fuera}")
    return cruce["CUSEC"], cruce["CUMUN"]


def cruzar_edificios(puntos):
    """Edificio del Catastro: el que contiene el punto (si hay varios, el residencial y el más
    grande); si no hay, el más cercano a <= 20 m; si tampoco, vacío. Se leen los 106 ZIP."""
    mejor = {}                                         # id_anuncio -> (distancia, referencia)
    zips = sorted((MAPAS / "02_catastro_edificios").glob("*.zip"))
    for i, zp in enumerate(zips, 1):
        nombres = zipfile.ZipFile(zp).namelist()
        gml = next(n for n in nombres if n.endswith(".building.gml"))
        edificios = gpd.read_file(f"zip://{zp}!{gml}", columns=["reference", "currentUse"])
        edificios = edificios.to_crs(25830)            # 42 municipios vienen en EPSG:25829

        x0, y0, x1, y1 = edificios.total_bounds
        cerca = puntos.cx[x0 - 20:x1 + 20, y0 - 20:y1 + 20]     # anuncios de este municipio
        if cerca.empty:
            continue

        # a) Dentro de una huella: primero los residenciales y, después, los más grandes
        dentro = gpd.sjoin(cerca, edificios, predicate="within")
        dentro["residencial"] = dentro["currentUse"].eq("1_residential")
        dentro["superficie"] = edificios.area.loc[dentro["index_right"]].values
        dentro = dentro.sort_values(["residencial", "superficie"], ascending=False)
        for id_anuncio, ref in dentro.groupby(level=0)["reference"].first().items():
            mejor[id_anuncio] = (-1, ref)

        # b) Fuera de toda huella: el edificio más cercano a <= 20 m
        resto = cerca[[k not in mejor or mejor[k][0] >= 0 for k in cerca.index]]
        proximos = gpd.sjoin_nearest(resto, edificios[["reference", "geometry"]],
                                     max_distance=20, distance_col="distancia")
        for id_anuncio, fila in proximos.groupby(level=0).first().iterrows():
            if id_anuncio not in mejor or fila["distancia"] < mejor[id_anuncio][0]:
                mejor[id_anuncio] = (fila["distancia"], fila["reference"])
        print(f"   {i:>3}/{len(zips)} {zp.stem}: {len(cerca)} anuncios cerca")

    return pd.Series({k: ref for k, (_, ref) in mejor.items()}, dtype=object) \
             .reindex(puntos.index)


def cruzar_zonas_inundables(puntos):
    """Zona inundable más próxima y distancia a su borde: negativa si el anuncio está dentro."""
    zonas = gpd.read_file(MAPAS / "15_zonas_inundables/zonas_inundables_T100_sevilla.geojson")
    zonas = zonas.to_crs(25830).reset_index(drop=True)
    arbol = STRtree(zonas.geometry.values)
    geoms = puntos.geometry.values

    ids, distancias = [], []
    (_, cercana), _ = arbol.query_nearest(geoms, return_distance=True, all_matches=False)
    for k, punto in enumerate(geoms):
        contienen = arbol.query(punto, predicate="within")
        if len(contienen):                             # dentro: la zona en la que está más metido
            z = max(contienen, key=lambda z: zonas.geometry[z].boundary.distance(punto))
            d = -zonas.geometry[z].boundary.distance(punto)
        else:
            z = cercana[k]
            d = zonas.geometry[z].distance(punto)
        ids.append(str(zonas["ID_ZONA"][z]))
        distancias.append(round(d, 1))
    print(f"   Anuncios dentro de una zona inundable: {sum(d < 0 for d in distancias)}")
    return pd.Series(ids, index=puntos.index), pd.Series(distancias, index=puntos.index)


def asignar_zona_idealista(conn, df):
    """Montequinto y San José por la etiqueta de Fotocasa; Sevilla por el barrio (solo los
    emparejamientos validados); el resto, su municipio; sin página en idealista, la provincia."""
    cursor = conn.cursor()
    cursor.execute("SELECT id_zona_idealista, cod_ine FROM ZONA_IDEALISTA "
                   "WHERE nivel = 'municipio' "
                   "AND id_zona_idealista NOT IN ('montequinto', 'san-jose-de-la-rinconada')")
    por_municipio = {cod_ine: zona for zona, cod_ine in cursor.fetchall()}

    pareja = pd.read_csv(DATASETS / "z_auxiliares/emparejamiento_distritos_sevilla.csv",
                         sep=";", dtype=str, encoding="utf-8-sig")
    pareja = pareja[pareja["estado"] == "validado"]
    por_barrio = {(d, b): z for d, b, z in
                  zip(pareja["distrito_fotocasa"], pareja["barrio_fotocasa"], pareja["zona_idealista"])}

    def zona(f):
        if f.municipio_fotocasa == "Montequinto":
            return "montequinto"
        if f.distrito == "San José de la Rinconada":
            return "san-jose-de-la-rinconada"
        if f.cod_ine == "41091" and (f.distrito, f.barrio) in por_barrio:
            return por_barrio[(f.distrito, f.barrio)]
        return por_municipio.get(f.cod_ine, "sevilla-provincia")

    zonas = df.apply(zona, axis=1)
    print("   Zona de idealista:", zonas.map(lambda z: "provincia" if z == "sevilla-provincia"
                                             else "otra").value_counts().to_dict())
    return zonas


# ============================================================
# 1. ANUNCIO  (ELT: JSON -> STG_ANUNCIO -> ANUNCIO)
# ============================================================
COLUMNAS_STG = ["id_anuncio", "fecha_captura", "fecha_publicacion", "tipo", "precio", "rebaja",
                "obra_nueva", "calle", "barrio", "distrito", "coord_x", "coord_y", "exacta",
                "anunciante", "url", "ocupado", "subasta", "alquilado", "nuda_propiedad",
                "cod_seccion", "ref_catastral", "id_zona_inundable", "dist_zona_inundable",
                "id_zona_idealista"]


def cargar_anuncio(conn, monitor, df, original):
    inicio = time.perf_counter()

    # Extract + Load: datos en bruto (más los cruces) a la tabla de paso; la descripción, CLOB
    crear_stg(conn, "STG_ANUNCIO", COLUMNAS_STG)
    ejecutar_sql(conn, "ALTER TABLE STG_ANUNCIO ADD (descripcion CLOB)")
    columnas = COLUMNAS_STG + ["descripcion"]
    datos = [[texto(v) for v in fila] for fila in df[columnas].itertuples(index=False)]
    insertar(conn, "STG_ANUNCIO", columnas, datos, tipos={"descripcion": oracledb.DB_TYPE_CLOB})

    # Transform: tipos de dato, traducción de los valores de Fotocasa y precio de relleno
    ejecutar_sql(conn, """
        INSERT INTO ANUNCIO (id_anuncio, fecha_captura, fecha_publicacion, tipo_inmueble,
               precio, precio_anterior, obra_nueva, calle, barrio, distrito, coord_x, coord_y,
               precision_ubicacion, descripcion, tipo_anunciante, url, cod_seccion,
               ref_catastral, id_zona_inundable, dist_zona_inundable, id_zona_idealista)
        SELECT TO_NUMBER(id_anuncio),
               TO_DATE(SUBSTR(fecha_captura, 1, 19), 'YYYY-MM-DD"T"HH24:MI:SS'),
               TO_DATE(SUBSTR(fecha_publicacion, 1, 19), 'YYYY-MM-DD"T"HH24:MI:SS'),
               DECODE(tipo, 'Flat', 'piso', 'House_Chalet', 'casa_chalet',
                            'SemidetachedHouse', 'casa_adosada', 'TerracedHouse', 'casa_adosada',
                            'CountryHouse', 'casa_rustica', 'Apartment', 'apartamento',
                            'GroundFloorWithGarden', 'planta_baja_jardin',
                            'GroundFloor', 'planta_baja', 'Attic', 'atico', 'Penthouse', 'atico',
                            'Duplex', 'duplex', 'Triplex', 'triplex', 'Study', 'estudio',
                            'Loft', 'loft'),
               CASE WHEN precio = '16777214' THEN NULL ELSE TO_NUMBER(precio) END,
               CASE WHEN precio <> '16777214'
                    THEN TO_NUMBER(precio) + TO_NUMBER(REGEXP_REPLACE(rebaja, '[^0-9]', '')) END,
               DECODE(obra_nueva, 'True', 'S', 'N'),
               calle, barrio, distrito,
               TO_NUMBER(coord_x), TO_NUMBER(coord_y),
               DECODE(exacta, 'True', 'exacta', 'aproximada'),
               descripcion,
               DECODE(anunciante, 'professional', 'profesional', 'particular', 'particular'),
               url, cod_seccion, ref_catastral, id_zona_inundable,
               TO_NUMBER(dist_zona_inundable), id_zona_idealista
        FROM STG_ANUNCIO
    """)

    relleno = consultar(conn, "SELECT COUNT(*) FROM STG_ANUNCIO WHERE precio = '16777214'")
    sin_precio = consultar(conn, "SELECT COUNT(*) FROM ANUNCIO WHERE precio IS NULL")
    sin_edificio = consultar(conn, "SELECT COUNT(*) FROM ANUNCIO WHERE ref_catastral IS NULL")
    print(f"   Precio de relleno (16.777.214 €) guardado como vacío: {relleno} | "
          f"sin precio en total: {sin_precio} | sin edificio: {sin_edificio}")

    descartadas = original - len(df)
    registrar(monitor, conn, "ANUNCIO", original, inicio, descartadas=descartadas,
              motivo=f"{descartadas} repetidos o fuera de la provincia")


# ============================================================
# 2. ANUNCIO_SITUACION  (ELT: 4 columnas True/False de STG_ANUNCIO -> filas)
# ============================================================
def cargar_anuncio_situacion(conn, monitor, df):
    inicio = time.perf_counter()

    # Transform: UNPIVOT convierte cada columna en una fila; solo pasan las marcadas
    ejecutar_sql(conn, """
        INSERT INTO ANUNCIO_SITUACION (id_anuncio, situacion_especial)
        SELECT TO_NUMBER(id_anuncio), situacion
        FROM (SELECT id_anuncio, ocupado, subasta, alquilado, nuda_propiedad FROM STG_ANUNCIO)
        UNPIVOT (marca FOR situacion IN (ocupado        AS 'ocupado',
                                         subasta        AS 'subasta',
                                         alquilado      AS 'alquilado',
                                         nuda_propiedad AS 'nuda_propiedad'))
        WHERE marca = 'True'
    """)

    marcadas = int((df[list(SITUACIONES.values())] == "True").sum().sum())
    registrar(monitor, conn, "ANUNCIO_SITUACION", marcadas, inicio)


# ============================================================
# 3. ANUNCIO_CARACTERISTICA  (método directo: traducción y filtro de fiabilidad en Python)
# ============================================================
MEDIDAS = {"surface": "superficie", "rooms": "habitaciones", "bathrooms": "banos"}

# Solo los códigos fiables de codigos_fotocasa.txt (confirmados o deducidos con fiabilidad)
ANTIGUEDAD = {4: "10 a 20 años", 5: "20 a 30 años", 6: "30 a 50 años", 7: "50 a 70 años",
              8: "70 a 100 años", 9: "Más de 100 años"}
ESTADO = {1: "Casi nuevo", 2: "Muy bien", 3: "Bien", 4: "A reformar"}
PLANTA = {3: 0, 6: 1, 7: 2, 8: 3, 9: 4, 10: 5}                  # Bajo = 0 … 5.ª = 5

EXTRAS = {
    "elevator": "ascensor", "parking": "garaje", "community_parking": "garaje_comunitario",
    "storage_room": "trastero", "terrace": "terraza", "balcony": "balcon", "yard": "patio",
    "private_garden": "jardin_privado", "community_garden": "jardin_comunitario",
    "swimming_pool": "piscina_privada", "private_pool": "piscina_privada",
    "community_pool": "piscina_comunitaria", "air_conditioner": "aire_acondicionado",
    "heating": "calefaccion", "equiped_kitchen": "cocina_equipada",
    "cabinets": "armarios_empotrados", "ensuite_bathroom": "bano_en_suite",
    "laundry": "lavadero", "furnished": "amueblado", "childrens_zone": "zona_infantil",
    "community_zone": "zona_comunitaria", "sport_area": "zona_deportiva",
    "fitness_center": "gimnasio", "porter_service": "porteria", "tennis_court": "pista_tenis",
    "jacuzzi": "jacuzzi", "sauna": "sauna", "armored_door": "puerta_blindada",
    "alarm": "alarma", "video_surveillance_system": "videovigilancia",
    "home_automation": "domotica",
}
EXTRAS_SIN_VALOR = ("hotWater", "oven", "fridge", "microwave", "washing_machine", "tv",
                    "internet", "household_appliances", "not_furnished", "kitchen_office",
                    "parquet", "ceramic_stoneware")


def traducir_caracteristica(clave, valor):
    """(clave, valor) de Fotocasa -> (clave, valor_num, valor_txt), o el motivo del descarte."""
    if clave in MEDIDAS:
        return (MEDIDAS[clave], valor, None)
    if clave == "antiquity":
        return ("antiguedad", None, ANTIGUEDAD[valor]) if valor in ANTIGUEDAD \
               else "antigüedad con código no fiable"
    if clave == "conservationStatus":
        return ("estado", None, ESTADO[valor]) if valor in ESTADO \
               else "estado con código no fiable"
    if clave == "floor":
        return ("planta", PLANTA[valor], None) if valor in PLANTA \
               else "planta fuera de Bajo a 5.ª"
    if clave == "orientation":
        return "orientación (no se usa)"
    if clave in EXTRAS:
        return (EXTRAS[clave], None, "S")
    if clave in EXTRAS_SIN_VALOR:
        return "extra sin valor para el análisis"
    return "característica desconocida"


def cargar_anuncio_caracteristica(conn, monitor, caracteristicas, ids):
    inicio = time.perf_counter()
    datos, descartes, original = {}, {}, 0
    for id_anuncio in ids:
        for f in caracteristicas[id_anuncio]:
            original += 1
            resultado = traducir_caracteristica(f["key"], f["value"])
            if isinstance(resultado, str):
                motivo = resultado
            elif (id_anuncio, resultado[0]) in datos:  # piscina privada con dos claves
                motivo = "repetida"
            else:
                datos[(id_anuncio, resultado[0])] = (id_anuncio, *resultado)
                continue
            descartes[motivo] = descartes.get(motivo, 0) + 1

    insertar(conn, "ANUNCIO_CARACTERISTICA", ["id_anuncio", "clave", "valor_num", "valor_txt"],
             list(datos.values()))
    registrar(monitor, conn, "ANUNCIO_CARACTERISTICA", original, inicio,
              descartadas=sum(descartes.values()),
              motivo=", ".join(f"{n} {m}" for m, n in descartes.items()))


# ============================================================
# CERCANÍAS: lo que hay a un paseo de cada anuncio, y siempre el más cercano
# ============================================================
RADIO_COLEGIOS, RADIO_SALUD, RADIO_OSM = 1000, 2000, 500     # metros, en línea recta


def cercanos(puntos, geometrias, radio):
    """Parejas anuncio-destino a <= radio metros, más el destino más cercano de cada anuncio."""
    arbol = STRtree(geometrias)
    origen = puntos.geometry.values
    a, b = arbol.query(origen, predicate="dwithin", distance=radio)
    a2, b2 = arbol.query_nearest(origen, all_matches=False)
    pares = pd.DataFrame({"a": np.r_[a, a2], "b": np.r_[b, b2]}).drop_duplicates()
    pares["distancia"] = shapely.distance(origen[pares["a"]], geometrias[pares["b"]]).round(1)
    pares["id_anuncio"] = puntos.index.values[pares["a"]]
    return pares


def leer(conn, sql):
    """Lee de Oracle los destinos ya cargados en el bloque de entorno."""
    cursor = conn.cursor()
    cursor.execute(sql)
    return cursor.fetchall()


# ============================================================
# 4. CERCANIA_EDUCATIVO  (método directo: colegios a <= 1 km + el más cercano)
# ============================================================
def cargar_cercania_educativo(conn, monitor, puntos):
    inicio = time.perf_counter()
    filas = leer(conn, "SELECT codigo, coord_x, coord_y FROM CENTRO_EDUCATIVO "
                       "WHERE coord_x IS NOT NULL")
    codigos = [f[0] for f in filas]
    geometrias = shapely.points([(f[1], f[2]) for f in filas])

    pares = cercanos(puntos, geometrias, RADIO_COLEGIOS)
    datos = [(int(i), codigos[b], float(d))
             for i, b, d in zip(pares["id_anuncio"], pares["b"], pares["distancia"])]
    insertar(conn, "CERCANIA_EDUCATIVO", ["id_anuncio", "codigo", "distancia"], datos)
    registrar(monitor, conn, "CERCANIA_EDUCATIVO", len(datos), inicio)


# ============================================================
# 5. CERCANIA_SANITARIO  (método directo: centros a <= 2 km + el más cercano)
# ============================================================
def cargar_cercania_sanitario(conn, monitor, puntos):
    inicio = time.perf_counter()
    filas = leer(conn, "SELECT id_ise, coord_x, coord_y FROM CENTRO_SANITARIO")
    ids = [f[0] for f in filas]
    geometrias = shapely.points([(f[1], f[2]) for f in filas])

    pares = cercanos(puntos, geometrias, RADIO_SALUD)
    datos = [(int(i), int(ids[b]), float(d))
             for i, b, d in zip(pares["id_anuncio"], pares["b"], pares["distancia"])]
    insertar(conn, "CERCANIA_SANITARIO", ["id_anuncio", "id_ise", "distancia"], datos)
    registrar(monitor, conn, "CERCANIA_SANITARIO", len(datos), inicio)


# ============================================================
# 6. CERCANIA_OSM  (método directo: elementos a <= 500 m + el más cercano de cada categoría)
# ============================================================
def cargar_cercania_osm(conn, monitor, puntos):
    inicio = time.perf_counter()
    oracledb.defaults.fetch_lobs = False                 # la geometría (CLOB) llega como texto
    filas = leer(conn, """
        SELECT e.tipo_elemento, e.osm_id, s.categoria, e.geometria
        FROM ELEMENTO_OSM e JOIN SUBCATEGORIA_OSM s ON s.subcategoria = e.subcategoria
        WHERE e.estado = 'en_servicio'""")              # sin las estaciones de la L3, en obras
    osm = pd.DataFrame(filas, columns=["tipo_elemento", "osm_id", "categoria", "geometria"])
    osm["geometria"] = shapely.from_wkt(osm["geometria"])

    datos = []
    for categoria, grupo in osm.groupby("categoria"):   # el más cercano, en cada categoría
        pares = cercanos(puntos, grupo["geometria"].values, RADIO_OSM)
        tipos, ids = grupo["tipo_elemento"].values, grupo["osm_id"].values
        datos += [(int(i), tipos[b], int(ids[b]), float(d))
                  for i, b, d in zip(pares["id_anuncio"], pares["b"], pares["distancia"])]
    insertar(conn, "CERCANIA_OSM", ["id_anuncio", "tipo_elemento", "osm_id", "distancia"], datos)
    registrar(monitor, conn, "CERCANIA_OSM", len(datos), inicio)


# ============================================================
# PROGRAMA PRINCIPAL
# ============================================================
def main():
    monitor = Monitor()
    conn = get_connection()
    preparar_sesion(conn)

    vaciar(conn, ["ANUNCIO_CARACTERISTICA", "ANUNCIO_SITUACION", "CERCANIA_EDUCATIVO",
                  "CERCANIA_SANITARIO", "CERCANIA_OSM", "ANUNCIO"])

    df, caracteristicas, original = leer_anuncios()
    puntos = a_metros(df)
    df["coord_x"] = puntos.geometry.x.round(2).values
    df["coord_y"] = puntos.geometry.y.round(2).values

    seccion, cod_ine = cruzar_secciones(puntos)
    df["cod_seccion"], df["cod_ine"] = seccion.values, cod_ine.values
    df = df[df["cod_seccion"].notna()].copy()          # más de 2 km fuera de la provincia
    puntos = puntos.loc[df["id_anuncio"]]

    df["ref_catastral"] = cruzar_edificios(puntos).values
    zona, distancia = cruzar_zonas_inundables(puntos)
    df["id_zona_inundable"], df["dist_zona_inundable"] = zona.values, distancia.values
    df["id_zona_idealista"] = asignar_zona_idealista(conn, df).values

    cargar_anuncio(conn, monitor, df, original)
    cargar_anuncio_situacion(conn, monitor, df)
    cargar_anuncio_caracteristica(conn, monitor, caracteristicas, df["id_anuncio"])
    cargar_cercania_educativo(conn, monitor, puntos)
    cargar_cercania_sanitario(conn, monitor, puntos)
    cargar_cercania_osm(conn, monitor, puntos)

    monitor.finish()
    generar_dashboard(monitor)
    conn.close()


if __name__ == "__main__":
    main()
