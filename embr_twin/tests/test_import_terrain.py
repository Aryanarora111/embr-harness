"""Swapping terrain data: catalogue, tiling and a round trip through a GeoTIFF nobody has seen before."""
import json

import numpy as np
import pytest

from embr_twin.geo.dem import DEM, dataset_path
from embr_twin.geo.import_terrain import load_entry, main, names, urls_for


def test_every_source_and_site_is_complete():
    for kind in ("sources", "map_sources", "sites"):
        assert names(kind)
        for n in names(kind):
            assert load_entry(kind, n)["id"] == n


def test_incomplete_source_is_refused(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"id": "x", "url": "a.tif"}))
    with pytest.raises(ValueError, match="licence"):
        load_entry("sources", p)


def test_box_across_tiles_lists_every_tile():
    cop = load_entry("sources", "cop30")
    urls = urls_for(cop, (-120.5, 48.9, -119.5, 49.1))
    assert len(urls) == len(set(urls)) == 4
    assert len(urls_for(load_entry("sources", "terrain_tiles"), (-119.41, 49.928, -119.355, 49.957))) == 12


def test_unknown_terrain_says_how_to_get_it():
    with pytest.raises(FileNotFoundError, match="import_terrain"):
        dataset_path("nowhere")


def test_any_geotiff_becomes_a_terrain(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    pytest.importorskip("pyproj")
    # A plane rising 1 m per 10 m east and 1 m per 20 m north, in another CRS than the site's grid.
    e, n = np.meshgrid(499000 + 5 + 10 * np.arange(300), 5538000 - 5 - 10 * np.arange(300))
    z = ((e - 500000) / 10 + (n - 5536500) / 20 + 500).astype("float32")
    tif = tmp_path / "survey.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=300, height=300, count=1, dtype="float32", crs="EPSG:32611",
                       transform=rasterio.transform.from_origin(499000, 5538000, 10, 10)) as f:
        f.write(z, 1)
    out = tmp_path / "hill.npz"
    main(["--file", str(tif), "--spacing", "5", "--name", "hill", "--crs", "EPSG:32611", "--licence", "own",
          "--bbox", "-117.004", "49.976", "-116.996", "49.982", "--out", str(out)])
    d = DEM.load(name=str(out))
    w, s, ea, no = d.bounds_EN()
    E, N = (w + ea) / 2, (s + no) / 2
    p = d.patch(E, N, 40.0, 0.5)
    assert p.height_local(20, 0) == pytest.approx(2.0, abs=0.02) and p.height_local(0, 20) == pytest.approx(1.0, abs=0.02)
    assert d.manifest["source"]["licence"] == "own" and d.manifest["source"]["files"][0]["sha256"]
