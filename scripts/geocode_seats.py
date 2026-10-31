"""One-off: canton seats of Guayas via Nominatim, checked against GADM polygons."""
import json, time, urllib.request, urllib.parse
from shapely.geometry import shape, Point
SEATS = {  # GADM NAME_2: (display name, seat search name)
 'AlfredoBaquerizoMoreno': ('Alfredo Baquerizo Moreno', 'Jujan'),
 'Balao': ('Balao', 'Balao'), 'Balzar': ('Balzar', 'Balzar'), 'Colimes': ('Colimes', 'Colimes'),
 'CoronelMarcelinoMaridueña': ('Coronel Marcelino Maridueña', 'Coronel Marcelino Maridueña'),
 'Daule': ('Daule', 'Daule'), 'Durán': ('Durán', 'Durán'), 'ElEmpalme': ('El Empalme', 'Velasco Ibarra'),
 'ElTriunfo': ('El Triunfo', 'El Triunfo'), 'GeneralAntonioElizalde': ('General Antonio Elizalde', 'Bucay'),
 'Guayaquil': ('Guayaquil', 'Guayaquil'), 'IsidroAyora': ('Isidro Ayora', 'Isidro Ayora'),
 'LomasdeSargentillo': ('Lomas de Sargentillo', 'Lomas de Sargentillo'), 'Milagro': ('Milagro', 'Milagro'),
 'Naranjal': ('Naranjal', 'Naranjal'), 'Naranjito': ('Naranjito', 'Naranjito'), 'Nobol': ('Nobol', 'Nobol'),
 'Palestina': ('Palestina', 'Palestina'), 'PedroCarbo': ('Pedro Carbo', 'Pedro Carbo'),
 'Playas': ('Playas', 'General Villamil'), 'Samborondón': ('Samborondón', 'Samborondón'),
 'SanJacintodeYaguachi': ('Yaguachi', 'San Jacinto de Yaguachi'), 'SantaLucia': ('Santa Lucía', 'Santa Lucía'),
 'SimonBolivar': ('Simón Bolívar', 'Simón Bolívar'), 'UrbinaJado': ('Salitre', 'El Salitre'),
}
g = json.load(open('/data/keeling/a/snesbitt/python/alertas/gadm41_ECU_2.json'))
poly = {f['properties']['NAME_2']: shape(f['geometry']) for f in g['features'] if f['properties']['NAME_1'] == 'Guayas'}
out = {}
for k, (disp, q) in SEATS.items():
    url = 'https://nominatim.openstreetmap.org/search?' + urllib.parse.urlencode(
        {'q': f'{q}, Guayas, Ecuador', 'format': 'json', 'limit': 10})
    r = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'climas-tablero-guayas/1.0 (swnesbitt@illinois.edu)'}), timeout=30).read())
    hit = next((x for x in r if x.get('class') == 'place' and x.get('type') in ('city', 'town', 'village', 'hamlet', 'suburb') and poly[k].contains(Point(float(x['lon']), float(x['lat'])))), None)
    if hit: out[k] = {'name': disp, 'seat': q, 'lon': round(float(hit['lon']), 4), 'lat': round(float(hit['lat']), 4)}
    print(k, 'OK' if hit else 'MISS', hit and (hit['lat'], hit['lon'], hit['display_name'][:60]))
    time.sleep(1.2)
json.dump(out, open('scripts/seats.json', 'w'), ensure_ascii=False, indent=0)
