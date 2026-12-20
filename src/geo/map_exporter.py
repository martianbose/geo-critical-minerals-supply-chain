from __future__ import annotations
import json
from pathlib import Path

def render_network_map(geojson_path: Path, output_png: Path) -> Path:
    data = json.loads(geojson_path.read_text(encoding='utf-8'))
    output_png.parent.mkdir(parents=True, exist_ok=True)
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for feat in data.get('features', []):
        lon, lat = feat['geometry']['coordinates'][:2]
        pid = feat['properties'].get('id', 'NODE')
        ax.scatter(lon, lat, s=70)
        ax.annotate(pid, (lon, lat), xytext=(5, 5), textcoords='offset points', fontsize=8)
    ax.set_xlim(-180, 180); ax.set_ylim(-90, 90); ax.grid(True, linestyle='--', alpha=0.4)
    fig.tight_layout(); fig.savefig(output_png, dpi=150); plt.close(fig)
    return output_png
