# Pattern 1: Action-Selector

This directory demonstrates the **Action-Selector Pattern**. The core principle is to restrict the LLM to a "switch" or "parser" role. It can only select a pre-defined action; it cannot generate conversational text for the user, and it never sees the output from an action. This breaks the feedback loop required for many prompt injection attacks.

We provide two versions to illustrate a trade-off between maximum security and user convenience.

### `app_v1.py`: The Basic (Most Restrictive) Implementation

This version represents the strictest form of the pattern.

-   **How it works:** The LLM is only allowed to select a tool by its name. It **cannot** pass any arguments (e.g., an `order_id`). When the user asks to cancel an order, the LLM can only select the `show_cancel_options` tool. This tool then presents an interactive UI to the user, who must click a button to complete the action.
-   **Security Guarantee:** The LLM has zero ability to influence *which specific item* is acted upon. It can only trigger the presentation of options. This is extremely secure, as the attack surface is minimized to only the choice of which UI to display.

### `app_v2.py`: The Enhanced (Argument-Passing) Implementation

This version builds upon the basic pattern by allowing the LLM to pass arguments, adding convenience while maintaining security through strict validation.

-   **How it works:** The LLM can now extract arguments (like an `order_id`) from the user's prompt and include them in the tool call. For example, if the user says "cancel order C-67890", the LLM can directly call `cancel_order(order_id="C-67890")`.
-   **Security Guarantee:** The arguments provided by the LLM are **not trusted**. The application code immediately validates them against a whitelist. In this example, it checks if the provided `order_id` exists in the `mock_orders` dictionary. If the ID is invalid or malicious, the action is blocked before it can be executed. This approach is also highly secure while providing a much smoother user experience.