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
    send_email,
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
10. When the user asks to email a recap or schedule summary, use `send_email` with a clear subject and plain-text body. Known family emails: Jen = `jennifer.lyg@gmail.com`.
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
                send_email,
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
triggered_label = None
today = datetime.datetime.now(ZoneInfo(TIMEZONE)).date()

with st.sidebar:
    st.header("Quick Actions")
    if st.button("📋 This Week's Briefing", use_container_width=True):
        end_day = today + datetime.timedelta(days=6)
        triggered_label = "📋 *This Week's Briefing*"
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
        label_visibility="collapsed",
    )
    if uploaded_file is not None:
        if uploaded_file.type.startswith("image/"):
            st.image(uploaded_file, caption=uploaded_file.name, width=250)
        else:
            st.caption(f"Attached PDF: {uploaded_file.name}")

# Render previous messages
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Quick-action prompt buttons above the chat box
col1, col2, col3, col4 = st.columns(4)
with col1:
    if st.button("Today", use_container_width=True):
        triggered_label = "Today's schedule"
        triggered_prompt = f"Show me today's schedule ({today.isoformat()}) with times and locations."
with col2:
    if st.button("Tomorrow", use_container_width=True):
        tomorrow = today + datetime.timedelta(days=1)
        triggered_label = "Tomorrow's schedule"
        triggered_prompt = f"Show me tomorrow's schedule ({tomorrow.isoformat()}) with times and locations."
with col3:
    if st.button("This Weekend", use_container_width=True):
        days_until_sat = (5 - today.weekday()) % 7
        sat = today + datetime.timedelta(days=days_until_sat)
        sun = sat + datetime.timedelta(days=1)
        triggered_label = "This weekend's schedule"
        triggered_prompt = (
            f"Call `list_events_range` from {sat.isoformat()} to {sun.isoformat()} "
            "and summarize this weekend's schedule (Saturday and Sunday)."
        )
with col4:
    if st.button("Check Conflicts", use_container_width=True):
        end_day = today + datetime.timedelta(days=6)
        triggered_label = "Check next 7 days for conflicts"
        triggered_prompt = (
            f"Call `list_events_range` from {today.isoformat()} to {end_day.isoformat()} "
            "and check for any overlapping events or tight drive-time gaps between back-to-back events using `check_travel_time`."
        )

# Chat input pinned to the bottom of the page
chat_prompt = st.chat_input("Ask about the family schedule or describe the uploaded flyer...")
prompt = triggered_prompt or chat_prompt

if prompt:
    file_to_send = None
    if triggered_prompt:
        display_text = triggered_label or prompt
    else:
        display_text = prompt
        if uploaded_file is not None and uploaded_file.file_id != st.session_state.last_uploaded_file_id:
            file_bytes = uploaded_file.getvalue()
            file_to_send = types.Part.from_bytes(
                data=file_bytes,
                mime_type=uploaded_file.type,
            )
            st.session_state.last_uploaded_file_id = uploaded_file.file_id
            display_text = f"📎 *Attached: {uploaded_file.name}*\n\n{prompt}"

    st.session_state.messages.append({"role": "user", "content": display_text})
    with st.chat_message("user"):
        st.markdown(display_text)

    with st.chat_message("assistant"):
        with st.spinner("Reading and checking calendar..."):
            try:
                content = [file_to_send, prompt] if file_to_send is not None else prompt
                response = st.session_state.chat.send_message(content)
                reply = response.text
            except Exception as e:
                reply = f"Temporary error—please try again in a moment. ({e})"
        st.markdown(reply)

    st.session_state.messages.append({"role": "assistant", "content": reply})