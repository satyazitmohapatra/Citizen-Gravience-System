import os
import folium
import geopandas as gpd
from folium.plugins import HeatMap
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from database import get_db_connection

# -------------------------
# Database and chart paths
# -------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
CHART_DIR = os.path.join(PROJECT_ROOT, "Frontend", "static", "admin_charts")
os.makedirs(CHART_DIR, exist_ok=True)


# -------------------------
# District Mapping (DB → Shapefile)
# -------------------------
DISTRICT_MAP = {
    "angul": "Angul",
    "balangir": "Balangir",
    "balasore": "Baleshwar",   # shapefile uses Baleshwar
    "bargarh": "Bargarh",
    "bhadrak": "Bhadrak",
    "boudh": "Bauda",          # shapefile uses Bauda
    "cuttack": "Cuttack",
    "deogarh": "Debagarh",     # shapefile uses Debagarh
    "dhenkanal": "Dhenkanal",
    "gajapati": "Gajapati",
    "ganjam": "Ganjam",
    "jagatsinghpur": "Jagatsinghpur",
    "jajpur": "Jajapur",       # shapefile uses Jajapur
    "jharsuguda": "Jharsuguda",
    "kalahandi": "Kalahandi",
    "kandhamal": "Kandhamal",
    "kendrapara": "Kendrapara",
    "keonjhar": "Kendujhar",   # shapefile uses Kendujhar
    "khordha": "Khordha",
    "koraput": "Koraput",
    "malkangiri": "Malkangiri",
    "mayurbhanj": "Mayurbhanj",
    "nabarangpur": "Nabarangapur",  # shapefile uses Nabarangapur
    "nayagarh": "Nayagarh",
    "nuapada": "Nuapada",
    "puri": "Puri",
    "rayagada": "Rayagada",
    "sambalpur": "Sambalpur",
    "subarnapur": "Sonapur",   # shapefile uses Sonapur
    "sundargarh": "Sundargarh"
}


# -------------------------
# DB Connection
# -------------------------
def get_connection():
    return get_db_connection()


# -------------------------
# Generate Charts
# -------------------------
def generate_charts():
    charts = {}
    os.makedirs(CHART_DIR, exist_ok=True)

    conn = get_connection()
    try:
        rows = conn.execute("SELECT status, COUNT(*) FROM complaints GROUP BY status").fetchall()
        statuses, counts = zip(*[(row[0], row[1]) for row in rows]) if rows else ([], [])

        plt.figure(figsize=(6, 4))
        if statuses:
            plt.bar(statuses, counts)
        plt.title("Complaints by Status")
        path = os.path.join(CHART_DIR, "status_bar.png")
        plt.savefig(path)
        plt.close()
        charts["status_bar"] = "admin_charts/status_bar.png"
    except Exception as e:
        print(f"[Chart Error] Failed to generate status chart: {e}")
    finally:
        conn.close()

    return charts


# -------------------------
# Generate Odisha Heatmap
# -------------------------
def generate_odisha_heatmap():
    os.makedirs(CHART_DIR, exist_ok=True)
    out_path = os.path.join(CHART_DIR, "odisha_heatmap.html")

    conn = get_connection()
    try:
        # Get complaints grouped by district + status
        rows = conn.execute("SELECT district, status, COUNT(*) FROM complaints GROUP BY district, status").fetchall()
    except Exception as e:
        print(f"[Map Error] Failed to query district stats: {e}")
        rows = []
    finally:
        conn.close()

    # Map DB statuses → normalized keys
    STATUS_MAP = {
        "pending": "Pending",
        "in progress": "InProgress",
        "inprogress": "InProgress",
        "resolved": "Resolved"
    }

    # Build dictionary {district: {"Pending": x, "InProgress": y, "Resolved": z}}
    district_stats = {}
    for row in rows:
        d, s, c = row[0], row[1], row[2]
        if not d or not s:
            continue
        d = d.lower().strip()
        norm_status = STATUS_MAP.get(s.lower().strip(), None)
        if not norm_status:
            continue  # ignore unknown statuses
        if d not in district_stats:
            district_stats[d] = {"Pending": 0, "InProgress": 0, "Resolved": 0}
        district_stats[d][norm_status] += c

    # Load Odisha shapefile if available
    shp_path = os.path.join(BASE_DIR, "data", "gadm41_IND_2.shp")
    if not os.path.exists(shp_path):
        # Generate lightweight fallback map
        m = folium.Map(location=[20.9517, 85.0985], zoom_start=7, tiles="cartodbpositron")
        m.save(out_path)
        return "admin_charts/odisha_heatmap.html"

    try:
        gdf = gpd.read_file(shp_path)
        odisha_gdf = gdf[gdf["NAME_1"] == "Odisha"].copy()

        # Create DB-mapped column
        odisha_gdf["db_key"] = odisha_gdf["NAME_2"].apply(
            lambda n: next((k for k, v in DISTRICT_MAP.items() if v.lower() == str(n).lower()), None)
        )

        # Add complaint counts
        odisha_gdf["pending"] = odisha_gdf["db_key"].apply(
            lambda d: district_stats.get(d, {}).get("Pending", 0) if d else 0
        )
        odisha_gdf["inprogress"] = odisha_gdf["db_key"].apply(
            lambda d: district_stats.get(d, {}).get("InProgress", 0) if d else 0
        )
        odisha_gdf["resolved"] = odisha_gdf["db_key"].apply(
            lambda d: district_stats.get(d, {}).get("Resolved", 0) if d else 0
        )
        odisha_gdf["total"] = odisha_gdf["pending"] + odisha_gdf["inprogress"] + odisha_gdf["resolved"]

        # Map
        m = folium.Map(location=[20.9517, 85.0985], zoom_start=7, tiles="cartodbpositron")

        # Choropleth
        folium.Choropleth(
            geo_data=odisha_gdf,
            data=odisha_gdf,
            columns=["NAME_2", "total"],
            key_on="feature.properties.NAME_2",
            fill_color="YlOrRd",
            fill_opacity=0.7,
            line_opacity=0.8,
            legend_name="Total Complaints",
        ).add_to(m)

        # Tooltip
        folium.GeoJson(
            odisha_gdf,
            name="District Stats",
            style_function=lambda x: {"color": "black", "weight": 1, "fillOpacity": 0},
            tooltip=folium.GeoJsonTooltip(
                fields=["NAME_2", "pending", "inprogress", "resolved", "total"],
                aliases=["District:", "Pending:", "In Progress:", "Resolved:", "Total:"],
                localize=True,
                sticky=True,
            ),
        ).add_to(m)

        # Save
        m.save(out_path)
    except Exception as e:
        print(f"[Map Error] Heatmap generation failed, creating default map: {e}")
        m = folium.Map(location=[20.9517, 85.0985], zoom_start=7, tiles="cartodbpositron")
        m.save(out_path)

    return "admin_charts/odisha_heatmap.html"


# -------------------------
# Run as script
# -------------------------
if __name__ == "__main__":
    print("Generating charts + Odisha heatmap...")
    generate_charts()
    generate_odisha_heatmap()
    print("[Map] Done. Check static/admin_charts/")
