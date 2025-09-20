import sys
import os

from power_of_10.athletes import search_athletes, get_athlete
from power_of_10.rankings import get_rankings
from app.database import add_athlete, add_performance, create_tables
from datetime import datetime

# Add the parent directory to the Python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

def populate_database():
    """Fetch data from Power of 10 and populate the database."""
    # Create tables if they don't exist
    create_tables()

    # Search for Swansea Harriers senior men's team athletes
    athletes = search_athletes(firstname=None, surname=None, club="Swansea Harriers")
    print(f"Found {len(athletes)} athletes in Swansea Harriers.")

    for athlete in athletes:
        # Fetch detailed athlete information
        athlete_details = get_athlete(athlete['athlete_id'])

        # Prepare athlete data for insertion
        athlete_data = {
            'athlete_id': athlete['athlete_id'],
            'name': f"{athlete['firstname']} {athlete['surname']}",
            'age_group': athlete_details.get('age_group', None),
            'gender': athlete_details.get('gender', None),
            'club': athlete_details.get('club', None),
            'county': athlete_details.get('county', None),
            'region': athlete_details.get('region', None),
            'nation': athlete_details.get('nation', None),
            'lead_coach': athlete_details.get('lead coach', None),
            'about': athlete_details.get('about', None),
            'pb_1500': None,
            'pb_5000': None,
            'pb_10000': None,
            'pb_half_marathon': None,
            'pb_marathon': None,
            'sb_1500': None,
            'sb_5000': None,
            'sb_10000': None,
            'sb_half_marathon': None,
            'sb_marathon': None,
            'best_performance': None,
            'last_updated': datetime.now().isoformat()
        }

        # Extract personal bests and seasonal bests
        for pb in athlete_details.get('pbs', []):
            event = pb['event'].lower()
            if '1500' in event:
                athlete_data['pb_1500'] = pb['value']
            elif '5000' in event or '5k' in event:
                athlete_data['pb_5000'] = pb['value']
            elif '10000' in event or '10k' in event:
                athlete_data['pb_10000'] = pb['value']
            elif 'half' in event:
                athlete_data['pb_half_marathon'] = pb['value']
            elif 'marathon' in event:
                athlete_data['pb_marathon'] = pb['value']

        # Insert athlete data into the database
        add_athlete(athlete_data)

        # Insert performances into the database
        for performance in athlete_details.get('performances', []):
            performance_data = {
                'athlete_id': athlete['athlete_id'],
                'event': performance['event'],
                'performance': performance['value'],
                'date': performance['date'],
                'venue': performance['venue'],
                'meeting': performance['meeting']
            }
            add_performance(performance_data)

    print("Database population complete!")