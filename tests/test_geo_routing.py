import json
from pathlib import Path
from src.geo.geo_models import GeoPoint, estimated_route_km, haversine_km
from src.geo.map_exporter import render_network_map

def test_geo_pipeline(tmp_path: Path):
    geo = Path('data/geo/deposits_and_hubs.geojson')
    assert len(json.loads(geo.read_text())['features']) == 3
    d = haversine_km(-23.65, -70.39, 1.26, 103.82)
    dep = GeoPoint(location_id='D1', name='Atacama', country_or_zone='CL', kind='DEPOSIT', lat=-23.65, lon=-70.39)
    hub = GeoPoint(location_id='P1', name='SG', country_or_zone='SG', kind='PORT', lat=1.26, lon=103.82)
    assert estimated_route_km(dep, hub) > d
    assert render_network_map(geo, tmp_path / 'map.png').exists()
