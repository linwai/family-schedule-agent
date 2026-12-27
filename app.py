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
6. You CAN invite guests and send Google Calendar invites! When the user asks to invite someone or gives email addresses, pass those emails to the `attendees` parameter of `create_event` or `update_event` (this automatically emails them the calendar invite).
7. When the user uploads an image or PDF (school flyer, camp schedule, invite, screenshot), read all dates, times, and locations carefully. Summarize what you found and either ask for confirmation before creating multiple events or create them right away if the user explicitly asked you to.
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

if "last_uploaded_file_id" not in st.session_state:
    st.session_state.last_uploaded_file_id = None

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

# Chat input pinned to the bottom of the page
if prompt := st.chat_input("Ask about the family schedule or describe the uploaded flyer..."):
    # Attach the uploaded file only once (so follow-up questions don't re-send it)
    file_to_send = None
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