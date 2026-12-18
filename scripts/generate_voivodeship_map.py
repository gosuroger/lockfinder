"""Generate a small SVG map dataset from the public-domain GeoJSON boundaries."""

import json
import math
import sys
from pathlib import Path

CAPITALS = {
    "dolnośląskie": [("Wrocław", 17.0385, 51.1079)],
    "kujawsko-pomorskie": [("Bydgoszcz", 18.0084, 53.1235), ("Toruń", 18.5984, 53.0138)],
    "lubelskie": [("Lublin", 22.5684, 51.2465)],
    "lubuskie": [("Gorzów Wielkopolski", 15.2288, 52.7368), ("Zielona Góra", 15.5062, 51.9356)],
    "łódzkie": [("Łódź", 19.4560, 51.7592)],
    "małopolskie": [("Kraków", 19.9450, 50.0647)],
    "mazowieckie": [("Warszawa", 21.0122, 52.2297)],
    "opolskie": [("Opole", 17.9213, 50.6751)],
    "podkarpackie": [("Rzeszów", 22.0047, 50.0412)],
    "podlaskie": [("Białystok", 23.1688, 53.1325)],
    "pomorskie": [("Gdańsk", 18.6466, 54.3520)],
    "śląskie": [("Katowice", 19.0238, 50.2649)],
    "świętokrzyskie": [("Kielce", 20.6286, 50.8661)],
    "warmińsko-mazurskie": [("Olsztyn", 20.4801, 53.7784)],
    "wielkopolskie": [("Poznań", 16.9252, 52.4064)],
    "zachodniopomorskie": [("Szczecin", 14.5528, 53.4285)],
}


def simplify(points, tolerance):
    if len(points) <= 2:
        return points
    start, end = points[0], points[-1]
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = dx * dx + dy * dy
    distance, split = 0.0, 0
    for index, (x, y) in enumerate(points[1:-1], 1):
        t = max(0, min(1, ((x - start[0]) * dx + (y - start[1]) * dy) / length)) if length else 0
        d = (x - start[0] - t * dx) ** 2 + (y - start[1] - t * dy) ** 2
        if d > distance:
            distance, split = d, index
    if distance <= tolerance * tolerance:
        return [start, end]
    return simplify(points[:split + 1], tolerance)[:-1] + simplify(points[split:], tolerance)


def main(source, destination):
    data = json.loads(Path(source).read_text(encoding="utf-8"))
    features = data["features"]
    if len(features) != 16 or {f["properties"]["JPT_NAZWA_"] for f in features} != set(CAPITALS):
        raise ValueError("Unexpected voivodeship dataset")
    points = [p for f in features for ring in f["geometry"]["coordinates"] for p in ring]
    lon_scale = math.cos(math.radians(52))
    left = min(p[0] * lon_scale for p in points)
    top = max(p[1] for p in points)
    width = max(p[0] * lon_scale for p in points) - left
    height = top - min(p[1] for p in points)
    scale = min(580 / width, 530 / height)

    def project(lon, lat):
        return (round(10 + (lon * lon_scale - left) * scale, 2), round(10 + (top - lat) * scale, 2))

    regions = []
    for feature in features:
        name = feature["properties"]["JPT_NAZWA_"]
        if feature["geometry"]["type"] != "Polygon":
            raise ValueError(f"Unexpected geometry: {name}")
        paths = []
        for ring in feature["geometry"]["coordinates"]:
            projected = [project(*point[:2]) for point in ring]
            simplified = simplify(projected, 0.3)
            if len(simplified) < 4:
                simplified = projected
            paths.append("M" + "L".join(f"{x:g},{y:g}" for x, y in simplified) + "Z")
        regions.append({
            "name": "-".join(part[0].upper() + part[1:] for part in name.split("-")),
            "path": "".join(paths),
            "capitals": [{"name": city, "x": project(lon, lat)[0], "y": project(lon, lat)[1]}
                         for city, lon, lat in CAPITALS[name]],
        })
    result = {"viewBox": f"0 0 {math.ceil(width * scale + 20)} {math.ceil(height * scale + 20)}", "regions": regions}
    Path(destination).write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python generate_voivodeship_map.py input.geojson output.json")
    main(sys.argv[1], sys.argv[2])
