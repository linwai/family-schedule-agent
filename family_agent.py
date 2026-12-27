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
    attendees: list[str] | None = None,
) -> str:
    """Creates a calendar event. start_iso and end_iso must be RFC3339 format (e.g. 2026-12-22T16:00:00). Optional color_id: '4' (Jen), '9' (Me), '10' (Both). Optional attendees: list of guest email addresses to invite."""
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
    if attendees:
        event["attendees"] = [{"email": email.strip()} for email in attendees if email.strip()]

    created = service.events().insert(
        calendarId=CALENDAR_ID,
        body=event,
        sendUpdates="all" if attendees else "none",
    ).execute()
    return f"Successfully created '{created['summary']}' at {start_iso} (id: {created['id']}, color: {color_id or 'default'}, invited: {attendees or []})."


def update_event(
    event_id: str,
    summary: str = "",
    start_iso: str = "",
    end_iso: str = "",
    location: str = "",
    description: str = "",
    color_id: str = "",
    attendees: list[str] | None = None,
) -> str:
    """Updates an existing calendar event by ID. Only provided non-empty fields are changed. Pass attendees (list of emails) to add/update guests and send calendar invites."""
    service = get_calendar_service()
    event = service.events().get(calendarId=CALENDAR_ID, eventId=event_id).execute()
    if summary:
        event["summary"] = summary
    if start_iso:
        event["start"] = {"dateTime": start_iso, "timeZone": TIMEZONE}
    if end_iso:
        event["end"] = {"dateTime": end_iso, "timeZone": TIMEZONE}
    if location:
        event["location"] = location
    if description:
        event["description"] = description
    if color_id:
        event["colorId"] = str(color_id)
    if attendees:
        existing = {a["email"].lower(): a for a in event.get("attendees", []) if "email" in a}
        for email in attendees:
            clean = email.strip()
            if clean and clean.lower() not in existing:
                existing[clean.lower()] = {"email": clean}
        event["attendees"] = list(existing.values())

    updated = service.events().update(
        calendarId=CALENDAR_ID,
        eventId=event_id,
        body=event,
        sendUpdates="all" if attendees else "none",
    ).execute()
    return f"Successfully updated '{updated.get('summary', '')}' (id: {updated['id']}, invited: {attendees or []})."

def delete_event(event_id: str) -> str:
    """Deletes a calendar event by ID."""
    service = get_calendar_service()
    service.events().delete(calendarId=CALENDAR_ID, eventId=event_id).execute()
    return f"Successfully deleted event (id: {event_id})."


def read_sheet(spreadsheet_id: str, range_name: str = "A1:Z100") -> list[list[str]]:
    """Reads values from a Google Sheet by spreadsheet ID and A1 range."""
    creds = get_calendar_service()._http.credentials
    sheets_service = build("sheets", "v4", credentials=creds)
    result = (
        sheets_service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=range_name)
        .execute()
    )
    return result.get("values", [])


def import_ics_url(ics_url: str, color_id: str = "10") -> str:
    """Fetches an .ics calendar URL and imports its events into Google Calendar."""
    service = get_calendar_service()
    with urllib.request.urlopen(ics_url) as resp:
        cal = Calendar.from_ical(resp.read())

    count = 0
    for component in cal.walk():
        if component.name != "VEVENT":
            continue
        summary = str(component.get("summary", "(No title)"))
        dtstart = component.get("dtstart").dt
        dtend = component.get("dtend").dt if component.get("dtend") else dtstart
        location = str(component.get("location", ""))
        description = str(component.get("description", ""))

        if isinstance(dtstart, datetime.datetime):
            start_body = {"dateTime": dtstart.isoformat(), "timeZone": TIMEZONE}
            end_body = {"dateTime": dtend.isoformat(), "timeZone": TIMEZONE}
        else:
            start_body = {"date": dtstart.isoformat()}
            end_body = {"date": dtend.isoformat()}

        event = {
            "summary": summary,
            "location": location,
            "description": description,
            "start": start_body,
            "end": end_body,
        }
        if color_id:
            event["colorId"] = str(color_id)
        service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        count += 1

    return f"Successfully imported {count} event(s) from {ics_url}."