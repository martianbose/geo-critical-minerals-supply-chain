.PHONY: guard install test map verify

guard:
	@zsh scripts/guard_cwd.sh

install: guard
	python -m pip install -e ".[dev,maps]"

test: guard
	PYTHONPATH=. pytest -q tests/

map: guard
	PYTHONPATH=. python -c 'from pathlib import Path; from src.geo.map_exporter import render_network_map; render_network_map(Path("data/geo/deposits_and_hubs.geojson"), Path("artifacts/network_map.png"))'

verify: test map
