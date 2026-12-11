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


def _preparar_records_coloreados(df: pd.DataFrame) -> list[dict]:
    """Pinta de rojo [255, 50, 50, 220] los puntos 'Sin sector' y de verde [0, 255, 136, 185] los asignados."""
    es_sin_sector = (df["sector"] == "Sin sector").to_numpy(dtype=bool)[:, None]
    colores = np.where(
        es_sin_sector,
        np.array([[255, 50, 50, 220]], dtype=np.int32),
        np.array([[0, 255, 136, 185]], dtype=np.int32),
    )
    out = df[["cliente", "predio_viv", "sector", "lon", "lat"]].copy()
    out["color_rgba"] = colores.tolist()
    return out.to_dict(orient="records")


@st.fragment
def render_visor_interactivo(
    df_base: pd.DataFrame,
    sectores_data: list[dict],
    total_bd: int,
):
    c_filtro, c_slider, c_capas, c_sin_sec = st.columns([3, 2, 2, 2])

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

    with c_sin_sec:
        solo_sin_sector = st.checkbox('Solo "Sin sector"', value=False)

    sectores_disponibles = sorted(
        {_limpiar_sector(item["sector"]) for item in sectores_data}
        | {_limpiar_sector(x) for x in df_base["sector"].dropna().unique().tolist()}
    )
    sector_seleccionado = st.selectbox(
        "Filtrar por sector",
        options=["Todos los sectores"] + sectores_disponibles,
        index=0,
    )

    if solo_sin_sector:
        poligonos_visibles = sectores_data if mostrar_sectores else []
        df_sect = df_base[df_base["sector"] == "Sin sector"]
    elif sector_seleccionado != "Todos los sectores":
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

    sin_sector_count = int((df_base["sector"] == "Sin sector").sum()) if not df_base.empty else 0

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total en BD (usuarios_miaa)", f"{total_bd:,}")
    m2.metric("Puntos en mapa", f"{len(df_view):,}")
    m3.metric("Polígonos de sector", f"{len(poligonos_visibles):,}")
    m4.metric("Sin sector", f"{sin_sector_count:,}")

    if df_view.empty and (not mostrar_sectores or not poligonos_visibles):
        st.warning("Sin coincidencias para los filtros aplicados.")
        return

    if not df_view.empty:
        lat_centro = float(df_view["lat"].mean())
        lon_centro = float(df_view["lon"].mean())
        zoom_nivel = 15.0 if busqueda else (12.5 if solo_sin_sector else 11.5)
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
            data=_preparar_records_coloreados(df_view),
            get_position=["lon", "lat"],
            get_fill_color="color_rgba",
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

    df_sin_sec = df_base[df_base["sector"] == "Sin sector"][["cliente", "predio_viv", "sector", "lon", "lat"]]
    with st.expander(f'Ver clientes "Sin sector" ({len(df_sin_sec):,})'):
        if df_sin_sec.empty:
            st.info('No hay registros marcados como "Sin sector".')
        else:
            st.dataframe(df_sin_sec, use_container_width=True, height=280)
            st.download_button(
                label="Descargar CSV Sin sector",
                data=df_sin_sec.to_csv(index=False).encode("utf-8"),
                file_name="clientes_sin_sector.csv",
                mime="text/csv",
            )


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

    btn_sincronizar = st.button("💾 Sincronizar sector_hidr en PostgreSQL")
    btn_recargar = st.button("🔄 Recargar desde PostgreSQL")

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
