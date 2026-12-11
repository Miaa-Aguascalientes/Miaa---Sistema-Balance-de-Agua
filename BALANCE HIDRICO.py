# ==============================================================================
# SECCIÓN 1: Imports, configuración de página (tema claro y favicon), CSS y caché
# Sirve para inicializar dependencias, configurar favicon y ancho completo, aplicar
# el diseño claro tipo MIAA y preparar la carpeta de caché en disco.
# ==============================================================================
import gzip
import json
import pickle
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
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
        background-color: #f4f6f9;
        color: #1e293b;
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    }
    section[data-testid="stSidebar"] {
        background-color: #ffffff;
        border-right: 1px solid #e2e8f0;
    }
    .miaa-header-bar {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 12px 20px;
        margin-bottom: 14px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }
    .miaa-header-title {
        font-size: 1.35rem;
        font-weight: 700;
        color: #0f172a;
        margin: 0;
    }
    .miaa-header-date {
        font-size: 0.82rem;
        color: #64748b;
    }
    div[data-testid="stMetric"] {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 12px 16px;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }
    div[data-testid="stMetricLabel"] {
        color: #475569 !important;
        font-size: 0.78rem !important;
        font-weight: 700 !important;
        text-transform: uppercase;
    }
    div[data-testid="stMetricValue"] {
        color: #0f172a !important;
        font-size: 1.55rem !important;
        font-weight: 700 !important;
    }
    /* Panel flotante superpuesto en la esquina superior izquierda del mapa */
    .mapa-overlay-anchor {
        position: relative;
        z-index: 20;
        height: 0px;
        overflow: visible;
    }
    .mapa-overlay-box {
        position: absolute;
        top: 52px;
        left: 14px;
        width: 270px;
        background: rgba(255, 255, 255, 0.96);
        border: 1px solid #cbd5e1;
        border-radius: 8px;
        padding: 10px 12px 6px 12px;
        box-shadow: 0 6px 18px rgba(15, 23, 42, 0.18);
        font-size: 0.82rem;
        color: #1e293b;
        pointer-events: auto;
    }
    .mapa-overlay-section {
        font-weight: 700;
        color: #0f172a;
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.02em;
        margin: 4px 0 4px 0;
        padding-bottom: 2px;
        border-bottom: 1px solid #e2e8f0;
    }
    .mapa-overlay-box div[data-testid="stRadio"] > label,
    .mapa-overlay-box div[data-testid="stCheckbox"] > label {
        font-size: 0.80rem !important;
        margin-bottom: 0.1rem !important;
    }
    .mapa-overlay-box div[data-testid="stRadio"] .st-c4,
    .mapa-overlay-box div[data-testid="stRadio"] > div {
        gap: 0.15rem !important;
    }
    .mapa-overlay-box div[data-testid="stCheckbox"] {
        min-height: 1.5rem !important;
        margin-bottom: 0.1rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

CACHE_DIR = Path(".cache_miaa")
CACHE_DIR.mkdir(exist_ok=True)


# ==============================================================================
# SECCIÓN 2: Limpieza de nombres de sector y conexión a PostgreSQL
# Sirve para validar/limpiar los nombres de sector (evitando tuplas o cadenas
# corruptas) y mantener un pool de conexión reutilizable hacia PostgreSQL.
# ==============================================================================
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
# SECCIÓN 6: Sincronización del campo sector_hidr en PostgreSQL
# Sirve para guardar en la columna "sector_hidr" de "Usuarios"."usuarios_miaa"
# el nombre del sector asignado a cada cliente cuando se pulsa sincronizar.
# ==============================================================================
def sincronizar_sector_hidr_en_tabla(df_con_sector: pd.DataFrame) -> int:
    """Inserta en "Usuarios"."usuarios_miaa"."sector_hidr" el sector asignado a cada cliente."""
    if df_con_sector.empty:
        return 0

    engine = get_engine()
    asignaciones = (
        df_con_sector[["cliente", "sector"]]
        .dropna(subset=["cliente"])
        .drop_duplicates(subset=["cliente"])
    )
    if asignaciones.empty:
        return 0

    records = [
        {"cliente": str(r.cliente).strip(), "sector": _limpiar_sector(r.sector)}
        for r in asignaciones.itertuples(index=False)
        if str(r.cliente).strip()
    ]
    if not records:
        return 0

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
            UPDATE "Usuarios"."usuarios_miaa"
            SET "sector_hidr" = :sector
            WHERE BTRIM(cliente::text) = :cliente;
            """
        )
        for i in range(0, len(records), 5000):
            res = conn.execute(stmt, records[i : i + 5000])
            total_actualizados += res.rowcount or 0

    return total_actualizados


# ==============================================================================
# SECCIÓN 7: Panel flotante dentro del mapa, capas y visor Pydeck
# Sirve para colocar el control flotante de Mapa Base y Capas del Mapa encima
# del lienzo del mapa, renderizar las capas seleccionadas, mostrar KPIs y
# listar/exportar los clientes sin sector.
# ==============================================================================
def _df_a_records_ligeros(df: pd.DataFrame) -> list[dict]:
    return df[["cliente", "predio_viv", "sector", "lon", "lat"]].to_dict(orient="records")


def _resolver_estilo_mapa(estilo_seleccionado: str) -> tuple[str | None, bool]:
    """Devuelve (map_style_url, es_oscuro) para pydeck."""
    if estilo_seleccionado == "Modo Oscuro (CARTO)":
        return "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json", True
    if estilo_seleccionado == "Vista Clara":
        return "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json", False
    if estilo_seleccionado == "Satélite con Calles":
        return "https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json", False
    return "https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json", False


@st.fragment
def render_visor_interactivo(
    df_base: pd.DataFrame,
    sectores_data: list[dict],
    total_bd: int,
):
    c_busqueda, c_sector, c_radio = st.columns([3, 3, 2])

    with c_busqueda:
        busqueda = st.text_input(
            "Buscar por cliente o predio_viv",
            placeholder="Buscar cliente o predio_viv...",
            label_visibility="collapsed",
        ).strip()

    sectores_disponibles = sorted(
        {_limpiar_sector(item["sector"]) for item in sectores_data}
        | {_limpiar_sector(x) for x in df_base["sector"].dropna().unique().tolist()}
    )

    with c_sector:
        sector_seleccionado = st.selectbox(
            "Filtrar por sector",
            options=["Todos los sectores"] + sectores_disponibles,
            index=0,
            label_visibility="collapsed",
        )

    with c_radio:
        radio_punto = st.slider(
            "Radio (m)",
            min_value=2,
            max_value=25,
            value=5,
            label_visibility="collapsed",
        )

    # Ancla flotante para ubicar los controles de Mapa Base y Capas dentro del mapa
    st.markdown('<div class="mapa-overlay-anchor"><div class="mapa-overlay-box">', unsafe_allow_html=True)
    st.markdown('<div class="mapa-overlay-section">Mapa Base</div>', unsafe_allow_html=True)
    estilo_mapa = st.radio(
        "Estilo de mapa base",
        options=[
            "OpenStreetMap",
            "Modo Oscuro (CARTO)",
            "Satélite con Calles",
            "Vista Clara",
        ],
        index=0,
        label_visibility="collapsed",
    )
    st.markdown('<div class="mapa-overlay-section">Capas del Mapa</div>', unsafe_allow_html=True)
    mostrar_sectores = st.checkbox("Polígonos Sectores (sectores_hidr)", value=True)
    mostrar_con_sector = st.checkbox("Usuarios con sector", value=True)
    mostrar_sin_sector = st.checkbox("Usuarios sin sector", value=True)
    st.markdown("</div></div>", unsafe_allow_html=True)

    if sector_seleccionado != "Todos los sectores":
        poligonos_visibles = [
            item for item in sectores_data if item["sector"] == sector_seleccionado
        ]
        df_sect = df_base[df_base["sector"] == sector_seleccionado]
    else:
        poligonos_visibles = sectores_data
        df_sect = df_base

    if busqueda:
        b_lower = busqueda.lower()
        mask = (
            df_sect["cliente"].str.lower().str.contains(b_lower, na=False, regex=False)
            | df_sect["predio_viv"].str.lower().str.contains(b_lower, na=False, regex=False)
        )
        df_filtrado = df_sect.loc[mask, ["cliente", "predio_viv", "sector", "lon", "lat"]]
    else:
        df_filtrado = df_sect[["cliente", "predio_viv", "sector", "lon", "lat"]]

    df_con_sector = (
        df_filtrado[df_filtrado["sector"] != "Sin sector"]
        if mostrar_con_sector
        else df_filtrado.iloc[0:0]
    )
    df_sin_sector = (
        df_filtrado[df_filtrado["sector"] == "Sin sector"]
        if mostrar_sin_sector
        else df_filtrado.iloc[0:0]
    )

    puntos_visibles_total = len(df_con_sector) + len(df_sin_sector)
    sin_sector_global = int((df_base["sector"] == "Sin sector").sum()) if not df_base.empty else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total en BD (usuarios_miaa)", f"{total_bd:,}")
    m2.metric("Puntos visibles en mapa", f"{puntos_visibles_total:,}")
    m3.metric("Polígonos de sector", f"{len(poligonos_visibles) if mostrar_sectores else 0:,}")
    m4.metric("Usuarios sin sector", f"{sin_sector_global:,}")

    if puntos_visibles_total == 0 and (not mostrar_sectores or not poligonos_visibles):
        st.warning("No hay capas o registros visibles con los filtros actuales.")
        return

    df_para_centro = pd.concat([df_con_sector, df_sin_sector], ignore_index=True)
    if not df_para_centro.empty:
        lat_centro = float(df_para_centro["lat"].mean())
        lon_centro = float(df_para_centro["lon"].mean())
        zoom_nivel = 15.0 if busqueda else (12.5 if (mostrar_sin_sector and not mostrar_con_sector) else 11.5)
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

    map_style_url, es_oscuro = _resolver_estilo_mapa(estilo_mapa)
    color_borde_sector = [0, 229, 255, 220] if es_oscuro else [15, 76, 129, 220]
    color_relleno_sector = [0, 212, 255, 35] if es_oscuro else [2, 132, 199, 32]
    color_borde_punto = [255, 255, 255, 210] if es_oscuro else [15, 23, 42, 170]

    layers = []

    if mostrar_sectores and poligonos_visibles:
        layers.append(
            pdk.Layer(
                "PolygonLayer",
                data=poligonos_visibles,
                get_polygon="polygon",
                get_fill_color=color_relleno_sector,
                get_line_color=color_borde_sector,
                line_width_min_pixels=1.8,
                stroked=True,
                filled=True,
                extruded=False,
                pickable=True,
                auto_highlight=True,
                highlight_color=[195, 0, 255, 85],
            )
        )

    if mostrar_con_sector and not df_con_sector.empty:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=_df_a_records_ligeros(df_con_sector),
                get_position=["lon", "lat"],
                get_fill_color=[0, 255, 136, 190] if es_oscuro else [16, 185, 129, 200],
                get_line_color=color_borde_punto,
                get_radius=radio_punto,
                radius_min_pixels=2,
                radius_max_pixels=14,
                pickable=True,
                auto_highlight=True,
                highlight_color=[255, 215, 0, 255],
            )
        )

    if mostrar_sin_sector and not df_sin_sector.empty:
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=_df_a_records_ligeros(df_sin_sector),
                get_position=["lon", "lat"],
                get_fill_color=[225, 29, 72, 235],
                get_line_color=[255, 255, 255, 235],
                get_radius=radio_punto + 1,
                radius_min_pixels=3,
                radius_max_pixels=16,
                pickable=True,
                auto_highlight=True,
                highlight_color=[255, 215, 0, 255],
            )
        )

    tooltip = {
        "html": (
            "<div style='font-family: Segoe UI, sans-serif; padding: 6px;'>"
            "<b style='color: #38bdf8;'>sector:</b> {sector}<br/>"
            "<b style='color: #34d399;'>cliente:</b> {cliente}<br/>"
            "<b style='color: #fbbf24;'>predio_viv:</b> {predio_viv}"
            "</div>"
        ),
        "style": {
            "backgroundColor": "#0f172a",
            "color": "#ffffff",
            "border": "1px solid #38bdf8",
            "borderRadius": "6px",
        },
    }

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=view_state,
        map_style=map_style_url,
        tooltip=tooltip,
    )

    st.pydeck_chart(deck, use_container_width=True, height=700)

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


# ==============================================================================
# SECCIÓN 8: Encabezado MIAA, Sidebar, ejecución y renderizado principal
# Sirve para mostrar el encabezado institucional con fecha actual, el logo de
# MIAA en la barra lateral, los controles de carga y sincronización, y el mapa.
# ==============================================================================
fecha_actual_mx = datetime.now(ZoneInfo("America/Mexico_City")).strftime("%d/%m/%Y")

st.markdown(
    f"""
    <div class="miaa-header-bar">
        <div class="miaa-header-title">Mapa de Usuarios y Sectores — MIAA</div>
        <div class="miaa-header-date">Actualizado al: {fecha_actual_mx}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

if "forzar_bd" not in st.session_state:
    st.session_state.forzar_bd = False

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

    btn_sincronizar = st.button("💾 Sincronizar sector_hidr en PostgreSQL", use_container_width=True)
    btn_recargar = st.button("🔄 Recargar desde PostgreSQL", use_container_width=True)

total_bd = obtener_total_usuarios_bd(forzar_bd=st.session_state.forzar_bd)
sectores_data = cargar_sectores(forzar_bd=st.session_state.forzar_bd)
df_usuarios = cargar_usuarios(
    limite=limites[opcion_carga],
    forzar_bd=st.session_state.forzar_bd,
    sectores_data=sectores_data,
)

if st.session_state.forzar_bd:
    st.session_state.forzar_bd = False

if btn_sincronizar:
    with st.spinner("Escribiendo sector en columna sector_hidr de usuarios_miaa..."):
        actualizados = sincronizar_sector_hidr_en_tabla(df_usuarios)
    st.success(f"Sincronización completada: {actualizados:,} registros actualizados en sector_hidr.")

if btn_recargar:
    st.session_state.forzar_bd = True
    st.cache_data.clear()
    st.rerun()

render_visor_interactivo(df_usuarios, sectores_data, total_bd)
