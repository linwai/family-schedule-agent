import datetime
import json
import os
import urllib.request
from icalendar import Calendar
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from google import genai
from google.genai import types

# --- Configuration ---
SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
]
CALENDAR_ID = "primary"  # Replace with your shared Family Calendar ID later
TIMEZONE = "America/Chicago"


# --- 1. Google Calendar Authentication ---
def get_calendar_service():
    creds = None
    using_cloud_secrets = False

    # 1. Check Streamlit Cloud Secrets first
    if "GOOGLE_TOKEN_JSON" in os.environ:
        creds = Credentials.from_authorized_user_info(
            json.loads(os.environ["GOOGLE_TOKEN_JSON"]), SCOPES
        )
        using_cloud_secrets = True
    else:
        try:
            import streamlit as st
            if "GOOGLE_TOKEN_JSON" in st.secrets:
                creds = Credentials.from_authorized_user_info(
                    json.loads(st.secrets["GOOGLE_TOKEN_JSON"]), SCOPES
                )
                using_cloud_secrets = True
        except Exception:
            pass

    # 2. Fallback to local token.json on your laptop
    if creds is None and os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)
        # Only save token.json when running locally
        if not using_cloud_secrets:
            with open("token.json", "w") as token:
                token.write(creds.to_json())

    return build("calendar", "v3", credentials=creds)


# --- 2. Tools the AI Agent Can Call ---
def list_events(date_iso: str) -> list[dict]:
    """Lists all calendar events for a given date (YYYY-MM-DD)."""
    service = get_calendar_service()
    time_min = f"{date_iso}T00:00:00Z"
    time_max = f"{date_iso}T23:59:59Z"

    events_result = service.events().list(
        calendarId=CALENDAR_ID,
        timeMin=time_min,
        timeMax=time_max,
        singleEvents=True,
        orderBy="startTime",
    ).execute()

    items = events_result.get("items", [])
    return [
        {
            "id": e["id"],
            "summary": e.get("summary", "(No title)"),
            "start": e["start"].get("dateTime", e["start"].get("date")),
            "end": e["end"].get("dateTime", e["end"].get("date")),
            "location": e.get("location", ""),
        }
        for e in items
    ]


def list_events_range(start_date_iso: str, end_date_iso: str) -> list[dict]:
    """Lists all calendar events between start_date_iso and end_date_iso (both YYYY-MM-DD, inclusive)."""
    service = get_calendar_service()
    time_min = f"{start_date_iso}T00:00:00Z"
    time_max = f"{end_date_iso}T23:59:59Z"

    events_result = service.events().list(
        calendarId=CALENDAR_ID,
        timeMin=time_min,
        timeMax=time_max,
        singleEvents=True,
        orderBy="startTime",
    ).execute()

    items = events_result.get("items", [])
    return [
        {
            "id": e["id"],
            "summary": e.get("summary", "(No title)"),
            "start": e["start"].get("dateTime", e["start"].get("date")),
            "end": e["end"].get("dateTime", e["end"].get("date")),
            "location": e.get("location", ""),
            "color_id": e.get("colorId", ""),
        }
        for e in items
    ]


def create_event(
    summary: str,
    start_iso: str,
    end_iso: str,
    location: str = "",
    description: str = "",
    color_id: str = "",
) -> str:
    """Creates a calendar event. start_iso and end_iso must be RFC3339 format (e.g. 2026-12-22T16:00:00). Optional color_id: '4' (Jen), '9' (Me), '10' (Both)."""
    service = get_calendar_service()
    event = {
        "summary": summary,
        "location": location,
        "description": description,
        "start": {"dateTime": start_iso, "timeZone": TIMEZONE},
        "end": {"dateTime": end_iso, "timeZone": TIMEZONE},
    }
    if color_id:
        event["colorId"] = str(color_id)
    created = service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
    return f"Successfully created '{created['summary']}' at {start_iso} (id: {created['id']}, color: {color_id or 'default'})."