-- ============================================================
-- HispaliScore · Script 4 de 5
-- Bloque de anuncios (6 tablas)
-- ============================================================

DROP TABLE IF EXISTS CERCANIA_OSM CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS CERCANIA_SANITARIO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS CERCANIA_EDUCATIVO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ANUNCIO_CARACTERISTICA CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ANUNCIO_SITUACION CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ANUNCIO CASCADE CONSTRAINTS;


-- ============================================================
-- 1. ANUNCIO (Fotocasa)
-- ============================================================

CREATE TABLE ANUNCIO (
    id_anuncio          NUMBER(10)      NOT NULL,
    fecha_captura       DATE            NOT NULL,
    fecha_publicacion   DATE,
    tipo_inmueble       VARCHAR2(30)    NOT NULL,
    precio              NUMBER(10),
    precio_anterior     NUMBER(10),
    obra_nueva          CHAR(1)         DEFAULT 'N' NOT NULL,
    calle               VARCHAR2(200),
    barrio              VARCHAR2(100),
    distrito            VARCHAR2(100),
    coord_x             NUMBER(10,2)    NOT NULL,
    coord_y             NUMBER(10,2)    NOT NULL,
    precision_ubicacion VARCHAR2(10)    NOT NULL,
    descripcion         CLOB,
    tipo_anunciante     VARCHAR2(15)    NOT NULL,
    url                 VARCHAR2(400)   NOT NULL,
    cod_seccion         CHAR(10)        NOT NULL,
    ref_catastral       VARCHAR2(14),
    id_zona_inundable   VARCHAR2(30)    NOT NULL,
    dist_zona_inundable NUMBER(7,1)     NOT NULL,
    id_zona_idealista   VARCHAR2(60)    NOT NULL,

    CONSTRAINT pk_anuncio
        PRIMARY KEY (id_anuncio),
    CONSTRAINT uq_anuncio_url
        UNIQUE (url),
    CONSTRAINT ck_anuncio_precio
        CHECK (precio >= 0),
    CONSTRAINT ck_anuncio_precio_anterior
        CHECK (precio_anterior >= 0),
    CONSTRAINT ck_anuncio_obra_nueva
        CHECK (obra_nueva IN ('S', 'N')),
    CONSTRAINT ck_anuncio_precision
        CHECK (precision_ubicacion IN ('exacta', 'aproximada')),
    CONSTRAINT ck_anuncio_anunciante
        CHECK (tipo_anunciante IN ('particular', 'profesional')),
    CONSTRAINT fk_anuncio_seccion
        FOREIGN KEY (cod_seccion) REFERENCES SECCION_CENSAL (cod_seccion),
    CONSTRAINT fk_anuncio_edificio
        FOREIGN KEY (ref_catastral) REFERENCES EDIFICIO (ref_catastral),
    CONSTRAINT fk_anuncio_inundable
        FOREIGN KEY (id_zona_inundable) REFERENCES ZONA_INUNDABLE (id_zona_inundable),
    CONSTRAINT fk_anuncio_idealista
        FOREIGN KEY (id_zona_idealista) REFERENCES ZONA_IDEALISTA (id_zona_idealista)
);


-- ============================================================
-- 2. ANUNCIO_SITUACION (situaciones especiales)
-- ============================================================

CREATE TABLE ANUNCIO_SITUACION (
    id_anuncio          NUMBER(10)      NOT NULL,
    situacion_especial  VARCHAR2(30)    NOT NULL,

    CONSTRAINT pk_anuncio_situacion
        PRIMARY KEY (id_anuncio, situacion_especial),
    CONSTRAINT ck_situacion_valor
        CHECK (situacion_especial IN ('ocupado', 'subasta', 'alquilado', 'nuda_propiedad')),
    CONSTRAINT fk_situacion_anuncio
        FOREIGN KEY (id_anuncio) REFERENCES ANUNCIO (id_anuncio)
);


-- ============================================================
-- 3. ANUNCIO_CARACTERISTICA (superficie, habitaciones, extras...)
-- ============================================================

CREATE TABLE ANUNCIO_CARACTERISTICA (
    id_anuncio          NUMBER(10)      NOT NULL,
    clave               VARCHAR2(40)    NOT NULL,
    valor_num           NUMBER(10,2),
    valor_txt           VARCHAR2(60),

    CONSTRAINT pk_anuncio_caracteristica
        PRIMARY KEY (id_anuncio, clave),
    CONSTRAINT ck_caracteristica_valor
        CHECK ((valor_num IS NOT NULL AND valor_txt IS NULL)
            OR (valor_num IS NULL AND valor_txt IS NOT NULL)),
    CONSTRAINT fk_caracteristica_anuncio
        FOREIGN KEY (id_anuncio) REFERENCES ANUNCIO (id_anuncio)
);


-- ============================================================
-- 4. CERCANIA_EDUCATIVO (anuncio - centro educativo)
-- ============================================================

CREATE TABLE CERCANIA_EDUCATIVO (
    id_anuncio          NUMBER(10)      NOT NULL,
    codigo              CHAR(8)         NOT NULL,
    distancia           NUMBER(7,1)     NOT NULL,

    CONSTRAINT pk_cercania_educativo
        PRIMARY KEY (id_anuncio, codigo),
    CONSTRAINT ck_cerc_edu_distancia
        CHECK (distancia >= 0),
    CONSTRAINT fk_cerc_edu_anuncio
        FOREIGN KEY (id_anuncio) REFERENCES ANUNCIO (id_anuncio),
    CONSTRAINT fk_cerc_edu_centro
        FOREIGN KEY (codigo) REFERENCES CENTRO_EDUCATIVO (codigo)
);


-- ============================================================
-- 5. CERCANIA_SANITARIO (anuncio - centro sanitario)
-- ============================================================

CREATE TABLE CERCANIA_SANITARIO (
    id_anuncio          NUMBER(10)      NOT NULL,
    id_ise              NUMBER(14)      NOT NULL,
    distancia           NUMBER(7,1)     NOT NULL,

    CONSTRAINT pk_cercania_sanitario
        PRIMARY KEY (id_anuncio, id_ise),
    CONSTRAINT ck_cerc_san_distancia
        CHECK (distancia >= 0),
    CONSTRAINT fk_cerc_san_anuncio
        FOREIGN KEY (id_anuncio) REFERENCES ANUNCIO (id_anuncio),
    CONSTRAINT fk_cerc_san_centro
        FOREIGN KEY (id_ise) REFERENCES CENTRO_SANITARIO (id_ise)
);


-- ============================================================
-- 6. CERCANIA_OSM (anuncio - elemento de OpenStreetMap)
-- ============================================================

CREATE TABLE CERCANIA_OSM (
    id_anuncio          NUMBER(10)      NOT NULL,
    tipo_elemento       VARCHAR2(8)     NOT NULL,
    osm_id              NUMBER(12)      NOT NULL,
    distancia           NUMBER(7,1)     NOT NULL,

    CONSTRAINT pk_cercania_osm
        PRIMARY KEY (id_anuncio, tipo_elemento, osm_id),
    CONSTRAINT ck_cerc_osm_distancia
        CHECK (distancia >= 0),
    CONSTRAINT fk_cerc_osm_anuncio
        FOREIGN KEY (id_anuncio) REFERENCES ANUNCIO (id_anuncio),
    CONSTRAINT fk_cerc_osm_elemento
        FOREIGN KEY (tipo_elemento, osm_id) REFERENCES ELEMENTO_OSM (tipo_elemento, osm_id)
);


-- ============================================================
-- ÍNDICES
-- a) Claves foráneas que no encabezan la clave primaria
-- ============================================================

CREATE INDEX idx_anuncio_seccion
ON ANUNCIO (cod_seccion);

CREATE INDEX idx_anuncio_edificio
ON ANUNCIO (ref_catastral);

CREATE INDEX idx_anuncio_inundable
ON ANUNCIO (id_zona_inundable);

CREATE INDEX idx_anuncio_idealista
ON ANUNCIO (id_zona_idealista);

CREATE INDEX idx_cerc_edu_centro
ON CERCANIA_EDUCATIVO (codigo);

CREATE INDEX idx_cerc_san_centro
ON CERCANIA_SANITARIO (id_ise);

CREATE INDEX idx_cerc_osm_elemento
ON CERCANIA_OSM (tipo_elemento, osm_id);

-- ============================================================
-- b) Columnas de las consultas del E3
-- ============================================================

CREATE INDEX idx_situacion_valor
ON ANUNCIO_SITUACION (situacion_especial);

CREATE INDEX idx_caracteristica_clave
ON ANUNCIO_CARACTERISTICA (clave);