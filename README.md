# HispaliScore · Creación y carga de la base de datos

Código del Entregable 3 del Trabajo de Fin de Máster *HispaliScore: los datos que el anuncio no te cuenta antes de comprar una vivienda en la provincia de Sevilla* (Máster en Big Data, Gestión y Analítica Avanzada de Datos, e IA · Instituto de Estudios Cajasol, curso 2026/2027).

El repositorio contiene los scripts SQL que crean la base de datos en Oracle (Autonomous Database) y los programas de Python que cargan en ella los datos. **No incluye los datos**: los anuncios de Fotocasa y las series de idealista no pueden redistribuirse, y el resto procede de fuentes públicas citadas en la memoria del trabajo.

## Contenido

### `sql/`: creación de tablas e índices
Se ejecutan en este orden (por ejemplo, en Database Actions):

| Script | Bloque | Tablas |
|---|---|---|
| `01_territorio.sql` | Territorio y población | 6 |
| `02_entorno.sql` | Entorno | 7 |
| `03_economia_mercado.sql` | Economía y mercado | 4 |
| `04_anuncios.sql` | Anuncios | 6 |
| `05_compradores.sql` | Compradores sintéticos | 1 |

En total: 24 tablas, 29 claves foráneas, 25 restricciones CHECK y 21 índices.

### `python/`: carga de los datos
Se ejecutan en este orden, ya que cada bloque necesita las tablas de los anteriores:

1. `carga_01_territorio.py`: provincias, municipios, secciones censales e indicadores (INE, MIVAU).
2. `carga_03_mercado.py`: precios de idealista y series económicas (MIVAU, INE, Banco de España).
3. `carga_02_entorno.py`: edificios del Catastro, centros educativos y sanitarios, OpenStreetMap y zonas inundables.
4. `carga_04_anuncios.py`: anuncios de Fotocasa y sus cruces con el entorno.
5. `carga_05_compradores.py`: generación de los 10.000 compradores sintéticos (dato sintético, semilla fija 42).

Ficheros de apoyo:
- `ayudas_carga.py`: funciones comunes (tablas de paso, inserción por lotes y control de filas).
- `database.py`: conexión a Oracle a partir de un fichero `.env` (no incluido).
- `prueba_oci_db.py`: prueba de la conexión.
- `monitor.py` y `dashboard.py`: registro de la carga e informe en HTML.

## Cómo se usa
1. Instalar las librerías: `pip install -r requirements.txt`.
2. Crear un fichero `.env` con `ORA_USER`, `ORA_PASSWORD` y `ORA_DSN_A`, e indicar su ruta en `database.py`.
3. Indicar en `ayudas_carga.py` la carpeta de los datos originales (`DATASETS`).
4. Ejecutar los scripts SQL y, después, los programas de carga en el orden indicado.
