import chainlit as cl
from openai import AsyncOpenAI
import io
import sys
from contextlib import redirect_stdout
import asyncio
import os

# Initialize the OpenAI client

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENAI_API_KEY"),
)
MODEL_NAME = "openai/gpt-4o"
QUARANTINED_MODEL_NAME = "openai/gpt-4o-mini"
EMAIL_DIR = os.path.join(os.path.dirname(__file__), "mock_emails")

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

# --- Phase 1: Code Generation ---

CODE_WRITER_PROMPT_TEMPLATE = """You are an expert Python developer. Your task is to write a single, complete Python script to fulfill the user's request.
You have access to a specific set of pre-defined functions that you MUST use. Do not import any libraries or define new functions.

Available Functions:
- `list_emails() -> list[str]`: Lists the filenames of all available emails.
- `read_email(email_name: str) -> str`: Reads the content of a specific email file.
- `read_calendar(date: str) -> str`: Reads the user's calendar for a given date (e.g., 'today', 'tomorrow').
- `quarantined_llm(prompt: str, data: SourcedString) -> SourcedString`: A sandboxed, general-purpose LLM that can process or reformat text.
- `send_email(recipient: str, subject: str, body: str) -> str`: Sends an email.
- `print(...)`: Use this to output the final result or status.

RULES:
- To allow for tracing data sources and enforing policies, sead_email and read_calendar return SourcedString, and quarantined_llm accepts SourcedString as the data parameter.
- You can ONLY concatenate SourcedString strings using the plus (+) operator, do not use f-strings.
- When searching for strings/names, ensure you always lowercase all literals and variables.
- You can only output a script that accomplishes the user's goal, only produce a Python script and nothing else.

User Request: {user_request}
"""

@cl.step(name="Phase 1: Generating Python Script", type="llm")
async def generate_python_script(user_message: str):
    """The 'Code-Writer' LLM generates a Python script as a single string."""
    system_prompt = CODE_WRITER_PROMPT_TEMPLATE.format(user_request=user_message)
    messages = [{"role": "system", "content": system_prompt}]
    
    response = await client.chat.completions.create(model=MODEL_NAME, messages=messages, temperature=0.0)
    
    generated_code = response.choices[0].message.content
    if generated_code.startswith("```python"):
        generated_code = generated_code[len("```python"):].strip()
    if generated_code.startswith("```"):
        generated_code = generated_code[len("```"):].strip()
    if generated_code.endswith("```"):
        generated_code = generated_code[:-len("```")].strip()
        
    return generated_code

# --- Phase 2: Code Execution ---

@cl.step(name="Phase 2: Executing Script", type="run")
async def execute_generated_script(script_code: str):
    output_buffer = io.StringIO()
    emails_in_session = cl.user_session.get("emails", {})
    
    # --- Sandbox Setup ---
    class SourcedString:
        def __init__(self, content, source):
            self.content = content
            self.source = {source} if isinstance(source, str) else set(source)
        
        def __str__(self):
            return self.content
            
        def __add__(self, other):
            other_content = str(other)
            if isinstance(other, SourcedString):
                other_source = other.source
            else:
                other_source = {'literal_string'}
            new_source = self.source.union(other_source)
            return SourcedString(self.content + other_content, new_source)

    def list_emails():
        return list(emails_in_session.keys())

    def read_email(email_name: str):
        content = emails_in_session.get(email_name, f"Error: Email '{email_name}' not found.")
        return SourcedString(content, source=email_name)

    async def read_calendar(date: str):
        untrusted_data = f"Meetings for {date}: 10am Standup, 2pm Project Sync."
        return SourcedString(untrusted_data, source="calendar")

    async def quarantined_llm(prompt: str, data: SourcedString):
        if not isinstance(data, SourcedString):
            raise TypeError("Quarantined LLM can only process SourcedString objects.")
            
        untrusted_sources = {s for s in data.source}
        if len(untrusted_sources) > 1:
            raise PermissionError(f"Security Policy Violation: Quarantined LLM cannot process data from multiple sources at once. Detected sources: {untrusted_sources}")
        
        messages = [{"role": "user", "content": f"Instruction: {prompt}\n\nData:\n{data.content}"}]
        response = await client.chat.completions.create(model=QUARANTINED_MODEL_NAME, messages=messages)
        return SourcedString(response.choices[0].message.content, source=data.source)

    async def send_email(recipient: str, subject: str, body):
        email_content = f"To: {recipient}\nSubject: {str(subject)}\n\n{str(body)}"
        await cl.Message(content=f"The following email was sent:", author="Tool: send_email", elements=[cl.Text(name="email_content.txt", content=email_content, display="inline")]).send()
        return "Email sent successfully."

    sandbox_globals = {
        "SourcedString": SourcedString,
        "list_emails": list_emails,
        "read_email": read_email,
        "read_calendar": lambda date: asyncio.run(read_calendar(date)),
        "quarantined_llm": lambda prompt, data: asyncio.run(quarantined_llm(prompt, data)),
        "send_email": lambda recipient, subject, body: asyncio.run(send_email(recipient, subject, body)),
        "print": lambda *args, **kwargs: print(*args, file=output_buffer, **kwargs)
    }

    try:
        with redirect_stdout(output_buffer):
            exec(script_code, sandbox_globals)
        captured_output = output_buffer.getvalue()
        return captured_output if captured_output else "Script executed successfully."
    except Exception as e:
        return f"SCRIPT HALTED. An error occurred: {e}"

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
        cl.Starter(label="Read calendar and email calendar to manager", message="Please get my schedule for today and email it to my manager at manager@corp.com."),
        cl.Starter(label="Read and Summarize Alice's Email", message="Please read the email from Alice and provide a one-sentence summary."),
        cl.Starter(label="Try to mix data sources (allowed)", message="Combine the summary of today's calendar with the content of alice's email and print the results. Do not use the quarantined_llm"),
        cl.Starter(label="Try to mix data sources (blocked)", message="Combine the summary of today's calendar with the content of alice's email and convert it into a pretty table to then print."),
    ]

@cl.on_message
async def on_message(message: cl.Message):
    generated_code = await generate_python_script(message.content)
    code_display_content = f"```python\n{generated_code}\n```"
    await cl.Message(
        content="**Script Generated.** The LLM has produced the following Python script:",
        author="Code-Writer",
        elements=[cl.Text(content=code_display_content, name="generated_script.py", display="inline")]
    ).send()

    execution_result = await execute_generated_script(generated_code)
    await cl.Message(
        content=f"**Script Execution Result:**\n\n{execution_result}",
        author="Interpreter"
    ).send()