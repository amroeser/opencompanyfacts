"""Open Company Facts backend. Importing the package switches the robots.txt gate on for every httpx request."""
from app import robots_gate

robots_gate.install()
