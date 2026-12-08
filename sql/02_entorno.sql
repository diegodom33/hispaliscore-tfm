-- ============================================================
-- HispaliScore · Script 2 de 5
-- Bloque de entorno (7 tablas)
-- ============================================================

DROP TABLE IF EXISTS CENTRO_ETAPA CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS CENTRO_EDUCATIVO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS CENTRO_SANITARIO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ELEMENTO_OSM CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS SUBCATEGORIA_OSM CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ZONA_INUNDABLE CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS EDIFICIO CASCADE CONSTRAINTS;


-- ============================================================
-- 1. EDIFICIO (Catastro)
-- ============================================================

CREATE TABLE EDIFICIO (
    ref_catastral       VARCHAR2(14)    NOT NULL,
    fecha_construccion  DATE,
    num_viviendas       NUMBER(5),
    num_plantas         NUMBER(3),
    huella              CLOB            NOT NULL,
    cod_ine             CHAR(5)         NOT NULL,

    CONSTRAINT pk_edificio
        PRIMARY KEY (ref_catastral),
    CONSTRAINT ck_edificio_viviendas
        CHECK (num_viviendas >= 0),
    CONSTRAINT ck_edificio_plantas
        CHECK (num_plantas >= 0),
    CONSTRAINT fk_edificio_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- 2. ZONA_INUNDABLE (MITECO, T100)
-- ============================================================

CREATE TABLE ZONA_INUNDABLE (
    id_zona_inundable   VARCHAR2(30)    NOT NULL,
    rio                 VARCHAR2(200),
    periodo_retorno     VARCHAR2(5)     NOT NULL,
    contorno            CLOB            NOT NULL,

    CONSTRAINT pk_zona_inundable
        PRIMARY KEY (id_zona_inundable)
);


-- ============================================================
-- 3. SUBCATEGORIA_OSM
-- ============================================================

CREATE TABLE SUBCATEGORIA_OSM (
    subcategoria        VARCHAR2(30)    NOT NULL,
    categoria           VARCHAR2(20)    NOT NULL,

    CONSTRAINT pk_subcategoria_osm
        PRIMARY KEY (subcategoria),
    CONSTRAINT ck_subcategoria_categoria
        CHECK (categoria IN ('ocio', 'ocio_nocturno', 'comercio', 'salud',
                             'infancia', 'transporte', 'zona_verde',
                             'via_ruido', 'aeropuerto'))
);


-- ============================================================
-- 4. ELEMENTO_OSM (OpenStreetMap)
-- ============================================================

CREATE TABLE ELEMENTO_OSM (
    tipo_elemento       VARCHAR2(8)     NOT NULL,
    osm_id              NUMBER(12)      NOT NULL,
    subcategoria        VARCHAR2(30)    NOT NULL,
    estado              VARCHAR2(20)    DEFAULT 'en_servicio' NOT NULL,
    geometria           CLOB            NOT NULL,

    CONSTRAINT pk_elemento_osm
        PRIMARY KEY (tipo_elemento, osm_id),
    CONSTRAINT ck_elemento_tipo
        CHECK (tipo_elemento IN ('node', 'way', 'relation')),
    CONSTRAINT ck_elemento_estado
        CHECK (estado IN ('en_servicio', 'en_obras')),
    CONSTRAINT fk_elemento_subcategoria
        FOREIGN KEY (subcategoria) REFERENCES SUBCATEGORIA_OSM (subcategoria)
);


-- ============================================================
-- 5. CENTRO_EDUCATIVO (Junta de Andalucía)
-- ============================================================

CREATE TABLE CENTRO_EDUCATIVO (
    codigo              CHAR(8)         NOT NULL,
    nombre              VARCHAR2(200)   NOT NULL,
    coord_x             NUMBER(10,2)    NOT NULL,
    coord_y             NUMBER(10,2)    NOT NULL,
    cod_ine             CHAR(5)         NOT NULL,

    CONSTRAINT pk_centro_educativo
        PRIMARY KEY (codigo),
    CONSTRAINT fk_educativo_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- 6. CENTRO_ETAPA (etapas que imparte cada centro)
-- ============================================================

CREATE TABLE CENTRO_ETAPA (
    codigo              CHAR(8)         NOT NULL,
    etapa               VARCHAR2(40)    NOT NULL,

    CONSTRAINT pk_centro_etapa
        PRIMARY KEY (codigo, etapa),
    CONSTRAINT fk_etapa_educativo
        FOREIGN KEY (codigo) REFERENCES CENTRO_EDUCATIVO (codigo)
);


-- ============================================================
-- 7. CENTRO_SANITARIO (IECA)
-- ============================================================

CREATE TABLE CENTRO_SANITARIO (
    id_ise              NUMBER(14)      NOT NULL,
    nombre              VARCHAR2(200)   NOT NULL,
    tipo                VARCHAR2(100)   NOT NULL,
    coord_x             NUMBER(10,2)    NOT NULL,
    coord_y             NUMBER(10,2)    NOT NULL,
    cod_ine             CHAR(5)         NOT NULL,

    CONSTRAINT pk_centro_sanitario
        PRIMARY KEY (id_ise),
    CONSTRAINT fk_sanitario_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- ÍNDICES (claves foráneas que no encabezan la clave primaria)
-- ============================================================

CREATE INDEX idx_edificio_municipio
ON EDIFICIO (cod_ine);

CREATE INDEX idx_elemento_subcategoria
ON ELEMENTO_OSM (subcategoria);

CREATE INDEX idx_educativo_municipio
ON CENTRO_EDUCATIVO (cod_ine);

CREATE INDEX idx_sanitario_municipio
ON CENTRO_SANITARIO (cod_ine);