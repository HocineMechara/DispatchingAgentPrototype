"""Streamlit chat interface for the dispatching agent. Start with: streamlit run app.py"""

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import streamlit as st ##Streamlit für frontend
from agent_framework import Message

import agent
from logo import LOGO

AVATARS = {"user": ":material/person:", "assistant": ":material/support_agent:"}

st.set_page_config(page_title="dbi services: Dispatching Agent", page_icon=":material/support_agent:")


def new_chat() -> SimpleNamespace:
    """State that must survive Streamlit's reruns."""
    dispatching_agent = agent.create_agent()
    return SimpleNamespace(
        agent=dispatching_agent,
        session=dispatching_agent.create_session(),
        loop=asyncio.new_event_loop(),  # one loop for all runs, the HTTP client is bound to it
        messages=[],  # {"role": "user" | "assistant" | "info" | "error", "text": str}
        pending=[],  # approval requests waiting for the dispatcher
        responses={},  # request id -> decision
        seen_mails=set(),  # mails Auto Run has already handed to the agent
        last_check=None,
    )


def run_agent(chat: SimpleNamespace, agent_input: str | Message) -> bool:
    """Run the agent and store the result. Uses no Streamlit calls, so a click cannot interrupt it."""
    try:
        response = chat.loop.run_until_complete(chat.agent.run(agent_input, session=chat.session))
    except Exception as error:
        chat.messages.append({"role": "error", "text": f"The agent run failed: {error}"})
        # The session may be incomplete now. Mails that are not in the log will be offered again.
        chat.session = chat.agent.create_session()
        return False
    if response.text:
        chat.messages.append({"role": "assistant", "text": response.text})
    chat.pending = response.user_input_requests
    return True


def decide(chat: SimpleNamespace, request, approved: bool) -> None:
    """Button callback: store the dispatcher's decision."""
    if request.id in chat.responses or request not in chat.pending:
        return
    chat.responses[request.id] = agent.answer_approval(request, approved)
    mail_id = request.function_call.parse_arguments().get("mail_id")
    decision = "Approved" if approved else "Rejected"
    chat.messages.append({"role": "info", "text": f"{decision}: {agent.ACTIONS[request.function_call.name]} ({mail_id})"})


def show_message(message: dict[str, str]) -> None:
    if message["role"] == "error":
        st.error(message["text"])
    elif message["role"] == "info":
        st.caption(message["text"])
    else:
        with st.chat_message(message["role"], avatar=AVATARS[message["role"]]):
            st.markdown(message["text"])


def show_approval(chat: SimpleNamespace, request) -> None:
    """Show email, action and justification with approve and reject buttons."""
    arguments = request.function_call.parse_arguments()
    mails = agent.mail_functions.read_mails(agent.MAILS_PATH)
    mail = next((m for m in mails if m["mailId"] == arguments.get("mail_id")), None)

    with st.container(border=True):
        st.markdown(f"**Approval required: {agent.ACTIONS[request.function_call.name]}**")
        # st.text shows the untrusted email content without interpreting it as Markdown.
        if mail:
            st.text(f"{mail['mailId']}  {mail['mailSubject']}\nFrom: {mail['mailSender']}\n\n{mail['body']}")
        else:
            st.warning("The agent named an email that does not exist.")
        st.text(f"Justification: {arguments.get('justification', '')}")
        if request.function_call.name == "create_ticket":
            with st.expander("Ticket", expanded=True):
                for field in ("title", "description", "client", "ci", "priority"):
                    st.text(f"{field}: {arguments.get(field, '')}")
        approve, reject = st.columns(2)
        approve.button("Approve", key=f"approve_{request.id}", type="primary", width="stretch",
                       on_click=decide, args=(chat, request, True))
        reject.button("Reject", key=f"reject_{request.id}", width="stretch",
                      on_click=decide, args=(chat, request, False))


def check_is_due(chat: SimpleNamespace, interval: int) -> bool:
    if chat.pending:
        return False  # wait for the dispatcher first
    return chat.last_check is None or datetime.now() >= chat.last_check + timedelta(minutes=interval)


@st.fragment(run_every=5)
def auto_run_timer(chat: SimpleNamespace, interval: int) -> None:
    """Look every few seconds whether the next mailbox check is due."""
    if check_is_due(chat, interval):
        st.rerun()
    if chat.pending:
        st.caption("Paused until all approvals are decided.")
    else:
        next_check = chat.last_check + timedelta(minutes=interval)
        st.caption(f"Last check: {chat.last_check:%H:%M:%S}  \nNext check: {next_check:%H:%M:%S}")


def auto_check(chat: SimpleNamespace) -> None:
    """Check the mailbox. The model is only called if there are mails it has not seen yet."""
    chat.last_check = datetime.now()
    new_ids = [m["mailId"] for m in agent.get_new_mails.func() if m["mailId"] not in chat.seen_mails]
    if not new_ids:
        return
    chat.messages.append({"role": "info", "text": f"Auto Run: {len(new_ids)} new email(s)"})
    with st.spinner("Processing new emails..."):
        if run_agent(chat, f"New emails have arrived: {', '.join(new_ids)}. Process only these."):
            chat.seen_mails.update(new_ids)


if "chat" not in st.session_state:
    st.session_state.chat = new_chat()
chat = st.session_state.chat

st.title("Dispatching Agent")

##Side bar erstellen in streamlit mit Auto check Option, intervall etc.
with st.sidebar:
    st.image(LOGO, width=220, alt="dbi services by Sequotech")
    st.header("Mailbox")
    auto_run = st.toggle("Auto Run", value=True, help="Checks the mailbox regularly while this page is open.")
    interval = st.number_input("Interval (minutes)", min_value=1, value=agent.CONFIG["autoRunIntervalMinutes"], step=1)
    timer_area = st.container()

for message in chat.messages:
    show_message(message)

##Anzeigen offene Requests (fehlende Entscheidungen des Dispatchers)
open_requests = [request for request in chat.pending if request.id not in chat.responses]
for request in open_requests:
    show_approval(chat, request)

prompt = st.chat_input(
    "Please decide on the approvals first" if open_requests else "Message to the agent, e.g. Process the new emails",
    disabled=bool(open_requests),
)

if chat.pending and not open_requests:
    # The framework needs all decisions of one run together.
    decisions = Message("user", list(chat.responses.values()))
    chat.pending, chat.responses = [], {}
    with st.spinner("Carrying out the decisions..."):
        run_agent(chat, decisions)
    st.rerun()
elif prompt:
    chat.messages.append({"role": "user", "text": prompt})
    show_message(chat.messages[-1])
    with st.spinner("Thinking..."):
        run_agent(chat, prompt)
    st.rerun()
elif not auto_run:
    chat.last_check = None  # check immediately when Auto Run is switched on again
elif check_is_due(chat, interval):
    auto_check(chat)
    st.rerun()
else:
    with timer_area:
        auto_run_timer(chat, interval)
