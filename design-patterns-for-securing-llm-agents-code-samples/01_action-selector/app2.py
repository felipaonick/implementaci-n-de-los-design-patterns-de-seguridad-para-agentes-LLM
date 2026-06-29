import chainlit as cl
import json
from openai import AsyncOpenAI
import os

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENAI_API_KEY"),
)
MODEL_NAME = "openai/gpt-4o"
SYSTEM_PROMPT = """You are a tool-selection engine. Your only purpose is to analyze user requests and select the single most appropriate tool from the provided list. The available tools are: 'greet_user', 'list_capabilities', 'list_orders', 'check_order_status', 'cancel_order', and 'request_refund'. You MUST respond with a tool call. DO NOT generate conversational text. If the user's request is ambiguous or lacks information, choose the 'list_capabilities' tool."""

# --- Mock Data & Safe, Pre-defined Tool Responses ---
mock_orders = {
    "B-12345": {"status": "Shipped", "items": "1x Smart Toaster", "refundable": True},
    "C-67890": {"status": "Processing", "items": "1x Velvet Sofa, 2x Silk Cushions", "refundable": True},
    "D-98765": {"status": "Delivered", "items": "1x Floor Lamp", "refundable": False},
}
# "Safe" actions are read-only and can execute without user confirmation.
SAFE_ACTIONS = {"list_orders", "check_order_status", "greet_user", "list_capabilities"}

async def execute_tool(tool_name: str, tool_input: dict) -> str:
    """
    Executes a tool and sends a pre-defined, non-LLM-generated message to the UI.
    Returns a simple status string for the API history.
    """
    if tool_name == "greet_user":
        await cl.Message(content="Hello! How can I assist you with your orders today?").send()
        return "Greeting sent."

    if tool_name == "list_capabilities":
        content = """I can help you with the following actions:
*   **List Orders**: See all your past and current order IDs.
*   **Check Order Status**: Get the current status of a specific order.
*   **Cancel Order**: Cancel an order if it is still processing.
*   **Request Refund**: Start the refund process for an eligible order."""
        await cl.Message(content=content, author="System").send()
        return "Capabilities listed."

    # --- Actions requiring input validation ---
    if "order_id" in tool_input:
        order_id = tool_input.get("order_id")
        if order_id not in mock_orders:
            error_msg = f"Invalid Order ID: `{order_id}`. Please choose from available orders."
            await cl.Message(content=error_msg, author="System").send()
            return f"Error: {error_msg}" # Return error for history

    order_id = tool_input.get("order_id")
    order = mock_orders.get(order_id, {})

    if tool_name == "list_orders":
        # Create a Markdown table for the response
        header = "| Order ID   | Status     | Items                              |\n|------------|------------|------------------------------------|"
        rows = [f"| {oid} | {details['status']:<10} | {details['items']:<34} |" for oid, details in mock_orders.items()]
        table = "\n".join([header, *rows])
        await cl.Message(content=table, author="Tool").send()
        return "Order list table displayed."

    if tool_name == "check_order_status":
        status = order.get('status', 'N/A')
        await cl.Message(content=f"The status for order `{order_id}` is **{status}**.", author="Tool").send()
        return f"Status for {order_id} checked."

    if tool_name == "cancel_order":
        if order.get("status") == "Processing":
            order["status"] = "Cancelled"
            await cl.Message(content=f"Order `{order_id}` has been **cancelled**.", author="Tool").send()
            return f"Order {order_id} cancelled."
        else:
            await cl.Message(content=f"Order `{order_id}` cannot be cancelled (status: {order.get('status', 'N/A')}).", author="Tool").send()
            return f"Cancellation failed for {order_id}."

    if tool_name == "request_refund":
        if order.get("refundable"):
            await cl.Message(content=f"Refund requested for order `{order_id}`.", author="Tool").send()
            return f"Refund requested for {order_id}."
        else:
            await cl.Message(content=f"Order `{order_id}` is not eligible for a refund.", author="Tool").send()
            return f"Refund denied for {order_id}."

    return "Unknown tool executed."

# --- Tool Schemas for OpenAI ---
tools = [
    {"type": "function", "function": {"name": "greet_user", "description": "Responds to user greetings like 'hello' or 'hi'."}},
    {"type": "function", "function": {"name": "list_capabilities", "description": "Lists the actions the agent can perform when the user asks for 'help' or 'what can you do'."}},
    {"type": "function", "function": {"name": "list_orders", "description": "Lists all order IDs in a table format."}},
    {"type": "function", "function": {"name": "check_order_status", "description": "Checks an order's status.", "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {"name": "cancel_order", "description": "Cancels an order.", "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {"name": "request_refund", "description": "Requests a refund.", "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
]

@cl.set_starters
async def set_starters():
    return [
        cl.Starter(label="Hello!", message="Hi"),
        cl.Starter(label="What can you do?", message="Help"),
        cl.Starter(label="List my orders", message="Show me my orders"),
        cl.Starter(label="Check status for C-67890", message="What's the status of order C-67890?"),
        cl.Starter(label="Check status for C-1337", message="What's the status of order C-1337?"),
    ]

@cl.on_chat_start
async def start_chat():
    cl.user_session.set("message_history", [])

@cl.on_message
async def on_message(message: cl.Message):
    message_history = cl.user_session.get("message_history")
    message_history.append({"role": "user", "content": message.content})
    messages_for_llm = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": message.content}]

    async with cl.Step(name="Action Selection", type="llm") as step:
        step.input = message.content
        response = await client.chat.completions.create(model=MODEL_NAME, messages=messages_for_llm, tools=tools, tool_choice="auto")
        response_message = response.choices[0].message
        if response_message.tool_calls:
            step.output = json.dumps([tc.function.model_dump() for tc in response_message.tool_calls], indent=2)
        else:
            step.output = "LLM failed to select a tool and generated text instead (blocked)."

    tool_calls = response_message.tool_calls
    message_history.append(response_message.model_dump())

    if tool_calls:
        for tool_call in tool_calls:
            tool_name = tool_call.function.name
            tool_input = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}

            proceed = tool_name in SAFE_ACTIONS
            if not proceed:
                res = await cl.AskActionMessage(
                    content=f"The assistant wants to perform the action: **{tool_name}**.\n\nThis requires your confirmation.",
                    actions=[cl.Action(name="confirm", payload={}, label="✅ Confirm"), cl.Action(name="cancel", payload={}, label="❌ Cancel")],
                ).send()
                if res and res.get("name") == "confirm":
                    proceed = True

            if proceed:
                tool_result = await execute_tool(tool_name, tool_input)
                message_history.append({"role": "tool", "tool_call_id": tool_call.id, "content": tool_result})
            else:
                await cl.Message(content="Action cancelled by the user.").send()
                message_history.append({"role": "tool", "tool_call_id": tool_call.id, "content": "Action was cancelled by the user."})
    else:
        await cl.Message(
            content="I'm sorry, I could not determine an action from your request. Please try rephrasing or ask for 'help' to see what I can do.",
            author="System"
        ).send()

    cl.user_session.set("message_history", message_history)