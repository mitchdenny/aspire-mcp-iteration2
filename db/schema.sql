-- Weather Database Schema
-- This script is used by Aspire to initialize the weather database

-- Cities table: stores major cities with their coordinates
CREATE TABLE IF NOT EXISTS cities (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL,
    latitude DECIMAL(10, 7) NOT NULL,
    longitude DECIMAL(10, 7) NOT NULL,
    UNIQUE(name, country)
);

-- Weather data table: stores weather observations for each city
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
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_weather_data_city_id ON weather_data(city_id);
CREATE INDEX IF NOT EXISTS idx_weather_data_recorded_at ON weather_data(recorded_at DESC);

-- Seed data: major cities around the world
INSERT INTO cities (name, country, latitude, longitude) VALUES
    ('New York', 'United States', 40.7128, -74.0060),
    ('London', 'United Kingdom', 51.5074, -0.1278),
    ('Tokyo', 'Japan', 35.6762, 139.6503),
    ('Paris', 'France', 48.8566, 2.3522),
    ('Sydney', 'Australia', -33.8688, 151.2093),
    ('Dubai', 'United Arab Emirates', 25.2048, 55.2708),
    ('Singapore', 'Singapore', 1.3521, 103.8198),
    ('Hong Kong', 'China', 22.3193, 114.1694),
    ('Mumbai', 'India', 19.0760, 72.8777),
    ('São Paulo', 'Brazil', -23.5505, -46.6333),
    ('Moscow', 'Russia', 55.7558, 37.6173),
    ('Berlin', 'Germany', 52.5200, 13.4050),
    ('Cairo', 'Egypt', 30.0444, 31.2357),
    ('Lagos', 'Nigeria', 6.5244, 3.3792),
    ('Mexico City', 'Mexico', 19.4326, -99.1332),
    ('Buenos Aires', 'Argentina', -34.6037, -58.3816),
    ('Seoul', 'South Korea', 37.5665, 126.9780),
    ('Istanbul', 'Turkey', 41.0082, 28.9784),
    ('Bangkok', 'Thailand', 13.7563, 100.5018),
    ('Toronto', 'Canada', 43.6532, -79.3832),
    ('Los Angeles', 'United States', 34.0522, -118.2437),
    ('Chicago', 'United States', 41.8781, -87.6298),
    ('Beijing', 'China', 39.9042, 116.4074),
    ('Shanghai', 'China', 31.2304, 121.4737),
    ('Jakarta', 'Indonesia', -6.2088, 106.8456),
    ('Manila', 'Philippines', 14.5995, 120.9842),
    ('Johannesburg', 'South Africa', -26.2041, 28.0473),
    ('Nairobi', 'Kenya', -1.2921, 36.8219),
    ('Rome', 'Italy', 41.9028, 12.4964),
    ('Madrid', 'Spain', 40.4168, -3.7038)
ON CONFLICT (name, country) DO NOTHING;
