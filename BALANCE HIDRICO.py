import streamlit as st
import pandas as pd
import numpy as np
import pydeck as pdk
from sqlalchemy import create_engine, text

st.set_page_config(
    page_title="Mapa de Usuarios MIAA",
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


@st.cache_data(ttl=3600, show_spinner="Consultando usuarios en PostgreSQL...")
def cargar_usuarios(limite: int | None = None) -> pd.DataFrame:
    engine = get_engine()
    limit_sql = f"LIMIT {int(limite)}" if limite else ""

    # Se extraen únicamente los campos solicitados y las coordenadas desde geom
    query = text(
        f"""
        WITH coords AS (
            SELECT
                cliente::text AS cliente,
                predio_viv::text AS predio_viv,
                ST_X(ST_Transform(geom, 4326)) AS lon,
                ST_Y(ST_Transform(geom, 4326)) AS lat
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

    with engine.connect() as conn:
        df = pd.read_sql(query, conn)

    if df.empty:
        return pd.DataFrame(
            columns=["cliente", "predio_viv", "lon", "lat"]
        )

    df["lon"] = pd.to_numeric(df["lon"], errors="coerce").astype(np.float32)
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce").astype(np.float32)
    df = df.dropna(subset=["lon", "lat"]).reset_index(drop=True)

    df["cliente"] = df["cliente"].fillna("Sin dato").str.strip()
    df["predio_viv"] = df["predio_viv"].fillna("S/D").str.strip()
    return df


@st.fragment
def render_visor_interactivo(df_base: pd.DataFrame):
    c_filtro, c_slider, c_btn = st.columns([3, 2, 1])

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

    with c_btn:
        st.caption(f"Radio: {radio_punto} m")

    if busqueda:
        b_lower = busqueda.lower()
        mask = (
            df_base["cliente"].str.lower().str.contains(b_lower, na=False, regex=False)
            | df_base["predio_viv"].str.lower().str.contains(b_lower, na=False, regex=False)
        )
        df_view = df_base.loc[mask, ["cliente", "predio_viv", "lon", "lat"]]
    else:
        df_view = df_base

    m1, m2 = st.columns(2)
    m1.metric("Puntos en mapa", f"{len(df_view):,}")
    m2.metric("Total cargados", f"{len(df_base):,}")

    if df_view.empty:
        st.warning("Sin coincidencias para el filtro aplicado.")
        return

    lat_centro = float(df_view["lat"].mean())
    lon_centro = float(df_view["lon"].mean())

    view_state = pdk.ViewState(
        latitude=lat_centro,
        longitude=lon_centro,
        zoom=15.0 if busqueda else 11.5,
        pitch=0,
    )

    layer = pdk.Layer(
        "ScatterplotLayer",
        data=df_view,
        get_position=["lon", "lat"],
        get_fill_color=[0, 212, 255, 185],
        get_line_color=[255, 255, 255, 220],
        get_radius=radio_punto,
        radius_min_pixels=2,
        radius_max_pixels=14,
        pickable=True,
        auto_highlight=True,
        highlight_color=[0, 255, 136, 255],
    )

    tooltip = {
        "html": (
            "<div style='font-family: Segoe UI, sans-serif; padding: 6px;'>"
            "<b style='color: #00d4ff;'>cliente:</b> {cliente}<br/>"
            "<b style='color: #00ff88;'>predio_viv:</b> {predio_viv}"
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
        layers=[layer],
        initial_view_state=view_state,
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip=tooltip,
    )

    st.pydeck_chart(deck, use_container_width=True, height=700)


st.title("Mapa de Usuarios — MIAA")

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

    if st.button("Limpiar caché y recargar"):
        st.cache_data.clear()
        st.rerun()

df_usuarios = cargar_usuarios(limite=limites[opcion_carga])
render_visor_interactivo(df_usuarios)
