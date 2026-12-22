#LIST OF RIVER GAUGES AND DATA FETCH
import requests

gauge_ids = ["SACC1", "VONC1", "FMWC1", "TISC1", "CLAC1", "CLSC1", "RVBC1","PATC1","VNSC1", "MOSC1","SAMC1","MDSC1","MHBC1","MCNC1","MSGC1","TRCC1","FARC1","MRYC1","GRIC1","YWPC1","FBLC1","NCOC1","APCC1","SHEC1","NVRC1", "BRWC1","CEMC1","WOOC1","HEAC1","GUEC1","HOPC1","CLKC1","OBBC1","WWBC1","POHC1","HPIC1","THTC1","OTTC1"]  # Selected river gauges

for gauge_id in gauge_ids:
    url = f"https://api.water.noaa.gov/nwps/v1/gauges/{gauge_id}"
    response = requests.get(url, headers={"accept": "application/json"})
    response.raise_for_status()

    gauge = response.json()
    observed = gauge["status"]["observed"]

    print(
        gauge["lid"],
        "|", gauge["name"],
        "|", observed["floodCategory"],
        "|", observed["primary"], observed["primaryUnit"]
    )

#BUILDING THE ICONS

#GAUGE POINT & ICON COLOR
import requests
from PIL import Image, ImageDraw
import os
import zipfile
import html

# Use your existing gauge_ids list.
# NOAA ArcGIS layers: 0 = observed; 2 = 48-hour forecast.
BASE = (
    "https://mapservices.weather.noaa.gov/eventdriven/rest/services/"
    "water/riv_gauges/MapServer"
)

colors = {
    "no_flooding": "#25C45A",
    "action":      "#FFFF00",
    "minor":       "#FF9900",
    "moderate":    "#FF0000",
    "major":       "#CC66FF",
    "not_defined": "#72AFE9",
    "obs_not_current": "#BFC2BB",
    "no_forecast": "#BFC2BB",
    "out_of_service": "#666666",
    "unknown":     "#888888",
}

def make_icon(filename, color, shape):
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    drawing = ImageDraw.Draw(image)
    bounds = (4, 4, 60, 60)

    if shape == "circle":
        drawing.ellipse(bounds, fill=color, outline="#222222", width=3)
    else:
        drawing.rectangle(bounds, fill=color, outline="#222222", width=3)

    image.save(filename)

# Generate each category in both circle and square forms.
styles = []
icon_files = []

for category, color in colors.items():
    for shape in ("circle", "square"):
        icon_name = f"{category}_{shape}.png"
        make_icon(icon_name, color, shape)
        icon_files.append(icon_name)

        styles.append(f"""
        <Style id="{category}_{shape}">
          <IconStyle>
            <scale>{1.5 if shape == "square" else 1.0}</scale>
            <Icon><href>{icon_name}</href></Icon>
          </IconStyle>
        </Style>
        """)

def query_layer(layer_id):
    """Fetch features for the selected gauges from one NOAA map layer."""
    ids = ",".join("'" + str(g).replace("'", "''") + "'" for g in gauge_ids)
    params = {
        "where": f"gaugelid IN ({ids})",
        "outFields": "*",
        "returnGeometry": "true",
        "outSR": "4326",
        "f": "geoJSON",
    }
    response = requests.get(
        f"{BASE}/{layer_id}/query",
        params=params,
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("features", [])

def safe_text(value):
    return html.escape(str(value if value is not None else "—"))

def add_placemarks(features, shape, label, value_field):
    placemarks = []

    for feature in features:
        props = feature.get("properties", {})
        geometry = feature.get("geometry") or {}
        coords = geometry.get("coordinates")

        if not coords or len(coords) < 2:
            continue

        # GeoJSON coordinates are longitude, latitude.
        lon, lat = coords[0], coords[1]
        category = str(props.get("status") or "unknown").lower()
        if category not in colors:
            category = "unknown"

        lid = props.get("gaugelid", "")
        location = props.get("location") or lid or "River gauge"
        value = props.get(value_field)
        units = props.get("units") or ""

        title = f"{location} — {label}"
        if value not in (None, ""):
            title += f": {value} {units}"

        description = (
            f"Gauge: {safe_text(lid)}<br>"
            f"{label}: {safe_text(value)} {safe_text(units)}<br>"
            f"Flood category: {safe_text(props.get('status'))}<br>"
            f"Forecast time: {safe_text(props.get('fcsttime'))}"
        )

        placemarks.append(f"""
        <Placemark>
          <name>{safe_text(title)}</name>
          <styleUrl>#{category}_{shape}</styleUrl>
          <description><![CDATA[{description}]]></description>
          <Point><coordinates>{lon},{lat},0</coordinates></Point>
        </Placemark>
        """)

    return "".join(placemarks)

observed_features = query_layer(0)
forecast_features = query_layer(4)

observed_marks = add_placemarks(
    observed_features, "circle", "Observed", "forecast"
)
forecast_marks = add_placemarks(
    forecast_features, "square", "96-hour forecast", "forecast"
)

#BUILDING THE KMZ FILES
def export_kmz(output, name, shape, placemarks):
    # Include only the styles and icon images for this symbol shape.
    shape_styles = [
        style for style in styles
        if f"_{shape}" in style
    ]
    shape_icons = [
        icon for icon in icon_files
        if icon.endswith(f"_{shape}.png")
    ]

    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <kml xmlns="http://www.opengis.net/kml/2.2">
      <Document>
        <name>{name}</name>
        {''.join(shape_styles)}
        <Folder>
          <name>{name}</name>
          {placemarks}
        </Folder>
      </Document>
    </kml>
    """

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as kmz:
        kmz.writestr("doc.kml", kml)
        for icon_name in shape_icons:
            kmz.write(icon_name, icon_name)

import os
os.makedirs("site", exist_ok=True)

export_kmz(
    "site/CNRFC_observed.kmz",
    "CNRFC Observed",
    "circle",
    observed_marks,
)

export_kmz(
    "site/CNRFC_forecast.kmz",
    "CNRFC 96-hour Forecast",
    "square",
    forecast_marks,
)
