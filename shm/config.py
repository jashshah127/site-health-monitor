"""Scenario settings for the simulated fleet.

Everything in this demo is simulated. No Laminar data, customers or internals are used. The numbers
are picked to be plausible for a food and beverage clean-in-place (CIP) line, and every one of them
can be changed here.
"""

from datetime import date
from typing import Any

SEED = 11
START_DATE = date(2026, 6, 22)  # Monday of week 1
N_WEEKS = 26  # week 26 ends Sunday, Dec 20, 2026
AS_OF_DAY = N_WEEKS * 7 - 1  # day index of Dec 20, 2026
CYCLES_PER_DAY = 2
DT_S = 5  # inline sensor sample period, seconds
CLEAN_THRESHOLD = 1.0  # residue index; below this a step counts as clean
NOISE_SD = 0.15  # sensor noise, residue index units
KNOWN_STATE_SAMPLES = 6  # 30 s of fresh water read at the start of every cycle
FIT_WINDOW_S = 120  # v2 reads the first two minutes of a step, then predicts

PHASES = ("pre_rinse", "caustic_wash", "final_rinse")
PHASE_LABEL = {"pre_rinse": "Pre-rinse", "caustic_wash": "Caustic wash", "final_rinse": "Final rinse"}
RINSE_PHASES = ("pre_rinse", "final_rinse")
FIXED_MIN = {"pre_rinse": 11.0, "caustic_wash": 21.0, "final_rinse": 13.0}  # the plant's timer recipe
TAU_MIN = {"pre_rinse": 1.7, "caustic_wash": 3.6, "final_rinse": 2.0}  # washout time constant at full flow
C0 = {"pre_rinse": 60.0, "caustic_wash": 45.0, "final_rinse": 50.0}  # residue index at step start
TAIL_MAX = 0.025  # up to 2.5% of residue sits in dead legs and gaskets...
TAIL_SLOWDOWN = 2.2  # ...and washes out 2.2 times slower
NOMINAL_FLOW_M3H = 20.0

# v1: the rule running on the edge since go-live
LEGACY = {"threshold": 0.85, "smooth_samples": 6, "hold_samples": 4, "margin_s": 30, "min_s": 90}

# Default cost assumptions (editable in the app)
COSTS = {"line_usd_per_min": 12.0, "water_usd_per_m3": 3.5, "caustic_usd_per_min": 1.1}

# v2: physics core + learned sensor response + conformal safety margin
MARGIN_QUANTILE = 0.999
MARGIN_BUFFER = 0.03
MODELS: dict[str, dict[str, Any]] = {
    "v2.0": {"fit_weeks": (1, 10), "calib_weeks": (11, 12), "built": date(2026, 9, 14)},
    "v2.1": {"fit_weeks": (1, 18), "calib_weeks": (19, 20), "built": date(2026, 11, 9)},
}
REPLAY_WEEKS = (21, 26)  # Nov 9 to Dec 20, held out from both models
REFERENCE_WEEKS = (1, 8)  # what normal looks like at each site
BUSINESS_CASE_FACTOR = 0.95  # go-live business cases sit a little under expected savings

SITE_COLOR = {"A": "#3A6EA5", "B": "#7B4EA3", "C": "#C8743B", "D": "#0E7C86"}

# Monitoring limits
KNOWN_STATE_LIMIT = 0.10  # fresh water should read 0; alert at 10% of the clean threshold
NOVEL_LIMIT = 0.10  # share of cycles with a product signature outside the normal range
SIGNATURE_PAD = 0.07  # padding around the reference signature range
TAU_LIMIT = 1.07  # washout 7% slower than normal...
FLOW_LIMIT = 0.94  # ...while CIP flow is 6% lower
EARLY_LIMIT = 0.005  # early calls: at most 0.5% of steps
NONINF_MARGIN = 0.02  # "as well or better": within 2% of today, with 95% confidence
MONITOR_FROM_DAY = 56  # alerts start after the reference weeks

SITES: dict[str, dict[str, Any]] = {
    "A": {
        "name": "Site A",
        "industry": "Dairy",
        "region": "Wisconsin, US",
        "renewal": date(2027, 6, 30),
        "circuits": 6,
        "tag": "SITEA.CIP01",
        "circuit": "Circuit 1: milk silo and filler line",
        "products": [
            {"name": "Whole milk", "soil": 1.00, "signature": 1.00, "gain": 1.0},
            {"name": "Skim milk", "soil": 0.88, "signature": 1.03, "gain": 1.0},
        ],
    },
    "B": {
        "name": "Site B",
        "industry": "Brewery",
        "region": "Leuven, Belgium",
        "renewal": date(2027, 2, 5),
        "circuits": 4,
        "tag": "SITEB.CIP02",
        "circuit": "Circuit 2: bright beer tanks and filler",
        "next_shutdown": date(2026, 12, 22),
        "products": [
            {"name": "Lager", "soil": 0.95, "signature": 0.98, "gain": 1.0},
            {"name": "IPA", "soil": 1.05, "signature": 1.04, "gain": 1.0},
        ],
        # the optical window fouls: the sensor zero creeps up from Nov 23, and noise grows with it
        "sensor_drift": {"start_day": 154, "per_day": 0.02, "noise_gain": 0.6},
    },
    "C": {
        "name": "Site C",
        "industry": "Juice and nectar",
        "region": "Querétaro, Mexico",
        "renewal": date(2027, 4, 16),
        "circuits": 5,
        "tag": "SITEC.CIP01",
        "circuit": "Circuit 1: juice filler line",
        "products": [
            {"name": "Orange juice", "soil": 1.00, "signature": 0.99, "gain": 1.0},
            {"name": "Apple juice", "soil": 0.90, "signature": 1.02, "gain": 1.0},
            # launched Oct 5; the sensor reads it at 40% of its true residue
            {"name": "Mango nectar", "soil": 1.10, "signature": 1.45, "gain": 0.4, "from_day": 105, "weight": 2.0},
        ],
        # once the early calls were flagged, the nectar ran on the timer recipe from Oct 7
        "fixed_recipe": {"product": "Mango nectar", "from_day": 107},
    },
    "D": {
        "name": "Site D",
        "industry": "Soft drinks",
        "region": "Valencia, Spain",
        "renewal": date(2027, 3, 12),
        "circuits": 3,
        "tag": "SITED.CIP01",
        "circuit": "Circuit 1: syrup room and filler",
        "products": [
            {"name": "Cola", "soil": 1.00, "signature": 1.01, "gain": 1.0},
            {"name": "Lemon soda", "soil": 0.92, "signature": 0.97, "gain": 1.0},
        ],
        # the CIP supply pump wears: flow slides from 100% to 88% between Aug 31 and Dec 20
        "flow_drop": {"start_day": 70, "end_day": 181, "to": 0.88},
    },
}

# Plant telemetry (generated on a separate random stream, so the core simulation is unchanged)
TEMP_SET = {"pre_rinse": 45.0, "caustic_wash": 78.0, "final_rinse": 25.0}  # setpoints, deg C
TEMP_START = {"pre_rinse": 30.0, "caustic_wash": 55.0, "final_rinse": 60.0}
TEMP_BAND = 2.0  # inside the controller band, temperature has no effect on washout...
TEMP_EFFECT = 0.03  # ...below it, washout slows 3% per degree
COND_WATER = 0.4  # mS/cm
COND_SOIL = 4.0  # mS/cm of product in the line at the start of the pre-rinse
COND_CAUSTIC = 75.0  # mS/cm, about 1.5% caustic

# Unfamiliar-product guard: farther than this from every training signature -> abstain, timer runs
GUARD_DISTANCE = 0.08

# Release stages after the shadow replay
CANARY_DAYS = 14
CANARY_MAX_ABSTAIN = 0.20

# Fault sandbox: inject one fault at one site, after both models were built
FAULTS = {
    "sensor": "Sensor window fouls",
    "product": "New product the sensor under-reads",
    "pump": "CIP supply pump wears out",
    "heater": "Caustic heater runs cold",
}
NEW_PRODUCT = {"A": "Chocolate milk", "B": "Fruit beer", "C": "Coconut water", "D": "Energy drink"}
FAULT_DAYS = (140, 160)  # Nov 9 to Nov 29: after training, early enough to show by the as-of date
HEATER_DROP = 8.0  # deg C below the caustic setpoint
TEMP_LIMIT = TEMP_SET["caustic_wash"] - TEMP_BAND

# Expansion finder: each site has more CIP circuits than the one Laminar covers today
CIRCUIT_FACTOR = 0.7  # an uncovered circuit is assumed to save 70% of the covered one's business case
WEEKS_PER_YEAR = 52

# Handover: validation swabs run on a schedule per product, plus after any fix or upgrade
VALIDATION_DAYS = 28
