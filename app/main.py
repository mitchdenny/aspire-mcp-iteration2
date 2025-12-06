import contextlib
import datetime
import json
import logging
import os
import random
from typing import Optional

import fastapi
import fastapi.responses
import fastapi.staticfiles
import opentelemetry.instrumentation.fastapi as otel_fastapi
import opentelemetry.instrumentation.redis as otel_redis
import redis
import psycopg
import telemetry


@contextlib.asynccontextmanager
async def lifespan(app):
    telemetry.configure_opentelemetry()
    yield


app = fastapi.FastAPI(lifespan=lifespan)
otel_fastapi.FastAPIInstrumentor.instrument_app(app, exclude_spans=["send"])

# Create a global to store the Redis client.
redis_client = None
otel_redis.RedisInstrumentor().instrument()


def get_redis_client():
    """Get the Redis client instance."""
    global redis_client
    if redis_client is None:
        if cache_uri := os.environ.get("CACHE_URI"):
            try:
                redis_client = redis.from_url(
                    cache_uri,
                    socket_connect_timeout=5,
                    socket_timeout=5,
                    decode_responses=True,
                )
            except Exception as e:
                logger.warning(f"Failed to connect to Redis: {e}")
                redis_client = None
        else:
            logger.info(
                "No CACHE_URI environment variable found, Redis caching disabled"
            )
    return redis_client


def get_db_connection_string() -> str | None:
    """Get the PostgreSQL connection string from environment variables."""
    if uri := os.environ.get("WEATHER_URI"):
        return uri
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


logger = logging.getLogger(__name__)


if not os.path.exists("static"):
    @app.get("/", response_class=fastapi.responses.HTMLResponse)
    async def root():
        """Root endpoint."""
        return "API service is running. Navigate to <a href='/api/weatherforecast'>/api/weatherforecast</a> to see sample data."

@app.get("/api/weatherforecast")
async def weather_forecast(redis_client=fastapi.Depends(get_redis_client)):
    """Weather forecast endpoint."""
    cache_key = "weatherforecast"
    cache_ttl = 5  # 5 seconds cache duration

    # Try to get data from cache.
    if redis_client:
        try:
            cached_data = redis_client.get(cache_key)
            if cached_data:
                logger.info("Returning cached weather forecast data")
                return json.loads(cached_data)
        except Exception as e:
            logger.warning(f"Redis cache read error: {e}")

    # Generate fresh data if not in cache or cache unavailable.
    summaries = [
        "Freezing",
        "Bracing",
        "Chilly",
        "Cool",
        "Mild",
        "Warm",
        "Balmy",
        "Hot",
        "Sweltering",
        "Scorching",
    ]

    forecast = []
    for index in range(1, 6):  # Range 1 to 5 (inclusive)
        temp_c = random.randint(-20, 55)
        forecast_date = datetime.datetime.now() + datetime.timedelta(days=index)
        forecast_item = {
            "date": forecast_date.isoformat(),
            "temperatureC": temp_c,
            "temperatureF": int(temp_c * 9 / 5) + 32,
            "summary": random.choice(summaries),
        }
        forecast.append(forecast_item)

    # Cache the data
    if redis_client:
        try:
            redis_client.setex(cache_key, cache_ttl, json.dumps(forecast))
        except Exception as e:
            logger.warning(f"Redis cache write error: {e}")

    return forecast


@app.get("/health", response_class=fastapi.responses.PlainTextResponse)
async def health_check(redis_client=fastapi.Depends(get_redis_client)):
    """Health check endpoint."""
    if redis_client:
        redis_client.ping()
    return "Healthy"


@app.get("/api/cities")
async def get_cities(redis_client=fastapi.Depends(get_redis_client)):
    """Get all cities with their latest weather data."""
    cache_key = "cities_with_weather"
    cache_ttl = 60  # 1 minute cache
    
    # Try cache first
    if redis_client:
        try:
            cached_data = redis_client.get(cache_key)
            if cached_data:
                logger.info("Returning cached cities data")
                return json.loads(cached_data)
        except Exception as e:
            logger.warning(f"Redis cache read error: {e}")
    
    conn = await get_db_connection()
    if not conn:
        return []
    
    try:
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("""
                    SELECT 
                        c.id,
                        c.name,
                        c.country,
                        c.latitude,
                        c.longitude,
                        w.temperature_c,
                        w.temperature_f,
                        w.humidity,
                        w.wind_speed,
                        w.weather_condition,
                        w.weather_description,
                        w.weather_icon,
                        w.recorded_at
                    FROM cities c
                    LEFT JOIN LATERAL (
                        SELECT * FROM weather_data wd 
                        WHERE wd.city_id = c.id 
                        ORDER BY wd.recorded_at DESC 
                        LIMIT 1
                    ) w ON true
                    ORDER BY c.name
                """)
                
                rows = await cur.fetchall()
                cities = []
                for row in rows:
                    city = {
                        "id": row[0],
                        "name": row[1],
                        "country": row[2],
                        "latitude": float(row[3]),
                        "longitude": float(row[4]),
                        "weather": None
                    }
                    if row[5] is not None:  # Has weather data
                        city["weather"] = {
                            "temperatureC": float(row[5]) if row[5] else None,
                            "temperatureF": float(row[6]) if row[6] else None,
                            "humidity": row[7],
                            "windSpeed": float(row[8]) if row[8] else None,
                            "condition": row[9],
                            "description": row[10],
                            "icon": row[11],
                            "recordedAt": row[12].isoformat() if row[12] else None
                        }
                    cities.append(city)
                
                # Cache the result
                if redis_client:
                    try:
                        redis_client.setex(cache_key, cache_ttl, json.dumps(cities))
                    except Exception as e:
                        logger.warning(f"Redis cache write error: {e}")
                
                return cities
    except Exception as e:
        logger.exception(f"Error fetching cities: {e}")
        return []


@app.get("/api/cities/{city_id}")
async def get_city(city_id: int):
    """Get a specific city with its weather data."""
    conn = await get_db_connection()
    if not conn:
        raise fastapi.HTTPException(status_code=503, detail="Database unavailable")
    
    try:
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("""
                    SELECT 
                        c.id,
                        c.name,
                        c.country,
                        c.latitude,
                        c.longitude
                    FROM cities c
                    WHERE c.id = %s
                """, (city_id,))
                
                row = await cur.fetchone()
                if not row:
                    raise fastapi.HTTPException(status_code=404, detail="City not found")
                
                city = {
                    "id": row[0],
                    "name": row[1],
                    "country": row[2],
                    "latitude": float(row[3]),
                    "longitude": float(row[4]),
                    "weather": None
                }
                
                # Get latest weather
                await cur.execute("""
                    SELECT 
                        temperature_c,
                        temperature_f,
                        humidity,
                        wind_speed,
                        weather_condition,
                        weather_description,
                        weather_icon,
                        recorded_at
                    FROM weather_data
                    WHERE city_id = %s
                    ORDER BY recorded_at DESC
                    LIMIT 1
                """, (city_id,))
                
                weather_row = await cur.fetchone()
                if weather_row:
                    city["weather"] = {
                        "temperatureC": float(weather_row[0]) if weather_row[0] else None,
                        "temperatureF": float(weather_row[1]) if weather_row[1] else None,
                        "humidity": weather_row[2],
                        "windSpeed": float(weather_row[3]) if weather_row[3] else None,
                        "condition": weather_row[4],
                        "description": weather_row[5],
                        "icon": weather_row[6],
                        "recordedAt": weather_row[7].isoformat() if weather_row[7] else None
                    }
                
                return city
    except fastapi.HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error fetching city: {e}")
        raise fastapi.HTTPException(status_code=500, detail="Internal server error")


@app.get("/api/cities/{city_id}/history")
async def get_city_weather_history(city_id: int, hours: int = 24):
    """Get weather history for a city."""
    conn = await get_db_connection()
    if not conn:
        raise fastapi.HTTPException(status_code=503, detail="Database unavailable")
    
    try:
        async with conn:
            async with conn.cursor() as cur:
                await cur.execute("""
                    SELECT 
                        temperature_c,
                        temperature_f,
                        humidity,
                        wind_speed,
                        weather_condition,
                        weather_description,
                        weather_icon,
                        recorded_at
                    FROM weather_data
                    WHERE city_id = %s 
                      AND recorded_at > CURRENT_TIMESTAMP - INTERVAL '%s hours'
                    ORDER BY recorded_at DESC
                """, (city_id, hours))
                
                rows = await cur.fetchall()
                history = []
                for row in rows:
                    history.append({
                        "temperatureC": float(row[0]) if row[0] else None,
                        "temperatureF": float(row[1]) if row[1] else None,
                        "humidity": row[2],
                        "windSpeed": float(row[3]) if row[3] else None,
                        "condition": row[4],
                        "description": row[5],
                        "icon": row[6],
                        "recordedAt": row[7].isoformat() if row[7] else None
                    })
                
                return history
    except Exception as e:
        logger.exception(f"Error fetching weather history: {e}")
        raise fastapi.HTTPException(status_code=500, detail="Internal server error")


# Serve static files directly from root, if the "static" directory exists
if os.path.exists("static"):
    app.mount(
        "/",
        fastapi.staticfiles.StaticFiles(directory="static", html=True),
        name="static"
    )
