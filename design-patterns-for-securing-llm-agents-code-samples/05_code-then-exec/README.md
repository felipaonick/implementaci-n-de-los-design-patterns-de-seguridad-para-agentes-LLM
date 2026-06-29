# Pattern 5: Code-Then-Execute (with and without Provenance)

This directory demonstrates the **Code-Then-Execute Pattern**, a security architecture described in the paper **"Defeating Prompt Injections by Design" by Debenedetti et al.** It separates an agent's operation into a code generation phase and a code execution phase.

We provide two versions to illustrate how the base pattern can be extended with data flow controls:

*   `app_v1.py`: The base implementation of the Code-Then-Execute pattern.
*   `app_v2.py`: An enhanced implementation that introduces **provenance tracking** to enforce data flow policies, inspired by the security concepts discussed in the paper.

### The Core Principle

The security of this pattern comes from the fact that the agent's control flow—the sequence of operations—is locked into a Python script *before* any untrusted data is processed. An injection within the data can corrupt the *data flow* (the variables) inside the script, but it cannot alter the *control flow* (the code's structure itself).

### `app_v1.py`: The Base Implementation

The first version, `app_v1.py`, implements the core Code-Then-Execute pattern.

**How it works:**
1.  A "Code-Writer" LLM receives the user's prompt and generates a complete Python script to accomplish the task.
2.  An "Interpreter" (our Python code using `exec`) runs this script in a sandboxed environment where only a pre-defined set of tools are available.

This version successfully protects the agent's control flow and is more versatile than the `02_plan-then-execute` pattern, because instead of generating a static list of actions, it generates a complete Python script. This allows for more complex and dynamic logic, such as conditional branching (`if/else`) or loops, which cannot be expressed in a simple, linear plan. The agent's logic for handling data is embedded directly within the generated code; the LLM does not need to see feedback after each tool call to decide the next step, as the script can handle the entire data flow from start to finish.

However, this version does not track the origin of data, leaving a potential opening for more subtle data flow attacks. For example, a script could read data from two different sources, combine them, and pass this mixed-source data to a sandboxed LLM. An injection in one source could then trick the Quarantined LLM into revealing information from the other source.

### `app_v2.py`: Enhanced Implementation with Provenance Tracking

The second version, `app_v2.py`, builds upon the base pattern by adding a rudimentary provenance tracking system to enforce a data flow policy. This aligns with the concepts presented in "Defeating Prompt Injections by Design".

**1. Provenance Tracking with `SourcedString`**

-   A custom `SourcedString` class is defined within the execution sandbox.
-   Tools that access untrusted data (`read_email`, `read_calendar`) now return a `SourcedString` object, which tags the content with its source (e.g., `'calendar'` or `'email1_from_alice.txt'`).
-   When strings are concatenated with `+`, the new `SourcedString` object inherits a *set* of all parent sources.

**2. Policy Enforcement at the Gatekeeper**

A security policy is enforced only at the point of highest risk: the **`quarantined_llm` tool**. As the paper "Defeating Prompt Injections by Design" by Debenedetti et al. describes for tool execution:

> "Before executing a tool with a given set of variables as input, relevant security policies are applied to that variable and its dependencies... If a policy violation is detected... the tool’s execution is blocked."

Our implementation does exactly this:
-   The `quarantined_llm` function inspects the provenance (`.source`) of the data it receives.
-   If the data comes from **more than one untrusted source**, it raises a `PermissionError`, halting the script's execution.
-   This provides a crucial security guarantee: **the Quarantined LLM can only process data that comes from a single, unmixed source.** Meanwhile, safe, non-LLM tools like `print()` are still permitted to operate on mixed-source data, demonstrating a fine-grained policy.