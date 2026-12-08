-- ============================================================
-- HispaliScore · Script 3 de 5
-- Bloque de economía y mercado (4 tablas)
-- ============================================================

DROP TABLE IF EXISTS VALOR_SERIE CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS SERIE_ECONOMICA CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS PRECIO_IDEALISTA CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS ZONA_IDEALISTA CASCADE CONSTRAINTS;


-- ============================================================
-- 1. ZONA_IDEALISTA
-- ============================================================

CREATE TABLE ZONA_IDEALISTA (
    id_zona_idealista   VARCHAR2(60)    NOT NULL,
    nivel               VARCHAR2(10)    NOT NULL,
    nombre              VARCHAR2(100)   NOT NULL,
    cod_ine             CHAR(5),

    CONSTRAINT pk_zona_idealista
        PRIMARY KEY (id_zona_idealista),
    CONSTRAINT ck_zona_nivel
        CHECK (nivel IN ('provincia', 'municipio', 'distrito')),
    CONSTRAINT ck_zona_municipio
        CHECK (cod_ine IS NOT NULL OR nivel = 'provincia'),
    CONSTRAINT fk_zona_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- 2. PRECIO_IDEALISTA (precio de oferta por m2 y mes)
-- ============================================================

CREATE TABLE PRECIO_IDEALISTA (
    id_zona_idealista   VARCHAR2(60)    NOT NULL,
    mes                 DATE            NOT NULL,
    precio_m2           NUMBER(7,2)     NOT NULL,
    var_anual           NUMBER(6,2),

    CONSTRAINT pk_precio_idealista
        PRIMARY KEY (id_zona_idealista, mes),
    CONSTRAINT ck_precio_m2
        CHECK (precio_m2 > 0),
    CONSTRAINT fk_precio_zona
        FOREIGN KEY (id_zona_idealista) REFERENCES ZONA_IDEALISTA (id_zona_idealista)
);


-- ============================================================
-- 3. SERIE_ECONOMICA (diccionario de series)
-- ============================================================

CREATE TABLE SERIE_ECONOMICA (
    cod_serie           VARCHAR2(30)    NOT NULL,
    nombre              VARCHAR2(200)   NOT NULL,
    fuente              VARCHAR2(20)    NOT NULL,

    CONSTRAINT pk_serie_economica
        PRIMARY KEY (cod_serie)
);


-- ============================================================
-- 4. VALOR_SERIE (valor de cada serie por provincia y periodo)
-- ============================================================

CREATE TABLE VALOR_SERIE (
    cod_serie           VARCHAR2(30)    NOT NULL,
    cod_provincia       CHAR(2)         NOT NULL,
    periodo             VARCHAR2(7)     NOT NULL,
    valor               NUMBER(14,4)    NOT NULL,

    CONSTRAINT pk_valor_serie
        PRIMARY KEY (cod_serie, cod_provincia, periodo),
    CONSTRAINT fk_valserie_serie
        FOREIGN KEY (cod_serie) REFERENCES SERIE_ECONOMICA (cod_serie),
    CONSTRAINT fk_valserie_provincia
        FOREIGN KEY (cod_provincia) REFERENCES PROVINCIA (cod_provincia)
);


-- ============================================================
-- ÍNDICES (claves foráneas que no encabezan la clave primaria)
-- ============================================================

CREATE INDEX idx_zona_municipio
ON ZONA_IDEALISTA (cod_ine);

CREATE INDEX idx_valserie_provincia
ON VALOR_SERIE (cod_provincia);