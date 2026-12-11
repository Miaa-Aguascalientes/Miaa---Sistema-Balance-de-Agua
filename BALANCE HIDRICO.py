# ==============================================================================
# SECCIÓN 1: Imports, configuración de página (tema claro y favicon), CSS y caché
# Sirve para inicializar dependencias, configurar favicon y ancho completo, aplicar
# el diseño claro tipo MIAA y preparar .cache_miaa.
# ==============================================================================
import gzip
import hashlib
import json
import pickle
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import folium
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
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
    </style>
    """,
    unsafe_allow_html=True,
)

CACHE_DIR = Path(".cache_miaa")
CACHE_DIR.mkdir(exist_ok=True)


# ==============================================================================
# SECCIÓN 2: Limpieza de nombres de sector, paleta de colores y conexión BD
# Sirve para validar/limpiar nombres de sector, asignar un color distinto a cada
# sector y mantener un pool de conexión reutilizable hacia PostgreSQL.
# ==============================================================================
PALETA_SECTORES = [
    "#38bdf8", "#34d399", "#fbbf24", "#f472b6", "#a78bfa",
    "#fb923c", "#2dd4bf", "#60a5fa", "#a3e635", "#f87171",
    "#c084fc", "#4ade80", "#facc15", "#22d3ee", "#e879f9",
    "#818cf8", "#f97316", "#14b8a6", "#84cc16", "#ec4899",
]


def _limpiar_sector(val: object) -> str:
    if val is None:
        return "Sin sector"
    s = str(val).strip()
    if not s or s.lower() in {"none", "null", "nan", "sin sector"}:
        return "Sin sector"
    if s.startswith("(") or s.count(",") >= 3 or len(s) > 60:
        return "Sin sector"
    return s


def _color_por_sector(nombre_sector: str) -> str:
    digest = hashlib.md5(nombre_sector.encode("utf-8")).hexdigest()
    idx = int(digest, 16) % len(PALETA_SECTORES)
    return PALETA_SECTORES[idx]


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
# Sirve para extraer los polígonos de sectores en EPSG:4326 y asignarles un
# color distinto para su visualización en el mapa.
# ==============================================================================
@st.cache_data(ttl=86400, persist="disk", show_spinner="Cargando sectores hidráulicos...")
def cargar_sectores(forzar_bd: bool = False) -> list[dict]:
    cache_file = _ruta_cache_sectores()

    if cache_file.exists() and not forzar_bd:
        try:
            with gzip.open(cache_file, "rb") as f:
                data_cached = pickle.load(f)
            if isinstance(data_cached, list) and data_cached:
                for item in data_cached:
                    item["color"] = _color_por_sector(item["sector"])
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

        color_hex = _color_por_sector(nombre_sector)
        if geom_type == "Polygon":
            features.append({"sector": nombre_sector, "polygon": coords, "color": color_hex})
        elif geom_type == "MultiPolygon":
            for poly_coords in coords:
                features.append({"sector": nombre_sector, "polygon": poly_coords, "color": color_hex})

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
# SECCIÓN 7: Mapa interactivo con control interno de capas/mapa y sectores de color
# Sirve para construir el mapa con el panel flotante interno (radios de mapa base
# y checkboxes de capas), pintar cada sector de un color distinto, mostrar los
# puntos con/sin sector y listar/exportar los clientes sin sector.
# ==============================================================================
def _geojson_polygon_a_latlon(coords: list) -> list[list[list[float]]]:
    """Convierte coordenadas GeoJSON [lon, lat] a Folium [lat, lon] por anillo."""
    rings_latlon = []
    for ring in coords:
        rings_latlon.append([[float(pt[1]), float(pt[0])] for pt in ring if len(pt) >= 2])
    return rings_latlon


def _construir_html_mapa_con_controles(
    df_con_sector: pd.DataFrame,
    df_sin_sector: pd.DataFrame,
    poligonos_visibles: list[dict],
    lat_centro: float,
    lon_centro: float,
    zoom_nivel: int,
    max_puntos_render: int = 45_000,
) -> str:
    m = folium.Map(
        location=[lat_centro, lon_centro],
        zoom_start=zoom_nivel,
        tiles=None,
        control_scale=True,
    )

    tile_osm = folium.TileLayer(
        tiles="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr="OpenStreetMap",
        name="OpenStreetMap",
        overlay=False,
        control=False,
        show=True,
    )
    tile_dark = folium.TileLayer(
        tiles="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        attr="CARTO",
        name="Modo Oscuro (CARTO)",
        overlay=False,
        control=False,
        show=False,
    )
    tile_sat = folium.TileLayer(
        tiles="https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
        attr="Google Satellite",
        name="Satélite con Calles",
        overlay=False,
        control=False,
        show=False,
    )
    tile_light = folium.TileLayer(
        tiles="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
        attr="CARTO Light",
        name="Vista Clara",
        overlay=False,
        control=False,
        show=False,
    )

    tile_osm.add_to(m)
    tile_dark.add_to(m)
    tile_sat.add_to(m)
    tile_light.add_to(m)

    fg_sectores = folium.FeatureGroup(name="Polígonos Sectores (sectores_hidr)", show=True)
    for item in poligonos_visibles:
        color_fill = item.get("color") or _color_por_sector(item["sector"])
        rings = _geojson_polygon_a_latlon(item["polygon"])
        if not rings or not rings[0]:
            continue
        folium.Polygon(
            locations=rings,
            color="#1e293b",
            weight=1.6,
            opacity=0.85,
            fill=True,
            fill_color=color_fill,
            fill_opacity=0.45,
            tooltip=f"Sector: {item['sector']}",
        ).add_to(fg_sectores)
    fg_sectores.add_to(m)

    fg_con = folium.FeatureGroup(name="Usuarios con sector", show=True)
    if not df_con_sector.empty:
        sub_con = df_con_sector.head(max_puntos_render)
        for row in sub_con.itertuples(index=False):
            folium.CircleMarker(
                location=[float(row.lat), float(row.lon)],
                radius=4,
                color="#065f46",
                weight=1,
                fill=True,
                fill_color="#10b981",
                fill_opacity=0.85,
                tooltip=f"sector: {row.sector} | cliente: {row.cliente} | predio_viv: {row.predio_viv}",
            ).add_to(fg_con)
    fg_con.add_to(m)

    fg_sin = folium.FeatureGroup(name="Usuarios sin sector", show=True)
    if not df_sin_sector.empty:
        sub_sin = df_sin_sector.head(max_puntos_render)
        for row in sub_sin.itertuples(index=False):
            folium.CircleMarker(
                location=[float(row.lat), float(row.lon)],
                radius=5,
                color="#ffffff",
                weight=1.2,
                fill=True,
                fill_color="#e11d48",
                fill_opacity=0.95,
                tooltip=f"sector: {row.sector} | cliente: {row.cliente} | predio_viv: {row.predio_viv}",
            ).add_to(fg_sin)
    fg_sin.add_to(m)

    map_var = m.get_name()
    fg_sec_var = fg_sectores.get_name()
    fg_con_var = fg_con.get_name()
    fg_sin_var = fg_sin.get_name()
    t_osm_var = tile_osm.get_name()
    t_dark_var = tile_dark.get_name()
    t_sat_var = tile_sat.get_name()
    t_light_var = tile_light.get_name()

    panel_html = f"""
    <div id="miaa-layer-control" style="
        position: fixed;
        top: 64px;
        left: 14px;
        z-index: 9999;
        background: rgba(255, 255, 255, 0.96);
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        padding: 8px 12px;
        box-shadow: 0 3px 10px rgba(15, 23, 42, 0.22);
        font-family: 'Segoe UI', sans-serif;
        font-size: 12px;
        color: #1e293b;
        min-width: 205px;
    ">
        <div style="font-weight: 700; margin-bottom: 4px; color: #0f172a;">Mapa Base</div>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="radio" name="miaa_basemap" value="osm" checked onchange="miaaSwitchBase(this.value)"> OpenStreetMap
        </label>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="radio" name="miaa_basemap" value="dark" onchange="miaaSwitchBase(this.value)"> Modo Oscuro (CARTO)
        </label>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="radio" name="miaa_basemap" value="sat" onchange="miaaSwitchBase(this.value)"> Satélite con Calles
        </label>
        <label style="display:block; margin-bottom:7px; cursor:pointer;">
            <input type="radio" name="miaa_basemap" value="light" onchange="miaaSwitchBase(this.value)"> Vista Clara
        </label>

        <div style="font-weight: 700; margin-bottom: 4px; border-top: 1px solid #e2e8f0; padding-top: 5px; color: #0f172a;">Capas</div>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="checkbox" checked onchange="miaaToggleLayer('sec', this.checked)"> Polígonos Sectores (sectores_hidr)
        </label>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="checkbox" checked onchange="miaaToggleLayer('con', this.checked)"> Usuarios con sector
        </label>
        <label style="display:block; margin-bottom:2px; cursor:pointer;">
            <input type="checkbox" checked onchange="miaaToggleLayer('sin', this.checked)"> Usuarios sin sector
        </label>
    </div>

    <script>
    function miaaSwitchBase(mode) {{
        var mapObj = {map_var};
        var bases = {{
            "osm": {t_osm_var},
            "dark": {t_dark_var},
            "sat": {t_sat_var},
            "light": {t_light_var}
        }};
        Object.keys(bases).forEach(function(k) {{
            if (mapObj.hasLayer(bases[k])) {{
                mapObj.removeLayer(bases[k]);
            }}
        }});
        if (bases[mode] && !mapObj.hasLayer(bases[mode])) {{
            bases[mode].addTo(mapObj);
        }}
    }}

    function miaaToggleLayer(layerKey, visible) {{
        var mapObj = {map_var};
        var groups = {{
            "sec": {fg_sec_var},
            "con": {fg_con_var},
            "sin": {fg_sin_var}
        }};
        var grp = groups[layerKey];
        if (!grp) return;
        if (visible) {{
            if (!mapObj.hasLayer(grp)) mapObj.addLayer(grp);
        }} else {{
            if (mapObj.hasLayer(grp)) mapObj.removeLayer(grp);
        }}
    }}
    </script>
    """
    m.get_root().html.add_child(folium.Element(panel_html))
    return m.get_root().render()


@st.fragment
def render_visor_interactivo(
    df_base: pd.DataFrame,
    sectores_data: list[dict],
    total_bd: int,
):
    c_busqueda, c_sector, c_max_pts = st.columns([3, 3, 2])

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

    with c_max_pts:
        max_pts_mapa = st.selectbox(
            "Máx. marcadores en mapa",
            options=[25_000, 50_000, 100_000],
            index=1,
            format_func=lambda v: f"Hasta {v:,} puntos",
            label_visibility="collapsed",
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

    df_con_sector = df_filtrado[df_filtrado["sector"] != "Sin sector"]
    df_sin_sector = df_filtrado[df_filtrado["sector"] == "Sin sector"]
    sin_sector_global = int((df_base["sector"] == "Sin sector").sum()) if not df_base.empty else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total en BD (usuarios_miaa)", f"{total_bd:,}")
    m2.metric("Total cargados", f"{len(df_base):,}")
    m3.metric("Polígonos de sector", f"{len(poligonos_visibles):,}")
    m4.metric("Sin sector", f"{sin_sector_global:,}")

    if not df_filtrado.empty:
        lat_centro = float(df_filtrado["lat"].mean())
        lon_centro = float(df_filtrado["lon"].mean())
        zoom_nivel = 15 if busqueda else (13 if sector_seleccionado != "Todos los sectores" else 12)
    else:
        lat_centro = 21.8853
        lon_centro = -102.2916
        zoom_nivel = 12

    html_mapa = _construir_html_mapa_con_controles(
        df_con_sector=df_con_sector,
        df_sin_sector=df_sin_sector,
        poligonos_visibles=poligonos_visibles,
        lat_centro=lat_centro,
        lon_centro=lon_centro,
        zoom_nivel=zoom_nivel,
        max_puntos_render=int(max_pts_mapa),
    )

    components.html(html_mapa, height=700, scrolling=False)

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
