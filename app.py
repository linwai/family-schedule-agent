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
            ],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                maximum_remote_calls=30
            ),
        ),
    )

if "messages" not in st.session_state:
    st.session_state.messages = []

# Render previous messages
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Chat input pinned to the bottom of the page
if prompt := st.chat_input("Ask about the family schedule..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Checking calendar..."):
            try:
                response = st.session_state.chat.send_message(prompt)
                reply = response.text
            except Exception as e:
                reply = f"Temporary error—please try again in a moment. ({e})"
        st.markdown(reply)

    st.session_state.messages.append({"role": "assistant", "content": reply})