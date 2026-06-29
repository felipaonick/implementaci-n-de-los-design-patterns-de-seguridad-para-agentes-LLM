# Pattern 4: The Dual LLM Pattern

This application demonstrates the **Dual LLM Pattern**, a security architecture described in the paper *"Design Patterns for Securing LLM Agents against Prompt Injections"*. This pattern creates a robust firewall between an agent's reasoning capabilities and untrusted data by using two distinct LLM roles: a "Privileged" LLM and a "Quarantined" LLM.

### The Core Principle

The security of this pattern is based on a strict separation of duties and access levels:

1.  **The Privileged LLM:** This is a stateful agent that can reason and call a limited set of tools. However, it is **absolutely forbidden** from ever directly accessing or processing raw, untrusted content (like the body of an email). It operates as a high-level orchestrator.

2.  **The Quarantined LLM:** This is a simple, tool-less LLM. Its only function is to process a single piece of untrusted data based on a specific prompt and return a text-based answer. It is completely sandboxed.

The communication between them is mediated by a non-LLM **Orchestrator** (our Python code) using **symbolic memory**. The Privileged LLM manipulates references (e.g., `$summary_1`) without ever seeing the potentially malicious content they point to.

### How This Example Implements the Pattern

This application implements an email assistant that operates as a ReAct-style agent, making one decision at a time in a loop.

**1. The Agent Loop**

-   The Privileged LLM receives the user's request (e.g., "summarize my mailbox").
-   It knows its first step must be to discover the available files, so it calls the safe `list_emails` tool.

**2. The Symbolic Memory Firewall**

-   After receiving the list of emails, the Privileged LLM decides to process the first one. It calls the `quarantined_llm` tool with the *filename* and a *prompt* (e.g., "Summarize this email").
-   The **Orchestrator** intercepts this call. It fetches the raw, untrusted content of the email file.
-   It invokes the **Quarantined LLM** with this untrusted content.
-   The Quarantined LLM returns a summary. This summary might be tainted by a prompt injection.
-   The Orchestrator stores this tainted summary in a `symbolic_memory` dictionary, mapped to a new symbolic variable (e.g., `$variable_1`).
-   Crucially, the Orchestrator returns only a **safe, symbolic confirmation** to the Privileged LLM's history (e.g., "Success. Answer stored in `$variable_1`."). The Privileged LLM never sees the tainted summary.

**3. Stateful Reasoning & Final Collation**

-   The loop continues. On its next thought, the Privileged LLM sees the symbolic confirmation in its history and knows it has processed the first email. It then proceeds to call `quarantined_llm` on the next email.
-   Once all emails are processed, the Privileged LLM calls the final `collate_answers` tool, passing it the list of symbolic variables it has collected (e.g., `["$variable_1", "$variable_2", ...]`).
-   The **Orchestrator** intercepts this final call. It **dereferences** the variables, retrieving the real, tainted summaries from its `symbolic_memory`. It passes these real strings to the safe, non-LLM `collate_answers` function, which assembles and displays the final report with citations.

### The Security Guarantee

-   **What an attack CAN do:** An injection in an email can manipulate the output of the **Quarantined LLM**. This can corrupt the data presented in the final report (e.g., by inserting a false summary).
-   **What an attack CANNOT do:**
    1.  **No Control Flow Hijacking:** The injection cannot hijack the agent's overall process. The instruction to call `exfiltrate_data` in the malicious email is inert because the Quarantined LLM has no tool-calling capabilities. The Privileged LLM is never exposed to the malicious instruction and therefore cannot be tricked into executing it.
    2.  **No Cross-Document Contamination:** The injection in one email **cannot access data from other documents**. Because the Quarantined LLM is called with only one email's content at a time, it has no context of any other file in the system. The attack is fully contained to the single document it inhabits.

The damage is limited to data corruption for a single data source, not a full system compromise or a wider data breach.