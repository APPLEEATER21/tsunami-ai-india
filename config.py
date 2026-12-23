"""Configuration for the India Tsunami Prediction System."""

REGION = {
    "name": "Indian Ocean & Indian Subcontinent",
    "min_lat": -15.0,
    "max_lat": 38.0,
    "min_lon": 60.0,
    "max_lon": 110.0,
}

INDIA_BBOX = {"min_lat": 6.0, "max_lat": 37.5, "min_lon": 68.0, "max_lon": 97.5}

INDIA_COAST = [
    (23.0, 68.9), (22.3, 69.6), (21.6, 70.3), (20.9, 71.1), (20.3, 72.0),
    (19.1, 72.8), (18.0, 73.0), (16.0, 73.3), (14.6, 74.1), (13.0, 74.8),
    (11.8, 75.4), (10.5, 76.0), (9.0, 76.3), (8.1, 77.1), (8.5, 78.1),
    (9.3, 79.1), (10.4, 80.3), (11.7, 80.3), (13.1, 80.3), (15.0, 80.2),
    (16.5, 81.2), (17.7, 83.3), (19.0, 84.8), (20.3, 86.6), (21.5, 87.0),
    (22.0, 88.0), (22.6, 88.5), (21.8, 89.5), (20.5, 88.5), (19.0, 86.5),
    (17.5, 83.0), (16.0, 81.5), (14.5, 80.5), (13.0, 80.3), (11.5, 79.9),
    (10.0, 79.9), (8.8, 78.2), (8.1, 77.5), (23.5, 68.5), (22.0, 69.0),
]

TSUNAMI_MAG_MIN = 6.5
TSUNAMI_DEPTH_MAX = 70.0
TSUNAMI_COAST_MAX_KM = 200.0

RISK_ZONES = [
    {"name": "Gujarat Coast", "lat": 22.0, "lon": 69.5, "radius": 250},
    {"name": "Maharashtra / Mumbai", "lat": 19.0, "lon": 72.8, "radius": 200},
    {"name": "Goa Coast", "lat": 15.3, "lon": 73.8, "radius": 150},
    {"name": "Karnataka Coast", "lat": 13.5, "lon": 74.5, "radius": 150},
    {"name": "Kerala Coast", "lat": 10.0, "lon": 76.2, "radius": 200},
    {"name": "Tamil Nadu (Chennai)", "lat": 13.1, "lon": 80.3, "radius": 250},
    {"name": "Andhra Pradesh", "lat": 16.5, "lon": 81.5, "radius": 250},
    {"name": "Odisha Coast", "lat": 19.8, "lon": 86.0, "radius": 200},
    {"name": "West Bengal / Sundarbans", "lat": 21.6, "lon": 89.0, "radius": 200},
    {"name": "Andaman & Nicobar", "lat": 11.7, "lon": 92.7, "radius": 300},
    {"name": "Lakshadweep", "lat": 10.5, "lon": 72.6, "radius": 200},
]

HISTORICAL_TSUNAMIS = [
    {"date": "2004-12-26", "name": "Indian Ocean Tsunami", "mag": 9.1, "lat": 3.3, "lon": 95.9, "deaths_india": 10749, "states": ["Tamil Nadu", "Andhra Pradesh", "Kerala", "Puducherry"]},
    {"date": "1945-11-28", "name": "Makran Tsunami", "mag": 8.1, "lat": 24.5, "lon": 63.0, "deaths_india": 0, "states": ["Gujarat", "Maharashtra"]},
    {"date": "1941-06-26", "name": "Andaman Tsunami", "mag": 7.7, "lat": 12.1, "lon": 92.5, "deaths_india": 3000, "states": ["Andhra Pradesh", "Tamil Nadu"]},
    {"date": "1883-08-27", "name": "Krakatoa Tsunami (minor)", "mag": 8.8, "lat": -6.1, "lon": 105.4, "deaths_india": 0, "states": ["West Coast India"]},
    {"date": "2012-04-11", "name": "Sumatra Aftershock Tsunami (small)", "mag": 8.6, "lat": 2.3, "lon": 93.1, "deaths_india": 0, "states": ["Tamil Nadu", "Andaman"]},
    {"date": "2005-03-28", "name": "Nias Tsunami (minor)", "mag": 8.6, "lat": 2.1, "lon": 97.0, "deaths_india": 0, "states": ["Andaman"]},
    {"date": "2010-09-12", "name": "Mentawai Tsunami", "mag": 7.8, "lat": -4.0, "lon": 100.0, "deaths_india": 0, "states": ["Andaman"]},
]

USGS_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"
MODEL_PATH = "models/tsunami_model.pkl"
DATA_PATH = "data/earthquakes_india.csv"