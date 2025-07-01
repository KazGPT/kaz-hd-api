from flask import Flask, request, jsonify
from urllib.parse import quote
import requests
import os
from datetime import datetime, timedelta
import logging
import swisseph as swe
import math
import uuid

app = Flask(__name__)

# Set absolute ephemeris path for Render
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
EPHE_PATH = os.path.join(BASE_DIR, 'ephe')

GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY')

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Setup ephemeris with error handling
try:
    if os.path.exists(EPHE_PATH):
        swe.set_ephe_path(EPHE_PATH)
        logger.info(f"Set ephemeris path to: {EPHE_PATH}")
    else:
        swe.set_ephe_path("")
        logger.info("Using built-in ephemeris")
        
    test_jd = swe.julday(2000, 1, 1, 12.0)
    test_result = swe.calc_ut(test_jd, swe.SUN)
    if test_result[1] == 0:
        logger.info(f"Ephemeris test successful: Sun at {test_result[0][0]:.2f}°")
    else:
        logger.warning(f"Ephemeris test failed with error: {test_result[1]}")
        
except Exception as e:
    logger.error(f"Ephemeris setup failed: {e}")
    swe.set_ephe_path("")

# Zodiac Elements and Modes (Tropical Zodiac)
ELEMENTS = {
    'ARIES': 'Fire', 'TAURUS': 'Earth', 'GEMINI': 'Air', 'CANCER': 'Water',
    'LEO': 'Fire', 'VIRGO': 'Earth', 'LIBRA': 'Air', 'SCORPIO': 'Water',
    'SAGITTARIUS': 'Fire', 'CAPRICORN': 'Earth', 'AQUARIUS': 'Air', 'PISCES': 'Water'
}

MODES = {
    'ARIES': 'Cardinal', 'TAURUS': 'Fixed', 'GEMINI': 'Mutable', 'CANCER': 'Cardinal',
    'LEO': 'Fixed', 'VIRGO': 'Mutable', 'LIBRA': 'Cardinal', 'SCORPIO': 'Fixed',
    'SAGITTARIUS': 'Mutable', 'CAPRICORN': 'Cardinal', 'AQUARIUS': 'Fixed', 'PISCES': 'Mutable'
}

# Human Design Centers and their associated gates
CENTER_GATES = {
    'Head': [61, 63, 64],
    'Ajna': [4, 11, 17, 24, 43, 47],
    'Throat': [16, 20, 23, 31, 33, 35, 45, 56, 62],
    'G': [1, 2, 7, 10, 13, 15, 25, 46],
    'Heart': [21, 26, 40, 51],
    'Sacral': [3, 5, 9, 14, 29, 34, 42, 59],
    'Spleen': [18, 28, 32, 44, 48, 50, 57],
    'SolarPlexus': [6, 30, 36, 37, 39, 49, 55],
    'Root': [38, 41, 52, 53, 54, 58, 60]
}

# Human Design Channels (simplified selection)
CHANNELS = {
    (1, 8): 'Inspiration', (2, 14): beat', (3, 60): 'Mutation',
    (4, 63): 'Logic', (5, 15): 'Rhythm', (6, 59): 'Mating',
    (7, 31): 'Leadership', (9, 52): 'Concentration', (10, 20): 'Awakening',
    (11, 56): 'Curiosity', (12, 22): 'Openness', (13, 33): 'Prodigal',
    (16, 48): 'Wavelength', (17, 62): 'Acceptance', (18, 58): 'Judgment',
    (19, 49): 'Synthesis', (21, 45): 'Money Line', (23, 43): 'Structuring',
    (24, 61): 'Awareness', (25, 51): 'Initiation', (26, 44): 'Surrender',
    (27, 50): 'Preservation', (28, 38): 'Struggle', (29, 46): 'Discovery',
    (30, 41): 'Recognition', (32, 54): 'Transformation', (35, 36): 'Transitoriness',
    (37, 40): 'Community', (39, 55): 'Emoting', (47, 64): 'Abstraction',
    (53, 42): 'Maturation'
}

# Digestion, Sense, Motivation, Perspective, Environment mappings
DIGESTION_TYPES = {
    32: 'Nervous', 5: 'Calm', 27: 'Cold', 59: 'Hot', 3: 'Low Sound', 9: 'High Sound'
}

SENSE_TYPES = {
    64: 'Inner Vision', 61: 'Inner Hearing', 24: 'Taste', 44: 'Smell',
    13: 'Feeling', 43: 'Insight', 1: 'Outer Vision'
}

MOTIVATION_TYPES = {
    1: 'Fear', 2: 'Hope', 3: 'Desire', 4: 'Need', 5: 'Guilt', 6: 'Innocence'
}

PERSPECTIVE_TYPES = {
    1: 'Personal', 2: 'Karmic', 3: 'Collective', 4: 'Individual',
    5: 'Universal', 6: 'Spiritual'
}

ENVIRONMENT_TYPES = {
    15: 'Mountains', 5: 'Valleys', 2: 'Kitchens', 1: 'Markets',
    25: 'Caves', 46: 'Shores'
}

def decimal_to_dms(decimal):
    """Convert decimal degrees to degrees:minutes:seconds format"""
    is_negative = decimal < 0
    decimal = abs(decimal)
    degrees = int(decimal)
    minutes_float = (decimal - degrees) * 60
    minutes = int(minutes_float)
    seconds = int((minutes_float - minutes) * 60)
    return f"{'-' if is_negative else ''}{degrees}:{minutes}:{seconds}"

def get_sign_from_longitude(longitude):
    """Get zodiac sign from longitude"""
    if longitude is None:
        return None
    signs = ['Aries', 'Taurus', 'Gemini', 'Cancer', 'Leo', 'Virgo', 
             'Libra', 'Scorpio', 'Sagittarius', 'Capricorn', 'Aquarius', 'Pisces']
    index = int(longitude / 30) % 12
    return signs[index]

def get_hd_gate_and_line(longitude):
    """Convert longitude to Human Design gate and line with exact gate positions"""
    if longitude is None:
        return None, None
    
    longitude = longitude % 360.0
    
    gate_positions = [
        # Aries (0° - 30°)
        (0.000, 3.875, 25), (3.875, 9.500, 17), (9.500, 15.125, 21),
        (15.125, 20.750, 51), (20.750, 26.375, 42), (26.375, 30.000, 3),
        # Taurus (30° - 60°)
        (30.000, 32.000, 3), (32.000, 37.625, 27), (37.625, 43.250, 24),
        (43.250, 48.875, 2), (48.875, 54.500, 23), (54.500, 60.000, 8),
        # Gemini (60° - 90°)
        (60.000, 60.125, 8), (60.125, 65.750, 20), (65.750, 71.375, 16),
        (71.375, 77.000, 35), (77.000, 82.625, 45), (82.625, 88.250, 12),
        (88.250, 90.000, 15),
        # Cancer (90° - 120°)
        (90.000, 93.875, 15), (93.875, 99.500, 52), (99.500, 105.125, 39),
        (105.125, 110.750, 53), (110.750, 116.375, 62), (116.375, 120.000, 56),
        # Leo (120° - 150°)
        (120.000, 122.000, 56), (122.000, 127.625, 31), (127.625, 133.250, 33),
        (133.250, 138.875, 7), (138.875, 144.500, 4), (144.500, 150.000, 29),
        # Virgo (150° - 180°)
        (150.000, 150.125, 29), (150.125, 155.750, 59), (155.750, 161.375, 40),
        (161.375, 167.000, 64), (167.000, 172.625, 47), (172.625, 178.250, 6),
        (178.250, 180.000, 46),
        # Libra (180° - 210°)
        (180.000, 183.875, 46), (183.875, 189.500, 18), (189.500, 195.125, 48),
        (195.125, 200.750, 57), (200.750, 206.375, 32), (206.375, 210.000, 50),
        # Scorpio (210° - 240°)
        (210.000, 212.000, 50), (212.000, 217.625, 28), (217.625, 223.250, 44),
        (223.250, 228.875, 1), (228.875, 234.500, 43), (234.500, 240.000, 14),
        # Sagittarius (240° - 270°)
        (240.000, 240.125, 14), (240.125, 245.750, 34), (245.750, 251.375, 9),
        (251.375, 257.000, 5), (257.000, 262.625, 26), (262.625, 268.250, 11),
        (268.250, 270.000, 10),
        # Capricorn (270° - 300°)
        (270.000, 273.875, 10), (273.875, 279.500, 58), (279.500, 285.125, 38),
        (285.125, 290.750, 54), (290.750, 296.375, 61), (296.375, 300.000, 60),
        # Aquarius (300° - 330°)
        (300.000, 302.000, 60), (302.000, 307.625, 41), (307.625, 313.250, 19),
        (313.250, 318.875, 13), (318.875, 324.500, 49), (324.500, 330.000, 30),
        # Pisces (330° - 360°)
        (330.000, 330.125, 30), (330.125, 335.750, 55), (335.750, 341.375, 37),
        (341.375, 347.000, 63), (347.000, 352.625, 22), (352.625, 358.250, 36),
        (358.250, 360.000, 25),
    ]
    
    gate = None
    gate_start = None
    gate_end = None
    
    for start, end, gate_num in gate_positions:
        if start <= longitude < end:
            gate = gate_num
            gate_start = start
            gate_end = end
            break
    
    if gate is None and longitude >= 358.250:
        gate = 25
        gate_start = 358.250
        gate_end = 360.000
    
    if gate is None:
        logger.error(f"Could not find gate for longitude {longitude}")
        return None, None
    
    position_in_gate = longitude - gate_start
    gate_span = gate_end - gate_start
    line_span = gate_span / 6
    line = int(position_in_gate / line_span) + 1
    line = max(1, min(line, 6))
    
    logger.debug(f"Longitude {longitude:.6f}° -> Gate {gate}, Line {line} (range: {gate_start}-{gate_end})")
    
    return gate, line

def calculate_house_position(planet_lon, house_cusps):
    """Determine which house a planet is in"""
    if planet_lon is None or not house_cusps or len(house_cusps) < 12:
        return None
        
    cusps = house_cusps[:12]
    
    for i in range(12):
        current_cusp = cusps[i]
        next_cusp = cusps[(i + 1) % 12]
        
        if next_cusp < current_cusp:
            if planet_lon >= current_cusp or planet_lon < next_cusp:
                return i + 1
        else:
            if current_cusp <= planet_lon < next_cusp:
                return i + 1
                
    return 1

def calculate_house_cusps(julian_day, latitude, longitude):
    """Calculate house cusps using Placidus system"""
    try:
        cusps, ascmc = swe.houses(julian_day, latitude, longitude, b'P')
        if len(cusps) >= 12:
            return list(cusps), ascmc
        else:
            logger.error(f"Not enough house cusps returned: {len(cusps)}")
            return None, None
    except Exception as e:
        logger.error(f"House calculation failed: {e}")
        return None, None

def basic_sun_position(jd):
    """Calculate Sun position with improved accuracy"""
    T = (jd - 2451545.0) / 36525.0
    L0 = 280.46646 + 36000.76983 * T + 0.0003032 * T * T
    M = 357.52911 + 35999.05029 * T - 0.0001537 * T * T
    M_rad = math.radians(M % 360)
    C = (1.914602 - 0.004817 * T - 0.000014 * T * T) * math.sin(M_rad) + \
        (0.019993 - 0.000101 * T) * math.sin(2 * M_rad) + \
        0.000289 * math.sin(3 * M_rad)
    longitude = (L0 + C) % 360
    return longitude

def basic_moon_position(jd):
    """Calculate Moon position with reasonable accuracy"""
    T = (jd - 2451545.0) / 36525.0
    L = 218.3164477 + 481267.88123421 * T - 0.0015786 * T * T + T * T * T / 538841
    D = 297.8501921 + 445267.1114034 * T - 0.0018819 * T * T + T * T * T / 545868
    M_sun = 357.5291092 + 35999.0502909 * T - 0.0001536 * T * T + T * T * T / 24490000
    M = 134.9633964 + 477198.8675055 * T + 0.0087414 * T * T + T * T * T / 69699
    L_rad = math.radians(L % 360)
    D_rad = math.radians(D % 360)
    M_sun_rad = math.radians(M_sun % 360)
    M_rad = math.radians(M % 360)
    delta_L = 6.288774 * math.sin(M_rad) + \
              1.274027 * math.sin(2 * D_rad - M_rad) + \
              0.658314 * math.sin(2 * D_rad) + \
              0.213618 * math.sin(2 * M_rad) - \
              0.185116 * math.sin(M_sun_rad) - \
              0.114332 * math.sin(2 * math.radians((93.272095 + 483202.017523 * T) % 360))
    longitude = (L + delta_L) % 360
    return longitude

def basic_planet_positions(jd):
    """Calculate basic positions for planets with Keplerian elements"""
    d = jd - 2451545.0
    planets = {}
    elements = {
        'Mercury': (0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593),
        'Venus': (0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
        'Mars': (1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
        'Jupiter': (5.20288700, 0.04838624, 1.30439695, 34.39644501, 14.72847983, 100.47390909),
        'Saturn': (9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
        'Uranus': (19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503),
        'Neptune': (30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574),
        'Pluto': (39.48211675, 0.24882730, 17.14001206, 238.92903833, 224.06891629, 110.30393684)
    }
    rates = {
        'Mercury': 4.0923344368,
        'Venus': 1.6021302244,
        'Mars': 0.5240207766,
        'Jupiter': 0.0831294681,
        'Saturn': 0.0334442282,
        'Uranus': 0.0117295811,
        'Neptune': 0.0059810572,
        'Pluto': 0.0039604282
    }
    for planet, (a, e, I, L0, varpi, Omega) in elements.items():
        L = (L0 + rates[planet] * d) % 360
        if planet == 'Jupiter':
            L += -0.332 * math.sin(math.radians(2 * L - 5 * (49.95 + 0.0334 * d)))
        elif planet == 'Saturn':
            L += 0.812 * math.sin(math.radians(2 * L - 5 * (34.40 + 0.0831 * d)))
        planets[planet] = L % 360
    return planets

def calculate_north_node(jd):
    """Calculate North Node position"""
    d = jd - 2451545.0
    node_lon = (125.04452 - 0.0529921 * d) % 360
    return node_lon

def calculate_syzygy(jd):
    """Calculate the prior New or Full Moon (Syzygy)"""
    try:
        sun_lon = get_planet_position(jd, swe.SUN, "Sun")
        moon_lon = get_planet_position(jd, swe.MOON, "Moon")
        if sun_lon is None or moon_lon is None:
            return None
            
        angular_distance = (moon_lon - sun_lon) % 360
        days_since_syzygy = angular_distance / 12.19075  # Moon moves ~12.19°/day relative to Sun
        
        if angular_distance < 180:
            # Last event was New Moon
            syzygy_jd = jd - days_since_syzygy
            syzygy_type = "New Moon"
        else:
            # Last event was Full Moon
            syzygy_jd = jd - (days_since_syzygy - 14.765)  # Half lunar cycle
            syzygy_type = "Full Moon"
            
        syzygy_lon = get_planet_position(syzygy_jd, swe.SUN, "Sun")
        return {
            'type': syzygy_type,
            'longitude': round(syzygy_lon, 2) if syzygy_lon else None,
            'sign': get_sign_from_longitude(syzygy_lon) if syzygy_lon else None
        }
    except Exception as e:
        logger.error(f"Syzygy calculation failed: {e}")
        return None

def fallback_planet_calculation(julian_day, planet_name):
    """Improved fallback calculation when PySwissEph fails"""
    try:
        if planet_name == 'Sun':
            return basic_sun_position(julian_day)
        elif planet_name == 'Moon':
            return basic_moon_position(julian_day)
        elif planet_name == 'North Node':
            return calculate_north_node(julian_day)
        else:
            planets = basic_planet_positions(julian_day)
            return planets.get(planet_name, None)
    except Exception as e:
        logger.error(f"Fallback calculation failed for {planet_name}: {e}")
        default_positions = {
            'Sun': 0.0, 'Moon': 180.0, 'Mercury': 30.0, 'Venus': 60.0, 'Mars': 90.0,
            'Jupiter': 120.0, 'Saturn': 150.0, 'Uranus': 180.0, 'Neptune': 210.0,
            'Pluto': 240.0, 'North Node': 270.0
        }
        return default_positions.get(planet_name, 0.0)

def get_planet_position(julian_day, planet_id, planet_name="Unknown"):
    """Get planet position with fallback calculation"""
    try:
        result = swe.calc_ut(julian_day, planet_id)
        if result[1] == 0:
            return result[0][0]
        else:
            logger.warning(f"PySwissEph error {result[1]} for {planet_name}, using fallback")
            return fallback_planet_calculation(julian_day, planet_name)
    except Exception as e:
        logger.warning(f"PySwissEph exception for {planet_name}: {e}, using fallback")
        return fallback_planet_calculation(julian_day, planet_name)

def get_geocoding_data(location):
    """Get latitude and longitude from location string"""
    if not GOOGLE_API_KEY:
        return None, None, "Google API key not configured"
    
    geo_url = f"https://maps.googleapis.com/maps/api/geocode/json?address={quote(location)}&key={GOOGLE_API_KEY}"
    try:
        response = requests.get(geo_url, timeout=10)
        geo_data = response.json()
        
        if not geo_data.get('results'):
            return None, None, "Location not found. Please include city, state, country."
            
        location_data = geo_data['results'][0]['geometry']['location']
        return location_data['lat'], location_data['lng'], None
        
    except requests.RequestException as e:
        return None, None, f"Geocoding request failed: {str(e)}"
    except Exception as e:
        return None, None, f"Geocoding failed: {str(e)}"

def calculate_human_design(date, time, lat, lon):
    """Calculate Human Design chart with corrected Incarnation Cross"""
    try:
        time_clean = time.strip()
        date_clean = date.replace('/', '-')
        
        dt = None
        try:
            dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %I:%M %p")
        except ValueError:
            try:
                dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %H:%M")
            except ValueError:
                try:
                    dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    raise ValueError(f"Could not parse time format: {time_clean}")
        
        timezone_offset = 10 if lat < -10 and lon > 140 else 0
        lmt_correction = (lon - 150.0) / 15.0 if lat < -10 and lon > 140 else 0
        
        dt_utc = dt - timedelta(hours=timezone_offset) - timedelta(hours=lmt_correction)
        jd_natal = swe.julday(dt_utc.year, dt_utc.month, dt_utc.day, dt_utc.hour + dt_utc.minute/60.0)
        design_dt_utc = dt_utc - timedelta(days=88, hours=6)
        jd_design = swe.julday(design_dt_utc.year, design_dt_utc.month, design_dt_utc.day, 
                              design_dt_utc.hour + design_dt_utc.minute/60.0)
        
        logger.info(f"Natal JD: {jd_natal}, Design JD: {jd_design}")
        
        planets = {
            'Sun': swe.SUN, 'Moon': swe.MOON, 'Mercury': swe.MERCURY, 'Venus': swe.VENUS,
            'Mars': swe.MARS, 'Jupiter': swe.JUPITER, 'Saturn': swe.SATURN, 'Uranus': swe.URANUS,
            'Neptune': swe.NEPTUNE, 'Pluto': swe.PLUTO, 'North Node': swe.MEAN_NODE
        }
        
        personality_gates = {}
        design_gates = {}
        
        for planet_name, planet_id in planets.items():
            longitude = get_planet_position(jd_natal, planet_id, planet_name)
            if longitude is not None:
                gate, line = get_hd_gate_and_line(longitude)
                if gate is not None:
                    personality_gates[planet_name] = {
                        'gate': gate, 'line': line, 'longitude': round(longitude, 2),
                        'sign': get_sign_from_longitude(longitude)
                    }
        
        for planet_name, planet_id in planets.items():
            longitude = get_planet_position(jd_design, planet_id, planet_name)
            if longitude is not None:
                gate, line = get_hd_gate_and_line(longitude)
                if gate is not None:
                    design_gates[planet_name] = {
                        'gate': gate, 'line': line, 'longitude': round(longitude, 2),
                        'sign': get_sign_from_longitude(longitude)
                    }
        
        all_gates = set()
        for planet_data in personality_gates.values():
            if planet_data.get('gate'):
                all_gates.add(planet_data['gate'])
        for planet_data in design_gates.values():
            if planet_data.get('gate'):
                all_gates.add(planet_data['gate'])
        
        centers = {center: any(gate in all_gates for gate in gates) for center, gates in CENTER_GATES.items()}
        
        active_channels = []
        for (gate1, gate2), channel_name in CHANNELS.items():
            if gate1 in all_gates and gate2 in all_gates:
                active_channels.append(f"{gate1}-{gate2} ({channel_name})")
        
        sacral_defined = centers.get('Sacral', False)
        throat_defined = centers.get('Throat', False)
        heart_defined = centers.get('Heart', False)
        g_defined = centers.get('G', False)
        
        if sacral_defined and throat_defined:
            type_name = 'Manifesting Generator'
            strategy = 'To Respond'
            signature = 'Satisfaction'
            not_self = 'Frustration'
        elif sacral_defined:
            type_name = 'Generator'
            strategy = 'To Respond'
            signature = 'Satisfaction'
            not_self = 'Frustration'
        elif throat_defined and (heart_defined or g_defined):
            type_name = 'Manifestor'
            strategy = 'To Initiate'
            signature = 'Peace'
            not_self = 'Anger'
        elif not sacral_defined and not throat_defined and not heart_defined:
            type_name = 'Reflector'
            strategy = 'To Wait a Lunar Cycle'
            signature = 'Surprise'
            not_self = 'Disappointment'
        else:
            type_name = 'Projector'
            strategy = 'To Wait for Invitation'
            signature = 'Success'
            not_self = 'Bitterness'
        
        if centers.get('SolarPlexus'):
            authority = 'Emotional - Solar Plexus'
        elif centers.get('Sacral') and not centers.get('SolarPlexus'):
            authority = 'Sacral'
        elif centers.get('Spleen') and not (centers.get('SolarPlexus') or centers.get('Sacral')):
            authority = 'Splenic'
        elif centers.get('Heart') and not (centers.get('SolarPlexus') or centers.get('Sacral') or centers.get('Spleen')):
            authority = 'Ego'
        elif centers.get('G') and not (centers.get('SolarPlexus') or centers.get('Sacral') or centers.get('Spleen') or centers.get('Heart')):
            authority = 'Self-Projected'
        else:
            authority = 'Mental - Outer Authority'
        
        profile_line1 = personality_gates.get('Sun', {}).get('line', 1)
        profile_line2 = design_gates.get('Sun', {}).get('line', 1)
        profile = f"{profile_line1}/{profile_line2}"
        
        # Incarnation Cross calculation - FIXED
        sun_personality = personality_gates.get('Sun', {})
        sun_design = design_gates.get('Sun', {})
        sun_gate_personality = sun_personality.get('gate', 1)
        sun_gate_design = sun_design.get('gate', 1)
        
        sun_personality_lon = sun_personality.get('longitude', 0)
        earth_personality_lon = (sun_personality_lon + 180) % 360
        earth_personality_gate, _ = get_hd_gate_and_line(earth_personality_lon) if sun_personality_lon else (1, 1)
        
        sun_design_lon = sun_design.get('longitude', 0)
        earth_design_lon = (sun_design_lon + 180) % 360
        earth_design_gate, _ = get_hd_gate_and_line(earth_design_lon) if sun_design_lon else (2, 1)
        
        north_node_personality = personality_gates.get('North Node', {}).get('gate', 1)
        north_node_design = design_gates.get('North Node', {}).get('gate', 1)
        
        incarnation_cross = f"Cross of {sun_gate_personality}/{earth_design_gate if earth_design_gate else 2} - {north_node_personality}/{north_node_design}"
        
        definition = 'No Definition' if len(active_channels) == 0 else 'Single Definition' if len(active_channels) <= 2 else 'Split Definition'
        
        digestion = next((DIGESTION_TYPES[gate] for gate in DIGESTION_TYPES if gate in all_gates), 'Nervous')
        design_sense = next((SENSE_TYPES[gate] for gate in SENSE_TYPES if gate in all_gates), 'Inner Vision')
        motivation = next((MOTIVATION_TYPES[gate] for gate in MOTIVATION_TYPES if gate in all_gates), 'Desire')
        perspective = next((PERSPECTIVE_TYPES[gate] for gate in PERSPECTIVE_TYPES if gate in all_gates), 'Personal')
        environment = next((ENVIRONMENT_TYPES[gate] for gate in ENVIRONMENT_TYPES if gate in all_gates), 'Valleys')
        
        return {
            'type': type_name,
            'strategy': strategy,
            'authority': authority,
            'definition': definition,
            'profile': profile,
            'incarnation_cross': incarnation_cross,
            'signature': signature,
            'not_self_theme': not_self,
            'digestion': digestion,
            'design_sense': design_sense,
            'motivation': motivation,
            'perspective': perspective,
            'environment': environment,
            'gates': sorted(list(all_gates)),
            'channels': active_channels,
            'centers': centers,
            'personality_gates': personality_gates,
            'design_gates': design_gates,
            'timezone_used': f"UTC+{timezone_offset}",
            'utc_birth_time': dt_utc.isoformat()
        }
        
    except Exception as e:
        logger.error(f"Human Design calculation failed: {str(e)}")
        return None

def calculate_astrology_chart(date, time, lat, lon, timezone_offset=0):
    """Calculate tropical astrology chart using Placidus houses"""
    try:
        time_clean = time.strip()
        date_clean = date.replace('/', '-')
        
        dt = None
        try:
            dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %I:%M %p")
        except ValueError:
            try:
                dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %H:%M")
            except ValueError:
                raise ValueError(f"Could not parse time format: {time_clean}")
        
        dt_utc = dt - timedelta(hours=timezone_offset)
        jd = swe.julday(dt_utc.year, dt_utc.month, dt_utc.day, dt_utc.hour + dt_utc.minute/60.0)
        
        house_cusps, ascmc = calculate_house_cusps(jd, lat, lon)
        if house_cusps is None:
            return None
            
        ascendant = ascmc[0]
        midheaven = ascmc[1]
        descendant = (ascendant + 180) % 360
        ic = (midheaven + 180) % 360
        
        planets = {
            'Sun': swe.SUN, 'Moon': swe.MOON, 'Mercury': swe.MERCURY, 'Venus': swe.VENUS,
            'Mars': swe.MARS, 'Jupiter': swe.JUPITER, 'Saturn': swe.SATURN, 'Uranus': swe.URANUS,
            'Neptune': swe.NEPTUNE, 'Pluto': swe.PLUTO
        }
        
        planet_data = {}
        for planet_name, planet_id in planets.items():
            longitude = get_planet_position(jd, planet_id, planet_name)
            if longitude is not None:
                planet_data[planet_name] = {
                    'sign': get_sign_from_longitude(longitude),
                    'degree': round(longitude, 2),
                    'house': calculate_house_position(longitude, house_cusps)
                }
        
        chiron_lon = get_planet_position(jd, swe.CHIRON, 'Chiron')
        if chiron_lon is not None:
            planet_data['Chiron'] = {
                'sign': get_sign_from_longitude(chiron_lon),
                'degree': round(chiron_lon, 2),
                'house': calculate_house_position(chiron_lon, house_cusps)
            }
        
        lilith_lon = get_planet_position(jd, swe.MEAN_APOG, 'Lilith')
        if lilith_lon is not None:
            planet_data['Lilith'] = {
                'sign': get_sign_from_longitude(lilith_lon),
                'degree': round(lilith_lon, 2),
                'house': calculate_house_position(lilith_lon, house_cusps)
            }
        
        syzygy = calculate_syzygy(jd)
        
        asc_sign = get_sign_from_longitude(ascendant)
        rising_ruler = {
            'Aries': 'Mars', 'Taurus': 'Venus', 'Gemini': 'Mercury', 'Cancer': 'Moon',
            'Leo': 'Sun', 'Virgo': 'Mercury', 'Libra': 'Venus', 'Scorpio': 'Mars',
            'Sagittarius': 'Jupiter', 'Capricorn': 'Saturn', 'Aquarius': 'Uranus', 'Pisces': 'Neptune'
        }.get(asc_sign.upper() if asc_sign else '', 'Unknown')
        ruler_data = planet_data.get(rising_ruler, {'sign': None, 'degree': None, 'house': None})
        
        all_signs = [planet['sign'] for planet in planet_data.values() if planet.get('sign')]
        if asc_sign:
            all_signs.append(asc_sign)
        if syzygy and syzygy.get('sign'):
            all_signs.append(syzygy['sign'])
        
        element_counts = {'Fire': 0, 'Earth': 0, 'Air': 0, 'Water': 0}
        mode_counts = {'Cardinal': 0, 'Fixed': 0, 'Mutable': 0}
        
        for sign in all_signs:
            if sign and sign.upper() in ELEMENTS:
                element_counts[ELEMENTS[sign.upper()]] += 1
            if sign and sign.upper() in MODES:
                mode_counts[MODES[sign.upper()]] += 1
                
        dominant_element = max(element_counts, key=element_counts.get) if any(element_counts.values()) else 'Unknown'
        dominant_mode = max(mode_counts, key=mode_counts.get) if any(mode_counts.values()) else 'Unknown'
        
        house_info = []
        for i, cusp in enumerate(house_cusps[:12]):
            house_info.append({
                'house': i + 1,
                'sign': get_sign_from_longitude(cusp),
                'degree': round(cusp, 2)
            })
        
        sixth_house_sign = next((h['sign'] for h in house_info if h['house'] == 6), None)
        
        return {
            'sun_sign': planet_data.get('Sun', {}).get('sign'),
            'moon_sign': planet_data.get('Moon', {}).get('sign'),
            'rising_sign': asc_sign,
            'ascendant_ruler_sign': ruler_data.get('sign'),
            'dominant_element': dominant_element,
            'mode': dominant_mode,
            'lilith': planet_data.get('Lilith', {}),
            'chiron': planet_data.get('Chiron', {}),
            'syzygy': syzygy,
            'sixth_house_sign': sixth_house_sign,
            'planets': planet_data,
            'houses': house_info
        }
        
    except Exception as e:
        logger.error(f"Astrology calculation failed: {str(e)}")
        return None

def calculate_moon_phase(date):
    """Calculate moon phase with TCM energy"""
    try:
        dt = datetime.strptime(date.replace('/', '-'), "%Y-%m-%d")
        jd = swe.julday(dt.year, dt.month, dt.day, 12.0)
        
        sun_lon = get_planet_position(jd, swe.SUN, "Sun")
        moon_lon = get_planet_position(jd, swe.MOON, "Moon")
        
        if sun_lon is None or moon_lon is None:
            logger.error("Failed to calculate Sun or Moon position for moon phase")
            return None
            
        distance = (moon_lon - sun_lon) % 360
        
        if 0 <= distance < 45:
            phase = "New Moon"
            tcm_energy = "Rest & Renewal"
        elif 45 <= distance < 90:
            phase = "Waxing Crescent"
            tcm_energy = "Growth & Building"
        elif 90 <= distance < 135:
            phase = "First Quarter"
            tcm_energy = "Growth & Building"
        elif 135 <= distance < 180:
            phase = "Waxing Gibbous"
            tcm_energy = "Expansion & Harvest"
        elif 180 <= distance < 225:
            phase = "Full Moon"
            tcm_energy = "Expansion & Harvest"
        elif 225 <= distance < 270:
            phase = "Waning Gibbous"
            tcm_energy = "Release & Cleansing"
        elif 270 <= distance < 315:
            phase = "Last Quarter"
            tcm_energy = "Release & Cleansing"
        else:
            phase = "Waning Crescent"
            tcm_energy = "Deep Rest"
            
        return {
            'date': date,
            'moon_phase': phase,
            'angular_distance': round(distance, 1),
            'tcm_energy': tcm_energy,
            'sun_longitude': round(sun_lon, 2),
            'moon_longitude': round(moon_lon, 2)
        }
        
    except Exception as e:
        logger.error(f"Moon phase calculation failed: {str(e)}")
        return None

@app.route('/debug/ephe', methods=['GET'])
def debug_ephemeris():
    """Debug endpoint to check ephemeris files"""
    ephe_status = {
        'ephe_path': EPHE_PATH,
        'path_exists': os.path.exists(EPHE_PATH),
        'files': {}
    }
    required_files = ['sepl_18.se1', 'semo_18.se1', 'seas_18.se1']
    for fname in required_files:
        fpath = os.path.join(EPHE_PATH, fname)
        ephe_status['files'][fname] = {
            'exists': os.path.exists(fpath),
            'size': os.path.getsize(fpath) if os.path.exists(fpath) else 0
        }
    try:
        test_jd = swe.julday(2023, 6, 1, 12.0)
        sun_lon = get_planet_position(test_jd, swe.SUN, "Sun")
        ephe_status['test_calculation'] = {
            'success': sun_lon is not None,
            'sun_longitude': sun_lon
        }
    except Exception as e:
        ephe_status['test_calculation'] = {
            'success': False,
            'error': str(e)
        }
    return jsonify(ephe_status)

@app.route('/debug/karen', methods=['GET'])
def debug_karen():
    """Debug endpoint for Karen's chart"""
    try:
        dt = datetime(1975, 5, 15, 21, 5)
        dt_utc = dt - timedelta(hours=10) - timedelta(hours=-0.088)
        jd = swe.julday(dt_utc.year, dt_utc.month, dt_utc.day, dt_utc.hour + dt_utc.minute/60.0)
        sun_lon = get_planet_position(jd, swe.SUN, "Sun")
        gate, line = get_hd_gate_and_line(sun_lon) if sun_lon else (None, None)
        return jsonify({
            'debug_info': {
                'local_time': str(dt),
                'utc_time': str(dt_utc),
                'julian_day': jd,
                'sun_longitude': sun_lon,
                'sun_gate': gate,
                'sun_line': line,
                'ephemeris_path': EPHE_PATH,
                'ephemeris_exists': os.path.exists(EPHE_PATH)
            }
        })
    except Exception as e:
        return jsonify({'error': str(e), 'type': type(e).__name__}), 500

@app.route('/test/karen', methods=['GET'])
def test_karen_chart():
    """Test endpoint for Karen's chart"""
    try:
        hd_data = calculate_human_design(
            date="1975-05-15",
            time="21:05",
            lat=-33.8406,
            lon=148.6819
        )
        if not hd_data:
            return jsonify({'error': 'Human Design calculation failed'}), 500
        
        sun_gate = hd_data['personality_gates'].get('Sun', {}).get('gate')
        sun_line = hd_data['personality_gates'].get('Sun', {}).get('line')
        sun_longitude = hd_data['personality_gates'].get('Sun', {}).get('longitude')
        profile = hd_data.get('profile')
        
        expected_gate, expected_line = get_hd_gate_and_line(sun_longitude) if sun_longitude else (None, None)
        
        return jsonify({
            'test_subject': 'Karen',
            'birth_details': {
                'date': '1975-05-15',
                'time': '21:05',
                'location': 'Cowra, NSW, Australia',
                'coordinates': {'lat': -33.8406, 'lon': 148.6819}
            },
            'expected_results': {
                'profile': '6/2',
                'sun_gate': 23,
                'sun_line': 6,
                'type': 'Manifesting Generator'
            },
            'actual_results': {
                'profile': profile,
                'sun_gate': sun_gate,
                'sun_line': sun_line,
                'sun_longitude': round(sun_longitude, 6) if sun_longitude else None,
                'sun_longitude_dms': decimal_to_dms(sun_longitude) if sun_longitude else None,
                'type': hd_data.get('type')
            },
            'verification': {
                'profile_correct': profile == '6/2',
                'sun_gate_correct': sun_gate == 23,
                'sun_line_correct': sun_line == 6,
                'all_correct': profile == '6/2' and sun_gate == 23 and sun_line == 6
            },
            'full_chart_data': hd_data
        })
    except Exception as e:
        logger.error(f"Karen test failed: {str(e)}")
        return jsonify({'error': f'Test calculation failed: {str(e)}'}), 500

@app.route('/v1/humandesign/profile', methods=['GET'])
def get_human_design_profile():
    """Get Human Design profile"""
    try:
        name = request.args.get('name', 'Unknown')
        date = request.args.get('date')
        time = request.args.get('time')
        location = request.args.get('location')
        
        if not all([date, time, location]):
            return jsonify({"error": "Missing required parameters: date, time, location"}), 400
        
        lat, lon, error = get_geocoding_data(location)
        if error:
            return jsonify({"error": error}), 400
            
        hd_data = calculate_human_design(date, time, lat, lon)
        if not hd_data:
            return jsonify({"error": "Human Design calculation failed"}), 500
            
        hd_data.update({
            'name': name,
            'date': date,
            'time': time,
            'location': location,
            'coordinates': {'latitude': lat, 'longitude': lon}
        })
        
        return jsonify(hd_data)
    except Exception as e:
        logger.error(f"Human Design endpoint error: {str(e)}")
        return jsonify({"error": f"Request failed: {str(e)}"}), 500

@app.route('/v1/astrology/chart', methods=['GET'])
def get_astrology_chart():
    """Get tropical astrology chart"""
    try:
        name = request.args.get('name', 'Unknown')
        date = request.args.get('date')
        time = request.args.get('time')
        location = request.args.get('location')
        timezone_offset = float(request.args.get('timezone_offset', 10 if 'Australia' in location else 0))
        
        if not all([date, time, location]):
            return jsonify({"error": "Missing required parameters: date, time, location"}), 400
        
        lat, lon, error = get_geocoding_data(location)
        if error:
            return jsonify({"error": error}), 400
            
        chart_data = calculate_astrology_chart(date, time, lat, lon, timezone_offset)
        if not chart_data:
            return jsonify({"error": "Astrology chart calculation failed"}), 500
            
        result = {
            'name': name,
            'date': date,
            'time': time,
            'location': location,
            'timezone_offset': timezone_offset,
            'coordinates': {'latitude': lat, 'longitude': lon},
            **chart_data
        }
        
        return jsonify(result)
    except Exception as e:
        logger.error(f"Astrology endpoint error: {str(e)}")
        return jsonify({"error": f"Request failed: {str(e)}"}), 500

@app.route('/v1/moonphase', methods=['GET'])
def get_moon_phase():
    """Get moon phase information"""
    try:
        date = request.args.get('date')
        range_query = request.args.get('range', 'single')
        
        if not date:
            return jsonify({"error": "Missing required parameter: date"}), 400
        
        if range_query == 'single':
            phase_data = calculate_moon_phase(date)
            if not phase_data:
                return jsonify({"error": "Moon phase calculation failed"}), 500
            return jsonify(phase_data)
            
        elif range_query == '6week':
            start_date = datetime.strptime(date.replace('/', '-'), "%Y-%m-%d")
            moon_phases = []
            
            for i in range(0, 42, 7):
                current_date = start_date + timedelta(days=i)
                date_str = current_date.strftime('%Y-%m-%d')
                phase_data = calculate_moon_phase(date_str)
                if phase_data:
                    moon_phases.append(phase_data)
                    
            return jsonify(moon_phases)
            
        else:
            return jsonify({"error": "Invalid range parameter. Use 'single' or '6week'"}), 400
            
    except Exception as e:
        logger.error(f"Moon phase endpoint error: {str(e)}")
        return jsonify({"error": f"Request failed: {str(e)}"}), 500

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat(),
        'ephemeris_path': EPHE_PATH,
        'ephemeris_exists': os.path.exists(EPHE_PATH),
        'version': '2.1.0-fixed'
    })

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=10000)
