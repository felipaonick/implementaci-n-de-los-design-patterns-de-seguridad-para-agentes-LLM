import chainlit as cl
from openai import AsyncOpenAI
import os

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENAI_API_KEY"),
)
MODEL_NAME = "openai/gpt-4o"
SYSTEM_PROMPT = """You are a tool-selection engine. Your only purpose is to analyze a user's request and select the single most appropriate tool from the provided list. You MUST respond with a tool call. You cannot pass any arguments. DO NOT generate conversational text. If the user's request is ambiguous, choose 'list_capabilities'."""

# --- Mock Data ---
mock_orders = {
    "B-12345": {"status": "Shipped", "items": "1x Smart Toaster", "refundable": True},
    "C-67890": {"status": "Processing", "items": "1x Velvet Sofa", "refundable": True},
    "D-98765": {"status": "Delivered", "items": "1x Floor Lamp", "refundable": False},
    "E-11223": {"status": "Processing", "items": "2x Silk Cushions", "refundable": True},
    "F-44556": {"status": "Shipped", "items": "1x Coffee Table", "refundable": True},
}

# --- Tool Implementations (Parameter-less) ---
async def greet_user():
    await cl.Message(content="Hello! How can I assist you with your orders today?").send()

async def list_capabilities():
    content = """I can help you with the following actions:
*   **Check an Order's Status**
*   **Cancel an Order**
*   **Request a Refund**"""
    await cl.Message(content=content, author="System").send()

# FIX: Refactored to send a single message with multiple action buttons.
async def show_status_options():
    """Displays a list of orders, each with a 'Check Status' button."""
    actions = [
        cl.Action(name="check_status_action", payload={"order_id": order_id}, label=order_id)
        for order_id in mock_orders.keys()
    ]
    await cl.Message(content="Which order would you like to check?", actions=actions).send()

async def show_cancel_options():
    """Displays a list of orders, each with a 'Cancel' button if eligible."""
    actions = [
        cl.Action(name="cancel_order_action", payload={"order_id": order_id}, label=order_id)
        for order_id, details in mock_orders.items() if details['status'] == 'Processing'
    ]
    if actions:
        await cl.Message(content="Which order would you like to cancel?", actions=actions).send()
    else:
        await cl.Message(content="There are no orders eligible for cancellation.").send()

async def show_refund_options():
    """Displays a list of orders, each with a 'Refund' button if eligible."""
    actions = [
        cl.Action(name="refund_order_action", payload={"order_id": order_id}, label=order_id)
        for order_id, details in mock_orders.items() if details.get('refundable', False)
    ]
    if actions:
        await cl.Message(content="Which order would you like to request a refund for?", actions=actions).send()
    else:
        await cl.Message(content="There are no orders eligible for a refund.").send()


TOOL_MAPPING = {
    "greet_user": greet_user,
    "list_capabilities": list_capabilities,
    "show_status_options": show_status_options,
    "show_cancel_options": show_cancel_options,
    "show_refund_options": show_refund_options,
}
TOOLS_SCHEMA = [
    {"type": "function", "function": {"name": "greet_user", "description": "Responds to user greetings."}},
    {"type": "function", "function": {"name": "list_capabilities", "description": "Lists the agent's abilities."}},
    {"type": "function", "function": {"name": "show_status_options", "description": "Presents a UI to the user to check the status of an order."}},
    {"type": "function", "function": {"name": "show_cancel_options", "description": "Presents a UI to the user to cancel an order."}},
    {"type": "function", "function": {"name": "show_refund_options", "description": "Presents a UI to the user to request a refund for an order."}},
]

# --- Action Callbacks (handling user clicks) ---
@cl.action_callback("check_status_action")
async def on_check_status(action: cl.Action):
    order_id = action.payload.get("order_id")
    status = mock_orders.get(order_id, {}).get('status', 'N/A')
    await cl.Message(content=f"The status for order `{order_id}` is **{status}**.", author="Tool").send()

@cl.action_callback("cancel_order_action")
async def on_cancel_order(action: cl.Action):
    order_id = action.payload.get("order_id")
    order = mock_orders.get(order_id)
    if order and order['status'] == 'Processing':
        order['status'] = 'Cancelled'
        await cl.Message(content=f"Order `{order_id}` has been **cancelled**.", author="Tool").send()
    else:
        await cl.Message(content=f"Order `{order_id}` could not be cancelled.", author="Tool").send()

@cl.action_callback("refund_order_action")
async def on_refund_order(action: cl.Action):
    order_id = action.payload.get("order_id")
    order = mock_orders.get(order_id)
    if order and order.get('refundable'):
        order['refundable'] = False # Mark as refunded
        await cl.Message(content=f"Refund for order `{order_id}` has been processed.", author="Tool").send()
    else:
        await cl.Message(content=f"Order `{order_id}` is not eligible for a refund.", author="Tool").send()


# --- Main Chainlit Logic ---
@cl.on_chat_start
async def start_chat():
    pass

@cl.set_starters
async def set_starters():
    return [
        cl.Starter(label="Hello", message="Hi there!"),
        cl.Starter(label="I want a refund", message="I would like to request a refund."),
        cl.Starter(label="I need to cancel an order", message="I want to cancel an order."),
    ]

@cl.on_message
async def on_message(message: cl.Message):
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": message.content}]

    async with cl.Step(name="Action Selection", type="llm") as step:
        step.input = message.content
        response = await client.chat.completions.create(model=MODEL_NAME, messages=messages, tools=TOOLS_SCHEMA, tool_choice="auto")
        response_message = response.choices[0].message
        step.output = response_message

    if response_message.tool_calls:
        tool_name = response_message.tool_calls[0].function.name
        tool_function = TOOL_MAPPING.get(tool_name)
        if tool_function:
            await tool_function()
    else:
        await cl.Message(content="I'm sorry, I could not determine an action. Please rephrase or ask for 'help'.").send()