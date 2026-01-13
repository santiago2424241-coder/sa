from flask import Flask, request, render_template_string, jsonify
import requests
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
import json
import time

app = Flask(__name__)

CACHE_DISTANCIAS = {}
ORS_API_KEY = "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6IjA3MGY0ZThhYmI2MjRiNzY5ZjFkZDg1ZGQwM2VjYTM4IiwiaCI6Im11cm11cjY0In0="

COORDENADAS_SUGERIDAS = {
    "Barranquilla": (-74.7964, 10.9878),
    "Cartagena": (-75.5144, 10.3910),
    "Santa Marta": (-74.1990, 11.2408),
    "Valledupar": (-73.2532, 10.4631),
    "Monteria": (-75.8877, 8.7479),
    "Sincelejo": (-75.3978, 9.3047),
    "Riohacha": (-72.9071, 11.5444),
}


def decode_polyline(polyline_str):
    """Decodifica un string polyline a coordenadas [lon, lat]"""
    try:
        coords = []
        index = 0
        lat = 0
        lng = 0
        
        while index < len(polyline_str):
            b = 0
            shift = 0
            result = 0
            
            while True:
                b = ord(polyline_str[index]) - 63
                index += 1
                result |= (b & 0x1f) << shift
                shift += 5
                if b < 0x20:
                    break
            
            dlat = ~(result >> 1) if (result & 1) != 0 else (result >> 1)
            lat += dlat
            
            shift = 0
            result = 0
            
            while True:
                b = ord(polyline_str[index]) - 63
                index += 1
                result |= (b & 0x1f) << shift
                shift += 5
                if b < 0x20:
                    break
            
            dlng = ~(result >> 1) if (result & 1) != 0 else (result >> 1)
            lng += dlng
            
            coords.append([lng / 1e5, lat / 1e5])
        
        return coords
    except Exception as e:
        print(f"    ⚠️ Error decodificando polyline: {e}")
        return []


def obtener_distancia_ors(coord1, coord2):
    cache_key = f"{coord1[0]:.4f},{coord1[1]:.4f}-{coord2[0]:.4f},{coord2[1]:.4f}"
    
    if cache_key in CACHE_DISTANCIAS:
        print(f"    💾 Cache")
        return CACHE_DISTANCIAS[cache_key]
    
    try:
        url = "https://api.openrouteservice.org/v2/directions/driving-car"
        
        body = {
            "coordinates": [[coord1[0], coord1[1]], [coord2[0], coord2[1]]],
            "instructions": True,
            "language": "es"
        }
        
        headers = {"Authorization": ORS_API_KEY, "Content-Type": "application/json"}
        
        print(f"    📡 Consultando API...")
        res = requests.post(url, json=body, headers=headers, timeout=10)
        
        print(f"    Status: {res.status_code}")
        
        if res.status_code == 200:
            data = res.json()
            
            if isinstance(data, dict) and "routes" in data and len(data["routes"]) > 0:
                route = data["routes"][0]
                
                if "summary" not in route:
                    print(f"    ❌ Sin summary")
                    return (None, None, None, None)
                    
                distancia_km = route["summary"]["distance"] / 1000
                tiempo_horas = route["summary"]["duration"] / 3600
                
                instrucciones = []
                if "segments" in route:
                    for segment in route["segments"]:
                        if "steps" in segment:
                            for step in segment["steps"]:
                                if "instruction" in step:
                                    instrucciones.append({
                                        "instruccion": step["instruction"],
                                        "distancia": step.get("distance", 0) / 1000,
                                        "duracion": step.get("duration", 0) / 60
                                    })
                
                print(f"    📋 {len(instrucciones)} instrucciones")
                
                geometry = None
                
                if "geometry" in route:
                    geom_data = route["geometry"]
                    
                    if isinstance(geom_data, str):
                        print(f"    🔄 Decodificando polyline (len={len(geom_data)})...")
                        geometry = decode_polyline(geom_data)
                        print(f"    ✅ Geometría: {len(geometry)} puntos")
                        
                    elif isinstance(geom_data, dict) and "coordinates" in geom_data:
                        geometry = geom_data["coordinates"]
                        print(f"    ✅ Geometría dict: {len(geometry)} puntos")
                        
                    elif isinstance(geom_data, list):
                        geometry = geom_data
                        print(f"    ✅ Geometría lista: {len(geometry)} puntos")
                        
                    else:
                        geometry = [[coord1[0], coord1[1]], [coord2[0], coord2[1]]]
                else:
                    geometry = [[coord1[0], coord1[1]], [coord2[0], coord2[1]]]
                
                if not geometry or len(geometry) < 2:
                    geometry = [[coord1[0], coord1[1]], [coord2[0], coord2[1]]]
                
                resultado = (distancia_km, tiempo_horas, geometry, instrucciones)
                CACHE_DISTANCIAS[cache_key] = resultado
                
                print(f"    ✅ {distancia_km:.1f} km / {tiempo_horas:.1f} hrs")
                return resultado
            else:
                print(f"    ❌ Sin rutas")
                return (None, None, None, None)
        
        elif res.status_code == 429:
            print(f"    ⚠️ Límite de API (429)")
            return (None, None, None, None)
            
        else:
            print(f"    ❌ HTTP {res.status_code}")
            return (None, None, None, None)
            
    except Exception as e:
        print(f"    ❌ Error: {type(e).__name__}: {str(e)}")
        return (None, None, None, None)


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Sistema de Gestión de Flotas - GPS</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        .container {
            max-width: 1600px;
            margin: 0 auto;
            display: grid;
            grid-template-columns: 450px 1fr;
            gap: 20px;
        }
        .panel {
            background: white;
            border-radius: 15px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            padding: 25px;
            height: fit-content;
            max-height: 90vh;
            overflow-y: auto;
        }
        .map-container {
            background: white;
            border-radius: 15px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            overflow: hidden;
            height: 85vh;
            position: relative;
        }
        #map { width: 100%; height: 100%; }
        
        /* Navegación GPS */
        .nav-overlay {
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(0,0,0,0.95);
            z-index: 1000;
            display: none;
            flex-direction: column;
        }
        .nav-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            color: white;
        }
        .nav-title {
            font-size: 1.5em;
            font-weight: bold;
            margin-bottom: 10px;
        }
        .nav-stats {
            display: flex;
            gap: 20px;
            font-size: 0.9em;
        }
        .nav-content {
            flex: 1;
            overflow-y: auto;
            padding: 20px;
        }
        .nav-current-step {
            background: #2ecc71;
            color: white;
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 20px;
        }
        .nav-current-instruction {
            font-size: 1.3em;
            font-weight: bold;
            margin-bottom: 10px;
        }
        .nav-current-distance {
            font-size: 1.1em;
            opacity: 0.9;
        }
        .nav-next-steps {
            background: #34495e;
            color: white;
            border-radius: 10px;
            padding: 15px;
        }
        .nav-step {
            padding: 10px;
            border-bottom: 1px solid rgba(255,255,255,0.1);
            display: flex;
            gap: 15px;
            align-items: center;
        }
        .nav-step-number {
            background: #667eea;
            border-radius: 50%;
            width: 30px;
            height: 30px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: bold;
            flex-shrink: 0;
        }
        .nav-footer {
            background: #2c3e50;
            padding: 15px 20px;
            display: flex;
            gap: 10px;
        }
        .btn-nav {
            flex: 1;
            padding: 12px;
            border: none;
            border-radius: 8px;
            font-size: 1em;
            font-weight: 600;
            cursor: pointer;
        }
        .btn-nav-stop {
            background: #e74c3c;
            color: white;
        }
        .btn-nav-recenter {
            background: #3498db;
            color: white;
        }
        
        h1 { color: #333; margin-bottom: 5px; font-size: 1.8em; }
        h2 { color: #667eea; font-size: 1.3em; margin: 20px 0 10px 0; }
        .subtitle { color: #666; margin-bottom: 20px; font-size: 0.9em; }
        
        .vehiculo-card {
            background: #f8f9fa;
            border-radius: 10px;
            padding: 15px;
            margin-bottom: 15px;
            border-left: 4px solid #667eea;
        }
        .vehiculo-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 10px;
        }
        .vehiculo-nombre {
            font-size: 1.1em;
            font-weight: 600;
            color: #333;
        }
        .btn-eliminar {
            background: #e74c3c;
            color: white;
            border: none;
            padding: 5px 12px;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.85em;
        }
        .btn-eliminar:hover { background: #c0392b; }
        
        .ubicacion-input {
            margin-bottom: 15px;
        }
        .ubicacion-input label {
            font-size: 0.85em;
            color: #666;
            display: block;
            margin-bottom: 5px;
        }
        .ubicacion-input input {
            width: 100%;
            padding: 10px;
            border: 2px solid #ddd;
            border-radius: 5px;
            font-size: 0.95em;
        }
        .ubicacion-input input:focus {
            outline: none;
            border-color: #667eea;
        }
        .btn-buscar-mapa {
            background: #3498db;
            color: white;
            border: none;
            padding: 8px 15px;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.85em;
            width: 100%;
            margin-top: 5px;
        }
        .btn-buscar-mapa:hover { background: #2980b9; }
        
        .destino-item {
            background: white;
            padding: 10px;
            border-radius: 8px;
            margin-bottom: 8px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .destino-info {
            flex: 1;
        }
        .destino-nombre {
            font-weight: 600;
            color: #333;
        }
        .destino-coords {
            font-size: 0.8em;
            color: #999;
        }
        .btn-eliminar-destino {
            background: #e74c3c;
            color: white;
            border: none;
            padding: 5px 10px;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.8em;
        }
        
        .btn-add-destino {
            background: #27ae60;
            color: white;
            border: none;
            padding: 10px 15px;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.9em;
            width: 100%;
            margin-top: 10px;
        }
        .btn-add-destino:hover { background: #229954; }
        
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            padding: 12px 25px;
            font-size: 1em;
            border-radius: 8px;
            cursor: pointer;
            font-weight: 600;
            width: 100%;
            margin-top: 15px;
        }
        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 25px rgba(102, 126, 234, 0.4);
        }
        .btn-secondary {
            background: #95a5a6;
            color: white;
            border: none;
            padding: 10px 20px;
            font-size: 0.9em;
            border-radius: 8px;
            cursor: pointer;
            font-weight: 600;
            width: 100%;
            margin-top: 10px;
        }
        .btn-secondary:hover { background: #7f8c8d; }
        
        .alert {
            background: #fff3cd;
            padding: 12px;
            border-radius: 8px;
            margin-bottom: 15px;
            font-size: 0.85em;
            border-left: 4px solid #ffc107;
        }
        
        .resultado-card {
            background: white;
            border-radius: 10px;
            padding: 15px;
            margin-bottom: 15px;
            border-left: 4px solid #27ae60;
        }
        .resultado-vehiculo {
            font-size: 1.1em;
            font-weight: 600;
            color: #27ae60;
            margin-bottom: 8px;
        }
        .resultado-ruta {
            color: #555;
            margin-bottom: 8px;
            font-size: 0.95em;
        }
        .resultado-stats {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
            margin-top: 10px;
        }
        .stat-mini {
            background: #f8f9fa;
            padding: 8px;
            border-radius: 5px;
            text-align: center;
        }
        .stat-mini-label {
            font-size: 0.75em;
            color: #666;
        }
        .stat-mini-value {
            font-size: 1.2em;
            font-weight: bold;
            color: #667eea;
        }
        
        .btn-iniciar-viaje {
            background: #2ecc71;
            color: white;
            border: none;
            padding: 10px 15px;
            border-radius: 5px;
            cursor: pointer;
            font-size: 0.9em;
            width: 100%;
            margin-top: 10px;
            font-weight: 600;
        }
        .btn-iniciar-viaje:hover {
            background: #27ae60;
        }
        
        .loading {
            display: none;
            text-align: center;
            padding: 20px;
        }
        .spinner {
            border: 4px solid #f3f3f3;
            border-top: 4px solid #667eea;
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
            margin: 0 auto 10px;
        }
        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }
        
        .sugerencias {
            background: #f8f9fa;
            border-radius: 5px;
            max-height: 150px;
            overflow-y: auto;
            display: none;
            position: absolute;
            z-index: 1000;
            width: calc(100% - 30px);
            box-shadow: 0 5px 15px rgba(0,0,0,0.2);
        }
        .sugerencia-item {
            padding: 10px;
            cursor: pointer;
            border-bottom: 1px solid #ddd;
        }
        .sugerencia-item:hover {
            background: #667eea;
            color: white;
        }
        
        @media (max-width: 1200px) {
            .container { grid-template-columns: 1fr; }
            .map-container { height: 500px; }
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="panel">
            <h1>🚛 Gestión de Flota GPS</h1>
            <p class="subtitle">Con ubicaciones personalizadas y navegación en tiempo real</p>
            
            <div class="alert">
                <strong>💡 Nuevo:</strong><br>
                • Escribe cualquier dirección o ciudad<br>
                • Haz clic en el mapa para ubicaciones<br>
                • Inicia navegación GPS en tu viaje
            </div>
            
            <h2>Tractomulas</h2>
            
            <div id="vehiculos-container">
                <!-- Los vehículos se agregan aquí -->
            </div>
            
            <button class="btn-secondary" onclick="agregarVehiculo()">
                + Agregar Tractomula
            </button>
            
            <button class="btn-primary" onclick="calcularRutas()">
                🔍 Calcular Rutas Óptimas
            </button>
            
            <div class="loading" id="loading">
                <div class="spinner"></div>
                <p>Calculando rutas óptimas...</p>
            </div>
            
            <div id="resultados-container" style="margin-top: 20px;">
                <!-- Los resultados aparecen aquí -->
            </div>
        </div>
        
        <div class="map-container">
            <div id="map"></div>
            
            <!-- Overlay de Navegación GPS -->
            <div class="nav-overlay" id="nav-overlay">
                <div class="nav-header">
                    <div class="nav-title">🧭 Navegación GPS Activa</div>
                    <div class="nav-stats">
                        <div>📍 <span id="nav-ubicacion-actual">Esperando GPS...</span></div>
                        <div>⏱️ <span id="nav-tiempo-restante">--</span></div>
                        <div>📏 <span id="nav-distancia-restante">--</span></div>
                    </div>
                </div>
                
                <div class="nav-content">
                    <div class="nav-current-step">
                        <div class="nav-current-instruction" id="nav-instruccion-actual">
                            Inicializando navegación...
                        </div>
                        <div class="nav-current-distance" id="nav-distancia-actual">
                            --
                        </div>
                    </div>
                    
                    <div class="nav-next-steps">
                        <h3 style="margin-bottom: 15px;">📋 Próximos Pasos</h3>
                        <div id="nav-proximos-pasos">
                            <!-- Pasos siguientes -->
                        </div>
                    </div>
                </div>
                
                <div class="nav-footer">
                    <button class="btn-nav btn-nav-recenter" onclick="recentrarMapa()">
                        📍 Re-centrar
                    </button>
                    <button class="btn-nav btn-nav-stop" onclick="detenerNavegacion()">
                        ⏹️ Detener Navegación
                    </button>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        const ciudadesSugeridas = {{ coordenadas_json|safe }};
        
        let vehiculos = [];
        let vehiculoCounter = 1;
        let map = L.map('map').setView([10.5, -74.5], 7);
        let resultadosRutas = null;
        let navegacionActiva = false;
        let watchId = null;
        let ubicacionActual = null;
        let rutaActual = null;
        let pasoActual = 0;
        let marcadorUsuario = null;
        
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap'
        }).addTo(map);
        
        // Mostrar ciudades sugeridas
        Object.keys(ciudadesSugeridas).forEach(ciudad => {
            const coord = ciudadesSugeridas[ciudad];
            L.circleMarker([coord[1], coord[0]], {
                radius: 6,
                fillColor: '#999',
                color: 'white',
                weight: 2,
                opacity: 1,
                fillOpacity: 0.7
            }).addTo(map).bindPopup(`<b>${ciudad}</b>`);
        });
        
        // Click en mapa para agregar ubicación
        let esperandoClick = null;
        map.on('click', function(e) {
            if (esperandoClick) {
                const { vehiculoId, tipo } = esperandoClick;
                const lat = e.latlng.lat.toFixed(6);
                const lon = e.latlng.lng.toFixed(6);
                
                if (tipo === 'origen') {
                    const input = document.getElementById(`origen-input-${vehiculoId}`);
                    input.value = `${lat}, ${lon}`;
                    actualizarUbicacion(vehiculoId, 'origen', lat, lon, `Ubicación ${lat}, ${lon}`);
                } else {
                    const input = document.getElementById(`destino-input-${vehiculoId}`);
                    input.value = `${lat}, ${lon}`;
                }
                
                esperandoClick = null;
                map.getContainer().style.cursor = '';
            }
        });
        
        function agregarVehiculo() {
            const id = vehiculoCounter++;
            vehiculos.push({
                id: id,
                nombre: `Tractomula ${id}`,
                origen: {
                    nombre: 'Barranquilla',
                    lat: 10.9878,
                    lon: -74.7964
                },
                destinos: []
            });
            renderizarVehiculos();
        }
        
        function eliminarVehiculo(id) {
            vehiculos = vehiculos.filter(v => v.id !== id);
            renderizarVehiculos();
        }
        
        function buscarEnMapa(vehiculoId, tipo) {
            esperandoClick = { vehiculoId, tipo };
            map.getContainer().style.cursor = 'crosshair';
            alert(`Haz clic en el mapa para seleccionar ${tipo === 'origen' ? 'el origen' : 'un destino'}`);
        }
        
        async function geocodificar(direccion) {
            try {
                const response = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(direccion)}&limit=1`);
                const data = await response.json();
                
                if (data && data.length > 0) {
                    return {
                        lat: parseFloat(data[0].lat),
                        lon: parseFloat(data[0].lon),
                        nombre: data[0].display_name
                    };
                }
                return null;
            } catch (error) {
                console.error('Error en geocodificación:', error);
                return null;
            }
        }
        
        function actualizarUbicacion(vehiculoId, tipo, lat, lon, nombre) {
            const vehiculo = vehiculos.find(v => v.id === vehiculoId);
            if (!vehiculo) return;
            
            if (tipo === 'origen') {
                vehiculo.origen = {
                    nombre: nombre,
                    lat: parseFloat(lat),
                    lon: parseFloat(lon)
                };
            }
        }
        
        async function agregarDestino(vehiculoId) {
            const input = document.getElementById(`destino-input-${vehiculoId}`);
            const valor = input.value.trim();
            
            if (!valor) {
                alert('Escribe una dirección o coordenadas');
                return;
            }
            
            const vehiculo = vehiculos.find(v => v.id === vehiculoId);
            if (!vehiculo) return;
            
            let ubicacion;
            
            // Verificar si son coordenadas (formato: lat, lon)
            const coordMatch = valor.match(/^(-?\d+\.?\d*),\s*(-?\d+\.?\d*)$/);
            if (coordMatch) {
                ubicacion = {
                    lat: parseFloat(coordMatch[1]),
                    lon: parseFloat(coordMatch[2]),
                    nombre: `Ubicación ${coordMatch[1]}, ${coordMatch[2]}`
                };
            } else {
                // Buscar en ciudades sugeridas primero
                const ciudadEncontrada = Object.keys(ciudadesSugeridas).find(
                    c => c.toLowerCase() === valor.toLowerCase()
                );
                
                if (ciudadEncontrada) {
                    const coord = ciudadesSugeridas[ciudadEncontrada];
                    ubicacion = {
                        lat: coord[1],
                        lon: coord[0],
                        nombre: ciudadEncontrada
                    };
                } else {
                    // Geocodificar dirección
                    ubicacion = await geocodificar(valor);
                    if (!ubicacion) {
                        alert('No se pudo encontrar la ubicación. Intenta con coordenadas o una dirección más específica.');
                        return;
                    }
                }
            }
            
            vehiculo.destinos.push(ubicacion);
            input.value = '';
            renderizarVehiculos();
        }
        
        function eliminarDestino(vehiculoId, index) {
            const vehiculo = vehiculos.find(v => v.id === vehiculoId);
            if (vehiculo) {
                vehiculo.destinos.splice(index, 1);
                renderizarVehiculos();
            }
        }
        
        async function cambiarOrigen(vehiculoId) {
            const input = document.getElementById(`origen-input-${vehiculoId}`);
            const valor = input.value.trim();
            
            if (!valor) return;
            
            const coordMatch = valor.match(/^(-?\d+\.?\d*),\s*(-?\d+\.?\d*)$/);
            if (coordMatch) {
                actualizarUbicacion(vehiculoId, 'origen', coordMatch[1], coordMatch[2], `Ubicación ${coordMatch[1]}, ${coordMatch[2]}`);
            } else {
                const ciudadEncontrada = Object.keys(ciudadesSugeridas).find(
                    c => c.toLowerCase() === valor.toLowerCase()
                );
                
                if (ciudadEncontrada) {
                    const coord = ciudadesSugeridas[ciudadEncontrada];
                    actualizarUbicacion(vehiculoId, 'origen', coord[1], coord[0], ciudadEncontrada);
                } else {
                    const ubicacion = await geocodificar(valor);
                    if (ubicacion) {
                        actualizarUbicacion(vehiculoId, 'origen', ubicacion.lat, ubicacion.lon, ubicacion.nombre);
                    }
                }
            }
        }
        
        function renderizarVehiculos() {
            const container = document.getElementById('vehiculos-container');
            
            if (vehiculos.length === 0) {
                container.innerHTML = '<p style="color: #999; text-align: center; padding: 20px;">No hay tractomulas. Agrega una para comenzar.</p>';
                return;
            }
            
            container.innerHTML = vehiculos.map(v => `
                <div class="vehiculo-card">
                    <div class="vehiculo-header">
                        <div class="vehiculo-nombre">🚛 ${v.nombre}</div>
                        <button class="btn-eliminar" onclick="eliminarVehiculo(${v.id})">✕</button>
                    </div>
                    
                    <div class="ubicacion-input">
                        <label>📍 Origen:</label>
                        <input type="text" 
                               id="origen-input-${v.id}" 
                               value="${v.origen.nombre}"
                               placeholder="Escribe ciudad, dirección o coordenadas"
                               onblur="cambiarOrigen(${v.id})">
                        <button class="btn-buscar-mapa" onclick="buscarEnMapa(${v.id}, 'origen')">
                            🗺️ Seleccionar en Mapa
                        </button>
                    </div>
                    
                    <div class="ubicacion-input">
                        <label>🎯 Agregar Destino:</label>
                        <input type="text" 
                               id="destino-input-${v.id}" 
                               placeholder="Ciudad, dirección o coordenadas"
                               onkeypress="if(event.key==='Enter') agregarDestino(${v.id})">
                        <button class="btn-buscar-mapa" onclick="buscarEnMapa(${v.id}, 'destino')">
                            🗺️ Seleccionar en Mapa
                        </button>
                        <button class="btn-add-destino" onclick="agregarDestino(${v.id})">
                            ➕ Agregar Destino
                        </button>
                    </div>
                    
                    <div>
                        <label style="font-size: 0.85em; color: #666; margin-bottom: 8px; display: block;">
                            📋 Destinos (${v.destinos.length}):
                        </label>
                        ${v.destinos.length === 0 
                            ? '<p style="color: #999; font-size: 0.85em; text-align: center; padding: 10px;">Sin destinos</p>'
                            : v.destinos.map((d, idx) => `
                                <div class="destino-item">
                                    <div class="destino-info">
                                        <div class="destino-nombre">${idx + 1}. ${d.nombre}</div>
                                        <div class="destino-coords">${d.lat.toFixed(4)}, ${d.lon.toFixed(4)}</div>
                                    </div>
                                    <button class="btn-eliminar-destino" onclick="eliminarDestino(${v.id}, ${idx})">✕</button>
                                </div>
                            `).join('')
                        }
                    </div>
                </div>
            `).join('');
        }
        
        async function calcularRutas() {
            if (vehiculos.length === 0) {
                alert('Agrega al menos una tractomula');
                return;
            }
            
            const vehiculosValidos = vehiculos.filter(v => v.destinos.length > 0);
            if (vehiculosValidos.length === 0) {
                alert('Asigna al menos un destino a una tractomula');
                return;
            }
            
            document.getElementById('loading').style.display = 'block';
            document.getElementById('resultados-container').innerHTML = '';
            
            const data = vehiculosValidos.map(v => ({
                nombre: v.nombre,
                origen: v.origen,
                destinos: v.destinos
            }));
            
            try {
                const response = await fetch('/optimizar_flota', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ vehiculos: data })
                });
                
                const result = await response.json();
                
                document.getElementById('loading').style.display = 'none';
                
                if (result.error) {
                    alert(result.error);
                    return;
                }
                
                resultadosRutas = result.rutas;
                mostrarResultados(result.rutas);
                dibujarRutasEnMapa(result.rutas);
                
            } catch (error) {
                document.getElementById('loading').style.display = 'none';
                alert('Error al calcular rutas: ' + error.message);
            }
        }
        
        function mostrarResultados(rutas) {
            const container = document.getElementById('resultados-container');
            
            container.innerHTML = '<h2>📊 Resultados</h2>' + rutas.map((ruta, idx) => `
                <div class="resultado-card">
                    <div class="resultado-vehiculo">🚛 ${ruta.vehiculo}</div>
                    <div class="resultado-ruta">
                        <strong>Ruta:</strong> ${ruta.ruta_completa}
                    </div>
                    <div class="resultado-stats">
                        <div class="stat-mini">
                            <div class="stat-mini-label">Distancia</div>
                            <div class="stat-mini-value">${Math.round(ruta.distancia_total)} km</div>
                        </div>
                        <div class="stat-mini">
                            <div class="stat-mini-label">Tiempo</div>
                            <div class="stat-mini-value">${ruta.tiempo_total.toFixed(1)} hrs</div>
                        </div>
                    </div>
                    
                    <button class="btn-iniciar-viaje" onclick="iniciarNavegacion(${idx})">
                        🧭 Iniciar Navegación GPS
                    </button>
                    
                    ${ruta.instrucciones && ruta.instrucciones.length > 0 ? `
                        <button onclick="toggleInstrucciones(${idx})" 
                                style="width: 100%; margin-top: 10px; padding: 8px; background: #3498db; color: white; border: none; border-radius: 5px; cursor: pointer;">
                            📋 Ver Instrucciones Completas
                        </button>
                        <div id="instrucciones-${idx}" style="display: none; margin-top: 10px; max-height: 300px; overflow-y: auto;">
                            ${generarInstruccionesHTML(ruta.instrucciones)}
                        </div>
                    ` : ''}
                </div>
            `).join('');
        }
        
        function generarInstruccionesHTML(instrucciones) {
            let html = '<div style="background: white; border-radius: 5px; padding: 10px;">';
            let paso = 1;
            
            instrucciones.forEach(inst => {
                if (inst.tipo === 'segmento') {
                    html += `
                        <div style="background: #667eea; color: white; padding: 10px; margin: 10px 0; border-radius: 5px; font-weight: bold;">
                            📍 ${inst.desde} → ${inst.hasta}
                            <div style="font-size: 0.85em; font-weight: normal; margin-top: 5px;">
                                ${inst.distancia.toFixed(1)} km • ${(inst.tiempo * 60).toFixed(0)} min
                            </div>
                        </div>
                    `;
                } else {
                    const distKm = inst.distancia;
                    const distText = distKm < 1 
                        ? `${Math.round(distKm * 1000)} m` 
                        : `${distKm.toFixed(1)} km`;
                    
                    html += `
                        <div style="display: flex; gap: 10px; padding: 8px; border-bottom: 1px solid #eee; align-items: start;">
                            <div style="background: #667eea; color: white; border-radius: 50%; width: 25px; height: 25px; display: flex; align-items: center; justify-content: center; font-size: 0.8em; font-weight: bold; flex-shrink: 0;">
                                ${paso}
                            </div>
                            <div style="flex: 1;">
                                <div style="font-size: 0.9em; color: #333;">${inst.instruccion}</div>
                                <div style="font-size: 0.75em; color: #999; margin-top: 3px;">
                                    ${distText} • ${Math.round(inst.duracion)} min
                                </div>
                            </div>
                        </div>
                    `;
                    paso++;
                }
            });
            
            html += '</div>';
            return html;
        }
        
        function toggleInstrucciones(idx) {
            const elem = document.getElementById(`instrucciones-${idx}`);
            if (elem.style.display === 'none') {
                elem.style.display = 'block';
            } else {
                elem.style.display = 'none';
            }
        }
        
        // =============================
        // SISTEMA DE NAVEGACIÓN GPS
        // =============================
        
        function iniciarNavegacion(rutaIdx) {
            if (!navigator.geolocation) {
                alert('Tu dispositivo no soporta GPS');
                return;
            }
            
            rutaActual = resultadosRutas[rutaIdx];
            pasoActual = 0;
            navegacionActiva = true;
            
            document.getElementById('nav-overlay').style.display = 'flex';
            
            // Iniciar seguimiento GPS
            watchId = navigator.geolocation.watchPosition(
                actualizarPosicionGPS,
                errorGPS,
                {
                    enableHighAccuracy: true,
                    timeout: 5000,
                    maximumAge: 0
                }
            );
            
            // Mostrar primera instrucción
            actualizarInterfazNavegacion();
        }
        
        function actualizarPosicionGPS(position) {
            ubicacionActual = {
                lat: position.coords.latitude,
                lon: position.coords.longitude
            };
            
            // Actualizar marcador en mapa
            if (marcadorUsuario) {
                map.removeLayer(marcadorUsuario);
            }
            
            marcadorUsuario = L.marker([ubicacionActual.lat, ubicacionActual.lon], {
                icon: L.divIcon({
                    className: 'gps-marker',
                    html: '<div style="background: #2ecc71; width: 20px; height: 20px; border-radius: 50%; border: 3px solid white; box-shadow: 0 0 10px rgba(0,0,0,0.5);"></div>',
                    iconSize: [20, 20]
                })
            }).addTo(map);
            
            map.setView([ubicacionActual.lat, ubicacionActual.lon], 15);
            
            document.getElementById('nav-ubicacion-actual').textContent = 
                `${ubicacionActual.lat.toFixed(4)}, ${ubicacionActual.lon.toFixed(4)}`;
            
            // Calcular distancia al próximo paso
            verificarProgreso();
        }
        
        function errorGPS(error) {
            console.error('Error GPS:', error);
            document.getElementById('nav-ubicacion-actual').textContent = 'Error GPS';
        }
        
        function calcularDistancia(lat1, lon1, lat2, lon2) {
            const R = 6371; // Radio de la Tierra en km
            const dLat = (lat2 - lat1) * Math.PI / 180;
            const dLon = (lon2 - lon1) * Math.PI / 180;
            const a = 
                Math.sin(dLat/2) * Math.sin(dLat/2) +
                Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
                Math.sin(dLon/2) * Math.sin(dLon/2);
            const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
            return R * c;
        }
        
        function verificarProgreso() {
            if (!ubicacionActual || !rutaActual) return;
            
            // Obtener instrucciones no-segmento
            const instruccionesReales = rutaActual.instrucciones.filter(i => i.tipo !== 'segmento');
            
            if (pasoActual >= instruccionesReales.length) {
                // Llegó al destino
                alert('¡Has llegado a tu destino! 🎉');
                detenerNavegacion();
                return;
            }
            
            // Aquí podrías calcular distancia al próximo punto
            // y avanzar automáticamente cuando esté cerca
            actualizarInterfazNavegacion();
        }
        
        function actualizarInterfazNavegacion() {
            if (!rutaActual) return;
            
            const instruccionesReales = rutaActual.instrucciones.filter(i => i.tipo !== 'segmento');
            
            if (pasoActual < instruccionesReales.length) {
                const instruccion = instruccionesReales[pasoActual];
                
                document.getElementById('nav-instruccion-actual').textContent = instruccion.instruccion;
                
                const distText = instruccion.distancia < 1 
                    ? `${Math.round(instruccion.distancia * 1000)} metros` 
                    : `${instruccion.distancia.toFixed(1)} km`;
                    
                document.getElementById('nav-distancia-actual').textContent = 
                    `En ${distText} (aprox ${Math.round(instruccion.duracion)} min)`;
                
                // Mostrar próximos 3 pasos
                let proximosHTML = '';
                for (let i = pasoActual + 1; i < Math.min(pasoActual + 4, instruccionesReales.length); i++) {
                    const paso = instruccionesReales[i];
                    const dist = paso.distancia < 1 
                        ? `${Math.round(paso.distancia * 1000)}m` 
                        : `${paso.distancia.toFixed(1)}km`;
                    
                    proximosHTML += `
                        <div class="nav-step">
                            <div class="nav-step-number">${i + 1}</div>
                            <div>
                                <div style="font-size: 0.9em;">${paso.instruccion}</div>
                                <div style="font-size: 0.75em; opacity: 0.7; margin-top: 3px;">${dist}</div>
                            </div>
                        </div>
                    `;
                }
                
                document.getElementById('nav-proximos-pasos').innerHTML = proximosHTML || 
                    '<p style="text-align: center; opacity: 0.7;">No hay más instrucciones</p>';
            }
            
            // Actualizar tiempo y distancia restante (calculado desde paso actual)
            let distanciaRestante = 0;
            let tiempoRestante = 0;
            
            for (let i = pasoActual; i < instruccionesReales.length; i++) {
                distanciaRestante += instruccionesReales[i].distancia;
                tiempoRestante += instruccionesReales[i].duracion;
            }
            
            document.getElementById('nav-distancia-restante').textContent = 
                `${distanciaRestante.toFixed(1)} km restantes`;
            document.getElementById('nav-tiempo-restante').textContent = 
                `${Math.round(tiempoRestante)} min restantes`;
        }
        
        function recentrarMapa() {
            if (ubicacionActual) {
                map.setView([ubicacionActual.lat, ubicacionActual.lon], 15);
            }
        }
        
        function detenerNavegacion() {
            if (watchId !== null) {
                navigator.geolocation.clearWatch(watchId);
                watchId = null;
            }
            
            if (marcadorUsuario) {
                map.removeLayer(marcadorUsuario);
                marcadorUsuario = null;
            }
            
            navegacionActiva = false;
            rutaActual = null;
            pasoActual = 0;
            ubicacionActual = null;
            
            document.getElementById('nav-overlay').style.display = 'none';
            map.setView([10.5, -74.5], 7);
        }
        
        let capasRutas = [];
        
        function dibujarRutasEnMapa(rutas) {
            capasRutas.forEach(capa => map.removeLayer(capa));
            capasRutas = [];
            
            const colores = ['#e74c3c', '#3498db', '#2ecc71', '#f39c12', '#9b59b6', '#1abc9c'];
            
            rutas.forEach((ruta, idx) => {
                const color = colores[idx % colores.length];
                
                if (ruta.segmentos_geometria) {
                    ruta.segmentos_geometria.forEach(geom => {
                        const polyline = L.polyline(geom, {
                            color: color,
                            weight: 4,
                            opacity: 0.8
                        }).addTo(map);
                        capasRutas.push(polyline);
                    });
                }
                
                ruta.ruta_orden.forEach((ubicacion, i) => {
                    const isOrigen = i === 0;
                    const isFin = i === ruta.ruta_orden.length - 1;
                    
                    const marker = L.circleMarker([ubicacion.lat, ubicacion.lon], {
                        radius: isOrigen || isFin ? 10 : 7,
                        fillColor: color,
                        color: 'white',
                        weight: 2,
                        opacity: 1,
                        fillOpacity: 0.9
                    }).addTo(map);
                    
                    marker.bindPopup(`
                        <b>${ruta.vehiculo}</b><br>
                        ${i + 1}. ${ubicacion.nombre}
                        ${isOrigen ? '<br>🏁 ORIGEN' : ''}
                        ${isFin ? '<br>🏁 FIN' : ''}
                    `);
                    
                    capasRutas.push(marker);
                });
            });
        }
        
        // Inicializar
        agregarVehiculo();
    </script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML_TEMPLATE, coordenadas_json=json.dumps(COORDENADAS_SUGERIDAS))


@app.route("/optimizar_flota", methods=["POST"])
def optimizar_flota():
    try:
        data = request.get_json()
        vehiculos = data.get("vehiculos", [])
        
        if len(vehiculos) == 0:
            return jsonify({"error": "No hay vehículos"}), 400
        
        resultados = []
        
        for vehiculo in vehiculos:
            nombre = vehiculo["nombre"]
            origen = vehiculo["origen"]
            destinos = vehiculo["destinos"]
            
            if len(destinos) == 0:
                continue
            
            print(f"\n🚛 {nombre}: {origen['nombre']} → {len(destinos)} destinos")
            
            ubicaciones_ruta = [origen] + destinos
            
            n = len(ubicaciones_ruta)
            matriz_dist = [[0.0] * n for _ in range(n)]
            matriz_tiempo = [[0.0] * n for _ in range(n)]
            geometrias = {}
            
            for i in range(n):
                for j in range(n):
                    if i != j:
                        ub1 = ubicaciones_ruta[i]
                        ub2 = ubicaciones_ruta[j]
                        c1 = (ub1['lon'], ub1['lat'])
                        c2 = (ub2['lon'], ub2['lat'])
                        
                        print(f"   Calculando: {ub1['nombre'][:30]} → {ub2['nombre'][:30]}")
                        dist, tiempo, geometry, instrucciones = obtener_distancia_ors(c1, c2)
                        
                        if dist is None:
                            return jsonify({"error": f"Error calculando ruta. Espera 60 segundos."}), 500
                        
                        matriz_dist[i][j] = dist
                        matriz_tiempo[i][j] = tiempo
                        geometrias[(i, j)] = (geometry, instrucciones)
                        
                        time.sleep(2)
            
            if len(destinos) == 1:
                ruta_indices = [0, 1]
            else:
                manager = pywrapcp.RoutingIndexManager(n, 1, 0)
                routing = pywrapcp.RoutingModel(manager)
                
                def distance_callback(from_index, to_index):
                    from_node = manager.IndexToNode(from_index)
                    to_node = manager.IndexToNode(to_index)
                    return int(matriz_dist[from_node][to_node] * 1000)
                
                transit_callback_index = routing.RegisterTransitCallback(distance_callback)
                routing.SetArcCostEvaluatorOfAllVehicles(transit_callback_index)
                
                search_params = pywrapcp.DefaultRoutingSearchParameters()
                search_params.first_solution_strategy = (
                    routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
                )
                
                solution = routing.SolveWithParameters(search_params)
                
                ruta_indices = []
                if solution:
                    index = routing.Start(0)
                    while not routing.IsEnd(index):
                        ruta_indices.append(manager.IndexToNode(index))
                        index = solution.Value(routing.NextVar(index))
            
            ruta_ubicaciones = [ubicaciones_ruta[i] for i in ruta_indices]
            ruta_nombres = [ub['nombre'] for ub in ruta_ubicaciones]
            
            distancia_total = 0
            tiempo_total = 0
            segmentos_geom = []
            todas_instrucciones = []
            
            for i in range(len(ruta_indices) - 1):
                idx1 = ruta_indices[i]
                idx2 = ruta_indices[i + 1]
                
                distancia_total += matriz_dist[idx1][idx2]
                tiempo_total += matriz_tiempo[idx1][idx2]
                
                geom_data = geometrias.get((idx1, idx2), ([], []))
                geom = geom_data[0]
                instrucciones = geom_data[1]
                
                todas_instrucciones.append({
                    "tipo": "segmento",
                    "desde": ubicaciones_ruta[idx1]['nombre'],
                    "hasta": ubicaciones_ruta[idx2]['nombre'],
                    "distancia": matriz_dist[idx1][idx2],
                    "tiempo": matriz_tiempo[idx1][idx2]
                })
                
                todas_instrucciones.extend(instrucciones)
                
                if len(geom) > 0:
                    geom_leaflet = [[coord[1], coord[0]] for coord in geom]
                    segmentos_geom.append(geom_leaflet)
            
            resultados.append({
                "vehiculo": nombre,
                "ruta_orden": ruta_ubicaciones,
                "ruta_completa": " → ".join([ub['nombre'][:25] for ub in ruta_ubicaciones]),
                "distancia_total": distancia_total,
                "tiempo_total": tiempo_total,
                "segmentos_geometria": segmentos_geom,
                "instrucciones": todas_instrucciones
            })
            
            print(f"   ✅ TOTAL: {distancia_total:.0f} km / {tiempo_total:.1f} hrs")
        
        return jsonify({"rutas": resultados})
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("="*60)
    print("🚛 SISTEMA DE GESTIÓN DE FLOTAS CON GPS")
    print("="*60)
    print("📍 Ubicaciones personalizadas")
    print("🗺️  Click en mapa para seleccionar")
    print("🧭 Navegación GPS en tiempo real")
    print("="*60)
    print("🌐 http://localhost:5000")
    print("="*60)
    app.run(host="0.0.0.0", port=5000, debug=True)