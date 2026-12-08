-- ============================================================
-- HispaliScore · Script 5 de 5
-- Bloque de compradores sintéticos (1 tabla)
-- ============================================================

DROP TABLE IF EXISTS COMPRADOR_SINTETICO CASCADE CONSTRAINTS;


-- ============================================================
-- 1. COMPRADOR_SINTETICO (dato sintético del E3)
-- ============================================================

CREATE TABLE COMPRADOR_SINTETICO (
    id_comprador            NUMBER(6)       NOT NULL,
    cod_ine_residencia      CHAR(5)         NOT NULL,
    cod_ine_busqueda        CHAR(5)         NOT NULL,
    miembros_hogar          NUMBER(1)       NOT NULL,
    ingresos_netos_anuales  NUMBER(9,2)     NOT NULL,
    ahorro_disponible       NUMBER(10,2)    NOT NULL,
    tipo_hipoteca           VARCHAR2(8)     NOT NULL,
    plazo_anios             NUMBER(2)       NOT NULL,
    tipo_buscado            VARCHAR2(5)     NOT NULL,
    habitaciones_min        NUMBER(1)       NOT NULL,

    CONSTRAINT pk_comprador
        PRIMARY KEY (id_comprador),
    CONSTRAINT ck_comprador_miembros
        CHECK (miembros_hogar BETWEEN 1 AND 4),       -- 4 = «4 o más»
    CONSTRAINT ck_comprador_ingresos
        CHECK (ingresos_netos_anuales >= 0),
    CONSTRAINT ck_comprador_ahorro
        CHECK (ahorro_disponible >= 0),
    CONSTRAINT ck_comprador_hipoteca
        CHECK (tipo_hipoteca IN ('FIJA', 'VARIABLE')),
    CONSTRAINT ck_comprador_plazo
        CHECK (plazo_anios BETWEEN 5 AND 40),
    CONSTRAINT ck_comprador_buscado
        CHECK (tipo_buscado IN ('PISO', 'CASA')),
    CONSTRAINT ck_comprador_habitaciones
        CHECK (habitaciones_min BETWEEN 1 AND 5),
    CONSTRAINT fk_comprador_residencia
        FOREIGN KEY (cod_ine_residencia) REFERENCES MUNICIPIO (cod_ine),
    CONSTRAINT fk_comprador_busqueda
        FOREIGN KEY (cod_ine_busqueda) REFERENCES MUNICIPIO (cod_ine)
);


-- ============================================================
-- ÍNDICES (claves foráneas que no encabezan la clave primaria)
-- ============================================================

CREATE INDEX idx_comprador_residencia
ON COMPRADOR_SINTETICO (cod_ine_residencia);

CREATE INDEX idx_comprador_busqueda
ON COMPRADOR_SINTETICO (cod_ine_busqueda);