"""Azimuth ambiguities ("ghosts") of bright targets, for step 9.

A radar image shows a very bright target a second time, much weaker, on each side of it along the flight direction:
its azimuth ambiguities. The copy of order m appears where the target would be at the azimuth angle

    psi = lambda * m * PRF / (2 V)

(Choi and Won 2021, eq. 2; lambda the wavelength, PRF the pulse repetition frequency, V the antenna velocity), so on
the ground at about R * psi from it, R being the slant range. For m = 1:

    offset = lambda * R * PRF / (2 V)

which is about 4.5 to 5.3 km for Sentinel-1 IW over the box (ledger L30). A point is taken as a ghost when a point at least --ghost-db
brighter in both VV and VH lies at that distance (within 10 %) along the flight direction, and within 300 m across it.

The geometry comes from the product annotation of the scene: the radar frequency, the PRF of each sub-swath and where
each sub-swath lies in the image, the orbit speed, and the geolocation grid (pixel, slant range time at known lon/lat).
The scene can be the downloaded zip, a SAFE folder, or the scene over S3 (as for `calibrate.py`).

    from ambiguity import Geometry, ghosts
    geom = Geometry("<zip>", "vv", srs_wkt)
    found = ghosts(rows, geom)          # {id of the ghost: (id of its source, distance m, expected m)}

Reference: J. H. Choi and J.-S. Won (2021), Efficient SAR azimuth ambiguity reduction in coastal waters using a simple
rotation matrix, Remote Sensing 13(23), 4865, https://doi.org/10.3390/rs13234865
"""
import numpy as np
from osgeo import osr
from scipy.interpolate import LinearNDInterpolator

from calibrate import Product

osr.UseExceptions()
C = 299_792_458.0  # speed of light, m/s


class Geometry:
    """Radar geometry of one scene, for points given in a map projection."""

    def __init__(self, scene: str, pol: str, srs_wkt: str):
        prod = Product(scene)
        root = prod.xml(prod.find("", pol))
        self.wavelength = C / float(root.findtext(".//radarFrequency"))
        self.prf = {d.findtext("swath"): float(d.findtext("prf")) for d in root.iter("downlinkInformation")}
        self.swaths = [(m.findtext("swath"), int(m.findtext(".//firstRangeSample")), int(m.findtext(".//lastRangeSample")))
                       for m in root.iter("swathMerge")]
        orbit = root.find(".//orbitList")
        self.speed = float(np.median([np.linalg.norm([float(v.findtext(k)) for k in "xyz"])
                                      for v in orbit.iter("velocity")]))
        grid = np.array([[float(p.findtext(k)) for k in ("longitude", "latitude", "pixel", "line", "slantRangeTime")]
                         for p in root.iter("geolocationGridPoint")])
        wgs, dst = osr.SpatialReference(), osr.SpatialReference()
        wgs.ImportFromEPSG(4326)
        dst.ImportFromWkt(srs_wkt)
        for s in (wgs, dst):
            s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        tr = osr.CoordinateTransformation(wgs, dst)
        xy = np.array([tr.TransformPoint(lon, lat)[:2] for lon, lat in grid[:, :2]])
        # map position -> image column (pixel) and slant range, by linear interpolation in the grid
        self.to_radar = LinearNDInterpolator(xy, np.c_[grid[:, 2], grid[:, 4] * C / 2])
        # flight direction on the map: the change of position along an image line, least squares over the grid
        coef, *_ = np.linalg.lstsq(np.c_[grid[:, 2], grid[:, 3], np.ones(len(grid))], xy, rcond=None)
        self.along = coef[1] / np.linalg.norm(coef[1])
        self.across = np.array([self.along[1], -self.along[0]])

    def swath(self, pixel: float) -> str | None:
        for name, first, last in self.swaths:
            if first <= pixel <= last:
                return name
        return None

    def offset(self, x: float, y: float) -> float:
        """Expected distance on the ground (m) between a target at (x, y) and its first azimuth ambiguity."""
        pixel, slant = self.to_radar(x, y)
        sw = self.swath(float(pixel)) if np.isfinite(pixel) else None
        if sw is None:
            return float("nan")
        return self.wavelength * float(slant) * self.prf[sw] / (2 * self.speed)


def ghosts(rows: list[dict], geom: Geometry, db: float = 20, along_tol: float = 0.10,
           across_m: float = 300) -> dict[int, tuple[int, float, float]]:
    """Points that lie where a much brighter point would put its first azimuth ambiguity.

    rows need id, x, y, peak_vv_db, peak_vh_db (as `points.py` measures them). Returns, for each ghost, the id of its
    source, the distance between them along the flight direction (m), and the expected distance (m).
    """
    xy = np.array([[r["x"], r["y"]] for r in rows])
    found = {}
    for i, r in enumerate(rows):
        expected = geom.offset(r["x"], r["y"])
        if not np.isfinite(expected):
            continue
        for j, s in enumerate(rows):
            if s["peak_vv_db"] - r["peak_vv_db"] < db or s["peak_vh_db"] - r["peak_vh_db"] < db:
                continue
            d = xy[j] - xy[i]
            along, across = abs(d @ geom.along), abs(d @ geom.across)
            if across <= across_m and abs(along - expected) <= along_tol * expected:
                found[r["id"]] = (s["id"], round(float(along)), round(expected))
    return found
