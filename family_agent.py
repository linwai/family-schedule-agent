import datetime
import json
import os
import smtplib
import urllib.request
from email.mime.text import MIMEText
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

# --- Saved Locations for Quick Travel-Time Lookups ---
SAVED_LOCATIONS = {
    "home": "2635 Oak Ave, Northbrook, IL 60062",
}

# Symmetric drive-time matrix (minutes) between frequent spots.
# Add pairs here later as you want custom estimates.
DRIVE_TIMES_MINUTES = {}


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
    recurrence: str = "",
) -> str:
    """Creates a calendar event (single or recurring). start_iso and end_iso must be RFC3339 format (e.g. 2026-12-22T16:00:00). Optional color_id: '4' (Jen), '9' (Me), '10' (Both). Optional attendees: list of guest emails. Optional recurrence: RFC5545 RRULE string (e.g. 'RRULE:FREQ=WEEKLY;BYDAY=TU,TH' or 'RRULE:FREQ=WEEKLY;COUNT=6')."""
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
    if recurrence:
        rule = recurrence.strip()
        if not rule.upper().startswith("RRULE:"):
            rule = f"RRULE:{rule}"
        event["recurrence"] = [rule]

    created = service.events().insert(
        calendarId=CALENDAR_ID,
        body=event,
        sendUpdates="all" if attendees else "none",
    ).execute()
    rec_note = f", recurrence: {recurrence}" if recurrence else ""
    return f"Successfully created '{created['summary']}' at {start_iso} (id: {created['id']}, color: {color_id or 'default'}, invited: {attendees or []}{rec_note})."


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


def check_travel_time(origin: str, destination: str) -> str:
    """Estimates driving time (in minutes) between two locations using saved family spots. Returns estimated minutes or notes if the pair isn't saved yet."""
    o_low, d_low = origin.lower(), destination.lower()

    o_key = next((k for k, v in SAVED_LOCATIONS.items() if k in o_low or v.lower() in o_low), None)
    d_key = next((k for k, v in SAVED_LOCATIONS.items() if k in d_low or v.lower() in d_low), None)

    if o_key and d_key:
        if o_key == d_key:
            return f"Same location ({o_key}): ~0 minutes drive."
        mins = DRIVE_TIMES_MINUTES.get((o_key, d_key)) or DRIVE_TIMES_MINUTES.get((d_key, o_key))
        if mins is not None:
            return f"Estimated drive from {o_key} to {d_key}: ~{mins} minutes."

    return (
        f"Exact drive time between '{origin}' and '{destination}' is not in SAVED_LOCATIONS yet. "
        "Use a conservative ~25-minute buffer when checking for tight back-to-back events."
    )

def send_email(to_email: str, subject: str, body: str) -> str:
    """Sends an email recap or schedule summary via Gmail SMTP. Uses GMAIL_USER and GMAIL_APP_PASSWORD from Streamlit Secrets or environment variables."""
    gmail_user = os.environ.get("GMAIL_USER")
    gmail_password = os.environ.get("GMAIL_APP_PASSWORD")

    if not gmail_user or not gmail_password:
        try:
            import streamlit as st
            gmail_user = gmail_user or st.secrets.get("GMAIL_USER")
            gmail_password = gmail_password or st.secrets.get("GMAIL_APP_PASSWORD")
        except Exception:
            pass

    if not gmail_user or not gmail_password:
        return (
            "Email is not configured yet: please add GMAIL_USER and GMAIL_APP_PASSWORD "
            "to your Streamlit Cloud Secrets."
        )

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = gmail_user
    msg["To"] = to_email.strip()

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(gmail_user, gmail_password)
            server.sendmail(gmail_user, [to_email.strip()], msg.as_string())
        return f"Successfully sent email '{subject}' to {to_email}."
    except Exception as e:
        return f"Failed to send email to {to_email}: {e}"