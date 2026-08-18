import streamlit as st
import folium
from streamlit_folium import st_folium

st.title("Map Test")

m = folium.Map(location=[30.0, 79.5], zoom_start=8)
folium.Marker([30.0, 79.5], popup="Center").add_to(m)

st_folium(m, width=700, height=500)