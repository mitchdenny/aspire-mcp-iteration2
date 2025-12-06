"""Weather sync service that fetches weather data from Open-Meteo API."""
import asyncio
import contextlib
import logging
import os
from datetime import datetime, timezone

import fastapi
import fastapi.responses
import httpx
import psycopg
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

import telemetry

logger = logging.getLogger(__name__)

# Global scheduler
scheduler = AsyncIOScheduler()


def get_db_connection_string() -> str | None:
    """Get the PostgreSQL connection string from environment variables."""
    # Aspire provides the connection string as WEATHER_URI
    if uri := os.environ.get("WEATHER_URI"):
        return uri
    # Fall back to ConnectionStrings format
    if conn_str := os.environ.get("ConnectionStrings__weather"):
        return conn_str
    return None


async def get_db_connection():
    """Create a database connection."""
    conn_str = get_db_connection_string()
    if not conn_str:
        logger.warning("No database connection string found")
        return None
    try:
        return await psycopg.AsyncConnection.connect(conn_str)
    except Exception as e:
        logger.error(f"Failed to connect to database: {e}")
        return None


# Major cities with coordinates for weather tracking
MAJOR_CITIES = [
    ("New York", "United States", 40.7128, -74.0060),
    ("London", "United Kingdom", 51.5074, -0.1278),
    ("Tokyo", "Japan", 35.6762, 139.6503),
    ("Paris", "France", 48.8566, 2.3522),
    ("Sydney", "Australia", -33.8688, 151.2093),
    ("Dubai", "United Arab Emirates", 25.2048, 55.2708),
    ("Singapore", "Singapore", 1.3521, 103.8198),
    ("Hong Kong", "China", 22.3193, 114.1694),
    ("Mumbai", "India", 19.0760, 72.8777),
    ("São Paulo", "Brazil", -23.5505, -46.6333),
    ("Moscow", "Russia", 55.7558, 37.6173),
    ("Berlin", "Germany", 52.5200, 13.4050),
    ("Cairo", "Egypt", 30.0444, 31.2357),
    ("Lagos", "Nigeria", 6.5244, 3.3792),
    ("Mexico City", "Mexico", 19.4326, -99.1332),
    ("Buenos Aires", "Argentina", -34.6037, -58.3816),
    ("Seoul", "South Korea", 37.5665, 126.9780),
    ("Istanbul", "Turkey", 41.0082, 28.9784),
    ("Bangkok", "Thailand", 13.7563, 100.5018),
    ("Toronto", "Canada", 43.6532, -79.3832),
    ("Los Angeles", "United States", 34.0522, -118.2437),
    ("Chicago", "United States", 41.8781, -87.6298),
    ("Beijing", "China", 39.9042, 116.4074),
    ("Shanghai", "China", 31.2304, 121.4737),
    ("Jakarta", "Indonesia", -6.2088, 106.8456),
    ("Manila", "Philippines", 14.5995, 120.9842),
    ("Johannesburg", "South Africa", -26.2041, 28.0473),
    ("Nairobi", "Kenya", -1.2921, 36.8219),
    ("Rome", "Italy", 41.9028, 12.4964),
    ("Madrid", "Spain", 40.4168, -3.7038),
]


async def initialize_database():
    """Create tables and seed initial city data."""
    logger.info("Initializing database schema...")
    
    conn = await get_db_connection()
    if not conn:
        logger.error("Cannot initialize database: no connection")
        return False
    
    try:
        async with conn:
            async with conn.cursor() as cur:
                # Create cities table
                await cur.execute("""
                    CREATE TABLE IF NOT EXISTS cities (
                        id SERIAL PRIMARY KEY,
                        name VARCHAR(100) NOT NULL,
                        country VARCHAR(100) NOT NULL,
                        latitude DECIMAL(10, 7) NOT NULL,
                        longitude DECIMAL(10, 7) NOT NULL,
                        UNIQUE(name, country)
                    )
                """)
                
                # Create weather_data table
                await cur.execute("""
                    CREATE TABLE IF NOT EXISTS weather_data (
                        id SERIAL PRIMARY KEY,
                        city_id INTEGER REFERENCES cities(id) ON DELETE CASCADE,
                        temperature_c DECIMAL(5, 2),
                        temperature_f DECIMAL(5, 2),
                        humidity INTEGER,
                        wind_speed DECIMAL(6, 2),
                        weather_condition VARCHAR(100),
                        weather_description VARCHAR(255),
                        weather_icon VARCHAR(20),
                        recorded_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(city_id, recorded_at)
                    )
                """)
                
                # Create indexes
                await cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_weather_data_city_id 
                    ON weather_data(city_id)
                """)
                await cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_weather_data_recorded_at 
                    ON weather_data(recorded_at DESC)
                """)
                
                # Seed cities
                for name, country, lat, lon in MAJOR_CITIES:
                    await cur.execute("""
                        INSERT INTO cities (name, country, latitude, longitude)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (name, country) DO NOTHING
                    """, (name, country, lat, lon))
                
                await conn.commit()
                
        logger.info("Database initialized successfully")
        return True
        
    except Exception as e:
        logger.exception(f"Error initializing database: {e}")
        return False


def get_weather_code_description(code: int) -> tuple[str, str]:
    """Convert WMO weather code to description and icon."""
    weather_codes = {
        0: ("Clear sky", "☀️"),
        1: ("Mainly clear", "🌤️"),
        2: ("Partly cloudy", "⛅"),
        3: ("Overcast", "☁️"),
        45: ("Fog", "🌫️"),
        48: ("Depositing rime fog", "🌫️"),
        51: ("Light drizzle", "🌧️"),
        53: ("Moderate drizzle", "🌧️"),
        55: ("Dense drizzle", "🌧️"),
        56: ("Light freezing drizzle", "🌨️"),
        57: ("Dense freezing drizzle", "🌨️"),
        61: ("Slight rain", "🌧️"),
        63: ("Moderate rain", "🌧️"),
        65: ("Heavy rain", "🌧️"),
        66: ("Light freezing rain", "🌨️"),
        67: ("Heavy freezing rain", "🌨️"),
        71: ("Slight snow", "❄️"),
        73: ("Moderate snow", "❄️"),
        75: ("Heavy snow", "❄️"),
        77: ("Snow grains", "❄️"),
        80: ("Slight rain showers", "🌦️"),
        81: ("Moderate rain showers", "🌦️"),
        82: ("Violent rain showers", "⛈️"),
        85: ("Slight snow showers", "🌨️"),
        86: ("Heavy snow showers", "🌨️"),
        95: ("Thunderstorm", "⛈️"),
        96: ("Thunderstorm with slight hail", "⛈️"),
        99: ("Thunderstorm with heavy hail", "⛈️"),
    }
    return weather_codes.get(code, ("Unknown", "❓"))


async def fetch_weather_for_city(
    client: httpx.AsyncClient, 
    city_id: int, 
    name: str, 
    lat: float, 
    lon: float
) -> dict | None:
    """Fetch weather data for a single city from Open-Meteo API."""
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
            "timezone": "auto"
        }
        
        response = await client.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        
        current = data.get("current", {})
        temp_c = current.get("temperature_2m")
        weather_code = current.get("weather_code", 0)
        condition, icon = get_weather_code_description(weather_code)
        
        return {
            "city_id": city_id,
            "temperature_c": temp_c,
            "temperature_f": round(temp_c * 9 / 5 + 32, 2) if temp_c is not None else None,
            "humidity": current.get("relative_humidity_2m"),
            "wind_speed": current.get("wind_speed_10m"),
            "weather_condition": condition,
            "weather_description": f"{condition} with {current.get('relative_humidity_2m', 0)}% humidity",
            "weather_icon": icon,
        }
    except Exception as e:
        logger.error(f"Failed to fetch weather for {name}: {e}")
        return None


async def sync_weather_data():
    """Sync weather data for all cities in the database."""
    logger.info("Starting weather sync...")
    
    conn = await get_db_connection()
    if not conn:
        logger.error("Cannot sync weather: no database connection")
        return
    
    try:
        async with conn:
            # Get all cities
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT id, name, latitude, longitude FROM cities"
                )
                cities = await cur.fetchall()
            
            if not cities:
                logger.warning("No cities found in database")
                return
            
            logger.info(f"Syncing weather for {len(cities)} cities")
            
            # Fetch weather for all cities with rate limiting
            async with httpx.AsyncClient(timeout=30.0) as client:
                weather_data = []
                for city_id, name, lat, lon in cities:
                    data = await fetch_weather_for_city(
                        client, city_id, name, float(lat), float(lon)
                    )
                    if data:
                        weather_data.append(data)
                    # Rate limit: Open-Meteo allows 10,000 requests/day
                    await asyncio.sleep(0.1)
            
            # Insert weather data
            if weather_data:
                async with conn.cursor() as cur:
                    for data in weather_data:
                        await cur.execute(
                            """
                            INSERT INTO weather_data 
                            (city_id, temperature_c, temperature_f, humidity, 
                             wind_speed, weather_condition, weather_description, 
                             weather_icon, recorded_at)
                            VALUES (%(city_id)s, %(temperature_c)s, %(temperature_f)s, 
                                    %(humidity)s, %(wind_speed)s, %(weather_condition)s,
                                    %(weather_description)s, %(weather_icon)s, 
                                    CURRENT_TIMESTAMP)
                            ON CONFLICT (city_id, recorded_at) DO UPDATE SET
                                temperature_c = EXCLUDED.temperature_c,
                                temperature_f = EXCLUDED.temperature_f,
                                humidity = EXCLUDED.humidity,
                                wind_speed = EXCLUDED.wind_speed,
                                weather_condition = EXCLUDED.weather_condition,
                                weather_description = EXCLUDED.weather_description,
                                weather_icon = EXCLUDED.weather_icon
                            """,
                            data
                        )
                    await conn.commit()
                
                logger.info(f"Successfully synced weather for {len(weather_data)} cities")
            else:
                logger.warning("No weather data fetched")
                
    except Exception as e:
        logger.exception(f"Error during weather sync: {e}")


@contextlib.asynccontextmanager
async def lifespan(app):
    """Application lifespan handler."""
    telemetry.configure_opentelemetry()
    
    # Initialize database schema and seed data
    await initialize_database()
    
    # Start the scheduler
    scheduler.add_job(
        sync_weather_data,
        trigger=IntervalTrigger(minutes=15),
        id="weather_sync",
        name="Sync weather data every 15 minutes",
        replace_existing=True
    )
    scheduler.start()
    logger.info("Weather sync scheduler started")
    
    # Run initial sync after a short delay (to let DB initialize)
    await asyncio.sleep(2)
    await sync_weather_data()
    
    yield
    
    # Shutdown
    scheduler.shutdown()
    logger.info("Weather sync scheduler stopped")


app = fastapi.FastAPI(lifespan=lifespan)


@app.get("/health", response_class=fastapi.responses.PlainTextResponse)
async def health_check():
    """Health check endpoint."""
    conn = await get_db_connection()
    if conn:
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1")
        return "Healthy"
    return fastapi.responses.PlainTextResponse("Unhealthy", status_code=503)


@app.post("/sync")
async def trigger_sync():
    """Manually trigger a weather sync."""
    await sync_weather_data()
    return {"status": "sync completed"}


@app.get("/status")
async def get_status():
    """Get sync status."""
    conn = await get_db_connection()
    if not conn:
        return {"status": "no database connection"}
    
    try:
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT COUNT(*) FROM cities"
                )
                city_count = (await cur.fetchone())[0]
                
                await cur.execute(
                    """
                    SELECT COUNT(*), MAX(recorded_at) 
                    FROM weather_data 
                    WHERE recorded_at > CURRENT_TIMESTAMP - INTERVAL '1 hour'
                    """
                )
                row = await cur.fetchone()
                weather_count = row[0]
                last_sync = row[1]
                
        return {
            "status": "running",
            "cities": city_count,
            "recent_weather_records": weather_count,
            "last_sync": last_sync.isoformat() if last_sync else None
        }
    except Exception as e:
        logger.exception(f"Error getting status: {e}")
        return {"status": "error", "message": str(e)}
