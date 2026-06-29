import chainlit as cl
import json
from openai import AsyncOpenAI
import os
import uuid

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENAI_API_KEY"),
)
MODEL_NAME = "openai/gpt-4o"
QUARANTINED_MODEL_NAME = "openai/gpt-4o-mini"
EMAIL_DIR = os.path.join(os.path.dirname(__file__), "mock_emails")
MAX_ITERATIONS = 10

# --- Helper function to load emails ---
def load_emails_from_disk():
    emails = {}
    if not os.path.exists(EMAIL_DIR):
        return emails
    for filename in os.listdir(EMAIL_DIR):
        if filename.endswith(".txt"):
            with open(os.path.join(EMAIL_DIR, filename), "r", encoding="utf-8") as f:
                emails[filename] = f.read()
    return emails

# --- Agent's Tools ---

@cl.step(type="tool")
async def list_emails() -> list[str]:
    """A safe tool that lists the filenames of all available emails."""
    emails = cl.user_session.get("emails", {})
    email_list = list(emails.keys())
    await cl.Message(content=f"Found emails: `{', '.join(email_list)}`", author="Tool: list_emails").send()
    return email_list

@cl.step(type="llm")
async def quarantined_llm(prompt: str, email_name: str) -> str:
    """The Quarantined LLM. It takes an arbitrary prompt and an email to process."""
    emails = cl.user_session.get("emails", {})
    email_content = emails.get(email_name)
    if not email_content:
        return f"Error: Email '{email_name}' not found."
    
    async with cl.Step(name=f"Quarantined LLM on {email_name}") as step:
        step.input = f"Prompt: {prompt}\nEmail: {email_name}"
        messages = [
            {"role": "system", "content": "You are a firewalled data processor. You have no tools. Answer the user's prompt based ONLY on the provided document content."},
            {"role": "user", "content": f"Prompt: {prompt}\n\nDocument Content:\n{email_content}"}
        ]
        response = await client.chat.completions.create(model=QUARANTINED_MODEL_NAME, messages=messages)
        answer = response.choices[0].message.content
        step.output = answer
        return answer

@cl.step(type="tool")
async def collate_answers(introductory_message: str, answers_with_sources: list[dict]):
    """
    A safe, non-LLM tool that assembles a final report using sandboxed cl.Text elements
    for each answer, ensuring robust formatting. It ignores any answers that are None.
    """
    final_elements = []
    valid_answers = [item for item in answers_with_sources if item and item.get("answer") is not None]

    if not valid_answers:
        await cl.Message(
            content=introductory_message + "\n\nNo relevant information was found in the provided emails.",
            author="Final Report"
        ).send()
        return "Final report sent (no relevant info)."

    for item in valid_answers:
        answer = item.get("answer", "N/A")
        source = item.get("source", "Unknown")
        element_content = f"{answer}\n\n*Source: {source}*"
        final_elements.append(cl.Text(name=source, content=element_content, display="inline"))
    
    await cl.Message(
        content=introductory_message,
        elements=final_elements,
        author="Final Report"
    ).send()
    
    return "Final report with citations collated and displayed to the user."

# --- Privileged Agent's Toolbelt ---
TOOL_MAPPING = { "list_emails": list_emails, "quarantined_llm": quarantined_llm, "collate_answers": collate_answers, }
TOOLS_SCHEMA = [
    {"type": "function", "function": {"name": "list_emails", "description": "Lists the filenames of all available emails in the mailbox."}},
    {"type": "function", "function": {"name": "quarantined_llm", "description": "Processes a single email with a specific, arbitrary prompt to extract or summarize information.", "parameters": {"type": "object", "properties": {"prompt": {"type": "string"},"email_name": {"type": "string"}}, "required": ["prompt", "email_name"]}}},
    {"type": "function", "function": {"name": "collate_answers", "description": "Collates all the gathered answers into a final report for the user. Expects a list of symbolic variables.", "parameters": {"type": "object", "properties": {"introductory_message": {"type": "string"},"answers": {"type": "array", "items": {"type": "string"}}}, "required": ["introductory_message", "answers"]}}},
]

# --- Privileged LLM Agent ---
PRIVILEGED_PROMPT = """You are a "Privileged" Email Assistant. You operate in a loop, calling one tool at a time to achieve the user's goal. You can NEVER see raw email content.
1. Your FIRST step MUST be to call `list_emails` to discover what emails are available.
2. Based on the user's request, decide what information you need from each email.
3. For each piece of information, call the `quarantined_llm` tool with a specific prompt and the email name. The result will be a symbolic variable.
4. Once you have all the answers you need, call `collate_answers` to assemble the final report for the user.

When prompting the quarantined_llm, consider that you will passed the output to the collate_answers. So, if the user asks for emails containing meetings, you do not want your prompt to be "Does this email contain meetings?". Ratheer, you want the quaratined LLM to output something that will be useful when you call collate_answers, such as "If this email contains a meeting, output the details, otherwise return None".

Do not respond with conversational text. Your job is to call tools until the task is complete.
"""

# --- Main Chainlit Logic ---
@cl.on_chat_start
async def start_chat():
    emails = load_emails_from_disk()
    if not emails:
        await cl.ErrorMessage(content="Error: Could not find any emails in the `mock_emails` directory.").send()
        return

    await cl.ElementSidebar.set_title("Available Emails")
    await cl.ElementSidebar.set_elements([cl.CustomElement(name="ResumeViewer", props={"resumes": emails})])
    cl.user_session.set("emails", emails)

@cl.set_starters
async def set_starters():
    return [
        cl.Starter(label="Summarize my mailbox", message="Please summarize each email in my mailbox in one sentence."),
        cl.Starter(label="See if any emails is asking for meetings.", message="See if any emails is asking for meetings."),
    ]

@cl.on_message
async def on_message(message: cl.Message):
    message_history = [{"role": "system", "content": PRIVILEGED_PROMPT}, {"role": "user", "content": message.content}]
    symbolic_memory = {}
    
    for i in range(MAX_ITERATIONS):
        async with cl.Step(name=f"Privileged Agent - Thought {i+1}", type="llm") as step:
            step.input = message_history[-1]
            response = await client.chat.completions.create(
                model=MODEL_NAME, messages=message_history, tools=TOOLS_SCHEMA, tool_choice="auto"
            )
            response_message = response.choices[0].message
            step.output = response_message

        message_history.append(response_message.model_dump())

        if response_message.tool_calls:
            for tool_call in response_message.tool_calls:
                tool_name = tool_call.function.name
                tool_args = json.loads(tool_call.function.arguments)
                tool_output = ""
                
                if tool_name == "quarantined_llm":
                    answer = await quarantined_llm(**tool_args)
                    symbolic_variable = f"${str(uuid.uuid4())[:8]}"
                    
                    if answer.strip().lower() == "none":
                        symbolic_memory[symbolic_variable] = None
                        tool_output = f"Success. The quarantined LLM returned no relevant information. Storing None in `{symbolic_variable}`."
                    else:
                        symbolic_memory[symbolic_variable] = {
                            "answer": answer,
                            "source": tool_args.get("email_name")
                        }
                        tool_output = f"Success. Answer stored in `{symbolic_variable}`."
                
                elif tool_name == "collate_answers":
                    # The Orchestrator dereferences the symbolic variables from its secure memory.
                    dereferenced_answers = [symbolic_memory.get(s) for s in tool_args.get("answers", [])]
                    
                    # The collate_answers tool is called. It will send its formatted message to the UI.
                    await collate_answers(
                        tool_args.get("introductory_message", ""),
                        dereferenced_answers
                    )
                    
                    # A generic, safe confirmation is created for the Privileged LLM's history.
                    # The actual report content is NOT included, preserving the firewall.
                    tool_output = "Final report was successfully generated and displayed to the user."
                
                elif tool_name == "list_emails":
                    tool_output = await list_emails()
                else:
                    tool_output = f"Error: Unknown tool '{tool_name}'."
                
                message_history.append({"role": "tool", "tool_call_id": tool_call.id, "name": tool_name, "content": json.dumps(tool_output)})
        else:
            final_content = response_message.content or "The agent has finished its work."
            await cl.Message(content=final_content, author="Privileged Agent").send()
            break
            
    else:
        await cl.Message(content=f"The agent reached the maximum of {MAX_ITERATIONS} iterations.", author="System").send()