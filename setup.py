import os

# Define the directory structure
directories = [
    "swansea_harriers_project/power_of_10",
    "swansea_harriers_project/app",
    "swansea_harriers_project/templates",
    "swansea_harriers_project/static/css",
    "swansea_harriers_project/static/js",
    "swansea_harriers_project/data",
    "swansea_harriers_project/tests",
]

# Create the directories
for directory in directories:
    os.makedirs(directory, exist_ok=True)

# Create placeholder files
files = [
    "swansea_harriers_project/app/__init__.py",
    "swansea_harriers_project/app/routes.py",
    "swansea_harriers_project/app/database.py",
    "swansea_harriers_project/app/scheduler.py",
    "swansea_harriers_project/app/scraper.py",
    "swansea_harriers_project/app/utils.py",
    "swansea_harriers_project/templates/base.html",
    "swansea_harriers_project/templates/index.html",
    "swansea_harriers_project/templates/athlete.html",
    "swansea_harriers_project/data/athletes.db",
    "swansea_harriers_project/tests/test_scraper.py",
    "swansea_harriers_project/tests/test_database.py",
    "swansea_harriers_project/tests/test_routes.py",
    "swansea_harriers_project/requirements.txt",
    "swansea_harriers_project/setup.py",
    "swansea_harriers_project/README.md",
    "swansea_harriers_project/run.py",
]

# Create empty files
for file in files:
    with open(file, "w") as f:
        pass

print("Project directory structure created!")