# ==============================================================================
# SECCIÓN 1: Imports, configuración de página (tema claro y favicon), CSS y caché
# Sirve para inicializar dependencias, configurar el favicon y ancho completo,
# aplicar el tema claro institucional con tarjetas KPI visuales y preparar caché.
# ==============================================================================
import gzip
import json
import pickle
from pathlib import Path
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
# SECCIÓN 7: Tarjetas KPI visuales, selector de capas y visor Pydeck sin color
# Sirve para mostrar los indicadores visuales, controlar mapa base y capas con
# botón de capas apiladas, dibujar sectores sin relleno de color y puntos en
# Pydeck, y listar/exportar clientes sin sector.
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


def _df_a_records_ligeros(df: pd.DataFrame) -> list[dict]:
    return df[["cliente", "predio_viv", "sector", "lon", "lat"]].to_dict(orient="records")


@st.fragment
def render_visor_interactivo(
    df_base: pd.DataFrame,
    sectores_data: list[dict],
    total_bd: int,
):
    c_filtro, c_slider, c_capas_btn = st.columns([4, 2, 1], vertical_alignment="center")

    with c_filtro:
        busqueda = st.text_input(
            "Buscar por cliente o predio_viv",
            placeholder="Buscar cliente o predio_viv...",
            label_visibility="collapsed",
        ).strip()

    with c_slider:
        radio_punto = st.slider(
            "Radio (m)",
            min_value=2,
            max_value=25,
            value=5,
            label_visibility="collapsed",
        )

    with c_capas_btn:
        with st.popover("🗂️ Capas", use_container_width=True):
            estilo_mapa = st.radio(
                "Mapa base",
                options=["Mapa Claro", "Mapa Negro"],
                index=0,
            )
            st.divider()
            mostrar_sectores = st.checkbox("Sectores hidráulicos (contorno)", value=True)
            mostrar_con_sector = st.checkbox("Usuarios con sector", value=True)
            mostrar_sin_sector = st.checkbox("Usuarios sin sector", value=True)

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

    df_con_sector = df_filtrado[df_filtrado["sector"] != "Sin sector"] if mostrar_con_sector else df_filtrado.iloc[0:0]
    df_sin_sector = df_filtrado[df_filtrado["sector"] == "Sin sector"] if mostrar_sin_sector else df_filtrado.iloc[0:0]

    puntos_visibles_total = len(df_con_sector) + len(df_sin_sector)
    sin_sector_global = int((df_base["sector"] == "Sin sector").sum()) if not df_base.empty else 0
    poligonos_visibles_count = len(poligonos_visibles) if mostrar_sectores else 0

    _render_kpi_cards(
        total_bd=total_bd,
        puntos_visibles_total=puntos_visibles_total,
        poligonos_visibles_count=poligonos_visibles_count,
        sin_sector_global=sin_sector_global,
    )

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

    es_mapa_negro = estilo_mapa == "Mapa Negro"
    map_style_url = (
        "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json"
        if es_mapa_negro
        else "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"
    )

    color_borde_sector = [0, 229, 255, 220] if es_mapa_negro else [0, 119, 182, 220]
    color_borde_punto = [255, 255, 255, 200] if es_mapa_negro else [15, 23, 42, 160]

    layers = []

    if mostrar_sectores and poligonos_visibles:
        capa_sectores = pdk.Layer(
            "PolygonLayer",
            data=poligonos_visibles,
            get_polygon="polygon",
            get_line_color=color_borde_sector,
            line_width_min_pixels=1.5,
            stroked=True,
            filled=False,
            extruded=False,
            pickable=True,
            auto_highlight=True,
            highlight_color=[195, 0, 255, 85],
        )
        layers.append(capa_sectores)

    if mostrar_con_sector and not df_con_sector.empty:
        capa_con_sector = pdk.Layer(
            "ScatterplotLayer",
            data=_df_a_records_ligeros(df_con_sector),
            get_position=["lon", "lat"],
            get_fill_color=[0, 200, 100, 190] if not es_mapa_negro else [0, 255, 136, 185],
            get_line_color=color_borde_punto,
            get_radius=radio_punto,
            radius_min_pixels=2,
            radius_max_pixels=14,
            pickable=True,
            auto_highlight=True,
            highlight_color=[255, 215, 0, 255],
        )
        layers.append(capa_con_sector)

    if mostrar_sin_sector and not df_sin_sector.empty:
        capa_sin_sector = pdk.Layer(
            "ScatterplotLayer",
            data=_df_a_records_ligeros(df_sin_sector),
            get_position=["lon", "lat"],
            get_fill_color=[225, 29, 72, 230],
            get_line_color=[255, 255, 255, 230],
            get_radius=radio_punto + 1,
            radius_min_pixels=3,
            radius_max_pixels=16,
            pickable=True,
            auto_highlight=True,
            highlight_color=[255, 215, 0, 255],
        )
        layers.append(capa_sin_sector)

    tooltip = {
        "html": (
            "<div style='font-family: Segoe UI, sans-serif; padding: 6px;'>"
            "<b style='color: #00d4ff;'>sector:</b> {sector}<br/>"
            "<b style='color: #00ff88;'>cliente:</b> {cliente}<br/>"
            "<b style='color: #ffd700;'>predio_viv:</b> {predio_viv}"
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
# SECCIÓN 8: Encabezado con Logo MIAA, Sidebar, ejecución y renderizado principal
# Sirve para mostrar el logotipo institucional de MIAA, gestionar los controles
# laterales (volumen de consulta, sincronizar sector_hidr en PostgreSQL y recargar)
# y dibujar el visor interactivo.
# ==============================================================================
col_logo, col_titulo = st.columns([1, 6], vertical_alignment="center")
with col_logo:
    st.image(LOGO_MIAA_URL, width=150)
with col_titulo:
    st.title("Mapa de Usuarios y Sectores — MIAA")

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
