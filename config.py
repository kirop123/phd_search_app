# PhD Search Configuration
import os

# Data directory (from environment or default)
DATA_DIR = os.environ.get('DATA_PATH', '.')

# Core domain fields
CORE_FIELDS = [
    "earth observation",
    "remote sensing",
    "geospatial",
    "GIS",
    "satellite data",
    "space science",
    "data science",
    "machine learning",
    "computer vision",
    "climate data",
]

# Degree/funding qualifiers
QUALIFIERS = ["PhD", "doctoral", "studentship", "fully funded"]

# Auto-generate search keywords
SEARCH_KEYWORDS = [
    f"{field} {qualifier}"
    for field in CORE_FIELDS
    for qualifier in QUALIFIERS
]

# Email Configuration (Gmail SMTP)
EMAIL_CONFIG = {
    "smtp_server": "smtp.gmail.com",
    "smtp_port": 587,
    "sender_email": os.environ.get("SENDER_EMAIL", "your_email@gmail.com"),
    "sender_password": os.environ.get("SENDER_PASSWORD", "your_app_password"),
    "recipient_email": os.environ.get("RECIPIENT_EMAIL", "your_email@gmail.com"),
}

# Database file path
DATABASE_PATH = os.path.join(DATA_DIR, "phd_opportunities.db")

# Maximum results per search term per site
MAX_RESULTS_PER_TERM = 10
