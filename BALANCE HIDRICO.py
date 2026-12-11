import gzip
import json
import pickle
from pathlib import Path
import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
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


def sincronizar_sector_hidr_en_postgres(batch_size: int = 50_000) -> int:
    """Cruza espacialmente usuarios_miaa.geom con sectores_hidr.geom y guarda el sector en sector_hidr."""
    engine = get_engine()

    prep_sql = text(
        """
        ALTER TABLE "Usuarios"."usuarios_miaa"
        ADD COLUMN IF NOT EXISTS "sector_hidr" TEXT;

        CREATE INDEX IF NOT EXISTS idx_usuarios_miaa_geom_gist
            ON "Usuarios"."usuarios_miaa" USING GIST (geom);

        CREATE INDEX IF NOT EXISTS idx_sectores_hidr_geom_gist
            ON "Sectorizacion"."sectores_hidr" USING GIST (geom);

        CREATE INDEX IF NOT EXISTS idx_usuarios_miaa_cliente
            ON "Usuarios"."usuarios_miaa" (cliente);

        ANALYZE "Usuarios"."usuarios_miaa";
        ANALYZE "Sectorizacion"."sectores_hidr";
        """
    )

    reset_sql = text(
        """
        UPDATE "Usuarios"."usuarios_miaa"
        SET "sector_hidr" = NULL
        WHERE geom IS NOT NULL;
        """
    )

    batch_sql = text(
        """
        WITH sectores_prep AS MATERIALIZED (
            SELECT
                BTRIM(sector::text) AS nombre_sector,
                ST_Transform(
                    ST_Force2D(
                        CASE
                            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                            ELSE geom
                        END
                    ),
                    4326
                ) AS geom_4326
            FROM "Sectorizacion"."sectores_hidr"
            WHERE geom IS NOT NULL
              AND sector IS NOT NULL
              AND BTRIM(sector::text) <> ''
        ),
        lote_usuarios AS (
            SELECT
                ctid,
                ST_Transform(
                    ST_Force2D(
                        CASE
                            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                            ELSE geom
                        END
                    ),
                    4326
                ) AS geom_4326
            FROM "Usuarios"."usuarios_miaa"
            WHERE geom IS NOT NULL
              AND "sector_hidr" IS NULL
            LIMIT :batch_size
        ),
        asignacion AS (
            SELECT
                lu.ctid,
                COALESCE(sub.nombre_sector, 'Sin sector') AS nombre_sector
            FROM lote_usuarios AS lu
            LEFT JOIN LATERAL (
                SELECT sp.nombre_sector
                FROM sectores_prep AS sp
                WHERE sp.geom_4326 IS NOT NULL
                  AND lu.geom_4326 IS NOT NULL
                  AND ST_Intersects(sp.geom_4326, lu.geom_4326)
                LIMIT 1
            ) AS sub ON TRUE
        )
        UPDATE "Usuarios"."usuarios_miaa" AS u
        SET "sector_hidr" = a.nombre_sector
        FROM asignacion AS a
        WHERE u.ctid = a.ctid;
        """
    )

    with engine.begin() as conn:
        conn.execute(prep_sql)
        conn.execute(reset_sql)

    total_actualizados = 0
    while True:
        with engine.begin() as conn:
            res = conn.execute(batch_sql, {"batch_size": batch_size})
            filas = res.rowcount or 0
        if filas == 0:
            break
        total_actualizados += filas

    return total_actualizados


def _ruta_cache_usuarios(limite: int | None) -> Path:
    sufijo = f"limit_{limite}" if limite else "all"
    return CACHE_DIR / f"usuarios_miaa_{sufijo}.pkl.gz"


def _ruta_cache_sectores() -> Path:
    return CACHE_DIR / "sectores_hidr.pkl.gz"


@st.cache_data(ttl=86400, persist="disk", show_spinner="Consultando usuarios en PostgreSQL...")
def cargar_usuarios(limite: int | None = None, forzar_bd: bool = False) -> pd.DataFrame:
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

    # Cruza espacialmente usuarios_miaa con sectores_hidr y usa sector_hidr si ya está poblado
    query = text(
        f"""
        WITH sectores_prep AS MATERIALIZED (
            SELECT
                BTRIM(sector::text) AS nombre_sector,
                ST_Transform(
                    ST_Force2D(
                        CASE
                            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                            ELSE geom
                        END
                    ),
                    4326
                ) AS geom_4326
            FROM "Sectorizacion"."sectores_hidr"
            WHERE geom IS NOT NULL
              AND sector IS NOT NULL
              AND BTRIM(sector::text) <> ''
        ),
        u_base AS (
            SELECT
                cliente::text AS cliente,
                predio_viv::text AS predio_viv,
                NULLIF(BTRIM("sector_hidr"::text), '') AS sector_guardado,
                ST_Transform(
                    ST_Force2D(
                        CASE
                            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 32613)
                            ELSE geom
                        END
                    ),
                    4326
                ) AS geom_4326
            FROM "Usuarios"."usuarios_miaa"
            WHERE geom IS NOT NULL
            {limit_sql}
        ),
        coords AS (
            SELECT
                ub.cliente,
                ub.predio_viv,
                COALESCE(ub.sector_guardado, sub.nombre_sector, 'Sin sector') AS sector,
                ROUND(ST_X(ub.geom_4326)::numeric, 5) AS lon,
                ROUND(ST_Y(ub.geom_4326)::numeric, 5) AS lat
            FROM u_base AS ub
            LEFT JOIN LATERAL (
                SELECT sp.nombre_sector
                FROM sectores_prep AS sp
                WHERE ub.sector_guardado IS NULL
                  AND sp.geom_4326 IS NOT NULL
                  AND ub.geom_4326 IS NOT NULL
                  AND ST_Intersects(sp.geom_4326, ub.geom_4326)
                LIMIT 1
            ) AS sub ON TRUE
            WHERE ub.geom_4326 IS NOT NULL
        )
        SELECT cliente, predio_viv, sector, lon, lat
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
    df["sector"] = df["sector"].map(_limpiar_sector)

    try:
        with gzip.open(cache_file, "wb", compresslevel=3) as f:
            pickle.dump(df, f, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        pass

    return df


@st.cache_data(ttl=86400, persist="disk", show_spinner="Consultando sectores hidráulicos...")
def cargar_sectores(forzar_bd: bool = False) -> list[dict]:
    cache_file = _ruta_cache_sectores()

    if cache_file.exists() and not forzar_bd:
        try:
            with gzip.open(cache_file, "rb") as f:
                data_cached = pickle.load(f)
            if isinstance(data_cached, list):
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
                5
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
        with st.spinner("Actualizando sector_hidr por cruce espacial en PostgreSQL..."):
            actualizados = sincronizar_sector_hidr_en_postgres(batch_size=50_000)
        st.session_state.forzar_bd = True
        st.cache_data.clear()
        st.toast(f"Sincronizados {actualizados:,} registros en sector_hidr")
        st.rerun()

    if st.button("Limpiar caché y recargar"):
        st.cache_data.clear()
        st.rerun()

df_usuarios = cargar_usuarios(limite=limites[opcion_carga], forzar_bd=st.session_state.forzar_bd)
sectores_data = cargar_sectores(forzar_bd=st.session_state.forzar_bd)

if st.session_state.forzar_bd:
    st.session_state.forzar_bd = False

render_visor_interactivo(df_usuarios, sectores_data)
