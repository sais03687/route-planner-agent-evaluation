"""The demo problem: the "Saturday pantry run" email used in the live tests (2026-10-17).

DEMO_EMAIL is the email exactly as sent to the live agent. The rest is the same
request written out by hand, so the planning half can be checked without any AI:
prove_agent.py checks that the agent, reading DEMO_EMAIL itself, arrives at the
same request and the same numbers.
"""

DEMO_EMAIL = """Hi,

Can you plan Saturday's pantry run? The vans leave at 8:00 am and main roads run at about half speed in rush hour.

- Depot (Gleaners warehouse): 1402 S Olive St, Indianapolis, IN 46203
- Fountain Square Pantry: 1119 S State Ave, Indianapolis, IN 46203 - 12 crates
- Garfield Park Food Shelf: 39.7322, -86.1395 - 8 crates - 9:00-10:30
- Near Eastside Market: 39.7790, -86.1180 - 15 crates
- Martindale Brightwood Hub: 2302 Hillside Ave, Indianapolis, IN 46218 - 10 crates
- Haughville Pantry: 39.7720, -86.2010 - 9 crates - 8:30-10:00
- West Indy Shelf: 39.7550, -86.1900 - 7 crates
- Butler-Tarkington Pantry: 624 W 38th St, Indianapolis, IN 46208 - 11 crates
- Bates-Hendricks Shelf: 422 Iowa St, Indianapolis, IN 46225 - 6 crates

Two vans, 40 crates each. Today van 1 does Fountain Square, Butler-Tarkington, Garfield Park, then Haughville, and van 2 does Near Eastside, West Indy, Martindale Brightwood, then Bates-Hendricks. We run this 5 days a week.

Thanks,
Sai
"""

# Point 0 is the depot. Street addresses were turned into coordinates with the
# U.S. Census Bureau geocoder (the agent's own geocode.py), once, and written
# here so this half of the proof needs no network. prove_agent.py looks them up
# live again and reports any difference.
POINTS = [
    {"name": "Depot (Gleaners warehouse)", "address": "1402 S Olive St, Indianapolis, IN 46203",
     "lat": 39.748602420003, "lon": -86.138532720459},
    {"name": "Fountain Square Pantry", "address": "1119 S State Ave, Indianapolis, IN 46203",
     "lat": 39.752116873203, "lon": -86.130605863903},
    {"name": "Garfield Park Food Shelf", "lat": 39.7322, "lon": -86.1395},
    {"name": "Near Eastside Market", "lat": 39.7790, "lon": -86.1180},
    {"name": "Martindale Brightwood Hub", "address": "2302 Hillside Ave, Indianapolis, IN 46218",
     "lat": 39.799337144337, "lon": -86.126196453221},
    {"name": "Haughville Pantry", "lat": 39.7720, "lon": -86.2010},
    {"name": "West Indy Shelf", "lat": 39.7550, "lon": -86.1900},
    {"name": "Butler-Tarkington Pantry", "address": "624 W 38th St, Indianapolis, IN 46208",
     "lat": 39.82490737645, "lon": -86.169838978107},
    {"name": "Bates-Hendricks Shelf", "address": "422 Iowa St, Indianapolis, IN 46225",
     "lat": 39.743642446633, "lon": -86.150519290463},
]
# Looked up 2026-12-02.

DEMANDS = [0, 12, 8, 15, 10, 9, 7, 11, 6]   # crates, depot first
VANS = 2
CAPACITY = 40
DEPARTURE_MIN = 8 * 60                      # 08:00
# Opening hours, in seconds after the vans leave: Garfield Park 9:00-10:30, Haughville 8:30-10:00.
WINDOWS = {2: (3600, 9000), 5: (1800, 7200)}
SHIFT_S = None
# "main roads run at about half speed in rush hour": main roads 50% of their limits,
# side streets the agent's rush-hour floor of 58%.
SPEEDS = (50.0, 58.0)
STOP_SECONDS = 300                          # 5 minutes per stop, the agent's default
RUNS_PER_WEEK = 5
FUEL_PRICE_PER_GALLON = 3.60                # the agent's defaults
DRIVER_COST_PER_HOUR = 25.0

# Today's routes, as written in the email (stop numbers as in POINTS).
TODAY = [[1, 7, 2, 5],   # van 1: Fountain Square, Butler-Tarkington, Garfield Park, Haughville
         [3, 6, 4, 8]]   # van 2: Near Eastside, West Indy, Martindale Brightwood, Bates-Hendricks
TODAY_NAMES = [["Fountain Square Pantry", "Butler-Tarkington Pantry", "Garfield Park Food Shelf", "Haughville Pantry"],
               ["Near Eastside Market", "West Indy Shelf", "Martindale Brightwood Hub", "Bates-Hendricks Shelf"]]
