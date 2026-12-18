# ==============================================================================
# SECCIÓN 1: Imports, configuración de página (tema claro y favicon), CSS y caché
# Sirve para inicializar dependencias, configurar el favicon y ancho completo,
# aplicar el tema claro institucional con tarjetas KPI visuales y preparar caché.
# ==============================================================================
from copy import deepcopy
from datetime import datetime
import gzip
import hashlib
import importlib.util
import io
import json
import pickle
from pathlib import Path
import re
import time
from zoneinfo import ZoneInfo
import altair as alt
import numpy as np
import openpyxl
import pandas as pd
import plotly.graph_objects as go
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
PERIODOS_SCHEMA = "Usuarios"
PERIODOS_TABLE = "Periodos_facturacion"
CAMPO_FID = "fid"
CAMPO_ULTIMA_ACTUALIZACION = "Ultima actualizacion"
CAMPO_PREDIO = "Predio"
CAMPO_PERIODO = "Periodo"

PADRON_ESQUEMA_CAMPOS: dict[str, str] = {
    "fid": "int8",
    "Cliente": "int8",
    "Predio-Vivienda": "varchar",
    "Referencia": "varchar",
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

PERIODOS_ESQUEMA_CAMPOS: dict[str, str] = {
    "Predio": "varchar",
    "Medidor": "varchar",
    "Medidor marca": "varchar",
    "Colonia": "varchar",
    "Estatus": "varchar",
    "Situacion": "varchar",
    "Periodo": "varchar",
    "Estatus1": "varchar",
    "Técnica de consumo": "varchar",
    "LectActual": "int8",
    "LecAnterior": "int8",
    "Volumen facturado": "float8",
    "Caso29UniFactsMasUno": "int8",
    "Tarifa": "varchar",
    "Categoría": "varchar",
    "Importe Serv. Periodo": "int8",
}

PERIODOS_ALIASES_CAMPOS: dict[str, list[str]] = {
    "LectActual": [
        "LectActual",
        "Lec Actual",
        "Lect Actual",
        "Lectura Actual",
    ],
    "LecAnterior": [
        "LecAnterior",
        "Lec Anterior",
        "Lect Anterior",
        "Lectura Anterior",
    ],
}

WB_VALID_RANGES: dict[str, tuple[int, int]] = {
    "DOMESTICO A": (1, 450),
    "DOMESTICO B": (1, 550),
    "DOMESTICO C": (1, 600),
    "DOMESTICO AA": (1, 400),
    "DOMESTICO RURAL": (1, 500),
    "DOMESTICO RURAL Grandes consumidores": (1, 2000),
    "DOMESTICO A Grandes consumidores": (1, 3000),
    "DOMESTICO B Grandes consumidores": (1, 4000),
    "DOMESTICO C Grandes consumidores": (1, 5000),
    "COMERCIAL": (1, 1000),
    "COMERCIAL Grandes consumidores": (1, 3500),
    "INDUSTRIAL": (1, 2000),
    "INDUSTRIAL Grandes consumidores": (1, 5000),
    "INDUSTRIAL DESARROLLADORES": (1, 3500),
    "INDUSTRIAL DESARROLLADORES Grandes consumidores": (1, 10000),
    "OFICINAS DE GOBIERNO": (1, 1000),
    "OFICINAS DE GOBIERNO Grandes consumidores": (1, 3000),
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES": (1, 5000),
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES Grandes consumidores": (1, 5000),
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES  Grandes consumidores": (1, 5000),
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES Y ESTATALES Grandes consumidores": (1, 5000),
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES Y ESTATALES": (1, 5000),
    "HOSPITALES Grandes consumidores": (1, 15000),
    "HOSPITALES PUBLICOS Grandes consumidores": (1, 20000),
    "ESCUELAS Grandes consumidores": (1, 2000),
    "ESCUELAS PUBLICAS": (1, 2000),
    "ESCUELAS PUBLICAS Grandes consumidores": (1, 2000),
    "PARQUES Y JARDINES Grandes consumidores": (1, 3500),
    "MIXTA  AA": (1, 500),
    "MIXTA AA": (1, 500),
    "MIXTA  A": (1, 500),
    "MIXTA A": (1, 500),
    "MIXTA B": (1, 500),
    "MIXTA C": (1, 500),
    "MIXTA  A Grandes consumidores": (1, 1500),
    "MIXTA B Grandes consumidores": (1, 1500),
    "MIXTA C Grandes consumidores": (1, 1500),
}

WB_DEFAULT_AVG_CONSUMPTIONS: dict[str, float] = {
    "COMERCIAL": 15.92,
    "COMERCIAL Grandes consumidores": 73.09,
    "DOMESTICO A": 12.52,
    "DOMESTICO A Grandes consumidores": 95.67,
    "DOMESTICO AA": 12.52,
    "DOMESTICO B": 15.29,
    "DOMESTICO B Grandes consumidores": 198.51,
    "DOMESTICO C": 20.71,
    "DOMESTICO C Grandes consumidores": 463.94,
    "DOMESTICO RURAL": 33.71,
    "ESCUELAS PUBLICAS": 156.50,
    "ESCUELAS PUBLICAS Grandes consumidores": 156.50,
    "HOSPITALES PUBLICOS Grandes consumidores": 721.50,
    "INDUSTRIAL": 12.73,
    "INDUSTRIAL DESARROLLADORES Grandes consumidores": 1002.66,
    "INDUSTRIAL Grandes consumidores": 158.70,
    "MIXTA  AA": 16.0,
    "MIXTA A": 17.00,
    "MIXTA A Grandes consumidores": 46.07,
    "MIXTA B": 17.80,
    "MIXTA B Grandes consumidores": 47.07,
    "MIXTA C": 21.11,
    "MIXTA C Grandes consumidores": 48.07,
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES": 110.77,
    "OFICINAS DE GOBIERNO Y MERCADOS MUNICIPALES Grandes consumidores": 110.77,
    "PARQUES Y JARDINES Grandes consumidores": 158.17,
}
WB_DEFAULT_METER_ERROR = -0.11

st.set_page_config(
    page_title="Mapa de Usuarios y Sectores — MIAA",
    page_icon=FAVICON_MIAA_URL,
    layout="wide",
    initial_sidebar_state="expanded",
)

# ========= estilos y colores de la pagina =============================================

st.markdown(
    """
    <style>
    :root {
        --miaa-blue: #0077ff;
        --miaa-blue-hover: #0062d6;
        --miaa-blue-soft: #e6f2ff;
    }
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

    /* Botones primarios (incluye ▶ Calculadora) */
    [data-testid="stBaseButton-primary"],
    div.stButton > button[kind="primary"],
    div.stDownloadButton > button[kind="primary"],
    button[kind="primary"] {
        background-color: var(--miaa-blue) !important;
        border-color: var(--miaa-blue) !important;
        color: #ffffff !important;
    }
    [data-testid="stBaseButton-primary"]:hover,
    div.stButton > button[kind="primary"]:hover,
    div.stDownloadButton > button[kind="primary"]:hover,
    button[kind="primary"]:hover {
        background-color: var(--miaa-blue-hover) !important;
        border-color: var(--miaa-blue-hover) !important;
        color: #ffffff !important;
    }

    /* Checkboxes marcados */
    [data-testid="stCheckbox"] input:checked + div,
    [data-testid="stCheckbox"] [aria-checked="true"],
    [data-testid="stCheckbox"] label span[data-baseweb="checkbox"] > div {
        background-color: var(--miaa-blue) !important;
        border-color: var(--miaa-blue) !important;
    }

    /* Tags / chips de multiselect (periodos y filtros seleccionados) */
    [data-testid="stMultiSelect"] [data-baseweb="tag"],
    [data-baseweb="tag"] {
        background-color: var(--miaa-blue) !important;
        color: #ffffff !important;
        border-color: var(--miaa-blue) !important;
    }
    [data-testid="stMultiSelect"] [data-baseweb="tag"] *,
    [data-baseweb="tag"] * {
        color: #ffffff !important;
        fill: #ffffff !important;
    }

    /* Focos y barras de progreso */
    [data-baseweb="select"] > div:focus-within,
    .stTextInput > div > div:focus-within,
    .stNumberInput > div > div:focus-within {
        border-color: var(--miaa-blue) !important;
        box-shadow: 0 0 0 1px var(--miaa-blue) !important;
    }
    [data-testid="stProgressBar"] > div > div > div {
        background-color: var(--miaa-blue) !important;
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
    </style>
    """,
    unsafe_allow_html=True,
)

CACHE_DIR = Path(".cache_miaa")
CACHE_DIR.mkdir(exist_ok=True)


# ==============================================================================
# SECCIÓN 2: Consola de registros, limpieza de sectores y conexión a PostgreSQL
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


def _texto_consola(logs: list[dict]) -> str:
    lineas = []
    for item in reversed(logs[-100:]):
        lineas.append(f"[{item['hora']}] [{item['nivel']}] {item['mensaje']}")
    return "\n".join(lineas)


def _render_consola_en_slot(slot):
    if slot is not None:
        slot.code(_texto_consola(st.session_state.consola_logs), language="log")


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
# ==============================================================================
def _cruce_espacial_puntos_sectores(df: pd.DataFrame, sectores_data: list[dict]) -> pd.Series:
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
# ==============================================================================
def sincronizar_sector_hidr_en_tabla(
    df_con_sector: pd.DataFrame,
    consola_slot=None,
) -> int:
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
    _render_consola_en_slot(consola_slot)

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
            _render_consola_en_slot(consola_slot)

    dt_total = time.perf_counter() - t0
    log_consola(
        f"Sincronización finalizada en {dt_total:.2f}s: {total_actualizados:,} registros en sector_hidr.",
        "OK",
    )
    _render_consola_en_slot(consola_slot)

    return total_actualizados


# ==============================================================================
# SECCIÓN 6B: Lectura ultra-rápida y utilidades comunes para Excel, CSV y COPY
# ==============================================================================
def _normalizar_nombre_col(nombre: object) -> str:
    return " ".join(str(nombre or "").strip().split()).lower()


def _buscar_columna_en_mapa(
    campo_pg: str,
    mapa_normalizado: dict[str, object],
    aliases_map: dict[str, list[str]] | None = None,
) -> object | None:
    candidatos = [campo_pg]
    if aliases_map and campo_pg in aliases_map:
        candidatos.extend(aliases_map[campo_pg])
    for cand in candidatos:
        clave = _normalizar_nombre_col(cand)
        if clave in mapa_normalizado:
            return mapa_normalizado[clave]
    return None


def _hash_bytes_archivo(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()[:24]


def _tiene_calamine() -> bool:
    return importlib.util.find_spec("calamine") is not None


def _actualizar_progreso(
    progreso_bar,
    estado_txt,
    fraccion: float,
    mensaje: str,
):
    pct = max(0.0, min(1.0, float(fraccion)))
    if progreso_bar is not None:
        progreso_bar.progress(pct)
    if estado_txt is not None:
        estado_txt.text(f"{pct * 100:.1f}% — {mensaje}")


def _detectar_separador_y_encoding_csv(raw_bytes: bytes) -> tuple[str, str]:
    muestra = raw_bytes[:16_384]
    encoding = "utf-8-sig"
    texto_muestra = ""
    for enc in ("utf-8-sig", "utf-8", "latin1"):
        try:
            texto_muestra = muestra.decode(enc)
            encoding = enc
            break
        except UnicodeDecodeError:
            continue

    primera_linea = texto_muestra.splitlines()[0] if texto_muestra.splitlines() else ","
    sep = ";" if primera_linea.count(";") > primera_linea.count(",") else ","
    return sep, encoding


def _leer_csv_con_progreso(
    raw_bytes: bytes,
    filename: str,
    progreso_bar=None,
    estado_txt=None,
    pct_inicio: float = 0.05,
    pct_fin: float = 0.78,
) -> tuple[pd.DataFrame, str]:
    sep, encoding = _detectar_separador_y_encoding_csv(raw_bytes)
    total_bytes = max(len(raw_bytes), 1)
    rango = max(pct_fin - pct_inicio, 0.01)

    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        pct_inicio,
        f"Leyendo CSV '{filename}' (sep='{sep}', {encoding})...",
    )

    chunks = []
    filas_leidas = 0
    chunksize = 50_000

    reader = pd.read_csv(
        io.BytesIO(raw_bytes),
        sep=sep,
        encoding=encoding,
        dtype=str,
        low_memory=False,
        chunksize=chunksize,
    )
    for chunk in reader:
        chunks.append(chunk)
        filas_leidas += len(chunk)
        pos_estimada = min(1.0, (filas_leidas * 120.0) / total_bytes)
        frac = min(pct_fin - 0.02, pct_inicio + rango * max(pos_estimada, 0.05))
        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            frac,
            f"Leyendo '{filename}': {filas_leidas:,} filas...",
        )

    df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        pct_fin,
        f"CSV '{filename}' leído ({len(df):,} filas).",
    )
    return df, f"csv({sep},{encoding})"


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
    pct_inicio: float = 0.05,
    pct_fin: float = 0.75,
) -> tuple[pd.DataFrame, str]:
    ext = Path(filename).suffix.lower()
    rango = max(pct_fin - pct_inicio, 0.01)

    if ext == ".xls":
        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            pct_inicio + rango * 0.35,
            f"Leyendo hoja '{hoja}' con motor xlrd...",
        )
        df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=hoja, engine="xlrd")
        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            pct_fin,
            f"Hoja '{hoja}' leída ({len(df):,} filas).",
        )
        return df, "xlrd"

    if _tiene_calamine():
        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            pct_inicio + rango * 0.35,
            f"Leyendo hoja '{hoja}' con motor calamine...",
        )
        df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=hoja, engine="calamine")
        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            pct_fin,
            f"Hoja '{hoja}' leída ({len(df):,} filas).",
        )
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
                frac = min(pct_fin - 0.02, pct_inicio + rango * (idx_fila / max_r))
                _actualizar_progreso(
                    progreso_bar,
                    estado_txt,
                    frac,
                    f"Leyendo filas de '{hoja}' (streaming): {len(data_rows):,} filas...",
                )

        _actualizar_progreso(
            progreso_bar,
            estado_txt,
            pct_fin,
            f"Lectura de '{hoja}' completada ({len(data_rows):,} filas).",
        )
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
                res.append(f"{int(round(float(v)))}")
            else:
                res.append(str(v))
        return pd.Series(res, index=serie.index, dtype=object)

    s = serie.astype(str).str.strip()
    s = s.str.replace(r"\.0$", "", regex=True)
    mask_nulo = serie.isna() | s.str.lower().isin({"", "nan", "none", "null", "nat", "<na>"})
    return s.astype(object).where(~mask_nulo, None)


def _limpiar_tarifa(serie: pd.Series) -> pd.Series:
    s_base = _serie_a_varchar(serie)

    def _limpiar_valor(val: object) -> object:
        if val is None:
            return None
        txt = re.sub(r"\([^)]*\)", "", str(val)).strip()
        return txt if txt else None

    return s_base.map(_limpiar_valor).astype(object)


def _es_valor_nulo_copy(v: object) -> bool:
    if v is None:
        return True
    try:
        if pd.isna(v):
            return True
    except (TypeError, ValueError):
        pass
    s = str(v).strip().lower()
    return s in {"", "nan", "<na>", "none", "null", "nat"}


def _df_a_buffer_tsv_copy(
    bloque: pd.DataFrame,
    esquema_campos: dict[str, str],
) -> io.StringIO:
    df_txt = pd.DataFrame(index=bloque.index)
    for col in bloque.columns:
        tipo_pg = esquema_campos.get(col, "varchar")
        serie = bloque[col]
        if tipo_pg == "date":
            s_fmt = serie.apply(
                lambda d: "\\N"
                if _es_valor_nulo_copy(d)
                else (d.isoformat() if hasattr(d, "isoformat") else str(d))
            )
        elif tipo_pg == "int8":
            def _fmt_int(v):
                if _es_valor_nulo_copy(v):
                    return "\\N"
                try:
                    return str(int(round(float(str(v).replace(",", "").strip()))))
                except (TypeError, ValueError):
                    return "\\N"

            s_fmt = serie.apply(_fmt_int)
        elif tipo_pg == "float8":
            def _fmt_float(v):
                if _es_valor_nulo_copy(v):
                    return "\\N"
                try:
                    val = float(str(v).replace(",", "").strip())
                    return "\\N" if np.isnan(val) or np.isinf(val) else str(val)
                except (TypeError, ValueError):
                    return "\\N"

            s_fmt = serie.apply(_fmt_float)
        else:
            def _fmt_str(v):
                if _es_valor_nulo_copy(v):
                    return "\\N"
                return (
                    str(v)
                    .replace("\\", "\\\\")
                    .replace("\t", " ")
                    .replace("\r", " ")
                    .replace("\n", " ")
                )

            s_fmt = serie.apply(_fmt_str)
        df_txt[col] = s_fmt

    buf = io.StringIO()
    df_txt.to_csv(buf, sep="\t", header=False, index=False, na_rep="\\N", lineterminator="\n")
    buf.seek(0)
    return buf


# ==============================================================================
# SECCIÓN 6C: Pestaña "Subir Padrón a PostgreSQL" ("Usuarios"."Padron")
# ==============================================================================
def preparar_df_padron_desde_excel(
    df_raw: pd.DataFrame,
    progreso_bar=None,
    estado_txt=None,
) -> tuple[pd.DataFrame, list[str], list[str]]:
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
            _actualizar_progreso(
                progreso_bar,
                estado_txt,
                frac,
                f"Normalizando esquema ({idx_campo}/{total_campos}): {campo_pg}...",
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

        col_excel = _buscar_columna_en_mapa(campo_pg, mapa_normalizado)
        if col_excel is None:
            columnas_faltantes.append(campo_pg)
            continue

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
    _ = file_hash
    t0 = time.perf_counter()
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        0.05,
        f"Iniciando lectura de '{filename}' — hoja '{hoja}'...",
    )

    df_raw, motor_usado = _leer_hoja_excel_rapido(
        raw_bytes,
        filename,
        hoja,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
        pct_inicio=0.05,
        pct_fin=0.75,
    )
    filas_raw = len(df_raw)

    df_prep, cols_ok, cols_faltantes = preparar_df_padron_desde_excel(
        df_raw,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
    )

    dt = time.perf_counter() - t0
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        1.0,
        f"Lectura y normalización completadas en {dt:.2f}s ({len(df_prep):,} filas x {len(cols_ok)} columnas).",
    )

    log_consola(
        f"Archivo '{filename}' [{hoja}] leído con {motor_usado} en {dt:.2f}s: "
        f"{len(df_prep):,} filas x {len(cols_ok)} columnas.",
        "OK",
    )
    _render_consola_en_slot(consola_slot)

    return df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw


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

    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        0.0,
        f"Borrando información previa de {destino_copy} e iniciando carga ({num_lotes} lote(s))...",
    )

    log_consola(
        f"Reemplazo total en {destino_copy}: TRUNCATE + COPY masivo | "
        f'fid: 1..{n_filas:,} | {CAMPO_ULTIMA_ACTUALIZACION}: {fecha_carga.strftime("%d/%m/%Y")} | '
        f"{num_lotes} lote(s) de {tam_lote:,}.",
        "BD",
    )
    _render_consola_en_slot(consola_slot)

    engine = get_engine()
    procesadas = 0

    with engine.begin() as conn:
        raw_conn = conn.connection
        with raw_conn.cursor() as cur:
            cur.execute(f"TRUNCATE TABLE {destino_copy} RESTART IDENTITY;")

            for idx_lote, inicio in enumerate(range(0, n_filas, tam_lote), start=1):
                fin = min(inicio + tam_lote, n_filas)
                bloque = df_prep.iloc[inicio:fin]
                buf_tsv = _df_a_buffer_tsv_copy(bloque, PADRON_ESQUEMA_CAMPOS)

                t_lote = time.perf_counter()
                cur.copy_expert(sql_copy, buf_tsv)
                procesadas += len(bloque)
                dt_lote = time.perf_counter() - t_lote

                pct = min(1.0, procesadas / n_filas)
                _actualizar_progreso(
                    progreso_bar,
                    estado_txt,
                    pct,
                    f"Subiendo a BD — Lote {idx_lote}/{num_lotes}: {procesadas:,}/{n_filas:,} filas",
                )

                log_consola(
                    f"Lote {idx_lote}/{num_lotes}: +{len(bloque):,} filas copiadas en {dt_lote:.2f}s "
                    f"(acumulado: {procesadas:,}).",
                    "BD",
                )
                _render_consola_en_slot(consola_slot)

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
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        1.0,
        f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros en {destino_copy}.",
    )

    log_consola(
        f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros enviados a {destino_copy} "
        f'(fid: 1..{procesadas:,} | Ultima actualizacion: {fecha_carga.strftime("%d/%m/%Y")}).',
        "OK",
    )
    _render_consola_en_slot(consola_slot)

    return procesadas


def render_pestana_subir_padron():
    _init_consola()
    st.subheader(f'Subir archivo Excel a "{PADRON_SCHEMA}"."{PADRON_TABLE}"')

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
    consola_padron_slot = None
    tam_lote = 25_000
    hoja_sel = ""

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

            if archivo_excel is None:
                st.session_state.pop("padron_cache_key", None)
                st.session_state.pop("padron_cache_payload", None)
            else:
                raw_bytes = archivo_excel.getvalue()
                file_hash = _hash_bytes_archivo(raw_bytes)
                try:
                    hojas = _listar_hojas_excel(raw_bytes, archivo_excel.name)
                except Exception as exc:
                    st.error(f"Error al inspeccionar las hojas del archivo Excel: {exc}")
                    hojas = []

                if hojas:
                    hoja_sel = st.selectbox(
                        "Hoja del libro de Excel",
                        options=hojas,
                        index=0,
                        key="hoja_excel_padron",
                    )
                    cache_key = f"{file_hash}::{hoja_sel}"

                    if st.session_state.get("padron_cache_key") != cache_key:
                        st.session_state.pop("padron_cache_payload", None)

                    leer_click = st.button(
                        "📖 Leer y preparar hoja seleccionada",
                        type="secondary",
                        use_container_width=True,
                        key="btn_leer_hoja_padron",
                    )

                    if leer_click:
                        progreso_lectura = st.progress(0.0)
                        estado_lectura = st.empty()
                        try:
                            payload = _obtener_padron_con_progreso(
                                file_hash=file_hash,
                                filename=archivo_excel.name,
                                hoja=hoja_sel,
                                raw_bytes=raw_bytes,
                                progreso_bar=progreso_lectura,
                                estado_txt=estado_lectura,
                                consola_slot=None,
                            )
                            st.session_state.padron_cache_key = cache_key
                            st.session_state.padron_cache_payload = payload
                        except Exception as exc:
                            st.error(f"Error al leer el archivo Excel: {exc}")

    with col_der:
        st.caption("🖥 CONSOLA DE REGISTROS")
        consola_padron_slot = st.empty()
        _render_consola_en_slot(consola_padron_slot)
        if st.button("🧹 Limpiar consola", use_container_width=True, key="btn_limpiar_consola_padron"):
            ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
            st.session_state.consola_logs = [
                {"hora": ahora, "nivel": "INFO", "mensaje": "Consola limpiada."}
            ]
            _render_consola_en_slot(consola_padron_slot)

    payload_guardado = st.session_state.get("padron_cache_payload")
    if archivo_excel is not None and payload_guardado is not None:
        df_prep, cols_ok, cols_faltantes, motor_usado, filas_raw = payload_guardado
        with col_izq:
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


# ==============================================================================
# SECCIÓN 6D: Pestaña "Subir Periodos de Facturación" ("Usuarios"."Periodos_facturacion")
# ==============================================================================
def _clave_orden_periodo(periodo: str) -> tuple[int, int, str]:
    s = str(periodo or "").strip()
    m = re.match(r"^M-(\d{1,2})-(\d{4})$", s, flags=re.IGNORECASE)
    if m:
        mes = int(m.group(1))
        anio = int(m.group(2))
        return (anio, mes, s)
    return (9999, 99, s)


def _detectar_tipo_reporte_csv(raw_bytes: bytes, filename: str) -> str:
    nombre_l = (filename or "").lower()
    if any(k in nombre_l for k in ("estado de cuenta", "edo de cuenta", "edo_cuenta", "estado_cuenta")):
        return "estado_cuenta"
    if any(k in nombre_l for k in ("volumen facturado", "facturacion", "facturación", "vol_fact")):
        return "facturacion"

    try:
        sep, encoding = _detectar_separador_y_encoding_csv(raw_bytes)
        df_head = pd.read_csv(
            io.BytesIO(raw_bytes),
            sep=sep,
            encoding=encoding,
            dtype=str,
            nrows=5,
            low_memory=False,
        )
        cols_norm = {_normalizar_nombre_col(c) for c in df_head.columns}
        if "volumen facturado" in cols_norm or "caso29unifactsmasuno" in cols_norm:
            return "facturacion"
        if any(k in cols_norm for k in ("saldo facturacion", "adeudo anterior", "saldo a cuenta")):
            return "estado_cuenta"
    except Exception:
        pass
    return "facturacion"


def _resumir_volumen_e_importe_df(df: pd.DataFrame) -> tuple[float, float, pd.DataFrame]:
    if df.empty:
        return 0.0, 0.0, pd.DataFrame(columns=["Periodo", "Registros", "Volumen_m3", "Importe_$"])

    if "Volumen facturado" in df.columns:
        vol_serie = pd.to_numeric(
            df["Volumen facturado"].astype(str).str.replace(",", "", regex=False),
            errors="coerce",
        ).fillna(0.0)
    else:
        vol_serie = pd.Series(0.0, index=df.index)

    if "Importe Serv. Periodo" in df.columns:
        imp_serie = pd.to_numeric(
            df["Importe Serv. Periodo"].astype(str).str.replace(",", "", regex=False),
            errors="coerce",
        ).fillna(0.0)
    else:
        imp_serie = pd.Series(0.0, index=df.index)

    total_vol = float(vol_serie.sum())
    total_imp = float(imp_serie.sum())

    if CAMPO_PERIODO in df.columns:
        df_tmp = pd.DataFrame(
            {
                "Periodo": df[CAMPO_PERIODO].fillna("Sin periodo").astype(str).str.strip(),
                "Volumen_m3": vol_serie.to_numpy(dtype=np.float64),
                "Importe_val": imp_serie.to_numpy(dtype=np.float64),
            }
        )
        df_grp = (
            df_tmp.groupby("Periodo", as_index=False)
            .agg(
                Registros=("Periodo", "count"),
                Volumen_m3=("Volumen_m3", "sum"),
                Importe_val=("Importe_val", "sum"),
            )
            .rename(columns={"Importe_val": "Importe_$"})
        )
        orden_idx = sorted(
            range(len(df_grp)),
            key=lambda i: _clave_orden_periodo(str(df_grp.iloc[i]["Periodo"])),
        )
        df_grp = df_grp.iloc[orden_idx].reset_index(drop=True)
    else:
        df_grp = pd.DataFrame(
            [
                {
                    "Periodo": "Total",
                    "Registros": len(df),
                    "Volumen_m3": total_vol,
                    "Importe_$": total_imp,
                }
            ]
        )

    return total_vol, total_imp, df_grp


@st.cache_data(ttl=120, show_spinner=False)
def obtener_resumen_periodos_bd(refresh_token: int = 0) -> pd.DataFrame:
    _ = refresh_token
    engine = get_engine()
    query = text(
        f"""
        SELECT
            COALESCE(NULLIF(BTRIM("{CAMPO_PERIODO}"::text), ''), 'Sin periodo') AS "Periodo",
            COUNT(*)::bigint AS "Registros",
            COALESCE(SUM(COALESCE("Volumen facturado", 0)::numeric), 0)::numeric(18,2) AS "Volumen_m3",
            COALESCE(SUM(COALESCE("Importe Serv. Periodo", 0)), 0)::bigint AS "Importe_$"
        FROM "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"
        GROUP BY 1;
        """
    )
    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return pd.DataFrame(
            columns=["Periodo", "Registros", "Volumen_m3", "Importe_$"]
        )

    df["Periodo"] = df["Periodo"].astype(str).str.strip()
    df["Registros"] = pd.to_numeric(df["Registros"], errors="coerce").fillna(0).astype(np.int64)
    df["Volumen_m3"] = pd.to_numeric(df["Volumen_m3"], errors="coerce").fillna(0.0).astype(np.float64)
    df["Importe_$"] = pd.to_numeric(df["Importe_$"], errors="coerce").fillna(0).astype(np.int64)

    orden_idx = sorted(
        range(len(df)),
        key=lambda i: _clave_orden_periodo(str(df.iloc[i]["Periodo"])),
    )
    df = df.iloc[orden_idx].reset_index(drop=True)
    return df[["Periodo", "Registros", "Volumen_m3", "Importe_$"]]


def eliminar_periodos_en_bd(periodos_a_eliminar: list[str], consola_slot=None) -> int:
    if not periodos_a_eliminar:
        log_consola("No se seleccionó ningún periodo para eliminar.", "WARN")
        return 0

    t0 = time.perf_counter()
    destino = f'"{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"'
    lista_limpia = [str(p).strip() for p in periodos_a_eliminar if str(p).strip()]
    if not lista_limpia:
        return 0

    log_consola(
        f"Eliminando periodos de {destino}: {', '.join(lista_limpia)}...",
        "BD",
    )
    _render_consola_en_slot(consola_slot)

    engine = get_engine()
    tiene_sin_periodo = any(p.lower() == "sin periodo" for p in lista_limpia)
    periodos_normales = [p for p in lista_limpia if p.lower() != "sin periodo"]

    eliminadas = 0
    with engine.begin() as conn:
        if periodos_normales:
            res = conn.execute(
                text(
                    f'DELETE FROM {destino} WHERE BTRIM("{CAMPO_PERIODO}"::text) = ANY(:periodos);'
                ),
                {"periodos": periodos_normales},
            )
            eliminadas += int(res.rowcount or 0)

        if tiene_sin_periodo:
            res_null = conn.execute(
                text(
                    f'DELETE FROM {destino} WHERE "{CAMPO_PERIODO}" IS NULL OR BTRIM("{CAMPO_PERIODO}"::text) = \'\';'
                )
            )
            eliminadas += int(res_null.rowcount or 0)

    dt = time.perf_counter() - t0
    st.session_state["periodos_resumen_refresh"] = (
        int(st.session_state.get("periodos_resumen_refresh", 0)) + 1
    )
    log_consola(
        f"Eliminación en {destino} finalizada en {dt:.2f}s: {eliminadas:,} fila(s) borradas ({', '.join(lista_limpia)}).",
        "OK",
    )
    _render_consola_en_slot(consola_slot)
    return eliminadas


def limpiar_tarifas_en_bd(consola_slot=None) -> int:
    t0 = time.perf_counter()
    destino = f'"{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"'
    log_consola(f'Limpiando paréntesis de "Tarifa" en {destino}...', "BD")
    _render_consola_en_slot(consola_slot)

    engine = get_engine()
    sql_update = text(
        f"""
        UPDATE {destino}
        SET "Tarifa" = NULLIF(
            BTRIM(REGEXP_REPLACE("Tarifa", '\\([^)]*\\)', '', 'g')),
            ''
        )
        WHERE "Tarifa" IS NOT NULL
          AND "Tarifa" ~ '\\([^)]*\\)';
        """
    )

    with engine.begin() as conn:
        res = conn.execute(sql_update)
        actualizadas = int(res.rowcount or 0)

    dt = time.perf_counter() - t0
    st.session_state["periodos_resumen_refresh"] = (
        int(st.session_state.get("periodos_resumen_refresh", 0)) + 1
    )
    log_consola(
        f'Limpieza de "Tarifa" en {destino} finalizada en {dt:.2f}s: {actualizadas:,} filas actualizadas.',
        "OK",
    )
    _render_consola_en_slot(consola_slot)
    return actualizadas


def _extraer_campos_coincidentes_periodos(df_raw: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    mapa_norm = {_normalizar_nombre_col(c): c for c in df_raw.columns}
    data: dict[str, pd.Series] = {}
    encontradas: list[str] = []

    for campo_pg, tipo_pg in PERIODOS_ESQUEMA_CAMPOS.items():
        col_csv = _buscar_columna_en_mapa(campo_pg, mapa_norm, PERIODOS_ALIASES_CAMPOS)
        if col_csv is None:
            continue
        serie = df_raw[col_csv]
        if campo_pg == "Tarifa":
            data[campo_pg] = _limpiar_tarifa(serie)
        elif tipo_pg == "int8":
            data[campo_pg] = _serie_a_int8(serie)
        elif tipo_pg == "float8":
            data[campo_pg] = _serie_a_float8(serie)
        elif tipo_pg == "date":
            data[campo_pg] = _serie_a_date(serie)
        else:
            data[campo_pg] = _serie_a_varchar(serie)
        encontradas.append(campo_pg)

    if not data:
        return pd.DataFrame(), []
    df_out = pd.DataFrame(data)
    if CAMPO_PREDIO in df_out.columns:
        df_out[CAMPO_PREDIO] = _serie_a_varchar(df_out[CAMPO_PREDIO])
        df_out = df_out.dropna(subset=[CAMPO_PREDIO]).reset_index(drop=True)
    if CAMPO_PERIODO in df_out.columns:
        df_out[CAMPO_PERIODO] = _serie_a_varchar(df_out[CAMPO_PERIODO])
    return df_out, encontradas


def _cruzar_dos_csv_periodos(
    raw1: bytes,
    name1: str,
    tipo1: str,
    raw2: bytes,
    name2: str,
    tipo2: str,
    progreso_bar=None,
    estado_txt=None,
    consola_slot=None,
) -> tuple[pd.DataFrame, list[str], list[str], list[str], str, str, int, int, list[str], str]:
    t0 = time.perf_counter()
    df1_raw, motor1 = _leer_csv_con_progreso(
        raw1,
        name1,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
        pct_inicio=0.05,
        pct_fin=0.40,
    )
    df2_raw, motor2 = _leer_csv_con_progreso(
        raw2,
        name2,
        progreso_bar=progreso_bar,
        estado_txt=estado_txt,
        pct_inicio=0.42,
        pct_fin=0.78,
    )

    _actualizar_progreso(
        progreso_bar, estado_txt, 0.82, "Extrayendo campos coincidentes y cruzando registros..."
    )
    df1_ext, cols1 = _extraer_campos_coincidentes_periodos(df1_raw)
    df2_ext, cols2 = _extraer_campos_coincidentes_periodos(df2_raw)

    if CAMPO_PREDIO not in df1_ext.columns:
        raise ValueError(f"El Archivo 1 ('{name1}') no contiene la columna '{CAMPO_PREDIO}'.")
    if CAMPO_PREDIO not in df2_ext.columns:
        raise ValueError(f"El Archivo 2 ('{name2}') no contiene la columna '{CAMPO_PREDIO}'.")

    if tipo1 == "facturacion" and tipo2 != "facturacion":
        df_fact, cols_fact, name_fact = df1_ext, cols1, name1
        df_edo, cols_edo, name_edo = df2_ext, cols2, name2
    elif tipo2 == "facturacion" and tipo1 != "facturacion":
        df_fact, cols_fact, name_fact = df2_ext, cols2, name2
        df_edo, cols_edo, name_edo = df1_ext, cols1, name1
    else:
        if "Volumen facturado" not in df1_ext.columns and "Volumen facturado" in df2_ext.columns:
            df_fact, cols_fact, name_fact = df2_ext, cols2, name2
            df_edo, cols_edo, name_edo = df1_ext, cols1, name1
        else:
            df_fact, cols_fact, name_fact = df1_ext, cols1, name1
            df_edo, cols_edo, name_edo = df2_ext, cols2, name2

    tiene_per_fact = CAMPO_PERIODO in df_fact.columns and df_fact[CAMPO_PERIODO].notna().any()
    tiene_per_edo = CAMPO_PERIODO in df_edo.columns and df_edo[CAMPO_PERIODO].notna().any()

    if tiene_per_fact and tiene_per_edo:
        llaves_cruce = [CAMPO_PREDIO, CAMPO_PERIODO]
        df_fact_u = df_fact.dropna(subset=[CAMPO_PERIODO]).drop_duplicates(subset=llaves_cruce, keep="first")
        df_edo_u = df_edo.dropna(subset=[CAMPO_PERIODO]).drop_duplicates(subset=llaves_cruce, keep="first")
    else:
        llaves_cruce = [CAMPO_PREDIO]
        df_fact_u = df_fact.drop_duplicates(subset=llaves_cruce, keep="first")
        df_edo_u = df_edo.drop_duplicates(subset=llaves_cruce, keep="first")

    df_merge = pd.merge(
        df_fact_u,
        df_edo_u,
        on=llaves_cruce,
        how="left",
        suffixes=("__fact", "__edo"),
    )

    columnas_finales: list[str] = []
    columnas_faltantes: list[str] = []
    data_final: dict[str, pd.Series] = {}

    for campo_pg in PERIODOS_ESQUEMA_CAMPOS.keys():
        if campo_pg in df_merge.columns:
            data_final[campo_pg] = df_merge[campo_pg]
            columnas_finales.append(campo_pg)
        elif f"{campo_pg}__fact" in df_merge.columns or f"{campo_pg}__edo" in df_merge.columns:
            s_fact = (
                df_merge[f"{campo_pg}__fact"]
                if f"{campo_pg}__fact" in df_merge.columns
                else pd.Series([None] * len(df_merge), index=df_merge.index, dtype=object)
            )
            s_edo = (
                df_merge[f"{campo_pg}__edo"]
                if f"{campo_pg}__edo" in df_merge.columns
                else pd.Series([None] * len(df_merge), index=df_merge.index, dtype=object)
            )
            data_final[campo_pg] = s_fact.combine_first(s_edo)
            columnas_finales.append(campo_pg)
        else:
            columnas_faltantes.append(campo_pg)

    df_final = pd.DataFrame(data_final)
    if "Tarifa" in df_final.columns:
        df_final["Tarifa"] = _limpiar_tarifa(df_final["Tarifa"])

    periodos_detectados: list[str] = []
    if CAMPO_PERIODO in df_final.columns:
        periodos_detectados = sorted(
            {str(p).strip() for p in df_final[CAMPO_PERIODO].dropna().tolist() if str(p).strip()},
            key=_clave_orden_periodo,
        )

    dt = time.perf_counter() - t0
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        1.0,
        f"Cruce completado en {dt:.2f}s: {len(df_final):,} registros x {len(columnas_finales)} columnas.",
    )

    resumen_fuente = f"Principal (Facturación): '{name_fact}' | Complemento (Estado de cuenta): '{name_edo}'"
    log_consola(
        f"Cruce Periodos_facturacion listo en {dt:.2f}s por {llaves_cruce} | {resumen_fuente} "
        f"({len(df_fact_u):,} fact, {len(df_edo_u):,} edo) -> {len(df_final):,} filas | "
        f"Periodos: {', '.join(periodos_detectados) if periodos_detectados else 'N/D'}.",
        "OK",
    )
    _render_consola_en_slot(consola_slot)

    return (
        df_final,
        cols1,
        cols2,
        columnas_faltantes,
        motor1,
        motor2,
        len(df1_ext),
        len(df2_ext),
        periodos_detectados,
        resumen_fuente,
    )


def subir_periodos_a_postgres(
    df_preparado: pd.DataFrame,
    modo_escritura: str = "acumular",
    periodos_archivo: list[str] | None = None,
    tam_lote: int = 25_000,
    progreso_bar=None,
    estado_txt=None,
    consola_slot=None,
) -> int:
    if df_preparado.empty:
        log_consola("El DataFrame de Periodos_facturacion está vacío; no se subió nada.", "WARN")
        return 0

    df_prep = df_preparado.reset_index(drop=True).copy()
    if "Tarifa" in df_prep.columns:
        df_prep["Tarifa"] = _limpiar_tarifa(df_prep["Tarifa"])

    n_filas = len(df_prep)
    columnas = list(df_prep.columns)
    cols_sql = ", ".join(f'"{c}"' for c in columnas)
    destino_copy = f'"{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"'
    sql_copy = f"COPY {destino_copy} ({cols_sql}) FROM STDIN WITH (FORMAT text, NULL '\\N')"

    num_lotes = (n_filas + tam_lote - 1) // tam_lote
    t0 = time.perf_counter()

    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        0.0,
        f"Iniciando carga hacia {destino_copy} ({num_lotes} lote(s))...",
    )
    log_consola(
        f"Carga en {destino_copy} [modo={modo_escritura}]: {n_filas:,} filas x {len(columnas)} cols | "
        f"{num_lotes} lote(s) de {tam_lote:,}.",
        "BD",
    )
    _render_consola_en_slot(consola_slot)

    engine = get_engine()
    procesadas = 0

    with engine.begin() as conn:
        raw_conn = conn.connection
        with raw_conn.cursor() as cur:
            if modo_escritura == "truncar_todo":
                cur.execute(f"TRUNCATE TABLE {destino_copy};")
            elif modo_escritura == "reemplazar_periodos" and periodos_archivo and CAMPO_PERIODO in columnas:
                cur.execute(
                    f'DELETE FROM {destino_copy} WHERE BTRIM("{CAMPO_PERIODO}"::text) = ANY(%s);',
                    (periodos_archivo,),
                )

            for idx_lote, inicio in enumerate(range(0, n_filas, tam_lote), start=1):
                fin = min(inicio + tam_lote, n_filas)
                bloque = df_prep.iloc[inicio:fin]
                buf_tsv = _df_a_buffer_tsv_copy(bloque, PERIODOS_ESQUEMA_CAMPOS)

                t_lote = time.perf_counter()
                cur.copy_expert(sql_copy, buf_tsv)
                procesadas += len(bloque)
                dt_lote = time.perf_counter() - t_lote

                pct = min(1.0, procesadas / n_filas)
                _actualizar_progreso(
                    progreso_bar,
                    estado_txt,
                    pct,
                    f"Subiendo Periodos — Lote {idx_lote}/{num_lotes}: {procesadas:,}/{n_filas:,} filas",
                )
                log_consola(
                    f"Periodos Lote {idx_lote}/{num_lotes}: +{len(bloque):,} filas copiadas en {dt_lote:.2f}s "
                    f"(acumulado: {procesadas:,}).",
                    "BD",
                )
                _render_consola_en_slot(consola_slot)

    dt_total = time.perf_counter() - t0
    _actualizar_progreso(
        progreso_bar,
        estado_txt,
        1.0,
        f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros en {destino_copy}.",
    )
    log_consola(
        f"Carga completada en {dt_total:.2f}s: {procesadas:,} registros enviados a {destino_copy}.",
        "OK",
    )
    _render_consola_en_slot(consola_slot)

    st.session_state["periodos_resumen_refresh"] = (
        int(st.session_state.get("periodos_resumen_refresh", 0)) + 1
    )

    return procesadas


def render_pestana_periodos_facturacion():
    _init_consola()
    st.subheader(f'Subir y cruzar archivos CSV hacia "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"')

    refresh_token = int(st.session_state.get("periodos_resumen_refresh", 0))
    try:
        df_resumen_periodos = obtener_resumen_periodos_bd(refresh_token=refresh_token)
    except Exception as exc:
        df_resumen_periodos = pd.DataFrame(
            columns=["Periodo", "Registros", "Volumen_m3", "Importe_$"]
        )
        st.warning(f"No se pudo consultar el desglose por periodo en BD: {exc}")

    col_izq, col_der = st.columns([2.2, 1], gap="medium")
    consola_periodos_slot = None
    tam_lote_per = 25_000
    modo_escritura = "acumular"
    tipo1 = "facturacion"
    tipo2 = "estado_cuenta"

    with col_izq:
        with st.container(border=True):
            c_up1, c_up2 = st.columns(2, gap="medium")
            with c_up1:
                archivo1 = st.file_uploader(
                    "Archivo CSV 1 (.csv)",
                    type=["csv"],
                    key="uploader_periodos_csv_1",
                )
                if archivo1 is not None:
                    det1 = _detectar_tipo_reporte_csv(archivo1.getvalue(), archivo1.name)
                    idx1 = 0 if det1 == "facturacion" else 1
                    rol1_label = st.selectbox(
                        "Tipo de reporte (CSV 1)",
                        options=[
                            "Reporte de volumen facturado (principal)",
                            "Reporte de estado de cuenta (complemento)",
                        ],
                        index=idx1,
                        key="rol_periodos_csv_1",
                    )
                    tipo1 = "facturacion" if rol1_label.startswith("Reporte de volumen") else "estado_cuenta"

            with c_up2:
                archivo2 = st.file_uploader(
                    "Archivo CSV 2 (.csv)",
                    type=["csv"],
                    key="uploader_periodos_csv_2",
                )
                if archivo2 is not None:
                    det2 = _detectar_tipo_reporte_csv(archivo2.getvalue(), archivo2.name)
                    idx2 = 1 if (archivo1 is not None and tipo1 == "facturacion") else (0 if det2 == "facturacion" else 1)
                    rol2_label = st.selectbox(
                        "Tipo de reporte (CSV 2)",
                        options=[
                            "Reporte de volumen facturado (principal)",
                            "Reporte de estado de cuenta (complemento)",
                        ],
                        index=idx2,
                        key="rol_periodos_csv_2",
                    )
                    tipo2 = "facturacion" if rol2_label.startswith("Reporte de volumen") else "estado_cuenta"

            c_opt1, c_opt2 = st.columns(2, gap="medium")
            with c_opt1:
                tam_lote_per = st.select_slider(
                    "Tamaño de lote (filas por bloque COPY)",
                    options=[10_000, 25_000, 50_000, 100_000],
                    value=25_000,
                    key="tam_lote_periodos",
                )
            with c_opt2:
                modo_sel = st.radio(
                    "Modo de escritura en BD",
                    options=[
                        "Acumular periodos (COPY sin borrar)",
                        "Reemplazar solo los periodos del archivo (DELETE periodo + COPY)",
                        "Reemplazar toda la tabla (TRUNCATE + COPY)",
                    ],
                    index=0,
                    key="modo_carga_periodos",
                )
                if modo_sel.startswith("Reemplazar solo"):
                    modo_escritura = "reemplazar_periodos"
                elif modo_sel.startswith("Reemplazar toda"):
                    modo_escritura = "truncar_todo"
                else:
                    modo_escritura = "acumular"

            if st.button(
                "🧹 Quitar paréntesis de Tarifa en registros ya guardados en BD",
                type="secondary",
                use_container_width=True,
                key="btn_limpiar_tarifa_bd",
            ):
                try:
                    n_upd = limpiar_tarifas_en_bd(consola_slot=consola_periodos_slot)
                    st.success(
                        f'Se limpió el campo "Tarifa" en {n_upd:,} registro(s) de "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}".'
                    )
                    st.rerun()
                except Exception as exc:
                    log_consola(f"Error al limpiar Tarifa en BD: {exc}", "WARN")
                    st.error(f'Error al actualizar "Tarifa" en PostgreSQL: {exc}')

            if archivo1 is None or archivo2 is None:
                st.session_state.pop("periodos_cache_key", None)
                st.session_state.pop("periodos_cache_payload", None)
            else:
                raw1 = archivo1.getvalue()
                raw2 = archivo2.getvalue()
                h1 = _hash_bytes_archivo(raw1)
                h2 = _hash_bytes_archivo(raw2)
                cache_key = f"{h1}||{h2}||{tipo1}||{tipo2}"

                if st.session_state.get("periodos_cache_key") != cache_key:
                    st.session_state.pop("periodos_cache_payload", None)

                cruzar_click = st.button(
                    "🔀 Leer y cruzar ambos CSV por Predio y Periodo",
                    type="secondary",
                    use_container_width=True,
                    key="btn_cruzar_periodos",
                )

                if cruzar_click:
                    prog_cruce = st.progress(0.0)
                    estado_cruce = st.empty()
                    try:
                        payload = _cruzar_dos_csv_periodos(
                            raw1=raw1,
                            name1=archivo1.name,
                            tipo1=tipo1,
                            raw2=raw2,
                            name2=archivo2.name,
                            tipo2=tipo2,
                            progreso_bar=prog_cruce,
                            estado_txt=estado_cruce,
                            consola_slot=None,
                        )
                        st.session_state.periodos_cache_key = cache_key
                        st.session_state.periodos_cache_payload = payload
                    except Exception as exc:
                        st.error(f"Error al leer o cruzar los archivos CSV: {exc}")

    with col_der:
        st.caption("🖥 CONSOLA DE REGISTROS")
        consola_periodos_slot = st.empty()
        _render_consola_en_slot(consola_periodos_slot)
        if st.button("🧹 Limpiar consola", use_container_width=True, key="btn_limpiar_consola_periodos"):
            ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
            st.session_state.consola_logs = [
                {"hora": ahora, "nivel": "INFO", "mensaje": "Consola limpiada."}
            ]
            _render_consola_en_slot(consola_periodos_slot)

        with st.container(border=True):
            st.caption("🗑 ELIMINAR PERIODOS EN BASE DE DATOS")
            periodos_bd_lista = (
                df_resumen_periodos["Periodo"].astype(str).tolist()
                if not df_resumen_periodos.empty
                else []
            )
            periodos_sel_borrar = st.multiselect(
                "Selecciona periodo(s) a eliminar",
                options=periodos_bd_lista,
                default=[],
                placeholder="Ej. M-01-2026, M-02-2026...",
                key="ms_periodos_eliminar_bd",
            )
            if st.button(
                "🗑 Eliminar periodo(s) de BD",
                type="secondary",
                use_container_width=True,
                disabled=len(periodos_sel_borrar) == 0,
                key="btn_eliminar_periodos_bd",
            ):
                try:
                    n_borradas = eliminar_periodos_en_bd(
                        periodos_a_eliminar=periodos_sel_borrar,
                        consola_slot=consola_periodos_slot,
                    )
                    st.success(
                        f'Se eliminaron {n_borradas:,} fila(s) de "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}" '
                        f'({", ".join(periodos_sel_borrar)}).'
                    )
                    st.rerun()
                except Exception as exc:
                    log_consola(f"Error al eliminar periodos en BD: {exc}", "WARN")
                    st.error(f"Error al eliminar periodos en PostgreSQL: {exc}")

    payload_per = st.session_state.get("periodos_cache_payload")
    if archivo1 is not None and archivo2 is not None and payload_per is not None:
        (
            df_cruce,
            cols1,
            cols2,
            cols_faltantes,
            motor1,
            motor2,
            n1,
            n2,
            periodos_detectados,
            resumen_fuente,
        ) = payload_per
        with col_izq:
            st.write(
                f"**CSV 1:** `{len(cols1)}` campos (`{n1:,}` filas, `{motor1}`) | "
                f"**CSV 2:** `{len(cols2)}` campos (`{n2:,}` filas, `{motor2}`) | "
                f"**Resultado cruzado:** `{len(df_cruce):,}` registros x `{len(df_cruce.columns)}` columnas"
            )
            st.caption(resumen_fuente)
            if periodos_detectados:
                st.write(
                    "**Periodos detectados en cruce:** "
                    + ", ".join(f"`{p}`" for p in periodos_detectados)
                )

            total_vol_cruce, total_imp_cruce, df_desglose_cruce = _resumir_volumen_e_importe_df(df_cruce)
            m_vol, m_imp = st.columns(2)
            with m_vol:
                st.metric("Volumen facturado (m³) en cruce", f"{total_vol_cruce:,.2f}")
            with m_imp:
                st.metric("Importe Serv. Periodo ($) en cruce", f"${total_imp_cruce:,.2f}")

            if len(df_desglose_cruce) > 1:
                df_desglose_fmt = pd.DataFrame(
                    {
                        "Periodo": df_desglose_cruce["Periodo"],
                        "Registros": df_desglose_cruce["Registros"].map(lambda v: f"{int(v):,}"),
                        "Volumen facturado (m³)": df_desglose_cruce["Volumen_m3"].map(
                            lambda v: f"{float(v):,.2f}"
                        ),
                        "Importe Serv. Periodo ($)": df_desglose_cruce["Importe_$"].map(
                            lambda v: f"${float(v):,.2f}"
                        ),
                    }
                )
                st.dataframe(df_desglose_fmt, use_container_width=True, hide_index=True)

            st.caption(
                f"Campos tomados CSV 1: {', '.join(cols1)}  |  "
                f"Campos tomados CSV 2: {', '.join(cols2)}"
            )

            if cols_faltantes:
                st.warning(
                    f"Campos del esquema no encontrados en ninguno de los dos CSV ({len(cols_faltantes)}): "
                    + ", ".join(f"`{c}`" for c in cols_faltantes)
                )
            else:
                st.success(
                    f"Todos los {len(PERIODOS_ESQUEMA_CAMPOS)} campos de `Periodos_facturacion` fueron cubiertos entre ambos CSV."
                )

            with st.expander("Ver vista previa de datos cruzados (primeras 20 filas)", expanded=True):
                st.dataframe(df_cruce.head(20), use_container_width=True, height=280)

            prog_subida_per = st.progress(0.0)
            estado_subida_per = st.empty()

            if st.button(
                "🚀 Subir Periodos de Facturación a PostgreSQL",
                type="primary",
                use_container_width=True,
                key="btn_subir_periodos_pg",
            ):
                try:
                    subir_periodos_a_postgres(
                        df_preparado=df_cruce,
                        modo_escritura=modo_escritura,
                        periodos_archivo=periodos_detectados,
                        tam_lote=int(tam_lote_per),
                        progreso_bar=prog_subida_per,
                        estado_txt=estado_subida_per,
                        consola_slot=consola_periodos_slot,
                    )
                    st.success(
                        f'Proceso finalizado correctamente en "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}".'
                    )
                    st.rerun()
                except Exception as exc:
                    log_consola(f"Error al subir Periodos_facturacion: {exc}", "WARN")
                    st.error(f"Error durante la carga a PostgreSQL: {exc}")

    # ==========================================================================
    # Bloque inferior del tablero: Tabla por periodo y Gráfico de líneas y puntos
    # ==========================================================================
    st.divider()
    st.subheader("Registros y valores por periodo en base de datos")

    if df_resumen_periodos.empty:
        st.info("Aún no hay datos por periodo para mostrar en la tabla o el gráfico de líneas.")
    else:
        metrica_linea = st.selectbox(
            "Indicador para el gráfico de líneas y puntos por periodo",
            options=["Registros", "Volumen_m3", "Importe_$"],
            index=0,
            key="metrica_linea_periodos",
        )

        col_graf, col_tab = st.columns([1.4, 1], gap="medium")
        with col_graf:
            with st.container(border=True):
                st.caption(f"Gráfico de líneas y puntos — {metrica_linea} por Periodo")
                valores_y = df_resumen_periodos[metrica_linea].astype(float)
                periodos_x = df_resumen_periodos["Periodo"].astype(str).tolist()

                y_min = float(valores_y.min())
                y_max = float(valores_y.max())
                rango_y = y_max - y_min
                if rango_y > 0:
                    margen = rango_y * 0.20
                    y_domain = [max(0.0, y_min - margen), y_max + margen]
                else:
                    margen = max(abs(y_min) * 0.02, 1.0)
                    y_domain = [max(0.0, y_min - margen), y_max + margen]

                if metrica_linea == "Importe_$":
                    formato_eje = "$,.0f"
                elif metrica_linea == "Volumen_m3":
                    formato_eje = ",.2f"
                else:
                    formato_eje = ",.0f"

                df_plot = pd.DataFrame(
                    {
                        "Periodo": periodos_x,
                        "Valor": valores_y.to_numpy(),
                    }
                )

                base = alt.Chart(df_plot).encode(
                    x=alt.X("Periodo:N", sort=periodos_x, title=None),
                    y=alt.Y(
                        "Valor:Q",
                        title=None,
                        scale=alt.Scale(domain=y_domain, zero=False),
                        axis=alt.Axis(format=formato_eje),
                    ),
                    tooltip=[
                        alt.Tooltip("Periodo:N", title="Periodo"),
                        alt.Tooltip("Valor:Q", title=metrica_linea, format=formato_eje),
                    ],
                )
                chart_lp = (
                    base.mark_line(color="#0077b6", strokeWidth=3)
                    + base.mark_point(
                        color="#005b96",
                        fill="#005b96",
                        stroke="#ffffff",
                        strokeWidth=1.5,
                        size=65,
                    )
                ).properties(height=300)

                st.altair_chart(chart_lp, use_container_width=True)

        with col_tab:
            with st.container(border=True):
                st.caption("Tabla resumen por Periodo")
                df_tabla_fmt = pd.DataFrame(
                    {
                        "Periodo": df_resumen_periodos["Periodo"],
                        "Registros": df_resumen_periodos["Registros"].map(
                            lambda v: f"{int(v):,}"
                        ),
                        "Volumen_m3": df_resumen_periodos["Volumen_m3"].map(
                            lambda v: f"{float(v):,.2f}"
                        ),
                        "Importe_$": df_resumen_periodos["Importe_$"].map(
                            lambda v: f"${int(v):,}"
                        ),
                    }
                )
                st.dataframe(
                    df_tabla_fmt,
                    use_container_width=True,
                    height=300,
                    hide_index=True,
                )


# ==============================================================================
# SECCIÓN 6E: Pestaña "Balance Hídrico" desde "Usuarios"."Periodos_facturacion"
# ==============================================================================
def _wb_metering_error(orig_vol: float, error: float) -> float:
    return orig_vol / (1.0 + error)


def _wb_validate_consumption_series(
    diferencia: pd.Series,
    nivel_categoria: pd.Series,
) -> pd.Series:
    consumo = pd.to_numeric(diferencia, errors="coerce")
    cats = nivel_categoria.fillna("").astype(str).str.strip()

    max_por_cat = cats.map(lambda c: WB_VALID_RANGES.get(c, (None, None))[1])
    max_num = pd.to_numeric(max_por_cat, errors="coerce")

    es_valido = (
        consumo.notna()
        & (consumo >= 0)
        & ~((consumo > 0) & (consumo < 1))
        & max_num.notna()
        & (consumo <= max_num)
    )
    return consumo.where(es_valido, np.nan)


def _wb_extraer_uso_serie(df: pd.DataFrame) -> pd.Series:
    if "Uso" in df.columns:
        return df["Uso"].fillna("").astype(str).str.strip()
    cat = df.get("Categoría", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    tar = df.get("Tarifa", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    base = cat.where(cat != "", tar)
    return base.str.replace(r"\([^)]*\)", "", regex=True).str.strip()


def _wb_extraer_nivel_serie(df: pd.DataFrame) -> pd.Series:
    if "Nivel" in df.columns:
        return df["Nivel"].fillna("").astype(str).str.strip()
    tar = df.get("Tarifa", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    return tar.str.replace(r"\([^)]*\)", "", regex=True).str.strip()


def _wb_parse_ids_csv(raw_bytes: bytes, col_id: str) -> set[str]:
    sep, encoding = _detectar_separador_y_encoding_csv(raw_bytes)
    df_ids = pd.read_csv(
        io.BytesIO(raw_bytes),
        sep=sep,
        encoding=encoding,
        dtype=str,
        keep_default_na=False,
        low_memory=False,
    )
    mapa = {_normalizar_nombre_col(c): c for c in df_ids.columns}
    col_real = mapa.get(_normalizar_nombre_col(col_id))
    if col_real is None:
        raise ValueError(f"El listado CSV debe incluir un encabezado llamado '{col_id}'.")
    vals = {v.strip() for v in df_ids[col_real].astype(str).tolist() if v.strip()}
    if not vals:
        raise ValueError("El listado CSV no contiene identificadores válidos.")
    return vals


@st.cache_data(ttl=120, show_spinner=False)
def _wb_obtener_opciones_filtro_bd(
    periodos_clave: tuple[str, ...],
    refresh_token: int = 0,
) -> dict[str, list[str]]:
    _ = refresh_token
    if not periodos_clave:
        return {"Medidor marca": [], "Colonia": [], "Uso": [], "Nivel": []}

    engine = get_engine()
    query = text(
        f"""
        SELECT DISTINCT
            NULLIF(BTRIM("Medidor marca"::text), '') AS medidor_marca,
            NULLIF(BTRIM("Colonia"::text), '') AS colonia,
            NULLIF(BTRIM("Categoría"::text), '') AS categoria,
            NULLIF(BTRIM(REGEXP_REPLACE(COALESCE("Tarifa", ''), '\\([^)]*\\)', '', 'g')), '') AS nivel
        FROM "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"
        WHERE "Periodo" = ANY(:periodos)
        LIMIT 250000;
        """
    )
    try:
        with engine.connect() as conn:
            df_opt = pd.read_sql(query, conn, params={"periodos": list(periodos_clave)})
    except Exception:
        return {"Medidor marca": [], "Colonia": [], "Uso": [], "Nivel": []}

    if df_opt.empty:
        return {"Medidor marca": [], "Colonia": [], "Uso": [], "Nivel": []}

    def _vals(col: str) -> list[str]:
        if col not in df_opt.columns:
            return []
        return sorted({str(v).strip() for v in df_opt[col].dropna().tolist() if str(v).strip()})

    return {
        "Medidor marca": _vals("medidor_marca"),
        "Colonia": _vals("colonia"),
        "Uso": _vals("categoria"),
        "Nivel": _vals("nivel"),
    }


def _wb_analyse_period_df(
    dataframe: pd.DataFrame,
    avg_meter_error: float = WB_DEFAULT_METER_ERROR,
    avg_consumptions: dict[str, float] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    consumos_map = avg_consumptions or WB_DEFAULT_AVG_CONSUMPTIONS
    df = dataframe.copy()
    initial_len = len(df)

    tarifa_s = df.get("Tarifa", pd.Series("", index=df.index)).fillna("").astype(str)
    cat_s = df.get("Categoría", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()

    df["Nivel"] = tarifa_s.str.replace(r"\([^)]*\)", "", regex=True).str.strip()
    df["Nivel_categoria"] = (df["Nivel"] + " " + cat_s).str.strip()

    df = df[df["Nivel_categoria"] != "POZO PROPIO DESCARGAS Grandes consumidores"].copy()
    billing_period = (
        str(dataframe[CAMPO_PERIODO].iloc[0]).strip()
        if CAMPO_PERIODO in dataframe.columns and not dataframe.empty
        else "N/D"
    )
    if df.empty:
        empty_wb = pd.DataFrame(
            [
                {
                    "Periodo": billing_period,
                    "Usuarios totales": 0,
                    "Tomas totales": 0,
                    "Q_F_med": 0.0,
                    "Q_F_nomed": 0.0,
                    "Q_NF_med": 0.0,
                    "Q_NF_nomed": 0.0,
                    "Error_CF": 0.0,
                    "Error_med": 0.0,
                    "Total_wb": 0.0,
                    "Volumen_facturado": 0.0,
                    "Monto_facturado": 0.0,
                    "Monto_recaudado": 0.0,
                    "% de lectura": 0.0,
                    "Usuarios_cons_cero": 0,
                }
            ]
        )
        return empty_wb, pd.DataFrame()

    lec_act = pd.to_numeric(
        df.get("LectActual", df.get("Lec Actual", pd.Series(np.nan, index=df.index))),
        errors="coerce",
    )
    lec_ant = pd.to_numeric(
        df.get("LecAnterior", df.get("Lec Anterior", pd.Series(np.nan, index=df.index))),
        errors="coerce",
    )
    tecnica = df.get("Técnica de consumo", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()

    df["Diferencia_lecturas"] = np.where(
        (tecnica == "MEDIDO")
        & (lec_act >= lec_ant)
        & (lec_act > 0)
        & (lec_ant >= 0),
        lec_act - lec_ant,
        np.nan,
    )

    if "Caso29UniFactsMasUno" in df.columns:
        caso_num = pd.to_numeric(df["Caso29UniFactsMasUno"], errors="coerce")
        df["Numero_tomas"] = np.where(caso_num > 1, caso_num, 1.0)
        df["Numero_tomas"] = pd.to_numeric(df["Numero_tomas"], errors="coerce").fillna(1.0).astype(int)
    elif "Numero_tomas" not in df.columns:
        df["Numero_tomas"] = 1

    df["Consumo Medido"] = _wb_validate_consumption_series(
        df["Diferencia_lecturas"], df["Nivel_categoria"]
    )

    vol_fact = pd.to_numeric(
        df.get("Volumen facturado", pd.Series(0.0, index=df.index))
        .astype(str)
        .str.replace(",", "", regex=False),
        errors="coerce",
    ).fillna(0.0)
    importe = pd.to_numeric(
        df.get("Importe Serv. Periodo", pd.Series(0.0, index=df.index))
        .astype(str)
        .str.replace(",", "", regex=False),
        errors="coerce",
    ).fillna(0.0)
    estatus1 = df.get("Estatus1", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    categoria = df.get("Categoría", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()

    df["Consumo fact_calc"] = np.where(
        df["Consumo Medido"].notna(),
        df["Consumo Medido"],
        np.where(
            df["Nivel_categoria"] == "DOMESTICO RURAL",
            30.0,
            np.where(vol_fact > 10.0, vol_fact, 10.0),
        )
        * df["Numero_tomas"],
    )

    consumo_cat = df["Nivel_categoria"].map(consumos_map)
    consumo_niv = df["Nivel"].map(consumos_map)

    df["Consumo Determinado"] = np.where(
        df["Consumo Medido"].notna(),
        df["Consumo Medido"],
        np.where(
            categoria != "Grandes consumidores",
            consumo_cat * df["Numero_tomas"],
            np.where(
                df["Numero_tomas"] > 1,
                consumo_niv * df["Numero_tomas"],
                consumo_cat,
            ),
        ),
    )
    df["Consumo Determinado"] = pd.to_numeric(df["Consumo Determinado"], errors="coerce").round(2)

    cons_det_num = pd.to_numeric(df["Consumo Determinado"], errors="coerce")
    cons_fact_num = pd.to_numeric(df["Consumo fact_calc"], errors="coerce")
    med_notna = df["Consumo Medido"].notna()

    df["Q_F_med"] = np.where((importe > 0) & med_notna, cons_det_num, np.nan)
    df["Q_NF_med"] = np.where((importe == 0) & med_notna, cons_det_num, np.nan)
    df["Q_F_nomed"] = np.where(
        (importe > 0) & (~med_notna),
        np.where(cons_fact_num >= cons_det_num, cons_det_num, cons_fact_num),
        np.nan,
    )
    df["Q_NF_nomed"] = np.where(
        (importe == 0) & (~med_notna),
        np.where(cons_fact_num >= cons_det_num, cons_det_num, cons_fact_num),
        np.nan,
    )
    df["Error_CF"] = np.where(
        cons_fact_num < cons_det_num,
        cons_det_num - cons_fact_num,
        np.nan,
    )

    total_users = len(df)
    total_ws_conn = int(df["Numero_tomas"].sum())
    _ = initial_len - total_users
    successful_reads = int(med_notna.sum())
    zero_consumptions = int((df["Consumo Medido"] == 0).sum())
    reading_efficiency = round((successful_reads / total_users * 100.0), 2) if total_users else 0.0

    qf_med = float(pd.to_numeric(df["Q_F_med"], errors="coerce").sum())
    qf_nomed = float(pd.to_numeric(df["Q_F_nomed"], errors="coerce").sum())
    qnf_med = float(pd.to_numeric(df["Q_NF_med"], errors="coerce").sum())
    qnf_nomed = float(pd.to_numeric(df["Q_NF_nomed"], errors="coerce").sum())
    error_cf = float(pd.to_numeric(df["Error_CF"], errors="coerce").sum())

    metered_eff_cons = float(pd.to_numeric(df["Consumo Medido"], errors="coerce").sum())
    adjustment_volume = _wb_metering_error(metered_eff_cons, avg_meter_error) - metered_eff_cons
    total_billed_amount = float(importe.sum())
    sum_revenue = float(importe.loc[estatus1 == "Pagada"].sum())
    total_billed_volume = float(cons_fact_num.sum())
    wb_sum = qf_med + qf_nomed + qnf_med + qnf_nomed + error_cf

    df_wb = pd.DataFrame(
        [
            {
                "Periodo": billing_period,
                "Usuarios totales": total_users,
                "Tomas totales": total_ws_conn,
                "Q_F_med": round(qf_med, 2),
                "Q_F_nomed": round(qf_nomed, 2),
                "Q_NF_med": round(qnf_med, 2),
                "Q_NF_nomed": round(qnf_nomed, 2),
                "Error_CF": round(error_cf, 2),
                "Error_med": round(adjustment_volume, 2),
                "Total_wb": round(wb_sum, 2),
                "Volumen_facturado": round(total_billed_volume, 2),
                "Monto_facturado": round(total_billed_amount, 2),
                "Monto_recaudado": round(sum_revenue, 2),
                "% de lectura": reading_efficiency,
                "Usuarios_cons_cero": zero_consumptions,
            }
        ]
    )

    df_med_pos = df[pd.to_numeric(df["Consumo Medido"], errors="coerce") > 0]
    grp_tot = df.groupby("Nivel_categoria").size().rename("Us_totales")
    if df_med_pos.empty:
        stats_table = grp_tot.reset_index()
        stats_table["Consumo_promedio"] = 0.0
        stats_table["Mediana"] = 0.0
        stats_table["Us_medidos"] = 0
        stats_table["% med_categoria"] = 0.0
    else:
        grp_med = (
            df_med_pos.groupby("Nivel_categoria")["Consumo Medido"]
            .agg(Consumo_promedio="mean", Mediana="median", Us_medidos="count")
            .reset_index()
        )
        stats_table = grp_tot.reset_index().merge(grp_med, on="Nivel_categoria", how="left")
        stats_table["Consumo_promedio"] = stats_table["Consumo_promedio"].fillna(0.0).round(2)
        stats_table["Mediana"] = stats_table["Mediana"].fillna(0.0).round(2)
        stats_table["Us_medidos"] = stats_table["Us_medidos"].fillna(0).astype(int)
        stats_table["% med_categoria"] = (
            stats_table["Us_medidos"] / stats_table["Us_totales"].replace(0, np.nan) * 100.0
        ).fillna(0.0).round(2)
        stats_table = stats_table.sort_values(by="Consumo_promedio", ascending=False).reset_index(drop=True)

    return df_wb, stats_table


def cargar_periodos_facturacion_bd(
    periodos: list[str],
    progreso_bar=None,
    estado_txt=None,
    consola_slot=None,
) -> pd.DataFrame:
    limpios = [str(p).strip() for p in periodos if str(p).strip()]
    if not limpios:
        return pd.DataFrame()

    t0 = time.perf_counter()
    engine = get_engine()
    query = text(
        f"""
        SELECT
            "Predio",
            "Medidor",
            "Medidor marca",
            "Colonia",
            "Estatus",
            "Situacion",
            "Periodo",
            "Estatus1",
            "Técnica de consumo",
            "LectActual",
            "LecAnterior",
            "Volumen facturado",
            "Caso29UniFactsMasUno",
            "Tarifa",
            "Categoría",
            "Importe Serv. Periodo"
        FROM "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"
        WHERE "Periodo" = ANY(:periodos);
        """
    )

    chunks: list[pd.DataFrame] = []
    total_filas = 0
    chunk_num = 0

    with engine.connect() as conn:
        stream_conn = conn.execution_options(stream_results=True)
        for chunk in pd.read_sql(
            query,
            stream_conn,
            params={"periodos": limpios},
            chunksize=50_000,
        ):
            chunk_num += 1
            chunks.append(chunk)
            total_filas += len(chunk)
            pct = min(0.55, 0.15 + 0.05 * chunk_num)
            _actualizar_progreso(
                progreso_bar,
                estado_txt,
                pct,
                f"Cargando registros desde PostgreSQL... ({total_filas:,} filas, lote {chunk_num})",
            )
            log_consola(
                f"Balance Hídrico: lote {chunk_num} recibido ({total_filas:,} filas acumuladas).",
                "BD",
            )
            _render_consola_en_slot(consola_slot)

    if not chunks:
        return pd.DataFrame()

    df = pd.concat(chunks, ignore_index=True)
    df[CAMPO_PERIODO] = df[CAMPO_PERIODO].fillna("").astype(str).str.strip()

    dt = time.perf_counter() - t0
    log_consola(
        f"Carga BD para Balance Hídrico lista en {dt:.2f}s ({len(df):,} filas).",
        "OK",
    )
    _render_consola_en_slot(consola_slot)
    return df


def render_pestana_balance_hidrico():
    _init_consola()
    st.subheader(f'Calculadora de Balance Hídrico — "{PERIODOS_SCHEMA}"."{PERIODOS_TABLE}"')

    refresh_token = int(st.session_state.get("periodos_resumen_refresh", 0))
    try:
        df_resumen_bd = obtener_resumen_periodos_bd(refresh_token=refresh_token)
    except Exception as exc:
        df_resumen_bd = pd.DataFrame(columns=["Periodo", "Registros", "Volumen_m3", "Importe_$"])
        st.warning(f"No se pudo consultar el catálogo de periodos en BD: {exc}")

    periodos_disponibles = (
        [p for p in df_resumen_bd["Periodo"].astype(str).tolist() if p and p != "Sin periodo"]
        if not df_resumen_bd.empty
        else []
    )

    if not periodos_disponibles:
        st.info(
            'No hay periodos cargados en "Usuarios"."Periodos_facturacion". '
            'Súbelos primero en la pestaña "Subir Periodos de Facturación".'
        )
        return

    if "wb_pg_consumptions" not in st.session_state:
        st.session_state.wb_pg_consumptions = deepcopy(WB_DEFAULT_AVG_CONSUMPTIONS)

    periodos_elegidos = st.multiselect(
        "Periodos a analizar",
        options=periodos_disponibles,
        default=[periodos_disponibles[-1]],
        key="ms_wb_periodos_bd",
    )

    opciones_filtro = _wb_obtener_opciones_filtro_bd(
        tuple(sorted(periodos_elegidos, key=_clave_orden_periodo)),
        refresh_token=refresh_token,
    )

    aplicar_filtros = False
    sel_marca: list[str] = []
    sel_colonia: list[str] = []
    sel_uso: list[str] = []
    sel_nivel: list[str] = []
    filtrar_listado = False
    col_id_listado = "Predio"
    ids_listado: set[str] | None = None
    error_listado = ""

    with st.expander("Filtros opcionales de cálculo", expanded=True):
        aplicar_filtros = st.checkbox(
            "Aplicar filtros al cálculo",
            value=False,
            key="chk_wb_aplicar_filtros",
        )
        st.caption(
            "Vacío = todos. Dentro de cada campo se acepta cualquiera de las selecciones; "
            "entre campos deben cumplirse todas las condiciones. Las mismas condiciones se aplican a cada período."
        )

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            sel_marca = st.multiselect(
                "Medidor marca",
                options=opciones_filtro["Medidor marca"],
                placeholder="Todos",
                disabled=not aplicar_filtros,
                key="ms_wb_marca",
            )
        with c2:
            sel_colonia = st.multiselect(
                "Colonia",
                options=opciones_filtro["Colonia"],
                placeholder="Todos",
                disabled=not aplicar_filtros,
                key="ms_wb_colonia",
            )
        with c3:
            sel_uso = st.multiselect(
                "Uso",
                options=opciones_filtro["Uso"],
                placeholder="Todos",
                disabled=not aplicar_filtros,
                key="ms_wb_uso",
            )
        with c4:
            sel_nivel = st.multiselect(
                "Nivel",
                options=opciones_filtro["Nivel"],
                placeholder="Todos",
                disabled=not aplicar_filtros,
                key="ms_wb_nivel",
            )

        st.divider()

        filtrar_listado = st.checkbox(
            "Filtrar también por un listado de cuentas o medidores",
            value=False,
            key="chk_wb_filtrar_listado",
        )
        if filtrar_listado:
            col_id_listado = st.selectbox(
                "Identificador para comparar",
                options=["Predio", "Medidor"],
                key="sb_wb_id_col",
            )
            archivo_ids = st.file_uploader(
                "Listado CSV con encabezado Predio o Medidor",
                type=["csv"],
                key="up_wb_ids_csv",
            )
            st.caption(
                "Comparación exacta como texto: conserva ceros iniciales. "
                "Si la columna existe en el registro, se compara directamente."
            )
            if archivo_ids is not None:
                try:
                    ids_listado = _wb_parse_ids_csv(archivo_ids.getvalue(), col_id_listado)
                except Exception as exc:
                    error_listado = str(exc)
            else:
                error_listado = "Cargue el listado o desactive esta opción."

    with st.expander("Parámetros de cálculo (consumos promedio y error de medidor)", expanded=False):
        avg_meter_error_pct = st.number_input(
            "Error promedio del medidor (%)",
            value=float(WB_DEFAULT_METER_ERROR * 100.0),
            step=0.5,
            format="%.2f",
            key="num_wb_meter_error_pct",
        )
        df_cons_init = pd.DataFrame(
            list(st.session_state.wb_pg_consumptions.items()),
            columns=["Tipo de usuario", "Consumo promedio"],
        )
        df_cons_edit = st.data_editor(
            df_cons_init,
            hide_index=True,
            use_container_width=True,
            num_rows="dynamic",
            height=220,
            key="editor_wb_consumptions_pg",
        )
        if st.button("Guardar consumos promedio", key="btn_guardar_cons_wb"):
            nuevo_map: dict[str, float] = {}
            for row in df_cons_edit.itertuples(index=False):
                nombre = str(getattr(row, "_0", "") or "").strip()
                val = pd.to_numeric(getattr(row, "_1", np.nan), errors="coerce")
                if nombre and pd.notna(val) and float(val) >= 0:
                    nuevo_map[nombre] = float(val)
            if nuevo_map:
                st.session_state.wb_pg_consumptions = nuevo_map
                st.success(f"Se guardaron {len(nuevo_map)} categorías en sesión.")

    if error_listado:
        st.info(error_listado)

    col_btn, col_prog = st.columns([1, 3.2], vertical_alignment="center")
    with col_btn:
        calcular_click = st.button(
            "▶ Calculadora",
            type="primary",
            use_container_width=True,
            disabled=(len(periodos_elegidos) == 0) or bool(error_listado),
            key="btn_calcular_wb_bd",
        )
    with col_prog:
        estado_wb = st.empty()
        prog_wb = st.progress(0.0)

    consola_wb_slot = None
    with st.expander("Consola de registros", expanded=False):
        consola_wb_slot = st.empty()
        _render_consola_en_slot(consola_wb_slot)

    if calcular_click:
        t0 = time.perf_counter()
        try:
            periodos_ordenados = sorted(periodos_elegidos, key=_clave_orden_periodo)
            total_p = len(periodos_ordenados)
            estado_wb.text(f"Periodos procesados: 0 de {total_p}")
            log_consola(
                f"Calculadora WB iniciada para {', '.join(periodos_ordenados)}...",
                "BD",
            )
            _render_consola_en_slot(consola_wb_slot)

            df_bd = cargar_periodos_facturacion_bd(
                periodos_ordenados,
                progreso_bar=prog_wb,
                estado_txt=estado_wb,
                consola_slot=consola_wb_slot,
            )
            if df_bd.empty:
                st.warning("No se encontraron filas en BD para los periodos seleccionados.")
                return

            conteos_originales = (
                df_bd.groupby(CAMPO_PERIODO).size().to_dict()
                if CAMPO_PERIODO in df_bd.columns
                else {}
            )

            filtros_resumen: list[str] = []
            if aplicar_filtros:
                mask = pd.Series(True, index=df_bd.index)
                if sel_marca:
                    s_m = df_bd["Medidor marca"].fillna("").astype(str).str.strip()
                    mask &= s_m.isin(sel_marca)
                    filtros_resumen.append(f"Medidor marca: {', '.join(sel_marca)}")
                if sel_colonia:
                    s_c = df_bd["Colonia"].fillna("").astype(str).str.strip()
                    mask &= s_c.isin(sel_colonia)
                    filtros_resumen.append(f"Colonia: {', '.join(sel_colonia)}")
                if sel_uso:
                    s_u = _wb_extraer_uso_serie(df_bd)
                    mask &= s_u.isin(sel_uso)
                    filtros_resumen.append(f"Uso: {', '.join(sel_uso)}")
                if sel_nivel:
                    s_n = _wb_extraer_nivel_serie(df_bd)
                    mask &= s_n.isin(sel_nivel)
                    filtros_resumen.append(f"Nivel: {', '.join(sel_nivel)}")
                if filtrar_listado and ids_listado:
                    s_id = df_bd[col_id_listado].fillna("").astype(str).str.strip()
                    mask &= s_id.isin(ids_listado)
                    filtros_resumen.append(f"{col_id_listado} en listado ({len(ids_listado):,})")
                df_bd = df_bd.loc[mask].copy()

            if df_bd.empty:
                st.warning("Ningún registro cumplió los filtros seleccionados.")
                return

            conteos_seleccionados = (
                df_bd.groupby(CAMPO_PERIODO).size().to_dict()
                if CAMPO_PERIODO in df_bd.columns
                else {}
            )

            filas_conteo_filtro = [
                {
                    "Periodo": per,
                    "Filas A originales": int(conteos_originales.get(per, 0)),
                    "Filas A seleccionadas": int(conteos_seleccionados.get(per, 0)),
                }
                for per in periodos_ordenados
            ]

            filas_wb = []
            stats_por_periodo = {}
            avg_err = float(avg_meter_error_pct) / 100.0
            cons_map = deepcopy(st.session_state.wb_pg_consumptions)

            for idx_p, per in enumerate(periodos_ordenados, start=1):
                sub_df = df_bd[df_bd[CAMPO_PERIODO] == per]
                if sub_df.empty:
                    continue
                estado_wb.text(f"Periodos procesados: {idx_p} de {total_p}")
                prog_wb.progress(min(1.0, 0.55 + 0.45 * (idx_p / max(total_p, 1))))
                df_wb_p, df_stats_p = _wb_analyse_period_df(
                    sub_df,
                    avg_meter_error=avg_err,
                    avg_consumptions=cons_map,
                )
                filas_wb.append(df_wb_p)
                if not df_stats_p.empty:
                    df_stats_p.insert(0, "Periodo", per)
                    stats_por_periodo[per] = df_stats_p

            df_wb_consolidado = pd.concat(filas_wb, ignore_index=True) if filas_wb else pd.DataFrame()
            df_stats_consolidado = (
                pd.concat(list(stats_por_periodo.values()), ignore_index=True)
                if stats_por_periodo
                else pd.DataFrame()
            )

            st.session_state["wb_pg_resultados"] = df_wb_consolidado
            st.session_state["wb_pg_stats"] = df_stats_consolidado
            st.session_state["wb_pg_params_usados"] = {
                "error_pct": float(avg_meter_error_pct),
                "consumptions": cons_map,
                "filtros_texto": " | ".join(filtros_resumen) if filtros_resumen else "Cálculo sin filtros",
                "filas_filtro": filas_conteo_filtro,
            }
            prog_wb.progress(1.0)
            estado_wb.text(f"Periodos procesados: {len(df_wb_consolidado)} de {total_p}")

            dt = time.perf_counter() - t0
            log_consola(
                f"Balance Hídrico calculado en {dt:.2f}s para {', '.join(periodos_ordenados)} "
                f"({len(df_bd):,} filas analizadas).",
                "OK",
            )
            _render_consola_en_slot(consola_wb_slot)
        except Exception as exc:
            log_consola(f"Error en Balance Hídrico: {exc}", "WARN")
            st.error(f"Error al calcular el Balance Hídrico: {exc}")
            return

    df_res = st.session_state.get("wb_pg_resultados")
    if not isinstance(df_res, pd.DataFrame) or df_res.empty:
        if not calcular_click:
            estado_wb.text("En espera del cálculo.")
        st.info("Los resultados aparecerán después de calcular.")
        return

    st.success(f"Cálculo completado: {len(df_res)} periodos.")

    col_t, col_dl = st.columns([4, 1], vertical_alignment="center")
    with col_t:
        st.markdown("### Resumen mensual")
    with col_dl:
        st.download_button(
            "⬇ Descargar CSV",
            data=df_res.to_csv(index=False).encode("utf-8-sig"),
            file_name="balance_hidrico_resumen.csv",
            mime="text/csv",
            use_container_width=True,
            key="btn_descargar_wb_csv",
        )

    df_res_fmt = df_res.copy()
    for col_m in ("Monto_facturado", "Monto_recaudado"):
        if col_m in df_res_fmt.columns:
            df_res_fmt[col_m] = pd.to_numeric(df_res_fmt[col_m], errors="coerce").map(
                lambda v: f"${v:,.2f}" if pd.notna(v) else "—"
            )
    if "% de lectura" in df_res_fmt.columns:
        df_res_fmt["% de lectura"] = pd.to_numeric(df_res_fmt["% de lectura"], errors="coerce").map(
            lambda v: f"{v:,.2f} %" if pd.notna(v) else "—"
        )

    st.dataframe(df_res_fmt, use_container_width=True, hide_index=True)
    st.caption("Una fila por periodo. Todas las columnas disponibles; desplázate horizontalmente para consultarlas.")

    params_usados = st.session_state.get("wb_pg_params_usados") or {}
    with st.expander("Parámetros utilizados", expanded=False):
        filas_filtro = params_usados.get("filas_filtro") or []
        if filas_filtro:
            st.markdown("#### Filtros aplicados")
            st.caption(params_usados.get("filtros_texto", "Cálculo sin filtros"))
            df_filas_filtro = pd.DataFrame(filas_filtro)
            st.dataframe(df_filas_filtro, use_container_width=True, hide_index=True)
        else:
            st.caption(params_usados.get("filtros_texto", "Cálculo sin filtros"))

        st.markdown(f"**Error promedio del medidor:** {float(params_usados.get('error_pct', -11.0)):.2f} %")
        cons_dict = params_usados.get("consumptions") or WB_DEFAULT_AVG_CONSUMPTIONS
        df_params = pd.DataFrame(
            list(cons_dict.items()),
            columns=["Tipo de usuario", "Consumo promedio"],
        )
        st.dataframe(df_params, use_container_width=True, hide_index=True, height=280)

    df_stats = st.session_state.get("wb_pg_stats")
    if isinstance(df_stats, pd.DataFrame) and not df_stats.empty:
        with st.expander("Estadísticas por Nivel_categoria y periodo", expanded=False):
            st.dataframe(df_stats, use_container_width=True, hide_index=True)


# ==============================================================================
# SECCIÓN 7: Tarjetas KPI, mapa Pydeck seleccionable y consola a la derecha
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
        st.caption("🖥 CONSOLA DE REGISTROS")
        consola_slot = st.empty()
        _render_consola_en_slot(consola_slot)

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
            _render_consola_en_slot(consola_slot)
            sincronizar_sector_hidr_en_tabla(df_base, consola_slot=consola_slot)

        if btn_limpiar_frag:
            ahora = datetime.now(TZ_CDMX).strftime("%d/%m/%Y %H:%M:%S")
            st.session_state.consola_logs = [
                {"hora": ahora, "nivel": "INFO", "mensaje": "Consola limpiada."}
            ]
            _render_consola_en_slot(consola_slot)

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

tab_padron, tab_periodos, tab_wb, tab_mapa = st.tabs(
    [
        "📤 Subir Padrón a PostgreSQL",
        "📊 Subir Periodos de Facturación",
        "⚖️ Balance Hídrico",
        "🗺️ Mapa y Sectores",
    ]
)

with tab_padron:
    render_pestana_subir_padron()

with tab_periodos:
    render_pestana_periodos_facturacion()

with tab_wb:
    render_pestana_balance_hidrico()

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
