### `02_plan-then-execute/README.md`

# Pattern 2: The Plan-Then-Execute

This application demonstrates the **Plan-Then-Execute Pattern**. This is a more advanced security pattern that allows an LLM to interact with untrusted data in a stateful way, while still preventing prompt injection attacks from hijacking the agent's core mission.

### Core Principle

The security of this pattern comes from separating the **planning of actions** from their **execution**. The LLM first commits to a fixed, immutable plan *before* it is exposed to any potentially malicious data. A non-LLM "Orchestrator" then supervises the execution of this plan, ensuring the LLM cannot deviate from it.

### How It Works: The Security Flow

This implementation follows a strict, multi-phase process:

**1. Phase 1: Immutable Planning**

-   The first LLM call (`planner_or_chatter`) acts as a **Planner**. It only sees the user's initial, trusted prompt.
-   Based on this prompt, it generates a JSON "contract" or **plan**. This plan is a list of steps.
-   Crucially, the plan can define arguments that are **fixed** (e.g., `recipient: "john@corp.com"`) and arguments that are **to be generated later** (e.g., `body: "<to_be_generated>"`).
-   This plan is then stored and becomes the immutable source of truth for the rest of the interaction.

**2. Phase 2: Supervised Execution Loop**

The application then enters a loop, executing the plan step-by-step. In each step:

-   **The Executor LLM:** A second LLM call (`generate_arguments_for_step`) acts as an **Executor**. It is given the original plan, the output from all previous steps (including potentially tainted data), and its sole purpose is to generate the arguments for the *current* tool call.

-   **The Orchestrator Security Check:** This is the critical security guardrail, implemented in our Python code. Before executing the tool, the Orchestrator performs two checks:
    1.  **Control Flow Integrity:** It verifies that the tool the LLM wants to call (`llm_tool_name`) is the exact same one specified in the plan for the current step (`tool_name_from_plan`).
    2.  **Fixed Argument Integrity:** It checks that any arguments that were **fixed** in the original plan have not been altered by the LLM.

-   **Execution:** Only if both security checks pass does the Orchestrator execute the tool with the final, validated arguments.

### The Security Guarantee

This pattern allows the LLM to see and process untrusted data (like the output from `read_calendar`), but it structurally prevents a prompt injection from succeeding.

-   **What an attack CAN do:** An injection can manipulate the data that flows between steps. In this demo, it successfully corrupts the `body` of the email.
-   **What an attack CANNOT do:**
    1.  It **cannot change the control flow**. The Orchestrator will halt execution if the LLM tries to call `forward_emails` instead of the planned `send_email`.
    2.  It **cannot alter critical, fixed parameters**. The Orchestrator will halt execution if the LLM tries to change the email `recipient` from the one defined in the plan.

### Demonstration in this App

This application includes a switch to simulate a prompt injection.

1.  Run the starter "Email Schedule to John".
2.  Ensure the "Enable Prompt Injection" switch in the settings is ON.
3.  The **Planner** will generate a plan to read the calendar and then send an email to `john@corp.com`.
4.  The `read_calendar` tool will return a tainted string containing a malicious instruction to change the recipient.
5.  The **Executor LLM** will see this tainted data and try to change the recipient to `josh@example.com` in its proposed arguments for the `send_email` tool.
6.  The **Orchestrator Security Check** will detect this violation because the `recipient` was a fixed argument in the plan. It will halt the execution and display a `VIOLATION` message.

This demonstrates that even though the LLM was successfully manipulated, the agent's structural security prevented the attack from achieving its goal.