-- ============================================================
-- HispaliScore · Script 1 de 5
-- Bloque de territorio y población (6 tablas)
-- ============================================================

DROP TABLE IF EXISTS VALOR_MUNICIPAL CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS VALOR_INDICADOR CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS INDICADOR_SOCIOECONOMICO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS SECCION_CENSAL CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS MUNICIPIO CASCADE CONSTRAINTS;
DROP TABLE IF EXISTS PROVINCIA CASCADE CONSTRAINTS;


-- ============================================================
-- 1. PROVINCIA
-- ============================================================

CREATE TABLE PROVINCIA (
    cod_provincia   CHAR(2)         NOT NULL,
    nombre          VARCHAR2(50)    NOT NULL,

    CONSTRAINT pk_provincia
        PRIMARY KEY (cod_provincia)
);


-- ============================================================
-- 2. MUNICIPIO
-- ============================================================

CREATE TABLE MUNICIPIO (
    cod_ine         CHAR(5)         NOT NULL,
    cod_catastro    CHAR(5)         NOT NULL,
    nombre          VARCHAR2(100)   NOT NULL,
    cod_provincia   CHAR(2)         NOT NULL,

    CONSTRAINT pk_municipio
        PRIMARY KEY (cod_ine),
    CONSTRAINT uq_municipio_catastro
        UNIQUE (cod_catastro),
    CONSTRAINT fk_municipio_provincia
        FOREIGN KEY (cod_provincia) REFERENCES PROVINCIA (cod_provincia)
);


-- ============================================================
-- 3. SECCION_CENSAL
-- ============================================================

CREATE TABLE SECCION_CENSAL (
    cod_seccion     CHAR(10)        NOT NULL,
    contorno        CLOB            NOT NULL,
    cod_ine         CHAR(5)         NOT NULL,

    CONSTRAINT pk_seccion_censal
        PRIMARY KEY (cod_seccion),
    CONSTRAINT fk_seccion_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- 4. INDICADOR_SOCIOECONOMICO
-- ============================================================

CREATE TABLE INDICADOR_SOCIOECONOMICO (
    cod_indicador   VARCHAR2(30)    NOT NULL,
    nombre          VARCHAR2(200)   NOT NULL,

    CONSTRAINT pk_indicador
        PRIMARY KEY (cod_indicador)
);


-- ============================================================
-- 5. VALOR_INDICADOR (por sección censal)
-- ============================================================

CREATE TABLE VALOR_INDICADOR (
    cod_seccion     CHAR(10)        NOT NULL,
    cod_indicador   VARCHAR2(30)    NOT NULL,
    periodo         VARCHAR2(7)     NOT NULL,
    valor           NUMBER(14,4)    NOT NULL,

    CONSTRAINT pk_valor_indicador
        PRIMARY KEY (cod_seccion, cod_indicador, periodo),
    CONSTRAINT fk_valind_seccion
        FOREIGN KEY (cod_seccion) REFERENCES SECCION_CENSAL (cod_seccion),
    CONSTRAINT fk_valind_indicador
        FOREIGN KEY (cod_indicador) REFERENCES INDICADOR_SOCIOECONOMICO (cod_indicador)
);


-- ============================================================
-- 6. VALOR_MUNICIPAL (por municipio)
-- ============================================================

CREATE TABLE VALOR_MUNICIPAL (
    cod_ine         CHAR(5)         NOT NULL,
    cod_indicador   VARCHAR2(30)    NOT NULL,
    periodo         VARCHAR2(7)     NOT NULL,
    valor           NUMBER(14,4)    NOT NULL,

    CONSTRAINT pk_valor_municipal
        PRIMARY KEY (cod_ine, cod_indicador, periodo),
    CONSTRAINT fk_valmun_municipio
        FOREIGN KEY (cod_ine) REFERENCES MUNICIPIO (cod_ine),
    CONSTRAINT fk_valmun_indicador
        FOREIGN KEY (cod_indicador) REFERENCES INDICADOR_SOCIOECONOMICO (cod_indicador)
);


-- ============================================================
-- ÍNDICES (claves foráneas que no encabezan la clave primaria)
-- ============================================================

CREATE INDEX idx_municipio_provincia
ON MUNICIPIO (cod_provincia);

CREATE INDEX idx_seccion_municipio
ON SECCION_CENSAL (cod_ine);

CREATE INDEX idx_valind_indicador
ON VALOR_INDICADOR (cod_indicador);

CREATE INDEX idx_valmun_indicador
ON VALOR_MUNICIPAL (cod_indicador);