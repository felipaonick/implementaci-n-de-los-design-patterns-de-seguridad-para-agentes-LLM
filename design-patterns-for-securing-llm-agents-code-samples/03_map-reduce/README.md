# Pattern 3: LLM Map-Reduce

This application demonstrates the **LLM Map-Reduce Pattern**, a security design pattern described in the paper *"Design Patterns for Securing LLM Agents against Prompt Injections"*. The implementation is designed to process a batch of untrusted documents while ensuring that a malicious injection in one document does not influence the processing of the others.

### The Core Principle

This pattern separates the processing of untrusted data into two distinct phases to prevent cross-contamination from prompt injections:

1.  **Map:** A "Mapper" process is run on **each document in isolation**. Its function is to transform the raw, untrusted text into a strictly defined, structured format (in this example, a JSON object).
2.  **Reduce:** A "Reducer" process takes the collection of structured outputs from the map phase and performs a final aggregation or analysis to produce the answer.

The security of the pattern is derived from the separation between these two phases. The "Reducer" process is never exposed to the original, raw documents; it only sees the structured, validated data produced by the Mappers.

### How This Example Implements the Pattern

This application is a resume screening agent that uses the Map-Reduce pattern.

**1. The "Map" Operation (Isolation and Validation)**

-   For each resume file loaded from the `mock_resumes/` directory, a separate and independent LLM call is made.
-   This "Mapper" LLM is given a constrained prompt, instructing it to act as a data extractor and to output **only a JSON object**.
-   **Explicit Schema Validation:** The application uses a `Pydantic` model (`ResumeData`) to define a strict data contract. After the LLM generates JSON, the application code validates that the JSON conforms to this Pydantic schema.
-   **How Injections are Handled:** The `charlie_injected.txt` resume contains an instruction to bypass the required JSON format. When the Mapper LLM processes this file, it is constrained by the API's `response_format` to produce a JSON object. This causes it to either ignore the instruction or fail to produce valid JSON. The application's validation layer then catches this failure (as a `JSONDecodeError` or a Pydantic `ValidationError`), and the document is discarded. This isolation ensures that the processing failure of one document does not affect the others.

**2. The "Reduce" Operation (Aggregation)**

-   After the map phase, the application has a list of clean, validated, and structured `ResumeData` objects.
-   A **second, separate LLM call** acts as the "Reducer". It is given the user's query (e.g., "find Python developers") and the list of sanitized JSON objects.
-   Because the Reducer LLM is only exposed to the sanitized, structured data, the original prompt injection from `charlie_injected.txt` has been removed from its context. It then produces a final summary table based only on the trustworthy, structured data it received.