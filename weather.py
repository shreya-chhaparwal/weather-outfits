import httpx
from mcp.server.fastmcp import FastMCP

# This creates the server. The name is what Claude will see.
mcp = FastMCP("weather-outfits")

GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def describe_weather_code(code: int) -> str:
    """Turn Open-Meteo's numeric weather code into a plain-English word."""
    if code == 0:
        return "clear sky"
    if code in (1, 2, 3):
        return "partly cloudy to overcast"
    if code in (45, 48):
        return "foggy"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain or drizzle"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "thunderstorms"
    return "unknown"


async def find_city(city: str) -> dict | None:
    """Look up a city name and return its latitude, longitude, and country."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(GEO_URL, params={"name": city, "count": 1})
        r.raise_for_status()
        results = r.json().get("results")
    return results[0] if results else None


@mcp.tool()
async def get_weather(city: str) -> dict:
    """Get the current weather and today's forecast for a city."""
    place = await find_city(city)
    if place is None:
        return {"error": f"Could not find a city called '{city}'."}

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(FORECAST_URL, params={
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,precipitation,wind_speed_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": 1,
        })
        r.raise_for_status()
        data = r.json()

    now = data["current"]
    today = data["daily"]
    return {
        "city": place["name"],
        "country": place.get("country", ""),
        "current": {
            "temperature_c": now["temperature_2m"],
            "feels_like_c": now["apparent_temperature"],
            "wind_kph": now["wind_speed_10m"],
            "precipitation_mm": now["precipitation"],
            "conditions": describe_weather_code(now["weather_code"]),
        },
        "today": {
            "high_c": today["temperature_2m_max"][0],
            "low_c": today["temperature_2m_min"][0],
            "max_rain_chance_pct": today["precipitation_probability_max"][0],
        },
    }


def build_outfit(feels_like_c: float, rain_chance: float, wind_kph: float) -> list[str]:
    """Simple rules that turn weather numbers into clothing items."""
    items = []

    # Temperature rules (based on "feels like")
    if feels_like_c < 0:
        items += ["heavy winter coat", "hat", "gloves", "scarf", "warm boots"]
    elif feels_like_c < 10:
        items += ["warm jacket or coat", "sweater", "long pants"]
    elif feels_like_c < 18:
        items += ["light jacket or hoodie", "long sleeves", "jeans or pants"]
    elif feels_like_c < 25:
        items += ["t-shirt", "light layer for evening", "pants or shorts"]
    else:
        items += ["light breathable clothes", "shorts", "sunscreen", "water bottle"]

    # Rain rule
    if rain_chance >= 40:
        items.append("umbrella or waterproof jacket")

    # Wind rule
    if wind_kph >= 30:
        items.append("windbreaker (it's windy)")

    return items


@mcp.tool()
async def suggest_outfit(city: str) -> dict:
    """Suggest what to wear today in a city, based on the forecast."""
    weather = await get_weather(city)
    if "error" in weather:
        return weather

    current = weather["current"]
    today = weather["today"]
    items = build_outfit(
        feels_like_c=current["feels_like_c"],
        rain_chance=today["max_rain_chance_pct"],
        wind_kph=current["wind_kph"],
    )
    return {
        "city": weather["city"],
        "weather": f"{current['conditions']}, feels like {current['feels_like_c']}°C, "
                   f"high {today['high_c']}°C / low {today['low_c']}°C",
        "suggested_items": items,
    }


if __name__ == "__main__":
    # "stdio" means the server talks to Claude through standard input and output.
    mcp.run(transport="stdio")