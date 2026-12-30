import streamlit as st
import requests
from datetime import datetime, timedelta
import folium
import streamlit.components.v1 as components

# ====================== Configuration ======================
API_BASE = "http://127.0.0.1:8000"
API_QUERY = f"{API_BASE}/api/query"
API_ROUTES = f"{API_BASE}/api/routes"
API_MAP = f"{API_BASE}/api/risk-map-data"
API_HELP = f"{API_BASE}/api/help/request"
API_CONNECTIVITY = f"{API_BASE}/api/connectivity/status"
HEALTH_URL = f"{API_BASE}/health"

# ====================== Page Config ======================
st.set_page_config(page_title="PahadLink", layout="wide")
st.title("🏔️ PahadLink")
st.subheader("Your Mountain Companion")

# ====================== Backend Health Check ======================
try:
    health_resp = requests.get(HEALTH_URL, timeout=3)
    if health_resp.status_code == 200:
        st.success("Backend is online ✅")
    else:
        st.error("Backend returned an unexpected status.")
        st.stop()
except Exception:
    st.error("Backend is offline ❌ – please start the FastAPI server.")
    st.stop()

try:
    if requests.get(f"{API_BASE}/api/data/status", timeout=5).json()["mode"] == "demo":
        st.warning("DEMO DATA — invented for demonstration. Do not travel on it.")
except Exception:
    pass
st.caption("Weather: Open-Meteo.com (CC BY 4.0) · Roads and places: © OpenStreetMap contributors (ODbL) · "
           "Warnings: NDMA SACHET · Closures: PWD Uttarakhand")

# ====================== Helper Functions ======================
@st.cache_data(ttl=60)
def get_available_routes():
    try:
        resp = requests.get(API_ROUTES, timeout=5)
        if resp.status_code == 200:
            data = resp.json()["routes"]
            return list(dict.fromkeys(f"{r['origin']} → {r['destination']}" for r in data))
    except Exception:
        pass
    return []

def get_connectivity_status():
    try:
        resp = requests.get(API_CONNECTIVITY, timeout=5)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None

# ====================== Sidebar: Connectivity ======================
with st.sidebar:
    st.header("📡 Connectivity")
    conn = get_connectivity_status()
    if conn:
        state = conn.get("state", "UNKNOWN")
        unsynced = conn.get("unsynced_messages", 0)
        if state == "ONLINE" and unsynced == 0:
            st.success("Online – all messages synced.")
        elif state == "OFFLINE" or unsynced > 0:
            st.warning(f"Offline mode – {unsynced} unsynced message(s).")
        else:
            st.info(f"State: {state}")
        nearby = conn.get("nearby_devices", [])
        if nearby:
            st.write("Nearby devices:")
            for d in nearby:
                st.markdown(f"- {d}")
        else:
            st.write("No devices found.")
    else:
        st.error("Could not get connectivity status.")

    st.markdown("---")
    st.caption("Simulate connectivity changes (for demo purposes)")
    col_off, col_on = st.columns(2)
    with col_off:
        if st.button("Go Offline", key="go_offline_btn"):
            try:
                requests.post(f"{API_BASE}/api/connectivity/set-state", json={"state": "OFFLINE"}, timeout=5)
                st.cache_data.clear()
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")
    with col_on:
        if st.button("Go Online", key="go_online_btn"):
            try:
                requests.post(f"{API_BASE}/api/connectivity/set-state", json={"state": "ONLINE"}, timeout=5)
                requests.post(f"{API_BASE}/api/offline/sync", timeout=5)
                st.cache_data.clear()
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")

# ====================== Main Tabs ======================
tab_go, tab_know, tab_help = st.tabs(["🚐 GO", "🗺️ KNOW", "🆘 HELP"])

# -------------------- GO Tab --------------------
with tab_go:
    st.header("Plan Your Journey")

    route_options = get_available_routes()
    if route_options:
        selected_route = st.selectbox("Select Route", route_options)
        origin, destination = selected_route.split(" → ")
    else:
        st.warning("No routes available. Please generate data first.")
        origin = st.text_input("Origin", value="Almora")
        destination = st.text_input("Destination", value="Dwarahat")

    default_time = (datetime.now() + timedelta(days=1)).replace(hour=8, minute=0)
    target_time = st.text_input(
        "Target Time (ISO format)",
        value=default_time.strftime("%Y-%m-%dT%H:%M:%S")
    )

    if st.button("Get Recommendation", key="go_btn"):
        payload = {
            "origin": origin,
            "destination": destination,
            "target_time": target_time,
        }
        try:
            with st.spinner("Calling PahadLink agents..."):
                response = requests.post(API_QUERY, json=payload, timeout=10)
            if response.status_code == 200:
                data = response.json()
                st.success("Recommendation received!")
                st.markdown(f"## {data['route']}")
                st.markdown(f"**Target time:** {data['target_time']}")

                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("### 🚐 Mobility")
                    mobility = data["mobility"]
                    st.metric("Availability Level", mobility["availability_level"])
                    score = mobility["mobility_score"]
                    st.metric("Mobility Score", "no data" if score is None else score)
                    st.write(f"Avg available vehicles: {mobility['available_vehicles_avg']}")
                    st.write(f"Avg demand level: {mobility['demand_level_avg']}")
                    st.write(f"Recommended window tomorrow: {mobility['recommended_window_tomorrow']}")

                with col2:
                    st.markdown("### ⚠️ Hazard Assessment")
                    hazard = data["hazard"]
                    st.metric("Risk Status", hazard["status"])
                    st.metric("Risk Score", hazard["risk_score"])
                    st.write("Reasons:")
                    for reason in hazard["reasons"]:
                        st.markdown(f"- {reason}")

                # -------- Transit Board (train/flight-style) --------
                transit = data.get("transit")
                if transit and transit.get("services"):
                    st.markdown("### 🚌 Transit Board")
                    best = transit.get("best_option")
                    if best and best.get("summary"):
                        st.success(best["summary"])
                    for svc in transit["services"]:
                        rel = svc.get("reliability", {}) or {}
                        if svc.get("route_type") == "scheduled":
                            label = svc.get("window_label") or "—"
                            conf = svc.get("confidence")
                            header = (
                                f"**{svc['service_name']}** ({svc['operator']}) — "
                                + (f"expected **{label}**, confidence {round(conf * 100)}%" if conf is not None
                                   else f"timetabled **{(svc.get('scheduled_departure') or '—')[11:16]}**, "
                                        "too few observed trips to predict")
                            )
                            st.markdown(header)
                            detail = []
                            if svc.get("delay_minutes") is not None:
                                d = svc["delay_minutes"]
                                sd = svc.get("delay_std_minutes")
                                detail.append(
                                    f"typical delay +{d:.0f} min"
                                    + (f" (±{sd:.0f})" if sd is not None else "")
                                )
                            if rel.get("sample_count") is not None:
                                detail.append(f"based on {rel['sample_count']} past trips")
                            if rel.get("data_freshness_hours") is not None:
                                detail.append(f"latest data {rel['data_freshness_hours']}h ago")
                            detail.append("✔ verified operator" if rel.get("operator_verified") else "unverified operator")
                            st.caption(" · ".join(detail))
                        else:
                            prob = svc.get("availability_probability")
                            st.markdown(
                                f"**{svc['service_name']}** ({svc['operator']}) — "
                                + (f"~**{round(prob * 100)}%** chance available within 20 min" if prob is not None
                                   else "not enough observations for an estimate")
                            )
                            note = rel.get("note")
                            st.caption(note if note else "Estimate, not live tracking.")

                elif transit and transit.get("data_gap"):
                    st.info(transit["data_gap"])

                # -------- Segment-level risk ("where is the danger") --------
                segments = hazard.get("segments") or []
                if segments:
                    st.markdown("### 🧭 Where is the risk? (by segment)")
                    level_icon = {"High": "🔴", "Moderate": "🟠", "Low": "🟢"}
                    for seg in segments:
                        icon = level_icon.get(seg.get("risk_level"), "⚪")
                        dist = seg.get("distance_km")
                        dist_str = f"{dist:.1f} km" if isinstance(dist, (int, float)) else "—"
                        st.markdown(
                            f"{icon} **Segment {seg.get('segment_index')}** "
                            f"({seg.get('terrain_type', 'unknown')}, {dist_str}) — "
                            f"risk **{seg.get('risk_score')}** ({seg.get('risk_level')}), "
                            f"mainly {seg.get('top_reason')}"
                        )

                st.markdown("### 🧠 Final Recommendation")
                st.info(data["final_recommendation"])

                # Show alternative route if available
                if "alternative_route" in data:
                    alt = data["alternative_route"]
                    st.markdown("### 🔁 Alternative Route Suggested")
                    st.success(
                        f"**{alt['origin']} → {alt['destination']}**\n"
                        f"Terrain: {alt['terrain_type']}\n"
                        f"Risk Score: {alt['risk_score']}\n"
                        f"Distance: {alt['distance_km']:.2f} km"
                    )
            else:
                st.error(f"Error {response.status_code}: {response.text}")
        except Exception as e:
            st.error(f"Could not connect to backend: {e}")

# -------------------- KNOW Tab --------------------
with tab_know:
    st.header("Situational Awareness")
    st.write("View route risk map and recent conditions.")

    if st.button("Load Risk Map", key="know_map_btn"):
        with st.spinner("Fetching risk data and building map..."):
            try:
                resp = requests.get(API_MAP, timeout=10)
                if resp.status_code == 200:
                    routes_data = resp.json()["routes"]

                    m = folium.Map(location=[30.0, 79.5], zoom_start=8)

                    coords_set = set()
                    for r in routes_data:
                        if r.get("origin_coords"):
                            coords_set.add(tuple(r["origin_coords"]))
                        if r.get("dest_coords"):
                            coords_set.add(tuple(r["dest_coords"]))
                    for coord in coords_set:
                        folium.CircleMarker(
                            location=coord,
                            radius=4,
                            color="blue",
                            fill=True,
                            fill_color="blue",
                            fill_opacity=0.6,
                        ).add_to(m)

                    for r in routes_data:
                        if r.get("origin_coords") and r.get("dest_coords"):
                            if r["risk_score"] >= 70:
                                color = "red"
                            elif r["risk_score"] >= 40:
                                color = "orange"
                            else:
                                color = "green"
                            popup = f"{r['origin']} → {r['destination']} Risk: {r['risk_score']}"
                            folium.PolyLine(
                                locations=[p for s in r.get("segments") or [] for p in s.get("line") or []]
                                or [r["origin_coords"], r["dest_coords"]],
                                color=color,
                                weight=3,
                                opacity=0.7,
                                popup=popup,
                            ).add_to(m)

                    map_html = m._repr_html_()
                    components.html(map_html, height=600)
                else:
                    st.error(f"Failed to load map data: {resp.status_code}")
            except Exception as e:
                st.error(f"Error: {e}")

    # Additional status info could go here (weather, alerts, etc.)

# -------------------- HELP Tab --------------------
with tab_help:
    st.header("Get Help")
    st.write("If something went wrong, tell us what happened and where you are.")

    with st.form("help_form"):
        problem_type = st.selectbox(
            "What happened?",
            ["breakdown", "puncture", "fuel", "battery", "medical", "accident", "blocked", "lost", "stranded", "other"]
        )
        severity = st.slider("Severity", min_value=1, max_value=3, value=1, help="1 = Assistance, 2 = Urgent, 3 = Emergency")
        description = st.text_area("Description (optional)", placeholder="Describe the situation...")
        location_lat = st.number_input("Latitude", value=29.5975)
        location_lon = st.number_input("Longitude", value=79.6591)
        submitted = st.form_submit_button("Send Help Request")

        if submitted:
            payload = {
                "location_lat": location_lat,
                "location_lon": location_lon,
                "problem_type": problem_type,
                "severity": severity,
                "description": description,
            }
            try:
                resp = requests.post(API_HELP, json=payload, timeout=10)
                if resp.status_code == 200:
                    result = resp.json()
                    if result.get("success"):
                        st.success("Help request saved.")
                        st.error(f"{result['contact_note']} "
                                 + " · ".join(f"{n['name']}: {n['number']}" for n in result["emergency_numbers"]))
                        if result.get("matched_provider"):
                            provider = result["matched_provider"]
                            st.markdown("### 🛠️ Nearest Listed Provider")
                            st.write(f"**Name:** {provider['name']}")
                            st.write(f"**Service Type:** {provider['service_type']}")
                            st.write(f"**Distance:** {provider['distance_km']} km")
                            trust = provider["trust_score"]
                            st.write(f"**Trust Score:** {'not assessed' if trust is None else f'{trust:.2f}'}")
                            st.write(f"**Phone:** {provider['phone'] or 'not listed'}")
                            if not provider["is_verified"]:
                                st.caption("This listing has not been checked by PahadLink.")
                        else:
                            st.info("No nearby provider found, but your request has been saved.")
                    else:
                        st.error("Failed to create help request.")
                else:
                    st.error(f"Error {resp.status_code}: {resp.text}")
            except Exception as e:
                st.error(f"Error: {e}")

    # Emergency section
    st.markdown("---")
    st.subheader("🚨 Crash Detection (experimental)")
    st.write("In a real emergency call 112 or 108. This is a simulation with unvalidated thresholds and contacts nobody.")

    if "pending_event_id" not in st.session_state:
        st.session_state.pending_event_id = None

    if st.button("Simulate Crash Detection"):
        # Simulate sensor data
        sensor_data = {
            "acceleration_g": 5.2,
            "rotation_rate_dps": 400,
            "orientation_change_deg": 45,
            "impact_force": 9.5,
            "post_impact_inactivity_sec": 15
        }
        try:
            resp = requests.post(f"{API_BASE}/api/emergency/detect", json={"sensor_data": sensor_data}, timeout=5)
            if resp.status_code == 200:
                result = resp.json()
                st.session_state.pending_event_id = result["event_id"]
                st.warning(f"Crash detected (event #{result['event_id']}, confidence {result['confidence']}%). Please confirm or cancel below.")
                st.json(result)
            else:
                st.error("Failed to detect crash.")
        except Exception as e:
            st.error(f"Error: {e}")

    if st.session_state.pending_event_id is not None:
        st.write(f"**Pending event:** #{st.session_state.pending_event_id}")
        col_confirm, col_cancel = st.columns(2)
        with col_confirm:
            if st.button("✅ Confirm — this is real", key="confirm_event"):
                try:
                    resp = requests.post(
                        f"{API_BASE}/api/emergency/respond",
                        json={"event_id": st.session_state.pending_event_id, "action": "confirm"},
                        timeout=5,
                    )
                    if resp.status_code == 200:
                        st.success(f"Confirmed. {resp.json()}")
                        st.session_state.pending_event_id = None
                    else:
                        st.error(f"Error {resp.status_code}: {resp.text}")
                except Exception as e:
                    st.error(f"Error: {e}")
        with col_cancel:
            if st.button("❌ Cancel — false alarm", key="cancel_event"):
                try:
                    resp = requests.post(
                        f"{API_BASE}/api/emergency/respond",
                        json={"event_id": st.session_state.pending_event_id, "action": "cancel"},
                        timeout=5,
                    )
                    if resp.status_code == 200:
                        st.info(f"Canceled. {resp.json()}")
                        st.session_state.pending_event_id = None
                    else:
                        st.error(f"Error {resp.status_code}: {resp.text}")
                except Exception as e:
                    st.error(f"Error: {e}")