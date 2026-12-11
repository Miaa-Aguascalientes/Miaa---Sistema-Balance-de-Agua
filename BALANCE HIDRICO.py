import gzip
import json
import pickle
from pathlib import Path
import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
from shapely.geometry import Point, Polygon, shape
from shapely.strtree import STRtree
from sqlalchemy import create_engine, text

st.set_page_config(
    page_title="Mapa de Usuarios y Sectores — MIAA",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp {
        background-color: #050a10;
        color: #e0f2fe;
    }
    h1, h2, h3 {
        color: #00d4ff !important;
        font-family: 'Segoe UI', sans-serif;
    }
    div[data-testid="stMetricValue"] {
        color: #00ff88;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

CACHE_DIR = Path(".cache_miaa")
CACHE_DIR.mkdir(exist_ok=True)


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


def _ruta_cache_usuarios(limite: int | None) -> Path:
    sufijo = f"limit_{limite}" if limite else "all"
    return CACHE_DIR / f"usuarios_con_sector_{sufijo}.pkl.gz"


def _ruta_cache_sectores() -> Path:
    return CACHE_DIR / "sectores_hidr_4326.pkl.gz"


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
                ST_Force2D(
                    CASE
                        WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                        ELSE geom
                    END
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


def asignar_sectores_shapely(df: pd.DataFrame, sectores_data: list[dict]) -> pd.DataFrame:
    """Cruza espacialmente cada punto (lon, lat) con los polígonos de sectores_hidr en EPSG:4326."""
    if df.empty or not sectores_data:
        df["sector"] = "Sin sector"
        return df

    geoms = []
    nombres = []
    for item in sectores_data:
        try:
            poly = Polygon(item["polygon"][0]) if isinstance(item["polygon"][0][0][0], (int, float)) else shape(
                {"type": "Polygon", "coordinates": item["polygon"]}
            )
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty:
                geoms.append(poly)
                nombres.append(item["sector"])
        except Exception:
            continue

    if not geoms:
        df["sector"] = "Sin sector"
        return df

    tree = STRtree(geoms)
    lons = df["lon"].to_numpy(dtype=np.float64)
    lats = df["lat"].to_numpy(dtype=np.float64)
    asignados = ["Sin sector"] * len(df)

    for idx, (x, y) in enumerate(zip(lons, lats)):
        pt = Point(float(x), float(y))
        candidatos = tree.query(pt)
        for cand in candidatos:
            poly = geoms[cand] if isinstance(cand, (int, np.integer)) else cand
            if poly.covers(pt) or poly.intersects(pt):
                asignados[idx] = nombres[geoms.index(poly)] if not isinstance(cand, (int, np.integer)) else nombres[int(cand)]
                break

    df["sector"] = asignados
    return df


@st.cache_data(ttl=86400, persist="disk", show_spinner="Cargando usuarios y cruzando sectores...")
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

    df = asignar_sectores_shapely(df, sectores_data)

    try:
        with gzip.open(cache_file, "wb", compresslevel=3) as f:
            pickle.dump(df, f, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass

    return df


def guardar_sectores_en_postgres(df_con_sector: pd.DataFrame) -> int:
    """Escribe el sector calculado en la columna sector_hidr de usuarios_miaa por cliente."""
    if df_con_sector.empty:
        return 0

    engine = get_engine()
    validos = df_con_sector[df_con_sector["sector"] != "Sin sector"][["cliente", "sector"]].drop_duplicates(subset=["cliente"])
    if validos.empty:
        return 0

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                ALTER TABLE "Usuarios"."usuarios_miaa"
                ADD COLUMN IF NOT EXISTS "sector_hidr" TEXT;
                """
            )
        )

        # Actualización por lotes desde valores calculados
        records = [{"cliente": str(r.cliente), "sector": str(r.sector)} for r in validos.itertuples(index=False)]
        total = 0
        stmt = text(
            """
            UPDATE "Usuarios"."usuarios_miaa"
            SET "sector_hidr" = :sector
            WHERE cliente::text = :cliente;
            """
        )
        for i in range(0, len(records), 5000):
            res = conn.execute(stmt, records[i : i + 5000])
            total += res.rowcount or 0

    return total


def _df_a_records_ligeros(df: pd.DataFrame) -> list[dict]:
    return df[["cliente", "predio_viv", "sector", "lon", "lat"]].to_dict(orient="records")


@st.fragment
def render_visor_interactivo(df_base: pd.DataFrame, sectores_data: list[dict]):
    c_filtro, c_slider, c_capas = st.columns([3, 2, 2])

    with c_filtro:
        busqueda = st.text_input(
            "Buscar por cliente o predio_viv",
            placeholder="Escribe cliente o predio_viv...",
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

    with c_capas:
        mostrar_sectores = st.checkbox("Mostrar sectores_hidr", value=True)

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
        df_view = df_sect.loc[mask, ["cliente", "predio_viv", "sector", "lon", "lat"]]
    else:
        df_view = df_sect[["cliente", "predio_viv", "sector", "lon", "lat"]]

    m1, m2, m3 = st.columns(3)
    m1.metric("Puntos en mapa", f"{len(df_view):,}")
    m2.metric("Total cargados", f"{len(df_base):,}")
    m3.metric("Polígonos de sector", f"{len(poligonos_visibles):,}")

    if df_view.empty and (not mostrar_sectores or not poligonos_visibles):
        st.warning("Sin coincidencias para los filtros aplicados.")
        return

    if not df_view.empty:
        lat_centro = float(df_view["lat"].mean())
        lon_centro = float(df_view["lon"].mean())
        zoom_nivel = 15.0 if busqueda else 11.5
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

    layers = []

    if mostrar_sectores and poligonos_visibles:
        capa_sectores = pdk.Layer(
            "PolygonLayer",
            data=poligonos_visibles,
            get_polygon="polygon",
            get_fill_color=[0, 212, 255, 35],
            get_line_color=[0, 229, 255, 220],
            line_width_min_pixels=1.5,
            stroked=True,
            filled=True,
            extruded=False,
            pickable=True,
            auto_highlight=True,
            highlight_color=[195, 0, 255, 90],
        )
        layers.append(capa_sectores)

    if not df_view.empty:
        capa_usuarios = pdk.Layer(
            "ScatterplotLayer",
            data=_df_a_records_ligeros(df_view),
            get_position=["lon", "lat"],
            get_fill_color=[0, 255, 136, 185],
            get_line_color=[255, 255, 255, 220],
            get_radius=radio_punto,
            radius_min_pixels=2,
            radius_max_pixels=14,
            pickable=True,
            auto_highlight=True,
            highlight_color=[255, 215, 0, 255],
        )
        layers.append(capa_usuarios)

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
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip=tooltip,
    )

    st.pydeck_chart(deck, use_container_width=True, height=700)


st.title("Mapa de Usuarios y Sectores — MIAA")

if "forzar_bd" not in st.session_state:
    st.session_state.forzar_bd = False

with st.sidebar:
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

    if st.button("🔄 Sincronizar desde PostgreSQL"):
        st.session_state.forzar_bd = True
        st.cache_data.clear()
        st.rerun()

    if st.button("Limpiar caché y recargar"):
        st.cache_data.clear()
        st.rerun()

sectores_data = cargar_sectores(forzar_bd=st.session_state.forzar_bd)
df_usuarios = cargar_usuarios(
    limite=limites[opcion_carga],
    forzar_bd=st.session_state.forzar_bd,
    sectores_data=sectores_data,
)

if st.session_state.forzar_bd:
    st.session_state.forzar_bd = False

render_visor_interactivo(df_usuarios, sectores_data)
