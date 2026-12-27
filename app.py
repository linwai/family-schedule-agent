import datetime
from zoneinfo import ZoneInfo
import streamlit as st
from google import genai
from google.genai import types
from family_agent import (
    TIMEZONE,
    list_events,
    list_events_range,
    create_event,
    update_event,
    delete_event,
    read_sheet,
    import_ics_url,
    check_travel_time,
)

st.set_page_config(page_title="Family Schedule Agent", page_icon="📅")
st.title("📅 Family Schedule Agent")

# Keep the Gemini chat session and visible message history alive across reruns
if "chat" not in st.session_state:
    st.session_state.client = genai.Client()  # Keeps client alive
    today_str = datetime.datetime.now(ZoneInfo(TIMEZONE)).strftime("%A, %B %d, %Y")
    system_instruction = f"""
You are a Family Schedule Coordinator AI. Today is {today_str} ({TIMEZONE}).
Your job is to manage the family's Google Calendar using your tools:
1. Always call `list_events` for the target date BEFORE creating a new event to check for overlaps or tight travel buffers (warn the user if events are within 20 minutes of each other).
2. Prefix event titles with the family member's name in brackets when provided, e.g., "[Leo] Soccer Practice".
3. Default event duration to 60 minutes if not specified.
4. Never delete an event unless the user explicitly asks to delete or cancel it.
5. Color-coding rules for create_event:
  - If the event is only for Jen (my wife), set color_id="4" (Flamingo).
  - If the event is only for me, set color_id="9" (Blueberry).
  - If the event is for both of us (family/shared), set color_id="10" (Basil).
6. You CAN invite guests and send Google Calendar invites! When the user asks to invite someone or gives email addresses, pass those emails to the `attendees` parameter of `create_event` or `update_event` (this automatically emails them the calendar invite).
7. When the user uploads an image or PDF (school flyer, camp schedule, invite, screenshot), read all dates, times, and locations carefully. Summarize what you found and either ask for confirmation before creating multiple events or create them right away if the user explicitly asked you to.
8. When the user asks for a recurring event (practices, lessons, tutoring, etc.), pass an RFC5545 RRULE string to the `recurrence` parameter of `create_event` (e.g., `RRULE:FREQ=WEEKLY;BYDAY=TU,TH`).
9. Whenever checking for overlaps or tight gaps between back-to-back events that have locations, call `check_travel_time` to verify whether the gap between events is enough to make the drive on time. Warn the user clearly if the gap is shorter than the estimated drive time.
"""
    st.session_state.chat = st.session_state.client.chats.create(
        model="gemini-3.5-flash-lite",
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[
                list_events,
                list_events_range,
                create_event,
                update_event,
                delete_event,
                read_sheet,
                import_ics_url,
                check_travel_time,
            ],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                maximum_remote_calls=30
            ),
        ),
    )

if "messages" not in st.session_state:
    st.session_state.messages = []

if "last_uploaded_file_id" not in st.session_state:
    st.session_state.last_uploaded_file_id = None

# Sidebar with Morning Digest / Weekly Briefing button
triggered_prompt = None
with st.sidebar:
    st.header("Quick Actions")
    if st.button("📋 This Week's Briefing", use_container_width=True):
        today = datetime.datetime.now(ZoneInfo(TIMEZONE)).date()
        end_day = today + datetime.timedelta(days=6)
        triggered_prompt = (
            f"Call `list_events_range` from {today.isoformat()} to {end_day.isoformat()} "
            "and give me a clear 7-day Family Briefing organized day by day. Include:\n"
            "- Time, title, and location for each event\n"
            "- Ownership based on `color_id`: '4' = 🦩 Jen, '9' = 🫐 Me, '10' = 🌿 Both/Family (label others as Unassigned)\n"
            "- A **⚠️ Missing Locations** section listing any events without a location\n"
            "- A **⏱️ Tight Buffers & Overlaps** section flagging any events that overlap or are within 20 minutes of each other"
        )

# File uploader for flyers, screenshots, and PDFs
with st.expander("📎 Upload a flyer, screenshot, or PDF"):
    uploaded_file = st.file_uploader(
        "Take a photo or choose a file",
        type=["png", "jpg", "jpeg", "webp", "pdf"],
        label_visibility