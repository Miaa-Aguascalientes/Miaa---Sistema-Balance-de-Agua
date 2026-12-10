import streamlit as st
import pandas as pd
import pydeck as pdk
from sqlalchemy import create_engine, text

# Configuración de página en modo ancho y oscuro
st.set_page_config(
    page_title="Mapa de Usuarios MIAA",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Estilos CSS personalizados (Tema oscuro / SCADA)
st.markdown("""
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
""", unsafe_allow_html=True)

@st.cache_resource
def get_engine():
    pg = st.secrets["postgres"]
    url = f"postgresql+psycopg2://{pg['user']}:{pg['password']}@{pg['host']}:{pg['port']}/{pg['database']}"
    return create_engine(url)

@st.cache_data(ttl=3600, show_spinner="Consultando puntos en PostgreSQL...")
def cargar_usuarios(limite: int | None = None):
    engine = get_engine()
    limit_clause = f"LIMIT {limite}" if limite else ""
    
    # Extraemos únicamente cliente, predio_viv y las coordenadas desde geom
    # ST_Transform(..., 4326) convierte automáticamente desde UTM (ej. 32613) a Lat/Lon
    query = text(f"""
        SELECT 
            cliente,
            predio_viv,
            ST_X(ST_Transform(geom, 4326)) AS lon,
            ST_Y(ST_Transform(geom, 4326)) AS lat
        FROM "Usuarios"."usuarios_miaa"
        WHERE geom IS NOT NULL
        {limit_clause};
    """)
    
    with engine.connect() as conn:
        df = pd.read_sql(query, conn)
        
    # Limpieza básica de coordenadas fuera de rango y valores nulos
    df = df.dropna(subset=["lon", "lat"])
    df = df[(df["lon"].between(-103.0, -101.5)) & (df["lat"].between(21.5, 22.5))]
    df["cliente"] = df["cliente"].fillna("Sin nombre").astype(str)
    df["predio_viv"] = df["predio_viv"].fillna("S/D").astype(str)
    return df

# --- INTERFAZ PRINCIPAL ---
st.title("📍 Visor Geográfico de Usuarios MIAA")

with st.sidebar:
    st.header("⚙️ Controles")
    
    # Debido a que la tabla pesa 173 MB, damos opción de cargar muestra o todo
    modo_carga = st.radio(
        "Volumen de registros a cargar:",
        options=["Muestra rápida (50,000)", "Muestra media (150,000)", "Todos los registros"],
        index=0
    )
    
    limite_map = {
        "Muestra rápida (50,000)": 50000,
        "Muestra media (150,000)": 150000,
        "Todos los registros": None
    }
    
    busqueda = st.text_input(
        "🔍 Buscar por Cliente o Predio:",
        placeholder="Ej. 123456 o Juan Perez"
    ).strip()
    
    radio_punto = st.slider("Tamaño de punto (metros)", min_value=2, max_value=30, value=6)
    
    if st.button("🔄 Recargar desde BD"):
        st.cache_data.clear()
        st.rerun()

# Carga de datos
df_usuarios = cargar_usuarios(limite=limite_map[modo_carga])

# Filtrado en memoria si hay búsqueda
if busqueda:
    mask = (
        df_usuarios["cliente"].str.contains(busqueda, case=False, na=False) |
        df_usuarios["predio_viv"].str.contains(busqueda, case=False, na=False)
    )
    df_filtrado = df_usuarios[mask]
else:
    df_filtrado = df_usuarios

# Métricas superiores
col1, col2 = st.columns(2)
col1.metric("Usuarios visibles en mapa", f"{len(df_filtrado):,}")
col2.metric("Registros cargados en memoria", f"{len(df_usuarios):,}")

if df_filtrado.empty:
    st.warning("No se encontraron registros con los criterios actuales.")
else:
    # Centrar mapa automáticamente en los puntos filtrados
    view_state = pdk.ViewState(
        latitude=float(df_filtrado["lat"].mean()),
        longitude=float(df_filtrado["lon"].mean()),
        zoom=15 if busqueda else 11.5,
        pitch=0
    )

    layer = pdk.Layer(
        "ScatterplotLayer",
        data=df_filtrado,
        get_position=["lon", "lat"],
        get_fill_color=[0, 212, 255, 190],  # Cian neón translúcido
        get_line_color=[255, 255, 255, 255],
        get_radius=radio_punto,
        radius_min_pixels=2,
        radius_max_pixels=15,
        pickable=True,
        auto_highlight=True,
        highlight_color=[0, 255, 136, 255]
    )

    tooltip = {
        "html": """
            <div style="font-family: 'Segoe UI', sans-serif; padding: 6px;">
                <b style="color: #00d4ff;">Cliente:</b> {cliente}<br/>
                <b style="color: #00ff88;">Predio Viv:</b> {predio_viv}
            </div>
        """,
        "style": {
            "backgroundColor": "#081421",
            "color": "white",
            "border": "1px solid #00d4ff",
            "borderRadius": "6px"
        }
    }

    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=view_state,
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip=tooltip
    )

    st.pydeck_chart(deck, use_container_width=True, height=680)

    # Tabla resumen debajo del mapa (limitada a 500 filas para no alentar el navegador)
    with st.expander("📋 Ver tabla de datos (primeros 500 resultados)"):
        st.dataframe(
            df_filtrado[["cliente", "predio_viv"]].head(500),
            use_container_width=True,
            hide_index=True
        )
