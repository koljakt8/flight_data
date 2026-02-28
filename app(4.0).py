from src.helpers import *
import pandas as pd
import streamlit as st
from streamlit_option_menu import option_menu
from streamlit_folium import st_folium
import matplotlib.pyplot as plt
import folium

# ── Cached data loaders ─────────────────────────────────────────────────
# Streamlit re-runs the entire script on every interaction.
# @st.cache_data ensures these expensive operations execute only once
# and are served from memory on every subsequent rerun.

@st.cache_data
def load_flight_data():
    return pd.read_csv("data/personal_flight_data.csv")

@st.cache_data
def load_airport_data():
    """Load airports.csv (~70k rows) and build O(1) lookup dicts for ICAO and IATA codes."""
    df = pd.read_csv("data/airports.csv", on_bad_lines='skip')
    icao_index = df.set_index(df['ident'].str.strip().str.upper()).to_dict('index')
    if 'iata_code' in df.columns:
        iata_df = df[df['iata_code'].notna() & (df['iata_code'].str.strip() != '')]
        iata_index = iata_df.set_index(iata_df['iata_code'].str.strip().str.upper()).to_dict('index')
    else:
        iata_index = {}
    return df, icao_index, iata_index

@st.cache_data
def load_static_data():
    leaf_keywords_df = pd.read_csv("data/green_aircraft.csv")
    leaf_keywords = [str(k).strip().lower() for k in leaf_keywords_df["keyword"].dropna()]
    airline_colors_df = pd.read_csv("data/airline_colors.csv")
    airline_color_dict = dict(zip(airline_colors_df['Airline'], airline_colors_df['Color']))
    airline_codes_df = pd.read_csv("data/airline_codes.csv")
    airline_code_dict = dict(zip(
        airline_codes_df['Code'].astype(str).str.strip().str.upper(),
        airline_codes_df['Airline'].astype(str).str.strip()
    ))
    return leaf_keywords, airline_color_dict, airline_code_dict

df = load_flight_data()
airport_df, icao_index, iata_index = load_airport_data()
leaf_keywords, airline_color_dict, airline_code_dict = load_static_data()

def find_airport(code):
    """O(1) airport lookup by ICAO or IATA code. Returns a dict or None."""
    if pd.isnull(code):
        return None
    code = str(code).strip().upper()
    return icao_index.get(code) or iata_index.get(code)

# ── Startup enrichment (skips entirely once all rows are complete) ────────
updates_made = False
if df["distance"].isnull().any():
    for index, row in df.iterrows():
        if pd.notnull(row.get('origin', None)) and pd.notnull(row.get('destination', None)) and row['origin'] and row['destination']:
            # Fill coordinates if missing
            if pd.isnull(row['origin_lat']) or pd.isnull(row['origin_lng']) or pd.isnull(row['destination_lat']) or pd.isnull(row['destination_lng']):
                origin_airport = find_airport(row['origin'])
                dest_airport = find_airport(row['destination'])
                if origin_airport is not None and dest_airport is not None:
                    df.at[index, 'origin_lat'] = origin_airport['latitude_deg']
                    df.at[index, 'origin_lng'] = origin_airport['longitude_deg']
                    df.at[index, 'destination_lat'] = dest_airport['latitude_deg']
                    df.at[index, 'destination_lng'] = dest_airport['longitude_deg']
                    updates_made = True
            lat1, lon1, lat2, lon2 = df.at[index, 'origin_lat'], df.at[index, 'origin_lng'], df.at[index, 'destination_lat'], df.at[index, 'destination_lng']
            if pd.isnull(row['distance']) and pd.notnull(lat1) and pd.notnull(lon1) and pd.notnull(lat2) and pd.notnull(lon2):
                df.at[index, 'distance'] = calculate_distance(lat1, lon1, lat2, lon2)
                updates_made = True
        else:
            continue
if df["origin_link"].isnull().any():
    update_links(df, airport_df, origin_col="origin", link_col="origin_link", second_origin_col="ident", second_link_col="home_link")
    updates_made = True
if df["destination_link"].isnull().any():
    update_links(df, airport_df, origin_col="destination", link_col="destination_link", second_origin_col="ident", second_link_col="home_link")
    updates_made = True
if df["origin_wikipedia_link"].isnull().any():
    update_links(df, airport_df, origin_col="origin", link_col="origin_wikipedia_link", second_origin_col="ident", second_link_col="wikipedia_link")
    updates_made = True
if df["destination_wikipedia_link"].isnull().any():
    update_links(df, airport_df, origin_col="destination", link_col="destination_wikipedia_link", second_origin_col="ident", second_link_col="wikipedia_link")
    updates_made = True

if updates_made:
    df.to_csv("data/personal_flight_data.csv", index=False)
    load_flight_data.clear()


#st.title("Your Streamlit App")

with st.sidebar:
    selection = option_menu(
        "Tabs",
        [
            "Overview",
            "Map",
            "More Statistics",
            "Add Data",
            "Edit/Delete Data",
            "Flighty Import",
            "Settings",
            "Information"  
        ],
        icons=[
            "airplane",
            "map",
            "bar-chart",
            "cloud-upload",
            "pencil-square",
            "cloud-arrow-down",
            "gear",
            "info-circle"  
        ],
        menu_icon="archive",
        default_index=0,
        styles={
            "container": {"padding": "0!important", "width": "100%", "background-color": "#02001e"},
            "icon": {"font-size": "14px", "margin-right": "5px", "color": "white"}, 
            "nav-link": {"font-size": "14px", "text-align": "left", "margin":"2px"},
        }
    )


if selection == "Overview":
    st.title("All your flights add up:")

    # 📅 Sort by date (most recent first)
    df_sorted = df.copy()
    df_sorted['Date'] = pd.to_datetime(df_sorted['Date'], dayfirst=True, errors='coerce')
    df_sorted = df_sorted.sort_values(by='Date', ascending=False)

    # 📅 Extract valid dates
    valid_dates = df_sorted['Date'].dropna()

    # Calculate streak
    if st.session_state.get("monthly_streak", False):
        # Monthly streak
        months = valid_dates.dt.to_period("M").sort_values(ascending=False).unique()
        streak = 1
        for i in range(1, len(months)):
            if months[i] == months[i - 1] - 1:
                streak += 1
            else:
                break
        if streak == 1:
            streak_text = f"{months[0].strftime('%b %Y')}"
        else:
            streak_text = f"{months[streak - 1].strftime('%b %Y')} → {months[0].strftime('%b %Y')}"
        streak_label = "month"
    else:
        # Yearly streak (default)
        years = valid_dates.dt.year.sort_values(ascending=False).unique()
        streak = 1
        for i in range(1, len(years)):
            if years[i] == years[i - 1] - 1:
                streak += 1
            else:
                break
        if streak == 1:
            streak_text = f"{years[0]}"
        else:
            streak_text = f"{years[streak - 1]} → {years[0]}"
        streak_label = "year"

    # 🎯 Display streak at the top, centered, and larger
    st.markdown(
        f"""
        <div style="text-align:center; margin-bottom: 30px;">
            <span style="font-size: 2.8em; font-weight: bold;">🔥 {streak} {streak_label}{'s' if streak > 1 else ''} in a row</span><br>
            <span style="font-size: 1.5em; color: #888;">({streak_text})</span>
        </div>
        """,
        unsafe_allow_html=True
    )

    # ✈️ Total flights and dynamic message
    total_flights = len(df)
    st.markdown(f"<div style='text-align:center;'><span style='font-size:2em;font-weight:bold;'>Total Flights: {total_flights}</span></div>", unsafe_allow_html=True)
    if total_flights < 5:
        msg = "Everyone starts somewhere!"
    elif total_flights < 50:
        msg = "Collecting miles, one flight at a time!"
    elif total_flights < 200:
        msg = "WOW you are unstoppable!"
    else:
        msg = "You have got to be a Pilot..."
    st.markdown(f"<div style='text-align:center; font-size:1.3em;'>{msg}</div>", unsafe_allow_html=True)

    # ✈️ Statistics (unit toggle)
    use_miles = st.session_state.get("use_miles", False)
    distance_km = get_column_sum(df, "distance")
    distance = round(distance_km * 0.621371) if use_miles else round(distance_km)
    unit = "miles" if use_miles else "km"
    surrounded = round(surrounded_world(distance_km if not use_miles else distance_km * 1.60934), ndigits=2) if not use_miles else round(surrounded_world(distance_km), ndigits=2)
    col1, col2 = st.columns(2)

    with col1:
        st.markdown(f"<span style='font-size:1.6em;'>✈️ Impressive you already covered <b>{distance}</b> {unit}</span>", unsafe_allow_html=True)
        st.markdown(f"<span style='font-size:1.6em;'>🌎 Surrounded world <b>{surrounded}</b> times</span>", unsafe_allow_html=True)

    with col2:
        # Most flown airline
        if not df['Airline'].dropna().empty:
            most_airline = df['Airline'].mode()[0]
            airline_count = df['Airline'].value_counts()[most_airline]
            st.markdown(f"<span style='font-size:1.6em;'>You really seem to love <b>{most_airline}</b> ❤️ ({airline_count} flights)</span>", unsafe_allow_html=True)
        else:
            st.markdown("<span style='font-size:1.6em;'>Most flown airline: N/A</span>", unsafe_allow_html=True)

        # Most flown aircraft (respect prefix mode)
        if not df['Aircraft'].dropna().empty:
            if st.session_state.get("aircraft_prefix_mode", False):
                # Use first 4 letters for grouping
                prefix_series = df['Aircraft'].dropna().astype(str).str[:4]
                most_prefix = prefix_series.mode()[0]
                prefix_count = prefix_series.value_counts()[most_prefix]
                st.markdown(f"<span style='font-size:1.6em;'>One aircraft family stands out, <b>{most_prefix}*</b> ({prefix_count} flights, with model)</span>", unsafe_allow_html=True)
            else:
                most_aircraft = df['Aircraft'].mode()[0]
                aircraft_count = df['Aircraft'].value_counts()[most_aircraft]
                st.markdown(f"<span style='font-size:1.6em;'>One aircraft stands out, the <b>{most_aircraft}</b> ({aircraft_count} flights)</span>", unsafe_allow_html=True)
        else:
            st.markdown("<span style='font-size:1.6em;'>Most flown aircraft: N/A</span>", unsafe_allow_html=True)

    st.write("---")
    # 🔝 Show the 5 most recent flights

    # --- Find longest and shortest flight indices for annotation ---
    longest_idx = None
    shortest_idx = None
    if not df['distance'].dropna().empty:
        longest_idx = df['distance'].idxmax()
        shortest_idx = df['distance'].idxmin()

    st.subheader("🆕 Most Recent Flights")
    
    for idx, row in df_sorted.head(5).iterrows():
        aircraft = row.get('Aircraft', '')
        leaf = ""
        if isinstance(aircraft, str) and any(kw in aircraft.lower() for kw in leaf_keywords):
            leaf = " 🍃"
        date_str = row['Date'].strftime('%d.%m.%Y') if pd.notnull(row['Date']) else "Unknown date"
        airline = row.get('Airline', None)
        if pd.notnull(airline):
            airline_key = airline.strip()
            bg_color = airline_color_dict.get(airline_key, "#AAAAAA")
        else:
            bg_color = "#AAAAAA"

        # Add longest/shortest flight label if this is the flight
        extra = ""
        if idx == longest_idx:
            extra = "<b> (Longest Flight)</b>"
        elif idx == shortest_idx:
            extra = "<b> (Shortest Flight)</b>"

        # Distance display
        flight_distance_km = row.get('distance', None)
        if pd.notnull(flight_distance_km):
            flight_distance = round(flight_distance_km * 0.621371) if use_miles else round(flight_distance_km)
            flight_unit = "miles" if use_miles else "km"
            distance_str = f"<b>{flight_distance} {flight_unit}</b>"
        else:
            distance_str = "N/A"

        st.markdown(
            f"""
            <div style="background-color:{bg_color};padding:10px;border-radius:8px;margin-bottom:8px;color:white;position:relative;">
                <b>{date_str}</b> — {row['Airline']} {row['Flight Number']}
                from {row['origin']} to {row['destination']} on a {row['Aircraft']}
                ({row['Seat']}, {row['Regestration']}){leaf}{extra} <span style='float:right;'>{distance_str}</span>
            </div>
            """,
            unsafe_allow_html=True
        )

    # 👇 Show/hide older flights with a button
    if "show_older" not in st.session_state:
        st.session_state.show_older = False

    if st.session_state.show_older:
        if st.button("Hide Older Flights", key="btn_hide_older"):
            st.session_state.show_older = False
            st.rerun()
        st.subheader("📋 Older Flights")
        for idx, row in df_sorted.iloc[5:].iterrows():
            aircraft = row.get('Aircraft', '')
            leaf = ""
            if isinstance(aircraft, str) and any(kw in aircraft.lower() for kw in leaf_keywords):
                leaf = " 🍃"
            date_str = row['Date'].strftime('%d.%m.%Y') if pd.notnull(row['Date']) else "Unknown date"
            airline = row.get('Airline', None)
            if pd.notnull(airline):
                airline_key = airline.strip()
                bg_color = airline_color_dict.get(airline_key, "#AAAAAA")
            else:
                bg_color = "#AAAAAA"

            st.markdown(
                f"""
                <div style="background-color:{bg_color};padding:10px;border-radius:8px;margin-bottom:8px;color:white;">
                    <b>{date_str}</b> — {row['Airline']} {row['Flight Number']}
                    from {row['origin']} to {row['destination']} on a {row['Aircraft']}
                    ({row['Seat']}, {row['Regestration']}){leaf}{extra} <span style='float:right;'>{distance_str}</span>
                </div>
                """,
                unsafe_allow_html=True
            )
    else:
        if st.button("Show Older Flights", key="btn_show_older"):
            st.session_state.show_older = True
            st.rerun()
        





if selection == "Map":
    st.title('Map')
    m = folium.Map(location=[df['origin_lat'].mean(), df['origin_lng'].mean()], zoom_start=2)


    import numpy as np
    def interpolate_great_circle(lat1, lon1, lat2, lon2, n_points=100):
        """
        Returns a list of (lat, lon) tuples along the great circle path using spherical linear interpolation (slerp).
        """
        # Convert degrees to radians
        lat1_rad, lon1_rad = np.radians(lat1), np.radians(lon1)
        lat2_rad, lon2_rad = np.radians(lat2), np.radians(lon2)

        # Convert to Cartesian coordinates
        def sph2cart(lat, lon):
            x = np.cos(lat) * np.cos(lon)
            y = np.cos(lat) * np.sin(lon)
            z = np.sin(lat)
            return np.array([x, y, z])

        p0 = sph2cart(lat1_rad, lon1_rad)
        p1 = sph2cart(lat2_rad, lon2_rad)

        # Angle between points
        omega = np.arccos(np.clip(np.dot(p0, p1), -1, 1))
        if omega == 0:
            return [(lat1, lon1), (lat2, lon2)]

        points = []
        for f in np.linspace(0, 1, n_points):
            sin_omega = np.sin(omega)
            a = np.sin((1 - f) * omega) / sin_omega
            b = np.sin(f * omega) / sin_omega
            p = a * p0 + b * p1
            # Convert back to lat/lon
            lat = np.arctan2(p[2], np.sqrt(p[0]**2 + p[1]**2))
            lon = np.arctan2(p[1], p[0])
            points.append((np.degrees(lat), np.degrees(lon)))
        return points

    for _, row in df.iterrows():
        try:
            lat1 = float(row.get('origin_lat', float('nan')))
            lng1 = float(row.get('origin_lng', float('nan')))
            lat2 = float(row.get('destination_lat', float('nan')))
            lng2 = float(row.get('destination_lng', float('nan')))
        except (TypeError, ValueError):
            continue
        if any(pd.isnull([lat1, lng1, lat2, lng2])):
            continue

        origin_val = str(row.get('origin', '') or '')
        dest_val = str(row.get('destination', '') or '')
        origin_popup = str(f"Origin: {origin_val} ({lat1}, {lng1})")
        dest_popup = str(f"Destination: {dest_val} ({lat2}, {lng2})")

        folium.Marker(
            location=[lat1, lng1],
            icon=folium.Icon(color='blue', icon='plane', prefix='fa'),
            popup=origin_popup
        ).add_to(m)
        folium.Marker(
            location=[lat2, lng2],
            icon=folium.Icon(color='blue', icon='plane', prefix='fa'),
            popup=dest_popup
        ).add_to(m)

        # Draw great circle path as a curved line
        try:
            path = interpolate_great_circle(lat1, lng1, lat2, lng2, n_points=100)
            folium.PolyLine(
                locations=path,
                color='red',
                weight=2
            ).add_to(m)
        except Exception:
            # Fallback to straight line if interpolation fails
            folium.PolyLine(
                locations=[[lat1, lng1], [lat2, lng2]],
                color='red',
                weight=2
            ).add_to(m)


    st_folium(m, width=725, height=500)

    # --- Minimalist Elevation Graph for 10 Most Used Airports ---
    st.subheader("Airports Elevations (Top 10)")
    # Count airport usage (origin + destination)
    airport_usage = pd.concat([df['origin'], df['destination']]).value_counts().head(10)
    airport_codes = airport_usage.index.tolist()
    # Get airport codes and elevations
    airport_info = []
    for code in airport_codes:
        match = airport_df[airport_df['ident'].str.upper() == str(code).upper()]
        if match.empty and 'iata_code' in airport_df.columns:
            match = airport_df[airport_df['iata_code'].str.upper() == str(code).upper()]
        if not match.empty:
            elevation = match.iloc[0]['elevation_ft']
            airport_info.append((str(code), elevation))
        else:
            airport_info.append((str(code), None))
    # Sort by elevation (lowest to highest)
    airport_info_sorted = sorted(airport_info, key=lambda x: x[1] if pd.notnull(x[1]) else float('-inf'))
    codes = [a[0] for a in airport_info_sorted]
    elevations = [a[1] if pd.notnull(a[1]) else 0 for a in airport_info_sorted]

    fig, ax = plt.subplots(figsize=(10, 7))  # Double the height for more vertical stretch
    # Draw a step-like black line: flat at each elevation for half the width of the column
    step_x = []
    step_y = []
    flat_width = 0.25  # quarter of the column width
    for i, elev in enumerate(elevations):
        left = i - flat_width / 1
        right = i + flat_width / 1
        if i == 0:
            step_x.append(left)
            step_y.append(elev)
        step_x.append(left)
        step_y.append(elev)
        step_x.append(right)
        step_y.append(elev)
    ax.plot(step_x, step_y, color="black", linewidth=2.5, zorder=1)
    ax.set_xticks(range(len(codes)))
    ax.set_xticklabels(codes, rotation=0, ha='center', fontsize=11)
    # Stretch the y axis for more visual impact
    if len(elevations) > 0:
        min_elev = min(elevations)
        min_elev = min(elevations)
        max_elev = max(elevations)
        pad = (max_elev - min_elev) * 0.15 if max_elev > min_elev else 100
        ax.set_ylim(min_elev - pad, max_elev + pad)
        # Add ruler-like notation at the right, twice as dense (8 ticks)
        ruler_x = len(codes) - 0.1
        tick_l = 0.15  # length of tick
        # Draw vertical ruler line
        ax.plot([ruler_x, ruler_x], [min_elev, max_elev], color="#222", linewidth=1.2, zorder=10)
        # Draw 8 ticks and labels
        for frac in [i/7 for i in range(8)]:
            y = min_elev + frac * (max_elev - min_elev)
            ax.plot([ruler_x, ruler_x + tick_l], [y, y], color="#222", linewidth=1.2, zorder=11)
            ax.text(ruler_x + tick_l + 0.05, y, f"{int(round(y))} ft", va='center', ha='left', fontsize=9, color="#222")
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.tick_params(axis='x', length=0)
    plt.tight_layout()
    st.pyplot(fig)



if selection == "More Statistics":
    st.title("Even more statistics")
   

    # --- Longest and Shortest Flight Banners ---
    use_miles = st.session_state.get("use_miles", False)
    if not df['distance'].dropna().empty:
        longest_idx = df['distance'].idxmax()
        shortest_idx = df['distance'].idxmin()
        longest_row = df.loc[longest_idx]
        shortest_row = df.loc[shortest_idx]
        def flight_details(row):
            date_str = pd.to_datetime(row['Date'], dayfirst=True, errors='coerce')
            date_str = date_str.strftime('%d.%m.%Y') if pd.notnull(date_str) else 'Unknown date'
            flight_distance_km = row.get('distance', None)
            if pd.notnull(flight_distance_km):
                flight_distance = round(flight_distance_km * 0.621371) if use_miles else round(flight_distance_km)
                flight_unit = "miles" if use_miles else "km"
                distance_str = f"<b>{flight_distance} {flight_unit}</b>"
            else:
                distance_str = "N/A"
            return f"<b>{date_str}</b> — {row['Airline']} {row['Flight Number']} from {row['origin']} to {row['destination']} on a {row['Aircraft']} ({row['Seat']}, {row['Regestration']})<br><span style='font-size:1.1em;'>Distance: {distance_str}</span>"
        st.markdown(f"""
            <div style='background:#1590ba;padding:14px 18px;border-radius:10px;margin-bottom:10px;color:white;display:flex;justify-content:space-between;'>
                <div><span style='font-size:1.3em;font-weight:bold;'>🏆 Longest Flight</span><br>{flight_details(longest_row)} Wooo were you visiting Proxima Centauri?</div>
            </div>
            <div style='background:#c41a1a;padding:14px 18px;border-radius:10px;margin-bottom:18px;color:white;display:flex;justify-content:space-between;'>
                <div><span style='font-size:1.3em;font-weight:bold;'>⬇️ Shortest Flight</span><br>{flight_details(shortest_row)} Come on that's walking distance</div>
            </div>
        """, unsafe_allow_html=True)

    # --- Unique airports and airlines summary below banners ---
    num_unique_airports = len(set(df['origin'].dropna().unique()).union(df['destination'].dropna().unique()))
    num_unique_aircraft = df['Aircraft'].nunique()
    num_unique_airlines = df['Airline'].nunique()
    st.markdown(f"<div style='background:#222;color:#fff;padding:12px 18px;border-radius:10px;margin-bottom:18px;font-size:1.2em;'>"
                f"<b>Unique Airports:</b> {num_unique_airports} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Unique Aircraft:</b> {num_unique_aircraft} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Unique Airlines:</b> {num_unique_airlines}"
                f"</div>", unsafe_allow_html=True)

        # --- Most Used Countries Section ---
    st.subheader("Which Countries have you flown to the most?")
        # Build a mapping from airport code to iso_country
    airport_country = {}
    for _, row in airport_df.iterrows():
        code = str(row['ident']).strip().upper()
        country = row['iso_country'] if 'iso_country' in row else None
        if pd.notnull(code) and pd.notnull(country):
            airport_country[code] = country
            # Also map IATA if available
        if 'iata_code' in airport_df.columns and pd.notnull(row.get('iata_code', None)):
            iata = str(row['iata_code']).strip().upper()
            if iata:
                airport_country[iata] = country

        # Count countries per flight (unique per flight)
    from collections import Counter
    country_counter = Counter()
    for _, flight in df.iterrows():
        origin_code = str(flight.get('origin', '')).strip().upper()
        dest_code = str(flight.get('destination', '')).strip().upper()
        countries = set()
        if origin_code in airport_country:
            countries.add(airport_country[origin_code])
        if dest_code in airport_country:
            countries.add(airport_country[dest_code])
        for c in countries:
            country_counter[c] += 1

        # Sort by most used
    most_used_countries = country_counter.most_common()
        # Split into two columns
    n = len(most_used_countries)
    half = (n + 1) // 2
    col_left, col_right = st.columns(2)
    for col, items in zip([col_left, col_right], [most_used_countries[:half], most_used_countries[half:]]):
        with col:
            for iso_country, count in items:
                flag_path = f"data/flags/{iso_country}.svg"
                    # Try to display SVG flag if it exists
                try:
                    with open(flag_path, "r", encoding="utf-8") as f:
                        svg = f.read()
                    st.markdown(f"<div style='display:flex;align-items:center;margin-bottom:8px;'><span style='width:72px;height:48px;display:inline-block;margin-right:14px;vertical-align:middle;'>{svg}</span><b>{iso_country}</b> &nbsp; <span style='font-size:1.1em;'>{count} flights</span></div>", unsafe_allow_html=True)
                except Exception:
                    st.markdown(f"<div style='display:flex;align-items:center;margin-bottom:8px;'><span style='width:72px;height:48px;display:inline-block;margin-right:14px;background:#eee;color:#888;text-align:center;vertical-align:middle;'>?</span><b>{iso_country}</b> &nbsp; <span style='font-size:1.1em;'>{count} flights</span></div>", unsafe_allow_html=True)
 

    # Prepare statistics
    origin_counts = df['origin'].value_counts()
    destination_counts = df['destination'].value_counts()
    aircraft_counts = df['Aircraft'].value_counts()
    airline_counts = df['Airline'].value_counts()

    def render_stat_blocks(title, counts, color="#4F8BF9", label="Flights"):
        st.subheader(title)
        # Find max label width for alignment
        max_label_len = max([len(str(item)) for item in counts.index]) if not counts.empty else 10
        for item, count in counts.items():
            block_count = min(count, 40)
            bar = f"<span style='display:inline-block;background:{color};height:24px;width:{block_count*10}px;border-radius:6px;'></span>"
            st.markdown(
                f"""
                <div style="display:flex;align-items:center;margin-bottom:8px;">
                    <span style="min-width:{max_label_len*8}px;font-weight:bold;">{item}</span>
                    {bar}
                    <span style="min-width:48px;font-weight:bold;text-align:left;margin-left:12px;font-size:1.1em;color:#222;">{count}</span>
                </div>
                """,
                unsafe_allow_html=True
            )
        st.write("---")

    # --- Registration duplicates block ---
    reg_counts = df['Regestration'].value_counts()
    duplicate_regs = reg_counts[reg_counts > 1]
    if not duplicate_regs.empty:
        st.subheader("✈️ Look at that, you have some favorite planes:")
        for reg, count in duplicate_regs.items():
            # Get the aircraft type for this registration (first occurrence)
            aircraft_type = df[df['Regestration'] == reg]['Aircraft'].iloc[0]
            st.markdown(f"- **{reg}** ({aircraft_type}): flown {count} times")
            
    # Arrange two statistics side by side, then the next two below
    col1, col2 = st.columns(2)
    with col1:
        render_stat_blocks("Most Flown Airlines", airline_counts, color="#1590ba", label="Flights")       
    with col2:
        render_stat_blocks("Most Flown Aircraft", aircraft_counts, color="#040086", label="Flights")      

    # --- Flights per year graph at the bottom ---
    st.subheader("Flights per Year")

    # Prepare data
    df_years = df.copy()
    df_years['Date'] = pd.to_datetime(df_years['Date'], dayfirst=True, errors='coerce')
    df_years = df_years.dropna(subset=['Date'])
    df_years['Year'] = df_years['Date'].dt.year
    flights_per_year = df_years['Year'].value_counts().sort_index()

    # Linear regression
    if not flights_per_year.empty and len(flights_per_year) > 1:
        import numpy as np
        from scipy.stats import linregress

        years = flights_per_year.index.values
        counts = flights_per_year.values
        slope, intercept, r_value, p_value, std_err = linregress(years, counts)
        reg_line = slope * years + intercept

        fig, ax = plt.subplots(figsize=(8, 4))
        fig.patch.set_facecolor('#222')  # dark gray background
        ax.set_facecolor('#222')
        bars = ax.bar(years, counts, color='#4F8BF9', edgecolor='white', width=0.7)
        ax.plot(years, reg_line, 'w--', linewidth=2, label='Linear Regression')
        ax.set_xlabel("Year", color='white')
        ax.set_ylabel("Number of Flights", color='white')
        ax.tick_params(colors='white')
        ax.spines['bottom'].set_color('white')
        ax.spines['left'].set_color('white')
        ax.spines['top'].set_color('#222')
        ax.spines['right'].set_color('#222')
        ax.legend(facecolor='#222', edgecolor='white', labelcolor='white')
        plt.tight_layout()
        st.pyplot(fig)
    else:
        st.info("Not enough data to display flights per year.")

    # --- Flights per month graph ---
    st.subheader("Flights per Month")

    df_months = df.copy()
    df_months['Date'] = pd.to_datetime(df_months['Date'], dayfirst=True, errors='coerce')
    df_months = df_months.dropna(subset=['Date'])
    df_months['Month'] = df_months['Date'].dt.to_period('M')
    flights_per_month = df_months['Month'].value_counts().sort_index()

    if not flights_per_month.empty and len(flights_per_month) > 1:
        months = flights_per_month.index.astype(str)
        counts = flights_per_month.values
        slope, intercept, r_value, p_value, std_err = linregress(np.arange(len(months)), counts)
        reg_line = slope * np.arange(len(months)) + intercept

        fig, ax = plt.subplots(figsize=(10, 4))
        fig.patch.set_facecolor('#222')
        ax.set_facecolor('#222')
        bars = ax.bar(months, counts, color='#1590ba', edgecolor='white', width=0.7)
        ax.plot(months, reg_line, 'w--', linewidth=2, label='Linear Regression')
        ax.set_xlabel("Month", color='white')
        ax.set_ylabel("Number of Flights", color='white')
        ax.tick_params(colors='white', rotation=45)
        ax.spines['bottom'].set_color('white')
        ax.spines['left'].set_color('white')
        ax.spines['top'].set_color('#222')
        ax.spines['right'].set_color('#222')
        ax.legend(facecolor='#222', edgecolor='white', labelcolor='white')
        plt.tight_layout()
        st.pyplot(fig)
    else:
        st.info("Not enough data to display flights per month.")

    col3, col4 = st.columns(2)
    with col3:
        render_stat_blocks("Most departure Airports", origin_counts, color="#c41a1a", label="Departures")      
    with col4:
        render_stat_blocks("Most destination Airports", destination_counts, color="#c41a5a", label="Arrivals")
        


if selection == "Add Data":
    st.title("Add Data")
    st.write("Add a new flight:")
    airline = st.text_input("Airline", placeholder="Lufthansa")
    aircraft = st.text_input("Aircraft", placeholder="B747-8i")
    registration = st.text_input("Registration", placeholder="D-EEGL")
    seat = st.text_input("Seat", placeholder="1A")
    flight_number = st.text_input("Flight Number", placeholder="LH 430")
    origin_airport = st.text_input("Origin Airport (IATA or ICAO)", placeholder="EDDF or FRA")
    destination_airport = st.text_input("Destination Airport (IATA or ICAO)", placeholder="KORD or ORD")
    date = st.text_input("Date", placeholder="05.06.2004")
    origin_address = st.text_input("Origin Address", placeholder="Frankfurt Arpt (FRA), 60547 Frankfurt am Main, Germany")
    destination_address = st.text_input("Destination Address", placeholder="O'Hare International Airport (ORD), 10000 W Balmoral Ave, Chicago, IL 60666, USA")

    if st.button("Add"):
        # Convert to ICAO (ident) if IATA entered
        def to_icao(code):
            airport = find_airport(code)
            if airport is not None:
                return airport['ident']
            return code
        origin_icao = to_icao(origin_airport)
        dest_icao = to_icao(destination_airport)
        new_row = {
            "Airline": airline,
            "Aircraft": aircraft,
            "Regestration": registration,
            "Seat": seat,
            "Flight Number": flight_number,
            "origin": origin_icao,
            "destination": dest_icao,
            "Date": date,
            "Origin Address": origin_address,
            "Destination Address": destination_address
        }
        df = add_row_to_dataframe(df, new_row)
        df.to_csv("data/personal_flight_data.csv", index=False)
        load_flight_data.clear()
        st.success("Flights keep flying in!")

if selection == "Edit/Delete Data":
    st.title("Edit Flight Data")
    st.write("Select a flight to edit:")

    # Create a summary string for each flight for easier selection
    df_sorted = df.copy()
    df_sorted['Date'] = pd.to_datetime(df_sorted['Date'], dayfirst=True, errors='coerce')
    df_sorted = df_sorted.sort_values(by='Date', ascending=False)
    flight_options = [
        f"{i}: {row['Date'].strftime('%d.%m.%Y') if pd.notnull(row['Date']) else 'Unknown date'} | {row['Airline']} {row['Flight Number']} | {row['origin']} → {row['destination']}"
        for i, row in df_sorted.iterrows()
    ]
    selected = st.selectbox("Choose flight to edit", flight_options)

    # Get the index of the selected flight
    if selected:
        idx = int(selected.split(":")[0])
        row = df.loc[idx]

        # Editable fields
        airline = st.text_input("Airline", value=row.get("Airline", ""))
        aircraft = st.text_input("Aircraft", value=row.get("Aircraft", ""))
        registration = st.text_input("Registration", value=row.get("Regestration", ""))
        seat = st.text_input("Seat", value=row.get("Seat", ""))
        flight_number = st.text_input("Flight Number", value=row.get("Flight Number", ""))
        origin_airport = st.text_input("Origin Airport (IATA or ICAO)", value=row.get("origin", ""))
        destination_airport = st.text_input("Destination Airport (IATA or ICAO)", value=row.get("destination", ""))
        date = st.text_input("Date", value=row.get("Date", ""))
        origin_address = st.text_input("Origin Address", value=row.get("Origin Address", ""))
        destination_address = st.text_input("Destination Address", value=row.get("Destination Address", ""))

        # Custom button layout: Save, Add as New, Delete
        col_save, col_add, col_delete = st.columns([2, 2, 2])
        with col_save:
            save_clicked = st.button("Save Changes", key="save_changes_btn", help="Save changes to this flight", use_container_width=True, type="secondary")
            st.markdown("""
                <style>
                div[data-testid='column'] button[kind='secondary'] {
                    background-color: #28a745 !important;
                    color: white !important;
                }
                </style>
            """, unsafe_allow_html=True)
        with col_add:
            add_new_clicked = st.button("Add as New Flight", key="add_new_flight_btn", help="Add this flight as a new entry", use_container_width=True, type="secondary")
            st.markdown("""
                <style>
                div[data-testid='column'] button[kind='secondary'] {
                    background-color: #007bff !important;
                    color: white !important;
                }
                </style>
            """, unsafe_allow_html=True)
        with col_delete:
            delete_clicked = st.button("Delete Flight", key="delete_flight_btn", help="Delete this flight", use_container_width=True, type="primary")
            st.markdown("""
                <style>
                div[data-testid='column'] button[kind='primary'] {
                    float: right !important;
                }
                </style>
            """, unsafe_allow_html=True)

        if save_clicked:
            # Convert to ICAO (ident) if IATA entered
            def to_icao(code):
                airport = find_airport(code)
                if airport is not None:
                    return airport['ident']
                return code
            df.at[idx, "Airline"] = airline
            df.at[idx, "Aircraft"] = aircraft
            df.at[idx, "Regestration"] = registration
            df.at[idx, "Seat"] = seat
            df.at[idx, "Flight Number"] = flight_number
            df.at[idx, "origin"] = to_icao(origin_airport)
            df.at[idx, "destination"] = to_icao(destination_airport)
            df.at[idx, "Date"] = date
            df.at[idx, "Origin Address"] = origin_address
            df.at[idx, "Destination Address"] = destination_address
            df.to_csv("data/personal_flight_data.csv", index=False)
            load_flight_data.clear()
            st.success("This ones all set! ✈️")

        if add_new_clicked:
            def to_icao(code):
                airport = find_airport(code)
                if airport is not None:
                    return airport['ident']
                return code
            new_row = {
                "Airline": airline,
                "Aircraft": aircraft,
                "Regestration": registration,
                "Seat": seat,
                "Flight Number": flight_number,
                "origin": to_icao(origin_airport),
                "destination": to_icao(destination_airport),
                "Date": date,
                "Origin Address": origin_address,
                "Destination Address": destination_address
            }
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
            df.to_csv("data/personal_flight_data.csv", index=False)
            load_flight_data.clear()
            st.success("Some tweaks huh? We got it added as a new flight!")

        # Delete confirmation popup
        if delete_clicked and not st.session_state.get("delete_confirm_popup", False):
            st.session_state["delete_confirm_popup"] = True
            st.rerun()

        if st.session_state.get("delete_confirm_popup", False):
            st.warning("Are you sure you want to delete this flight? This action cannot be undone.")
            confirm_delete = st.button("Delete Flight", key="confirm_delete_flight_btn", help="Confirm delete", type="primary")
            if confirm_delete:
                df = df.drop(idx).reset_index(drop=True)
                df.to_csv("data/personal_flight_data.csv", index=False)
                load_flight_data.clear()
                st.session_state["delete_success"] = "Flight deleted! Lets keep adding from now on ;)"
                st.session_state["delete_confirm_popup"] = False
                st.rerun()
            cancel_delete = st.button("Cancel", key="cancel_delete_flight_btn", help="Cancel delete", type="secondary")
            if cancel_delete:
                st.session_state["delete_confirm_popup"] = False
                st.rerun()

        if st.session_state.get("delete_success"):
            st.success(st.session_state["delete_success"])
            del st.session_state["delete_success"]


if selection == "Settings":
    st.title("Personalize your experience:")

    # Toggle for streak calculation mode (move this to the top)
    if "monthly_streak" not in st.session_state:
        st.session_state["monthly_streak"] = False
    if "aircraft_prefix_mode" not in st.session_state:
        st.session_state["aircraft_prefix_mode"] = False
    if "use_miles" not in st.session_state:
        st.session_state["use_miles"] = False

    with st.container():
        st.markdown(
            """
            <div style="background-color:#4c4c4c;padding:18px 16px;border-radius:10px;margin-bottom:16px;border:1px solid #e0e0e0;">
                <span style="font-size:1.1em;color:#FFFFFF;">
                    <b>Traveler, frequent traveler, or flying maniac?</b><br>
                    Per default, the streak will be yearly. For all you frequent flyers, you can switch to a monthly streak calculation to up the thrill.
                </span>
            """,
            unsafe_allow_html=True
        )
        btn_label = "Monthly Streak" if not st.session_state["monthly_streak"] else "Yearly Streak"
        btn_clicked = st.button(btn_label, key="toggle_streak_info", help="Toggle streak calculation mode")
        # New button for aircraft prefix mode
        st.markdown(
            """
            <div style="background-color:#4c4c4c;padding:18px 16px;border-radius:10px;margin-bottom:16px;border:1px solid #e0e0e0;">
                <span style="font-size:1.1em;color:#FFFFFF;">
                    <b>Youre not that specific about your aircraft?</b><br>
                    Per default, "most flown aircraft" takes into account the spicific aircraft variant. However you can change this to only care about the model.
                </span>
            """,
            unsafe_allow_html=True
        )
        prefix_btn_label = "General aircraft: OFF" if not st.session_state["aircraft_prefix_mode"] else "General aircraft: ON"
        prefix_btn_clicked = st.button(prefix_btn_label, key="toggle_aircraft_prefix_mode", help="Toggle most flown aircraft calculation mode")
        st.markdown("</div>", unsafe_allow_html=True)
        # Add unit toggle button below a box
        st.markdown(
            """
            <div style="background-color:#4c4c4c;padding:18px 16px;border-radius:10px;margin-bottom:16px;border:1px solid #e0e0e0;">
                <span style="font-size:1.1em;color:#FFFFFF;">
                    <b>Imperial or Metric:</b><br> Who knows which system you prefer... Just toggle the units to use your preffered one. System wide!
                </span>
            """,
            unsafe_allow_html=True
        )
        unit_btn_label = "Use Miles" if not st.session_state["use_miles"] else "Use Kilometers"
        unit_btn_clicked = st.button(unit_btn_label, key="toggle_unit_mode", help="Toggle distance units")
        st.markdown("</div>", unsafe_allow_html=True)
        if btn_clicked:
            st.session_state["monthly_streak"] = not st.session_state["monthly_streak"]
            st.rerun()
        if prefix_btn_clicked:
            st.session_state["aircraft_prefix_mode"] = not st.session_state["aircraft_prefix_mode"]
            st.rerun()
        if unit_btn_clicked:
            st.session_state["use_miles"] = not st.session_state["use_miles"]
            st.rerun()

if selection == "Flighty Import":
    st.title("Flighty Import")
    st.write("Import your flight history from a Flighty CSV export. You can Export in the Flighty app under Profile → Settings → Account Data → Export Your Flights. Place the CSV (Typically sent to you by Email) in the data/ folder of this app and enter the filename below (without the .csv extension).")

    filename_input = st.text_input(
        "CSV filename (without .csv)",
        placeholder="FlightyExport-2026-02-18",
        help="Place your Flighty export CSV in the data/ folder and enter the filename here."
    )

    if filename_input:
        import os
        flighty_path = os.path.join("data", filename_input.strip() + ".csv")
        if not os.path.exists(flighty_path):
            st.error(f"File not found: {flighty_path}. Make sure the CSV is in the data/ folder.")
        else:
            try:
                flighty_df = pd.read_csv(flighty_path)

                # Check required columns
                required_cols = {"Date", "Airline", "Flight", "From", "To", "Aircraft Type Name", "Tail Number", "Seat"}
                missing_cols = required_cols - set(flighty_df.columns)
                if missing_cols:
                    st.error(f"The selected file is missing required columns: {', '.join(missing_cols)}")
                else:
                    # Build mapped dataframe
                    mapped_rows = []
                    unmapped_codes = set()
                    for _, frow in flighty_df.iterrows():
                        # Convert date YYYY-MM-DD → DD.MM.YYYY
                        raw_date = str(frow.get("Date", "")).strip()
                        try:
                            converted_date = pd.to_datetime(raw_date, format="%Y-%m-%d").strftime("%d.%m.%Y")
                        except Exception:
                            converted_date = raw_date

                        # Resolve airline code → full name
                        raw_code = str(frow.get("Airline", "")).strip().upper()
                        airline_name = airline_code_dict.get(raw_code, None)
                        if airline_name is None:
                            unmapped_codes.add(raw_code)
                            airline_name = raw_code  # fall back to raw code

                        mapped_rows.append({
                            "Airline":        airline_name,
                            "Aircraft":       frow.get("Aircraft Type Name", ""),
                            "Regestration":   frow.get("Tail Number", ""),
                            "Seat":           frow.get("Seat", ""),
                            "Flight Number":  frow.get("Flight", ""),
                            "origin":         str(frow.get("From", "")).strip().upper(),
                            "destination":    str(frow.get("To", "")).strip().upper(),
                            "Date":           converted_date,
                        })

                    if unmapped_codes:
                        st.warning(
                            f"⚠️ The following airline codes were not found in `data/airline_codes.csv` and will be saved as-is: "
                            f"**{', '.join(sorted(unmapped_codes))}**. "
                            f"Add them to `data/airline_codes.csv` to have them resolved to full names."
                        )

                    mapped_df = pd.DataFrame(mapped_rows)

                    # Duplicate detection: flag flights already present in personal data
                    existing_keys = set(
                        zip(
                            df["Date"].astype(str),
                            df["Flight Number"].astype(str),
                            df["origin"].astype(str).str.upper(),
                            df["destination"].astype(str).str.upper(),
                        )
                    )
                    mapped_df["_duplicate"] = mapped_df.apply(
                        lambda r: (
                            str(r["Date"]),
                            str(r["Flight Number"]),
                            str(r["origin"]).upper(),
                            str(r["destination"]).upper(),
                        ) in existing_keys,
                        axis=1,
                    )

                    new_flights = mapped_df[~mapped_df["_duplicate"]]
                    dup_flights = mapped_df[mapped_df["_duplicate"]]

                    st.markdown(f"**{len(flighty_df)} flights found in file** — "
                                f"**{len(new_flights)} new**, "
                                f"**{len(dup_flights)} already in logbook** (will be skipped)")

                    # Preview table (without the helper column)
                    st.subheader("Preview")
                    preview_cols = ["Date", "Airline", "Flight Number", "origin", "destination", "Aircraft", "Regestration", "Seat"]
                    st.dataframe(
                        mapped_df[preview_cols + ["_duplicate"]].rename(columns={"_duplicate": "Already in logbook"}),
                        use_container_width=True,
                        hide_index=True,
                    )

                    if not new_flights.empty:
                        if st.button(f"Import {len(new_flights)} new flight(s)", type="primary"):
                            import_rows = new_flights.drop(columns=["_duplicate"])
                            combined = pd.concat([df, import_rows], ignore_index=True)
                            combined.to_csv("data/personal_flight_data.csv", index=False)
                            load_flight_data.clear()
                            st.success(f"{len(new_flights)} flight(s) imported successfully! Refresh the app to see them in your logbook.")
                    else:
                        st.info("All flights in this file are already in your logbook. Nothing to import.")

            except Exception as e:
                st.error(f"Could not read the file: {e}")


if selection == "Information":
    st.title("💡 Just to let you know...")
    info_boxes = [
        "The Flighty Import tries its best to correctly interpret the data pulled from Flighty. However, mistakes can happen. Either manually change wrong flights through the Edit Data Tab or contact me if a bigger issue is present.",
        "The color added to each flight is supposed to represent that airlines color. However, some airlines are automatically generated and therefore might not align with what youd expect. Make changes youself through the airline_colors.csv located in the data folder or, if your not tach-savvy, let me know.",
        "Tip: Use the 'Add Data' tab to enter new flights. You can edit or delete any flight in the 'Edit Data' tab later. <br><br> Tip: If two flights are similar, use the 'Add as New Flight' button after changin the existing flight, and save some keyboard pressing.",
        "The leaf symbol (🍃) next to an aircraft indicates that it is considered a 'green' aircraft, meaning it has lower emissions or is more environmentally friendly compared to other frequently used aircraft.",
        "Your data is saved locally as a CSV file. We dont make backups so if you care about your logbook please do that yourself!",
    ]

    for info in info_boxes:
        st.markdown(
            f"""
            <div style="background-color:#4c4c4c;padding:18px 16px;border-radius:10px;margin-bottom:16px;border:1px solid #e0e0e0;">
                <span style="font-size:1.1em;color:#FFFFFF;">{info}</span>
            </div>
            """,
            unsafe_allow_html=True
        )

    st.markdown(
            f"""
            <div style="text-align:center; margin-bottom: 30px;">
                <span style="font-size: 1em; color: #cdcdcd; ">Made with love in Hamburg EDDH/HAM 🖤</span><br>
                <span style="font-size: 1em; color: #cdcdcd;">by Cole</span>
            </div>
            """,
            unsafe_allow_html=True
        )




