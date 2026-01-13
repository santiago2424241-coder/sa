import requests

ORS_API_KEY = "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6IjY0YzZhZDE4MzJjNjQyNmZhN2NhZjNmMjI5YjIwZDYwIiwiaCI6Im11cm11cjY0In0="

def get_distance(coord1, coord2):

    url = "https://api.openrouteservice.org/v2/directions/driving-car"
    
    body = {
        "coordinates": [
            [coord1[0], coord1[1]],
            [coord2[0], coord2[1]]
        ]
    }

    headers = {
        "Authorization": ORS_API_KEY,
        "Content-Type": "application/json"
    }

    res = requests.post(url, json=body, headers=headers).json()

    # VALIDACIÓN por si algo falla
    if "routes" not in res:
        print("❌ ERROR ORS:", res)
        return 0, 0

    distancia_km = res["routes"][0]["summary"]["distance"] / 1000
    tiempo_horas = res["routes"][0]["summary"]["duration"] / 3600

    return distancia_km, tiempo_horas