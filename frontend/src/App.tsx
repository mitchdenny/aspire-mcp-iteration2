import { useState, useEffect, useCallback } from 'react'
import { MapContainer, TileLayer, Marker, Popup, useMap } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import './App.css'

// Fix for default marker icons in Leaflet with webpack/vite
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
delete (L.Icon.Default.prototype as any)._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
})

interface Weather {
  temperatureC: number | null
  temperatureF: number | null
  humidity: number | null
  windSpeed: number | null
  condition: string | null
  description: string | null
  icon: string | null
  recordedAt: string | null
}

interface City {
  id: number
  name: string
  country: string
  latitude: number
  longitude: number
  weather: Weather | null
}

// API base URL from Vite proxy
const API_BASE = '/api'

async function fetchCities(): Promise<City[]> {
  const response = await fetch(`${API_BASE}/cities`)
  if (!response.ok) {
    throw new Error(`Failed to fetch cities: ${response.status}`)
  }
  const data = await response.json()
  return data.map((city: {
    id: number
    name: string
    country: string
    latitude: number
    longitude: number
    weather: {
      temperatureC: number | null
      temperatureF: number | null
      humidity: number | null
      windSpeed: number | null
      condition: string | null
      description: string | null
      icon: string | null
      recordedAt: string | null
    } | null
  }) => ({
    id: city.id,
    name: city.name,
    country: city.country,
    latitude: city.latitude,
    longitude: city.longitude,
    weather: city.weather ? {
      temperatureC: city.weather.temperatureC,
      temperatureF: city.weather.temperatureF,
      humidity: city.weather.humidity,
      windSpeed: city.weather.windSpeed,
      condition: city.weather.condition,
      description: city.weather.description,
      icon: city.weather.icon,
      recordedAt: city.weather.recordedAt,
    } : null,
  }))
}

function getWeatherColor(tempC: number | null | undefined): string {
  if (tempC === null || tempC === undefined) return '#888888'
  if (tempC <= -10) return '#1E3A8A'
  if (tempC <= 0) return '#3B82F6'
  if (tempC <= 10) return '#06B6D4'
  if (tempC <= 20) return '#22C55E'
  if (tempC <= 30) return '#FFD700'
  if (tempC <= 40) return '#FF8C00'
  return '#FF4500'
}

function createWeatherIcon(city: City): L.DivIcon {
  const temp = city.weather?.temperatureC
  const icon = city.weather?.icon || '❓'
  const color = getWeatherColor(temp)
  
  return L.divIcon({
    className: 'weather-marker',
    html: `
      <div class="marker-container" style="--marker-color: ${color}">
        <div class="marker-icon">${icon}</div>
        <div class="marker-temp">${temp !== null && temp !== undefined ? Math.round(temp) + '°' : '--'}</div>
        <div class="marker-city">${city.name}</div>
      </div>
    `,
    iconSize: [80, 60],
    iconAnchor: [40, 60],
    popupAnchor: [0, -55],
  })
}

// Component to handle map fit to bounds
interface MapControllerProps {
  cities: City[]
  selectedCity: City | null
}

function MapController({ cities, selectedCity }: MapControllerProps) {
  const map = useMap()

  useEffect(() => {
    if (selectedCity) {
      map.flyTo(
        [selectedCity.latitude, selectedCity.longitude],
        10,
        { duration: 1.5 }
      )
    } else if (cities.length > 0) {
      const bounds = L.latLngBounds(
        cities.map(city => [city.latitude, city.longitude])
      )
      map.fitBounds(bounds, { padding: [50, 50] })
    }
  }, [cities, selectedCity, map])

  return null
}

// Weather detail panel component
interface WeatherPanelProps {
  city: City | null
  onClose: () => void
  useCelsius: boolean
  onToggleUnit: () => void
}

function WeatherPanel({ city, onClose, useCelsius, onToggleUnit }: WeatherPanelProps) {
  if (!city) return null

  const weather = city.weather

  return (
    <div className="weather-panel">
      <button className="close-button" onClick={onClose}>✕</button>
      
      <div className="panel-header">
        <h2 className="city-name">{city.name}</h2>
        <p className="country-name">{city.country}</p>
      </div>

      {weather ? (
        <div className="weather-details">
          <div className="weather-main">
            <span className="weather-icon-large">{weather.icon}</span>
            <div className="temperature-display">
              <span className="temperature-value">
                {useCelsius 
                  ? (weather.temperatureC !== null ? Math.round(weather.temperatureC) : '--')
                  : (weather.temperatureF !== null ? Math.round(weather.temperatureF) : '--')
                }°
              </span>
              <button className="unit-toggle" onClick={onToggleUnit}>
                {useCelsius ? 'C' : 'F'}
              </button>
            </div>
          </div>
          
          <p className="weather-condition">{weather.condition}</p>

          <div className="weather-stats">
            <div className="stat">
              <span className="stat-icon">💧</span>
              <span className="stat-label">Humidity</span>
              <span className="stat-value">{weather.humidity ?? '--'}%</span>
            </div>
            <div className="stat">
              <span className="stat-icon">💨</span>
              <span className="stat-label">Wind</span>
              <span className="stat-value">{weather.windSpeed ?? '--'} km/h</span>
            </div>
          </div>

          {weather.recordedAt && (
            <p className="update-time">
              Updated: {new Date(weather.recordedAt).toLocaleTimeString()}
            </p>
          )}
        </div>
      ) : (
        <div className="no-weather">
          <p>No weather data available</p>
          <p className="no-weather-hint">Data will sync shortly</p>
        </div>
      )}

      <div className="coordinates">
        📍 {city.latitude.toFixed(4)}, {city.longitude.toFixed(4)}
      </div>
    </div>
  )
}

function App() {
  const [cities, setCities] = useState<City[]>([])
  const [selectedCity, setSelectedCity] = useState<City | null>(null)
  const [useCelsius, setUseCelsius] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  const loadCities = useCallback(async () => {
    try {
      setError(null)
      const data = await fetchCities()
      setCities(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load cities')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    loadCities()
    // Refresh every 5 minutes
    const interval = setInterval(loadCities, 5 * 60 * 1000)
    return () => clearInterval(interval)
  }, [loadCities])

  const handleRefresh = async () => {
    setRefreshing(true)
    await loadCities()
  }

  const handleMarkerClick = (city: City) => {
    setSelectedCity(city)
  }

  const handleClosePanel = () => {
    setSelectedCity(null)
  }

  const handleToggleUnit = () => {
    setUseCelsius(prev => !prev)
  }

  const handleResetView = () => {
    setSelectedCity(null)
  }

  return (
    <div className="app-container">
      <header className="app-header">
        <h1 className="app-title">🌍 Global Weather Map</h1>
        <p className="app-subtitle">Live weather from 30 cities worldwide</p>
      </header>

      <main className="main-content">
        {loading ? (
          <div className="loading-overlay">
            <div className="loading-spinner" />
            <p>Loading weather data...</p>
          </div>
        ) : error ? (
          <div className="error-banner">
            <span>⚠️ {error}</span>
            <button onClick={handleRefresh}>Retry</button>
          </div>
        ) : null}

        <div className="map-container">
          <MapContainer
            center={[20, 0]}
            zoom={2}
            style={{ height: '100%', width: '100%' }}
            worldCopyJump={true}
          >
            <TileLayer
              attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
            
            <MapController cities={cities} selectedCity={selectedCity} />

            {cities.map(city => (
              <Marker
                key={city.id}
                position={[city.latitude, city.longitude]}
                icon={createWeatherIcon(city)}
                eventHandlers={{
                  click: () => handleMarkerClick(city),
                }}
              >
                <Popup>
                  <div className="popup-content">
                    <strong>{city.name}</strong>
                    {city.weather ? (
                      <>
                        <p className="popup-temp">
                          {city.weather.icon} {Math.round(city.weather.temperatureC ?? 0)}°C
                        </p>
                        <p className="popup-condition">{city.weather.condition}</p>
                      </>
                    ) : (
                      <p className="popup-no-data">No data</p>
                    )}
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>

          <div className="map-controls">
            <button
              className="control-button"
              onClick={handleResetView}
              title="Reset view"
            >
              🌍
            </button>
            <button
              className={`control-button refresh-button ${refreshing ? 'spinning' : ''}`}
              onClick={handleRefresh}
              disabled={refreshing}
              title="Refresh data"
            >
              🔄
            </button>
          </div>

          <WeatherPanel
            city={selectedCity}
            onClose={handleClosePanel}
            useCelsius={useCelsius}
            onToggleUnit={handleToggleUnit}
          />
        </div>
      </main>

      <footer className="app-footer">
        <nav>
          <span className="city-count">{cities.length} cities tracked</span>
          <a href="https://open-meteo.com" target="_blank" rel="noopener noreferrer">
            Powered by Open-Meteo
          </a>
        </nav>
      </footer>
    </div>
  )
}

export default App
