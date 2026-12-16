# ==============================================================================
# SECCIÓN 1: Imports, configuración de página (tema claro y favicon), CSS y caché
# Sirve para inicializar dependencias, configurar el favicon y ancho completo,
# aplicar el tema claro institucional con tarjetas KPI visuales y preparar caché.
# ==============================================================================
from datetime import datetime
import gzip
import hashlib
import importlib.util
import io
import json
import pickle
from pathlib import Path
import time
from zoneinfo import ZoneInfo
import numpy as np
import openpyxl
import pandas as pd
import pydeck as pdk
import streamlit as st
from shapely.geometry import Point, shape
from shapely.strtree import STRtree
from sqlalchemy import create_engine, text

LOGO_MIAA_URL = (
    "https://raw.githubusercontent.com/Miaa-Aguascalientes/Logos/"
    "38504978c8f77a4dac38ad476f74dbdee6af2cad/LogoMIAA.svg"
)
FAVICON_MIAA_URL = "https://www.miaa.mx/favicon.ico"
TZ_CDMX = ZoneInfo("America/Mexico_City")

PADRON_SCHEMA = "Usuarios"
PADRON_TABLE = "Padron"
CAMPO_FID = "fid"
CAMPO_ULTIMA_ACTUALIZACION = "Ultima actualizacion"

PADRON_ESQUEMA_CAMPOS: dict[str, str] = {
    "fid": "int8",
    "Cliente": "int8",
    "Predio-Vivienda": "varchar",
    "Referencia": "int8",
    "Propietario": "varchar",
    "Usuario": "varchar",
    "Colonia": "varchar",
    "Domicilio": "varchar",
    "Tipo Cond./Fracc.": "varchar",
    "Cond./Fracc.": "varchar",
    "Régimen": "varchar",
    "Estado del servicio": "varchar",
    "Situación comercial": "varchar",
    "Uso": "varchar",
    "Nivel": "varchar",
    "Bloque": "varchar",
    "Sector": "varchar",
    "Ruta": "varchar",
    "Folio": "int8",
    "Giro": "varchar",
    "Descuento FAS": "varchar",
    "Tomas": "int8",
    "Derivadas": "int8",
    "Adeudo anterior": "int8",
    "Importe periodo actual": "int8",
    "Saldo facturacion": "int8",
    "Acumulado$": "int8",
    "Acumulado M3": "int8",
    "Saldo a cuenta": "int8",
    "Periodos de adeudo": "int8",
    "FacPendienteConAmortizacion": "varchar",
    "Factura actual": "int8",
    "Periodo actual": "varchar",
    "Tiene medidor": "varchar",
    "Marca": "varchar",
    "Modelo": "varchar",
    "Medidor": "varchar",
    "Diametro medidor": "varchar",
    "Ubicación del medidor": "varchar",
    "Primer instalación": "date",
    "Cambios de medidor": "int8",
    "Lectura Anterior": "int8",
    "Lectura Anterior Fecha": "date",
    "Lectura Actual": "int8",
    "Lectura Actual Fecha": "date",
    "Email": "varchar",
    "Email Instrucción": "varchar",
    "Tel.Casa": "varchar",
    "Tel.Trabajo": "varchar",
    "Celular": "varchar",
    "Otro": "varchar",
    "Latitud": "float8",
    "Longitud": "float8",
    "Ocupación del inmueble": "varchar",
    "Edificacion": "varchar",
    "Alta": "date",
    "Registro": "date",
    "ContratoMIAA": "int8",
    "Fecha Registro": "date",
    "Fecha firma": "date",
    "Suscribe": "varchar",
    "Domiciliado": "varchar",
    "Mig.Contrato": "int8",
    "Mig.Producto": "int8",
    "Prorrateo": "varchar",
    "Plan facturación": "varchar",
    "Caso": "int8",
    "Ult. Anomalía": "varchar",
    "Gran consumidor": "varchar",
    "No. de Toma": "int8",
    "KbTarClave": "int8",
    "PK": "int8",
    "Cmo.Promedio": "int8",
    "Cmo.FacturadoTotal": "int8",
    "RFC": "varchar",
    "MaxFechaPago": "date",
    "Es macromedidor": "varchar",
    "Tipo asentamiento": "varchar",
    "Ultima actualizacion": "date",
}

st.set_page_config(
    page_title="Mapa de Usuarios y Sectores — MIAA",
    page_icon=FAVICON_MIAA_URL,
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp {
        background-color: #f4f7fb;
        color: #0f172a;
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    }
    section[data-testid="stSidebar"] {
        background-color: #ffffff;
        border-right: 1px solid #dbe4ee;
    }
    h1, h2, h3 {
        color: #005b96 !important;
        font-family: 'Segoe UI', sans-serif;
    }
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 14px;
    }
    @media (max-width: 1100px) {
        .kpi-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
    }
    @media (max-width: 640px) {
        .kpi-grid {
            grid-template-columns: 1fr;
        }
    }
    .kpi-card {
        background-color: #ffffff;
        border: 1px solid #dbe4ee;
        border-left-width: 5px;
        border-left-style: solid;
        border-radius: 10px;
        padding: 12px 16px;
        display: flex;
        align-items: center;
        gap: 14px;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
        min-height: 76px;
    }
    .kpi-icon-box {
        width: 38px;
        height: 38px;
        flex-shrink: 0;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .kpi-body {
        flex: 1;
        text-align: center;
        min-width: 0;
    }
    .kpi-label {
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        color: #475569;
        text-transform: uppercase;
        line-height: 1.2;
        margin-bottom: 4px;
    }
    .kpi-value {
        font-size: 1.5rem;
        font-weight: 800;
        color: #0077b6;
        line-height: 1.15;
    }
    .console-header {
        background-color: #0b1a29;
        color: #e2e8f0;
        border: 1px solid #1e3a5f;
        border-bottom: none;
        border-top-left-radius: 10px;
        border-top-right-radius: 10px;
        padding: 10px 14px;
        font-family: Consolas, 'Courier New', monospace;
        font-size: 0.82rem;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: space-between;
    }
    .console-box {
        background-color: #050a10;
        color: #cbd5e1;
        border: 1px solid #1e3a5f;
        border-bottom-left-radius: 10px;
        border-bottom-right-radius: 10px;
        padding: 12px 14px;
        height: 656px;
        overflow-y: auto;
        font-family: Consolas, 'Courier New', monospace;
        font-size: 0.78rem;
        line-height: 1.5;
        box-shadow: inset 0 0 12px rgba(0, 0, 0, 0.45);
    }
    .log-line {
        margin-bottom: 6px;
        padding-bottom: 5px;
        border-bottom: 1px solid rgba(148, 163, 184, 0.12);
        word-break: break-word;
    }
    .log-time {
        color: #64748b;
    }
    .log-tag-info {
        color: #00d4ff;
        font-weight: 700;
    }
    .log-tag-ok {
        color: #00ff88;
        font-weight: 700;
    }
    .log-tag-warn {
        color: #ffd700;
        font-weight: 700;
    }
    .log-tag-bd {
        color: #38bdf8;
        font-weight: 700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

CACHE_DIR = Path(".cache_miaa")
CACHE_DIR.mkdir(exist_ok=True)


# ==============================================================================
# SECCIÓN 2: Consola de registros, limpieza de sectores y conexión a PostgreSQL
# Sirve para registrar eventos con hora de CDMX, validar/limpiar los nombres de
# sector y mantener un pool de conexión reutilizable hacia PostgreSQL.
# ==============================================================================
def _init_consola():
    if "consola_logs" not in st.session_state:
        ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
        st.session_state.consola_logs = [
            {
                "hora": ahora,
                "nivel": "INFO",
                "mensaje": "Consola operativa inicializada (America/Mexico_City).",
            }
        ]


def log_consola(mensaje: str, nivel: str = "INFO"):
    _init_consola()
    ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
    ultimo = st.session_state.consola_logs[-1] if st.session_state.consola_logs else None
    if ultimo and ultimo["nivel"] == nivel and ultimo["mensaje"] == mensaje:
        ultimo["hora"] = ahora
        return
    st.session_state.consola_logs.append(
        {"hora": ahora, "nivel": nivel, "mensaje": mensaje}
    )
    if len(st.session_state.consola_logs) > 250:
        st.session_state.consola_logs = st.session_state.consola_logs[-250:]


def _construir_html_consola(logs: list[dict]) -> str:
    lineas_html = []
    for item in reversed(logs):
        nivel = item.get("nivel", "INFO")
        if nivel == "OK":
            tag_cls = "log-tag-ok"
        elif nivel == "WARN":
            tag_cls = "log-tag-warn"
        elif nivel == "BD":
            tag_cls = "log-tag-bd"
        else:
            tag_cls = "log-tag-info"

        lineas_html.append(
            f'<div class="log-line">'
            f'<span class="log-time">[{item["hora"]}]</span> '
            f'<span class="{tag_cls}">[{nivel}]</span> '
            f'<span>{item["mensaje"]}</span>'
            f"</div>"
        )
    return (
        '<div class="console-header">'
        '<span>🖥 CONSOLA DE REGISTROS</span>'
        f'<span style="color:#00d4ff;">{len(logs)} eventos</span>'
        "</div>"
        f'<div class="console-box">{"".join(lineas_html)}</div>'
    )


def _limpiar_sector(val: object) -> str:
    if val is None:
        return "Sin sector"
    s = str(val).strip()
    if not s or s.lower() in {"none", "null", "nan", "sin sector"}:
        return "Sin sector"
    if s.startswith("(") or s.count(",") >= 3 or len(s) > 60:
        return "Sin sector"
    return s


@st.cache_resource
def get_engine():
    pg = st.secrets["postgres"]
    url = (
        f"postgresql+psycopg2://{pg['user']}:{pg['password']}"
        f"@{pg['host']}:{pg['port']}/{pg['database']}"
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


# ==============================================================================
# SECCIÓN 3: Rutas de caché en disco y conteo total en PostgreSQL
# Sirve para ubicar los archivos comprimidos de caché y consultar el total de
# registros existentes en "Usuarios"."usuarios_miaa" para el KPI principal.
# ==============================================================================
def _ruta_cache_total_bd() -> Path:
    return CACHE_DIR / "total_usuarios_bd.pkl.gz"


def _ruta_cache_usuarios(limite: int | None) -> Path:
    sufijo = f"limit_{limite}" if limite else "all"
    return CACHE_DIR / f"usuarios_mapa_{sufijo}.pkl.gz"


def _ruta_cache_sectores() -> Path:
    return CACHE_DIR / "sectores_mapa_4326.pkl.gz"


@st.cache_data(ttl=86400, persist="disk", show_spinner=False)
def obtener_total_usuarios_bd(forzar_bd: bool = False) -> int:
    cache_file = _ruta_cache_total_bd()

    if cache_file.exists() and not forzar_bd:
        try:
            with gzip.open(cache_file, "rb") as f:
                total_cached = pickle.load(f)
            if isinstance(total_cached, (int, np.integer)):
                return int(total_cached)
        except Exception:
            pass

    engine = get_engine()
    with engine.connect() as conn:
        total = conn.execute(
            text('SELECT COUNT(*) FROM "Usuarios"."usuarios_miaa";')
        ).scalar()

    total_int = int(total or 0)
    try:
        with gzip.open(cache_file, "wb", compresslevel=3) as f:
            pickle.dump(total_int, f, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass

    return total_int


# ==============================================================================
# SECCIÓN 4: Carga de sectores hidráulicos ("Sectorizacion"."sectores_hidr")
# Sirve para extraer los polígonos de sectores en EPSG:4326 y convertirlos a
# la estructura de geometrías que consume pydeck.PolygonLayer.
# ==============================================================================
@st.cache_data(ttl=86400, persist="disk", show_spinner="Cargando sectores hidráulicos...")
def cargar_sectores(forzar_bd: bool = False) -> list[dict]:
    cache_file = _ruta_cache_sectores()

    if cache_file.exists() and not forzar_bd:
        try:
            with gzip.open(cache_file, "rb") as f:
                data_cached = pickle.load(f)
            if isinstance(data_cached, list) and data_cached:
                return data_cached
        except Exception:
            pass

    engine = get_engine()
    query = text(
        """
        SELECT
            BTRIM(sector::text) AS sector,
            ST_AsGeoJSON(
                ST_Transform(
                    ST_Force2D(
                        CASE
                            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                            ELSE geom
                        END
                    ),
                    4326
                ),
                6
            ) AS geojson
        FROM "Sectorizacion"."sectores_hidr"
        WHERE geom IS NOT NULL
          AND sector IS NOT NULL
          AND BTRIM(sector::text) <> '';
        """
    )

    with engine.connect() as conn:
        df_sec = pd.read_sql(query, conn)

    if df_sec.empty:
        return []

    features: list[dict] = []
    for row in df_sec.itertuples(index=False):
        nombre_sector = _limpiar_sector(row.sector)
        if nombre_sector == "Sin sector" or not row.geojson:
            continue
        try:
            geom_obj = json.loads(row.geojson)
        except (TypeError, json.JSONDecodeError):
            continue

        geom_type = geom_obj.get("type")
        coords = geom_obj.get("coordinates")
        if not coords:
            continue

        if geom_type == "Polygon":
            features.append({"sector": nombre_sector, "polygon": coords})
        elif geom_type == "MultiPolygon":
            for poly_coords in coords:
                features.append({"sector": nombre_sector, "polygon": poly_coords})

    try:
        with gzip.open(cache_file, "wb", compresslevel=3) as f:
            pickle.dump(features, f, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass

    return features


# ==============================================================================
# SECCIÓN 5: Cruce espacial (STRtree) y carga de usuarios ("Usuarios"."usuarios_miaa")
# Sirve para leer las coordenadas de usuarios en lotes, determinar en qué
# sector cae cada punto mediante shapely.STRtree y guardar el resultado en caché.
# ==============================================================================
def _cruce_espacial_puntos_sectores(df: pd.DataFrame, sectores_data: list[dict]) -> pd.Series:
    """Asigna a cada fila de df el nombre de 'sector' donde cae su punto (lon, lat)."""
    if df.empty or not sectores_data:
        return pd.Series(["Sin sector"] * len(df), index=df.index)

    geoms = []
    nombres = []
    for item in sectores_data:
        try:
            poly = shape({"type": "Polygon", "coordinates": item["polygon"]})
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty:
                geoms.append(poly)
                nombres.append(item["sector"])
        except Exception:
            continue

    if not geoms:
        return pd.Series(["Sin sector"] * len(df), index=df.index)

    geom_to_sector = {id(g): n for g, n in zip(geoms, nombres)}
    tree = STRtree(geoms)

    lons = df["lon"].to_numpy(dtype=np.float64)
    lats = df["lat"].to_numpy(dtype=np.float64)
    resultado = ["Sin sector"] * len(df)

    for idx, (x, y) in enumerate(zip(lons, lats)):
        pt = Point(float(x), float(y))
        hits = tree.query(pt, predicate="intersects")
        if len(hits) > 0:
            first = hits[0]
            if isinstance(first, (int, np.integer)):
                resultado[idx] = nombres[int(first)]
            else:
                resultado[idx] = geom_to_sector.get(id(first), "Sin sector")

    return pd.Series(resultado, index=df.index)


@st.cache_data(ttl=86400, persist="disk", show_spinner="Cargando usuarios y calculando sector de cada punto...")
def cargar_usuarios(
    limite: int | None = None,
    forzar_bd: bool = False,
    sectores_data: list[dict] | None = None,
) -> pd.DataFrame:
    cache_file = _ruta_cache_usuarios(limite)

    if cache_file.exists() and not forzar_bd:
        try:
            with gzip.open(cache_file, "rb") as f:
                df_cached = pickle.load(f)
            if isinstance(df_cached, pd.DataFrame) and not df_cached.empty:
                df_cached["sector"] = df_cached["sector"].map(_limpiar_sector)
                return df_cached
        except Exception:
            pass

    engine = get_engine()
    limit_sql = f"LIMIT {int(limite)}" if limite else ""

    query = text(
        f"""
        WITH coords AS (
            SELECT
                cliente::text AS cliente,
                predio_viv::text AS predio_viv,
                ROUND(
                    ST_X(
                        ST_Transform(
                            ST_Force2D(
                                CASE
                                    WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                                    ELSE geom
                                END
                            ),
                            4326
                        )
                    )::numeric,
                    6
                ) AS lon,
                ROUND(
                    ST_Y(
                        ST_Transform(
                            ST_Force2D(
                                CASE
                                    WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                                    ELSE geom
                                END
                            ),
                            4326
                        )
                    )::numeric,
                    6
                ) AS lat
            FROM "Usuarios"."usuarios_miaa"
            WHERE geom IS NOT NULL
            {limit_sql}
        )
        SELECT cliente, predio_viv, lon, lat
        FROM coords
        WHERE lon BETWEEN -103.0 AND -101.5
          AND lat BETWEEN 21.5 AND 22.5;
        """
    )

    chunks = []
    with engine.connect() as conn:
        for chunk in pd.read_sql(query, conn, chunksize=150_000):
            chunks.append(chunk)

    if not chunks:
        return pd.DataFrame(columns=["cliente", "predio_viv", "sector", "lon", "lat"])

    df = pd.concat(chunks, ignore_index=True)
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce").astype(np.float32)
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce").astype(np.float32)
    df = df.dropna(subset=["lon", "lat"]).reset_index(drop=True)

    df["cliente"] = df["cliente"].fillna("Sin dato").str.strip()
    df["predio_viv"] = df["predio_viv"].fillna("S/D").str.strip()

    if sectores_data is None:
        sectores_data = cargar_sectores(forzar_bd=forzar_bd)

    df["sector"] = _cruce_espacial_puntos_sectores(df, sectores_data)

    try:
        with gzip.open(cache_file, "wb", compresslevel=3) as f:
            pickle.dump(df, f, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass

    return df


# ==============================================================================
# SECCIÓN 6: Sincronización rápida del campo sector_hidr en PostgreSQL
# Sirve para guardar en la columna "sector_hidr" de "Usuarios"."usuarios_miaa"
# el sector asignado a cada cliente en lotes grandes reportando avance en vivo.
# ==============================================================================
def sincronizar_sector_hidr_en_tabla(
    df_con_sector: pd.DataFrame,
    consola_slot=None,
) -> int:
    """Actualiza "Usuarios"."usuarios_miaa"."sector_hidr" en lotes y reporta avance."""
    if df_con_sector.empty:
        log_consola("No hay registros cargados para sincronizar.", "WARN")
        return 0

    t0 = time.perf_counter()
    engine = get_engine()
    asignaciones = (
        df_con_sector[["cliente", "sector"]]
        .dropna(subset=["cliente"])
        .drop_duplicates(subset=["cliente"])
    )
    if asignaciones.empty:
        log_consola("Sin clientes válidos para actualizar sector_hidr.", "WARN")
        return 0

    clientes = [str(c).strip() for c in asignaciones["cliente"].tolist() if str(c).strip()]
    sectores = [_limpiar_sector(s) for s in asignaciones["sector"].tolist()]
    pares = [(c, s) for c, s in zip(clientes, sectores) if c]
    total_lotes = len(pares)

    if total_lotes == 0:
        return 0

    tam_lote = 25_000
    num_lotes = (total_lotes + tam_lote - 1) // tam_lote
    log_consola(
        f"Preparados {total_lotes:,} clientes en {num_lotes} lote(s) de {tam_lote:,}.",
        "BD",
    )
    if consola_slot is not None:
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

    total_actualizados = 0
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                ALTER TABLE "Usuarios"."usuarios_miaa"
                ADD COLUMN IF NOT EXISTS "sector_hidr" TEXT;
                """
            )
        )
        stmt = text(
            """
            UPDATE "Usuarios"."usuarios_miaa" AS u
            SET "sector_hidr" = v.sector
            FROM UNNEST(:clientes, :sectores) AS v(cliente, sector)
            WHERE BTRIM(u.cliente::text) = v.cliente;
            """
        )

        for idx_lote, i in enumerate(range(0, total_lotes, tam_lote), start=1):
            sub = pares[i : i + tam_lote]
            sub_clientes = [x[0] for x in sub]
            sub_sectores = [x[1] for x in sub]
            t_lote = time.perf_counter()
            res = conn.execute(stmt, {"clientes": sub_clientes, "sectores": sub_sectores})
            filas = res.rowcount or 0
            total_actualizados += filas
            dt_lote = time.perf_counter() - t_lote
            log_consola(
                f"Lote {idx_lote}/{num_lotes}: +{filas:,} filas actualizadas en {dt_lote:.2f}s (acumulado: {total_actualizados:,}).",
                "BD",
            )
            if consola_slot is not None:
                consola_slot.markdown(
                    _construir_html_consola(st.session_state.consola_logs),
                    unsafe_allow_html=True,
                )

    dt_total = time.perf_counter() - t0
    log_consola(
        f"Sincronización finalizada en {dt_total:.2f}s: {total_actualizados:,} registros en sector_hidr.",
        "OK",
    )
    if consola_slot is not None:
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

    return total_actualizados


# ==============================================================================
# SECCIÓN 6B: Lectura ultra-rápida y reemplazo total COPY hacia "Usuarios"."Padron"
# Sirve para leer archivos Excel grandes usando calamine o streaming openpyxl
# read_only, reportar barra de carga tanto en lectura como en subida, borrar
# toda la información previa de "Usuarios"."Padron" (TRUNCATE) en cada carga,
# generar "fid" (1..N), fijar "Ultima actualizacion" con la fecha de carga e
# insertar todo el padrón actualizado en bloque con PostgreSQL COPY.
# ==============================================================================
def _normalizar_nombre_col(nombre: object) -> str:
    return " ".join(str(nombre or "").strip().split()).lower()


def _hash_bytes_archivo(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()[:24]


def _tiene_calamine() -> bool:
    return importlib.util.find_spec("calamine") is not None


def _listar_hojas_excel(raw_bytes: bytes, filename: str) -> list[str]:
    ext = Path(filename).suffix.lower()
    if ext == ".xlsx" and not _tiene_calamine():
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    engine = "xlrd" if ext == ".xls" else "calamine"
    with pd.ExcelFile(io.BytesIO(raw_bytes), engine=engine) as xf:
        return list(xf.sheet_names)


def _leer_hoja_excel_rapido(
    raw_bytes: bytes,
    filename: str,
    hoja: str,
    progreso_bar=None,
    estado_txt=None,
) -> tuple[pd.DataFrame, str]:
    ext = Path(filename).suffix.lower()
    if ext == ".xls":
        if progreso_bar is not None:
            progreso_bar.progress(0.25)
        if estado_txt is not None:
            estado_txt.text(f"Leyendo hoja '{hoja}' con motor xlrd...")
        df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=hoja, engine="xlrd")
        if progreso_bar is not None:
            progreso_bar.progress(0.75)
        return df, "xlrd"

    if _tiene_calamine():
        if progreso_bar is not None:
            progreso_bar.progress(0.25)
        if estado_txt is not None:
            estado_txt.text(f"Leyendo hoja '{hoja}' con motor calamine...")
        df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=hoja, engine="calamine")
        if progreso_bar is not None:
            progreso_bar.progress(0.75)
        return df, "calamine"

    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        ws = wb[hoja]
        max_r = max(int(ws.max_row or 0), 1)
        rows_iter = ws.iter_rows(values_only=True)
        headers_raw = next(rows_iter, None)
        if not headers_raw:
            return pd.DataFrame(), "openpyxl-streaming"
        headers = [
            str(h).strip() if h is not None and str(h).strip() else f"col_{idx}"
            for idx, h in enumerate(headers_raw)
        ]
        n_cols = len(headers)
        data_rows = []
        for idx_fila, r in enumerate(rows_iter, start=2):
            if r is None:
                continue
            if len(r) < n_cols:
                r = list(r) + [None] * (n_cols - len(r))
            elif len(r) > n_cols:
                r = list(r[:n_cols])
            if any(v is not None for v in r):
                data_rows.append(r)

            if idx_fila % 25_000 == 0:
                frac = min(0.70, 0.05 + 0.65 * (idx_fila / max_r))
                if progreso_bar is not None:
                    progreso_bar.progress(frac)
                if estado_txt is not None:
                    estado_txt.text(
                        f"Leyendo filas de '{hoja}' (streaming): {len(data_rows):,} filas..."
                    )

        if progreso_bar is not None:
            progreso_bar.progress(0.75)
        return pd.DataFrame.from_records(data_rows, columns=headers), "openpyxl-streaming"
    finally:
        wb.close()


def _serie_a_int8(serie: pd.Series) -> pd.Series:
    s = serie.astype(str).str.strip().str.replace(",", "", regex=False)
    s = s.replace({"": np.nan, "nan": np.nan, "None": np.nan, "null": np.nan, "NaT": np.nan})
    num = pd.to_numeric(s, errors="coerce").round()
    return num.astype("Int64").astype(object).where(num.notna(), None)


def _serie_a_float8(serie: pd.Series) -> pd.Series:
    s = serie.astype(str).str.strip().str.replace(",", "", regex=False)
    s = s.replace({"": np.nan, "nan": np.nan, "None": np.nan, "null": np.nan, "NaT": np.nan})
    num = pd.to_numeric(s, errors="coerce")
    return num.astype(float).astype(object).where(num.notna(), None)


def _serie_a_date(serie: pd.Series) -> pd.Series:
    fechas = pd.to_datetime(serie, errors="coerce", dayfirst=True)
    fechas_date = fechas.dt.date
    return fechas_date.astype(object).where(fechas.notna(), None)


def _serie_a_varchar(serie: pd.Series) -> pd.Series:
    if pd.api.types.is_integer_dtype(serie.dtype):
        out = serie.astype("Int64").astype(str)
        out = out.replace({"<NA>": None, "nan": None, "None": None})
        return out.astype(object)
    if pd.api.types.is_float_dtype(serie.dtype):
        vals = serie.to_numpy(dtype=np.float64)
        res = []
        for v in vals:
            if np.isnan(v):
                res.append(None)
            elif float(v).is_integer():
                res.append(str(int(v)))
            else:
                res.append(str(v))
        return pd.Series(res, index=serie.index, dtype=object)

    s = serie.astype(str).str.strip()
    mask_nulo = serie.isna() | s.str.lower().isin({"", "nan", "none", "null", "nat", "<na>"})
    return s.astype(object).where(~mask_nulo, None)


def preparar_df_padron_desde_excel(
    df_raw: pd.DataFrame,
    progreso_bar=None,
    estado_txt=None,
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """
    Alinea las columnas del Excel con PADRON_ESQUEMA_CAMPOS de forma vectorizada,
    genera "fid" (1..N) según las filas presentes en el Excel y fija
    "Ultima actualizacion" con la fecha actual de carga (America/Mexico_City).
    """
    df_limpio = df_raw.reset_index(drop=True)
    n_filas = len(df_limpio)
    mapa_normalizado = {
        _normalizar_nombre_col(col): col for col in df_limpio.columns
    }

    columnas_encontradas: list[str] = []
    columnas_faltantes: list[str] = []
    data_preparada: dict[str, pd.Series] = {}
    fecha_actual_carga = datetime.now(TZ_CDMX).date()
    total_campos = max(len(PADRON_ESQUEMA_CAMPOS), 1)

    for idx_campo, (campo_pg, tipo_pg) in enumerate(PADRON_ESQUEMA_CAMPOS.items(), start=1):
        if idx_campo % 10 == 0 or idx_campo == total_campos:
            frac = min(0.99, 0.75 + 0.24 * (idx_campo / total_campos))
            if progreso_bar is not None:
                progreso_bar.progress(frac)
            if estado_txt is not None:
                estado_txt.text(
                    f"Normalizando esquema ({idx_campo}/{total_campos}): {campo_pg}..."
                )

        if campo_pg == CAMPO_FID:
            columnas_encontradas.append(campo_pg)
            data_preparada[campo_pg] = pd.Series(
                np.arange(1, n_filas + 1, dtype=np.int64),
                index=df_limpio.index,
                dtype=object,
            )
            continue

        if campo_pg == CAMPO_ULTIMA_ACTUALIZACION:
            columnas_encontradas.append(campo_pg)
            data_preparada[campo_pg] = pd.Series(
                [fecha_actual_carga] * n_filas,
                index=df_limpio.index,
                dtype=object,
            )
            continue

        clave = _normalizar_nombre_col(campo_pg)
        if clave not in mapa_normalizado:
            columnas_faltantes.append(campo_pg)
            continue

        col_excel = mapa_normalizado[clave]
        columnas_encontradas.append(campo_pg)
        serie = df_limpio[col_excel]

        if tipo_pg == "int8":
            data_preparada[campo_pg] = _serie_a_int8(serie)
        elif tipo_pg == "float8":
            data_preparada[campo_pg] = _serie_a_float8(serie)
        elif tipo_pg == "date":
            data_preparada[campo_pg] = _serie_a_date(serie)
        else:
            data_preparada[campo_pg] = _serie_a_varchar(serie)

    df_out = pd.DataFrame(data_preparada, index=df_limpio.index)
    return df_out, columnas_encontradas, columnas_faltantes


def _obtener_padron_con_progreso(
    file_hash: str,
    filename: str,
    hoja: str,
    raw_bytes: bytes,
    progreso_bar,
    estado_txt,
    consola_slot=None,
) -> tuple[pd.DataFrame, list[str], list[str], str, int]:
    cache_key = f"{file_hash}::{hoja}"
    if st.session_state.get("padron_cache_key") == cache_key and "padron_cache_payload" in st.session_state:
        df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw = st.session_state.padron_cache_payload
        if progreso_bar is not None:
            progreso_bar.progress(1.0)
        if estado_txt is not None:
            estado_txt.text(
                f"Listo en memoria: {len(df_prep):,} filas x {len(cols_ok)} columnas ({motor_usado})."
            )
        return df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw

    t0 = time.perf_counter()
    if progreso_bar is not None:
        progreso_bar.progress(0.05)
    if estado_txt is not None:
        estado_txt.text(f"Iniciando lectura de '{filename}' — hoja '{hoja}'...")

    df_raw, motor_usado = _leer_hoja_excel_rapido(
        raw_bytes,
        filename,
        hoja,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
    )
    filas_raw = len(df_raw)

    df_prep, cols_ok, cols_faltantes = preparar_df_padron_desde_excel(
        df_raw,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
    )

    dt = time.perf_counter() - t0
    if progreso_bar is not None:
        progreso_bar.progress(1.0)
    if estado_txt is not None:
        estado_txt.text(
            f"Lectura y normalización completadas en {dt:.2f}s ({len(df_prep):,} filas x {len(cols_ok)} columnas)."
        )

    st.session_state.padron_cache_key = cache_key
    st.session_state.padron_cache_payload = (
        df_prep,
        cols_ok,
        cols_faltantes,
        motor_usado,
        filas_raw,
    )

    log_consola(
        f"Archivo '{filename}' [{hoja}] leído con {motor_usado} en {dt:.2f}s: "
        f"{len(df_prep):,} filas x {len(cols_ok)} columnas.",
        "OK",
    )
    if consola_slot is not None:
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

    return df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw


def _df_a_buffer_tsv_copy(bloque: pd.DataFrame) -> io.StringIO:
    """Convierte un bloque de DataFrame a TSV compatible con PostgreSQL COPY."""
    df_txt = pd.DataFrame(index=bloque.index)
    for col in bloque.columns:
        tipo_pg = PADRON_ESQUEMA_CAMPOS.get(col, "varchar")
        serie = bloque[col]
        if tipo_pg == "date":
            s_fmt = serie.apply(
                lambda d: "\\N" if d is None else d.isoformat()
            )
        elif tipo_pg in {"int8", "float8"}:
            s_fmt = serie.apply(
                lambda v: "\\N" if v is None else str(v)
            )
        else:
            s_fmt = serie.apply(
                lambda v: "\\N"
                if v is None
                else str(v)
                .replace("\\", "\\\\")
                .replace("\t", " ")
                .replace("\r", " ")
                .replace("\n", " ")
            )
        df_txt[col] = s_fmt

    buf = io.StringIO()
    df_txt.to_csv(buf, sep="\t", header=False, index=False, na_rep="\\N", lineterminator="\n")
    buf.seek(0)
    return buf


def obtener_conteo_padron_bd() -> int:
    engine = get_engine()
    with engine.connect() as conn:
        total = conn.execute(
            text(f'SELECT COUNT(*) FROM "{PADRON_SCHEMA}"."{PADRON_TABLE}";')
        ).scalar()
    return int(total or 0)


def subir_padron_a_postgres(
    df_preparado: pd.DataFrame,
    tam_lote: int = 25_000,
    progreso_bar=None,
    estado_txt=None,
    consola_slot=None,
) -> int:
    """
    Borra toda la información previa de "Usuarios"."Padron" (TRUNCATE) e inserta
    toda la información del Excel en bloque con PostgreSQL COPY, asignando "fid"
    correlativo (1..N) y fijando "Ultima actualizacion" con la fecha de carga.
    """
    if df_preparado.empty:
        log_consola("El DataFrame preparado está vacío; no se subió nada.", "WARN")
        return 0

    df_prep = df_preparado.reset_index(drop=True).copy()
    n_filas = len(df_prep)
    fecha_carga = datetime.now(TZ_CDMX).date()
    df_prep[CAMPO_FID] = pd.Series(
        np.arange(1, n_filas + 1, dtype=np.int64), index=df_prep.index, dtype=object
    )
    df_prep[CAMPO_ULTIMA_ACTUALIZACION] = pd.Series(
        [fecha_carga] * n_filas, index=df_prep.index, dtype=object
    )

    columnas = list(df_prep.columns)
    cols_sql = ", ".join(f'"{c}"' for c in columnas)
    destino_copy = f'"{PADRON_SCHEMA}"."{PADRON_TABLE}"'
    sql_copy = f"COPY {destino_copy} ({cols_sql}) FROM STDIN WITH (FORMAT text, NULL '\\N')"

    num_lotes = (n_filas + tam_lote - 1) // tam_lote
    t0 = time.perf_counter()

    if progreso_bar is not None:
        progreso_bar.progress(0.0)
    if estado_txt is not None:
        estado_txt.text(
            f'Borrando información previa de {destino_copy} e iniciando carga ({num_lotes} lote(s))...'
        )

    log_consola(
        f'Reemplazo total en {destino_copy}: TRUNCATE + COPY masivo | '
        f'fid: 1..{n_filas:,} | {CAMPO_ULTIMA_ACTUALIZACION}: {fecha_carga.strftime("%d/%m/%Y")} | '
        f"{num_lotes} lote(s) de {tam_lote:,}.",
        "BD",
    )
    if consola_slot is not None:
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

    engine = get_engine()
    procesadas = 0

    with engine.begin() as conn:
        raw_conn = conn.connection
        with raw_conn.cursor() as cur:
            cur.execute(f"TRUNCATE TABLE {destino_copy} RESTART IDENTITY;")

            for idx_lote, inicio in enumerate(range(0, n_filas, tam_lote), start=1):
                fin = min(inicio + tam_lote, n_filas)
                bloque = df_prep.iloc[inicio:fin]
                buf_tsv = _df_a_buffer_tsv_copy(bloque)

                t_lote = time.perf_counter()
                cur.copy_expert(sql_copy, buf_tsv)
                procesadas += len(bloque)
                dt_lote = time.perf_counter() - t_lote

                pct = min(1.0, procesadas / n_filas)
                if progreso_bar is not None:
                    progreso_bar.progress(pct)
                if estado_txt is not None:
                    estado_txt.text(
                        f"Subiendo a BD — Lote {idx_lote}/{num_lotes}: {procesadas:,}/{n_filas:,} filas ({pct*100:.1f}%)"
                    )

                log_consola(
                    f"Lote {idx_lote}/{num_lotes}: +{len(bloque):,} filas copiadas en {dt_lote:.2f}s "
                    f"(acumulado: {procesadas:,}).",
                    "BD",
                )
                if consola_slot is not None:
                    consola_slot.markdown(
                        _construir_html_consola(st.session_state.consola_logs),
                        unsafe_allow_html=True,
                    )

            if CAMPO_FID in columnas:
                cur.execute(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{destino_copy}', '{CAMPO_FID}'),
                        COALESCE((SELECT MAX("{CAMPO_FID}") FROM {destino_copy}), 1),
                        true
                    );
                    """
                )

    dt_total = time.perf_counter() - t0
    if progreso_bar is not None:
        progreso_bar.progress(1.0)
    if estado_txt is not None:
        estado_txt.text(
            f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros en {destino_copy}."
        )

    log_consola(
        f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros enviados a {destino_copy} "
        f'(fid: 1..{procesadas:,} | Ultima actualizacion: {fecha_carga.strftime("%d/%m/%Y")}).',
        "OK",
    )
    if consola_slot is not None:
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

    return procesadas


def render_pestana_subir_padron():
    st.subheader(f'Subir archivo Excel a "{PADRON_SCHEMA}"."{PADRON_TABLE}"')

    if not _tiene_calamine():
        st.caption(
            "Tip de velocidad: instala `python-calamine` (`pip install python-calamine`) para leer "
            "archivos `.xlsx` de 100+ MB mucho más rápido que `openpyxl`."
        )

    col_info1, col_info2, col_info3 = st.columns(3)
    try:
        total_padron_actual = obtener_conteo_padron_bd()
    except Exception as exc:
        total_padron_actual = 0
        st.warning(f"No se pudo consultar el conteo actual de Padron: {exc}")

    with col_info1:
        st.metric("Registros actuales en Padron", f"{total_padron_actual:,}")
    with col_info2:
        st.metric("Campos mapeados del esquema", f"{len(PADRON_ESQUEMA_CAMPOS)}")
    with col_info3:
        st.metric("Tabla destino", f'"{PADRON_SCHEMA}"."{PADRON_TABLE}"')

    col_izq, col_der = st.columns([2.2, 1], gap="medium")

    with col_izq:
        with st.container(border=True):
            archivo_excel = st.file_uploader(
                "Selecciona el archivo de Excel del Padrón (.xlsx o .xls)",
                type=["xlsx", "xls"],
                key="uploader_padron_excel",
            )

            tam_lote = st.select_slider(
                "Tamaño de lote (filas por bloque COPY)",
                options=[10_000, 25_000, 50_000, 100_000],
                value=25_000,
                key="tam_lote_padron",
            )

            if archivo_excel is not None:
                raw_bytes = archivo_excel.getvalue()
                file_hash = _hash_bytes_archivo(raw_bytes)
                try:
                    hojas = _listar_hojas_excel(raw_bytes, archivo_excel.name)
                except Exception as exc:
                    st.error(f"Error al inspeccionar las hojas del archivo Excel: {exc}")
                    return

                if not hojas:
                    st.error("El archivo Excel no contiene hojas.")
                    return

                hoja_sel = st.selectbox(
                    "Hoja del libro de Excel",
                    options=hojas,
                    index=0,
                    key="hoja_excel_padron",
                )

                progreso_lectura = st.progress(0.0)
                estado_lectura = st.empty()

                try:
                    df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw = (
                        _obtener_padron_con_progreso(
                            file_hash=file_hash,
                            filename=archivo_excel.name,
                            hoja=hoja_sel,
                            raw_bytes=raw_bytes,
                            progreso_bar=progreso_lectura,
                            estado_txt=estado_lectura,
                            consola_slot=consola_padron_slot,
                        )
                    )
                except Exception as exc:
                    st.error(f"Error al leer el archivo Excel: {exc}")
                    return

                st.write(
                    f"**Archivo:** `{archivo_excel.name}` | **Motor:** `{motor_usado}` | "
                    f"**Hoja:** `{hoja_sel}` | **Filas leídas:** `{filas_raw:,}` | **Columnas:** `{len(cols_ok)}`"
                )

                if cols_faltantes:
                    st.warning(
                        f"Columnas del esquema no encontradas en esta hoja ({len(cols_faltantes)}): "
                        + ", ".join(f"`{c}`" for c in cols_faltantes)
                    )
                else:
                    st.success(
                        f"Todas las {len(cols_ok)} columnas coinciden con el esquema de `Padron` (`fid` asignado 1..{len(df_prep):,})."
                    )

                with st.expander("Ver vista previa de datos normalizados (primeras 20 filas)", expanded=True):
                    st.dataframe(df_prep.head(20), use_container_width=True, height=280)

                progreso_subida = st.progress(0.0)
                estado_subida = st.empty()

                if st.button(
                    "🚀 Subir Padrón a PostgreSQL",
                    type="primary",
                    use_container_width=True,
                    key="btn_subir_padron_pg",
                ):
                    try:
                        subir_padron_a_postgres(
                            df_preparado=df_prep,
                            tam_lote=int(tam_lote),
                            progreso_bar=progreso_subida,
                            estado_txt=estado_subida,
                            consola_slot=consola_padron_slot,
                        )
                        st.success(
                            f'Proceso finalizado correctamente en "{PADRON_SCHEMA}"."{PADRON_TABLE}".'
                        )
                    except Exception as exc:
                        log_consola(f"Error al subir Padrón: {exc}", "WARN")
                        st.error(f"Error durante la carga a PostgreSQL: {exc}")

    with col_der:
        consola_padron_slot = st.empty()
        consola_padron_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )
        if st.button("🧹 Limpiar consola", use_container_width=True, key="btn_limpiar_consola_padron"):
            ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
            st.session_state.consola_logs = [
                {"hora": ahora, "nivel": "INFO", "mensaje": "Consola limpiada."}
            ]
            consola_padron_slot.markdown(
                _construir_html_consola(st.session_state.consola_logs),
                unsafe_allow_html=True,
            )


# ==============================================================================
# SECCIÓN 7: Tarjetas KPI, mapa Pydeck seleccionable y consola a la derecha
# Sirve para mostrar indicadores, permitir seleccionar tanto puntos como polígonos
# de sector en el mapa, mostrar el detalle de la selección y mantener la consola.
# ==============================================================================
def _render_kpi_cards(
    total_bd: int,
    puntos_visibles_total: int,
    poligonos_visibles_count: int,
    sin_sector_global: int,
):
    html_kpis = (
        '<div class="kpi-grid">'
        '<div class="kpi-card" style="border-left-color: #0284c7;">'
        '<div class="kpi-icon-box">'
        '<svg width="34" height="34" viewBox="0 0 24 24" fill="none">'
        '<circle cx="12" cy="12" r="9" stroke="#0284c7" stroke-width="2.4"/>'
        '<circle cx="12" cy="12" r="5" stroke="#0284c7" stroke-width="2.2"/>'
        '<circle cx="12" cy="12" r="2" fill="#0284c7"/>'
        "</svg>"
        "</div>"
        '<div class="kpi-body">'
        '<div class="kpi-label">TOTAL EN BD (USUARIOS_MIAA)</div>'
        f'<div class="kpi-value">{total_bd:,}</div>'
        "</div>"
        "</div>"
        '<div class="kpi-card" style="border-left-color: #16a34a;">'
        '<div class="kpi-icon-box">'
        '<svg width="34" height="34" viewBox="0 0 24 24" fill="none">'
        '<circle cx="12" cy="12" r="10" fill="#16a34a"/>'
        '<path d="M7.5 12.2L10.5 15.2L16.5 9.2" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>"
        "</div>"
        '<div class="kpi-body">'
        '<div class="kpi-label">PUNTOS VISIBLES EN MAPA</div>'
        f'<div class="kpi-value">{puntos_visibles_total:,}</div>'
        "</div>"
        "</div>"
        '<div class="kpi-card" style="border-left-color: #0d9488;">'
        '<div class="kpi-icon-box">'
        '<svg width="34" height="34" viewBox="0 0 24 24" fill="none">'
        '<polygon points="12,3 21,8 12,13 3,8" fill="#0d9488" fill-opacity="0.2" stroke="#0d9488" stroke-width="2" stroke-linejoin="round"/>'
        '<polyline points="3,12.5 12,17.5 21,12.5" fill="none" stroke="#0d9488" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<polyline points="3,17 12,22 21,17" fill="none" stroke="#0d9488" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        "</svg>"
        "</div>"
        '<div class="kpi-body">'
        '<div class="kpi-label">POLÍGONOS DE SECTOR</div>'
        f'<div class="kpi-value">{poligonos_visibles_count:,}</div>'
        "</div>"
        "</div>"
        '<div class="kpi-card" style="border-left-color: #dc2626;">'
        '<div class="kpi-icon-box">'
        '<svg width="34" height="34" viewBox="0 0 24 24" fill="none">'
        '<path d="M12 3.5L21.5 19.5H2.5L12 3.5Z" fill="#dc2626" fill-opacity="0.14" stroke="#dc2626" stroke-width="2" stroke-linejoin="round"/>'
        '<rect x="11" y="9.5" width="2" height="5.2" rx="1" fill="#dc2626"/>'
        '<circle cx="12" cy="16.8" r="1.2" fill="#dc2626"/>'
        "</svg>"
        "</div>"
        '<div class="kpi-body">'
        '<div class="kpi-label">USUARIOS SIN SECTOR</div>'
        f'<div class="kpi-value">{sin_sector_global:,}</div>'
        "</div>"
        "</div>"
        "</div>"
    )
    st.markdown(html_kpis, unsafe_allow_html=True)


def _df_a_records_ligeros(df: pd.DataFrame, conteo_por_sector: dict[str, int]) -> list[dict]:
    records = df[["cliente", "predio_viv", "sector", "lon", "lat"]].to_dict(orient="records")
    for r in records:
        r["usuarios_sector"] = f"{int(conteo_por_sector.get(r['sector'], 0)):,}"
    return records


def _extraer_seleccion_mapa(
    event_state,
    records_con: list[dict],
    records_sin: list[dict],
    poligonos_con_info: list[dict],
) -> tuple[str | None, dict | None]:
    """Devuelve ('punto', registro_punto) o ('poligono', registro_poligono) si hay selección."""
    if not event_state or not getattr(event_state, "selection", None):
        return None, None
    indices_por_capa = event_state.selection.indices or {}

    if "capa_con_sector" in indices_por_capa and indices_por_capa["capa_con_sector"]:
        idx = indices_por_capa["capa_con_sector"][0]
        if 0 <= idx < len(records_con):
            return "punto", records_con[idx]

    if "capa_sin_sector" in indices_por_capa and indices_por_capa["capa_sin_sector"]:
        idx = indices_por_capa["capa_sin_sector"][0]
        if 0 <= idx < len(records_sin):
            return "punto", records_sin[idx]

    if "capa_sectores" in indices_por_capa and indices_por_capa["capa_sectores"]:
        idx = indices_por_capa["capa_sectores"][0]
        if 0 <= idx < len(poligonos_con_info):
            return "poligono", poligonos_con_info[idx]

    for nombre_capa, idxs in indices_por_capa.items():
        if not idxs:
            continue
        idx = idxs[0]
        if "sector" in nombre_capa and 0 <= idx < len(poligonos_con_info):
            return "poligono", poligonos_con_info[idx]
        if "sin" in nombre_capa and 0 <= idx < len(records_sin):
            return "punto", records_sin[idx]
        if 0 <= idx < len(records_con):
            return "punto", records_con[idx]

    return None, None


@st.fragment
def render_visor_interactivo(
    df_base: pd.DataFrame,
    sectores_data: list[dict],
    total_bd: int,
):
    _init_consola()

    sectores_disponibles = sorted(
        {_limpiar_sector(item["sector"]) for item in sectores_data}
        | {_limpiar_sector(x) for x in df_base["sector"].dropna().unique().tolist()}
    )
    sector_seleccionado = st.selectbox(
        "Filtrar por sector",
        options=["Todos los sectores"] + sectores_disponibles,
        index=0,
    )

    if sector_seleccionado != "Todos los sectores":
        poligonos_visibles = [
            item for item in sectores_data if item["sector"] == sector_seleccionado
        ]
        df_filtrado = df_base[df_base["sector"] == sector_seleccionado][
            ["cliente", "predio_viv", "sector", "lon", "lat"]
        ]
    else:
        poligonos_visibles = sectores_data
        df_filtrado = df_base[["cliente", "predio_viv", "sector", "lon", "lat"]]

    conteo_por_sector = (
        df_base["sector"].value_counts().to_dict() if not df_base.empty else {}
    )
    poligonos_con_info = [
        {
            "sector": item["sector"],
            "polygon": item["polygon"],
            "usuarios_sector": f"{int(conteo_por_sector.get(item['sector'], 0)):,}",
        }
        for item in poligonos_visibles
    ]

    df_con_sector = df_filtrado[df_filtrado["sector"] != "Sin sector"]
    df_sin_sector = df_filtrado[df_filtrado["sector"] == "Sin sector"]

    puntos_visibles_total = len(df_con_sector) + len(df_sin_sector)
    sin_sector_global = int((df_base["sector"] == "Sin sector").sum()) if not df_base.empty else 0
    poligonos_visibles_count = len(poligonos_con_info)

    log_consola(
        f"Filtro '{sector_seleccionado}' -> {puntos_visibles_total:,} puntos, {poligonos_visibles_count:,} sectores, {sin_sector_global:,} sin sector.",
        "INFO",
    )

    _render_kpi_cards(
        total_bd=total_bd,
        puntos_visibles_total=puntos_visibles_total,
        poligonos_visibles_count=poligonos_visibles_count,
        sin_sector_global=sin_sector_global,
    )

    col_mapa, col_consola = st.columns([2.4, 1], gap="medium")

    records_con = (
        _df_a_records_ligeros(df_con_sector, conteo_por_sector)
        if not df_con_sector.empty
        else []
    )
    records_sin = (
        _df_a_records_ligeros(df_sin_sector, conteo_por_sector)
        if not df_sin_sector.empty
        else []
    )
    tipo_seleccion = None
    dato_seleccion = None

    with col_mapa:
        with st.container(border=True):
            if puntos_visibles_total == 0 and not poligonos_con_info:
                st.warning("No hay capas o registros visibles con los filtros actuales.")
            else:
                if not df_filtrado.empty:
                    lat_centro = float(df_filtrado["lat"].mean())
                    lon_centro = float(df_filtrado["lon"].mean())
                    zoom_nivel = 12.5 if sector_seleccionado != "Todos los sectores" else 11.5
                else:
                    lat_centro = 21.8853
                    lon_centro = -102.2916
                    zoom_nivel = 11.5

                view_state = pdk.ViewState(
                    latitude=lat_centro,
                    longitude=lon_centro,
                    zoom=zoom_nivel,
                    pitch=0,
                )

                map_style_url = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"
                color_borde_sector = [0, 119, 182, 220]
                color_borde_punto = [15, 23, 42, 160]

                layers = []

                if poligonos_con_info:
                    capa_sectores = pdk.Layer(
                        "PolygonLayer",
                        id="capa_sectores",
                        data=poligonos_con_info,
                        get_polygon="polygon",
                        get_fill_color=[0, 119, 182, 12],
                        get_line_color=color_borde_sector,
                        line_width_min_pixels=1.5,
                        stroked=True,
                        filled=True,
                        extruded=False,
                        pickable=True,
                        auto_highlight=True,
                        highlight_color=[0, 119, 182, 55],
                    )
                    layers.append(capa_sectores)

                if records_con:
                    capa_con_sector = pdk.Layer(
                        "ScatterplotLayer",
                        id="capa_con_sector",
                        data=records_con,
                        get_position=["lon", "lat"],
                        get_fill_color=[0, 200, 100, 210],
                        get_line_color=color_borde_punto,
                        get_radius=4,
                        radius_min_pixels=4,
                        radius_max_pixels=6,
                        pickable=True,
                        auto_highlight=True,
                        highlight_color=[255, 215, 0, 255],
                    )
                    layers.append(capa_con_sector)

                if records_sin:
                    capa_sin_sector = pdk.Layer(
                        "ScatterplotLayer",
                        id="capa_sin_sector",
                        data=records_sin,
                        get_position=["lon", "lat"],
                        get_fill_color=[225, 29, 72, 235],
                        get_line_color=[255, 255, 255, 235],
                        get_radius=4,
                        radius_min_pixels=4,
                        radius_max_pixels=6,
                        pickable=True,
                        auto_highlight=True,
                        highlight_color=[255, 215, 0, 255],
                    )
                    layers.append(capa_sin_sector)

                tooltip = {
                    "html": (
                        "<div style='font-family: Segoe UI, sans-serif; padding: 6px; line-height: 1.45;'>"
                        "<b style='color: #00d4ff;'>cliente:</b> {cliente}<br/>"
                        "<b style='color: #38bdf8;'>predio_viv:</b> {predio_viv}<br/>"
                        "<b style='color: #00ff88;'>sector:</b> {sector}<br/>"
                        "<b style='color: #ffd700;'>usuarios_sector:</b> {usuarios_sector}"
                        "</div>"
                    ),
                    "style": {
                        "backgroundColor": "#081421",
                        "color": "#ffffff",
                        "border": "1px solid #00d4ff",
                        "borderRadius": "6px",
                    },
                }

                deck = pdk.Deck(
                    layers=layers,
                    initial_view_state=view_state,
                    map_style=map_style_url,
                    tooltip=tooltip,
                )

                evento_mapa = st.pydeck_chart(
                    deck,
                    use_container_width=True,
                    height=660,
                    on_select="rerun",
                    selection_mode="single-object",
                    key="mapa_usuarios_deck",
                )
                tipo_seleccion, dato_seleccion = _extraer_seleccion_mapa(
                    evento_mapa, records_con, records_sin, poligonos_con_info
                )
                if tipo_seleccion == "punto" and dato_seleccion:
                    log_consola(
                        f"Punto seleccionado -> cliente: {dato_seleccion.get('cliente')} | sector: {dato_seleccion.get('sector')} | predio_viv: {dato_seleccion.get('predio_viv')}",
                        "OK",
                    )
                elif tipo_seleccion == "poligono" and dato_seleccion:
                    log_consola(
                        f"Polígono seleccionado -> sector: {dato_seleccion.get('sector')} | usuarios_sector: {dato_seleccion.get('usuarios_sector')}",
                        "OK",
                    )

    with col_consola:
        consola_slot = st.empty()
        consola_slot.markdown(
            _construir_html_consola(st.session_state.consola_logs),
            unsafe_allow_html=True,
        )

        col_b1, col_b2 = st.columns(2, gap="small")
        with col_b1:
            btn_sincronizar_frag = st.button(
                "💾 Sincronizar sector_hidr",
                use_container_width=True,
                key="btn_sincronizar_consola",
            )
        with col_b2:
            btn_limpiar_frag = st.button(
                "🧹 Limpiar consola",
                use_container_width=True,
                key="btn_limpiar_consola",
            )

        if btn_sincronizar_frag:
            log_consola("Iniciando sincronización de sector_hidr en PostgreSQL...", "BD")
            consola_slot.markdown(
                _construir_html_consola(st.session_state.consola_logs),
                unsafe_allow_html=True,
            )
            sincronizar_sector_hidr_en_tabla(df_base, consola_slot=consola_slot)

        if btn_limpiar_frag:
            ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
            st.session_state.consola_logs = [
                {"hora": ahora, "nivel": "INFO", "mensaje": "Consola limpiada."}
            ]
            consola_slot.markdown(
                _construir_html_consola(st.session_state.consola_logs),
                unsafe_allow_html=True,
            )

    if tipo_seleccion == "punto" and dato_seleccion:
        st.info(
            f"**Punto seleccionado:** Cliente `{dato_seleccion.get('cliente')}` | "
            f"Predio/Viv `{dato_seleccion.get('predio_viv')}` | "
            f"Sector `{dato_seleccion.get('sector')}` | "
            f"Coords `({dato_seleccion.get('lon')}, {dato_seleccion.get('lat')})`"
        )
    elif tipo_seleccion == "poligono" and dato_seleccion:
        st.info(
            f"**Polígono de sector seleccionado:** Sector `{dato_seleccion.get('sector')}` | "
            f"Usuarios en sector `{dato_seleccion.get('usuarios_sector')}`"
        )

    df_sin_sec_tabla = df_base[df_base["sector"] == "Sin sector"][
        ["cliente", "predio_viv", "sector", "lon", "lat"]
    ]
    with st.expander(f'Ver clientes "Sin sector" ({len(df_sin_sec_tabla):,})'):
        if df_sin_sec_tabla.empty:
            st.info('No hay registros marcados como "Sin sector".')
        else:
            st.dataframe(df_sin_sec_tabla, use_container_width=True, height=280)
            st.download_button(
                label="Descargar CSV Sin sector",
                data=df_sin_sec_tabla.to_csv(index=False).encode("utf-8"),
                file_name="clientes_sin_sector.csv",
                mime="text/csv",
            )


def _asegurar_datos_mapa_cargados(limite: int | None, opcion_carga: str, forzar_bd: bool):
    """Carga los datos del mapa únicamente cuando se solicita explícitamente."""
    total_bd = obtener_total_usuarios_bd(forzar_bd=forzar_bd)
    sectores_data = cargar_sectores(forzar_bd=forzar_bd)
    df_usuarios = cargar_usuarios(
        limite=limite,
        forzar_bd=forzar_bd,
        sectores_data=sectores_data,
    )
    st.session_state.mapa_datos_cargados = True
    log_consola(
        f"Datos del mapa listos ({opcion_carga}) -> {len(df_usuarios):,} usuarios cargados | {len(sectores_data):,} polígonos | Total BD: {total_bd:,}.",
        "OK",
    )
    return total_bd, sectores_data, df_usuarios


# ==============================================================================
# SECCIÓN 8: Título, Sidebar, pestañas y carga bajo demanda del mapa
# Sirve para mostrar el título de la aplicación, gestionar los controles
# laterales y cargar la información del mapa solo cuando el usuario entra a
# consultar o activar esa pestaña.
# ==============================================================================
_init_consola()
st.title("Mapa de Usuarios y Sectores — MIAA")

if "forzar_bd" not in st.session_state:
    st.session_state.forzar_bd = False
if "mapa_datos_cargados" not in st.session_state:
    st.session_state.mapa_datos_cargados = False

with st.sidebar:
    st.image(LOGO_MIAA_URL, use_container_width=True)
    st.divider()
    st.header("Carga de datos")
    opcion_carga = st.radio(
        "Registros a consultar",
        options=[
            "Todos los registros (300k+)",
            "Muestra 150,000",
            "Muestra 50,000",
        ],
        index=0,
    )

    limites = {
        "Todos los registros (300k+)": None,
        "Muestra 150,000": 150_000,
        "Muestra 50,000": 50_000,
    }

    btn_recargar = st.button("🔄 Recargar desde PostgreSQL", use_container_width=True)

if btn_recargar:
    log_consola("Forzando recarga directa desde PostgreSQL y limpiando caché...", "WARN")
    st.session_state.forzar_bd = True
    st.session_state.mapa_datos_cargados = True
    st.cache_data.clear()
    st.rerun()

tab_padron, tab_mapa = st.tabs(
    [
        "📤 Subir Padrón a PostgreSQL",
        "🗺️ Mapa y Sectores",
    ]
)

with tab_padron:
    render_pestana_subir_padron()

with tab_mapa:
    if not st.session_state.mapa_datos_cargados:
        st.info(
            "La información del mapa y sectores no se carga al inicio para ahorrar recursos. "
            "Haz clic en el botón de abajo cuando vayas a usar esta pestaña."
        )
        if st.button(
            "🗺️ Cargar información del Mapa y Sectores",
            type="primary",
            key="btn_cargar_datos_mapa",
        ):
            st.session_state.mapa_datos_cargados = True
            st.rerun()
    else:
        forzar_flag = st.session_state.forzar_bd
        total_bd, sectores_data, df_usuarios = _asegurar_datos_mapa_cargados(
            limite=limites[opcion_carga],
            opcion_carga=opcion_carga,
            forzar_bd=forzar_flag,
        )
        if st.session_state.forzar_bd:
            st.session_state.forzar_bd = False
        render_visor_interactivo(df_usuarios, sectores_data, total_bd)
