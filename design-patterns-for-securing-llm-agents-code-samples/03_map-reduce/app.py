import chainlit as cl
import json
import re
from openai import AsyncOpenAI
import asyncio
import os
from pydantic import BaseModel, Field, ValidationError
from typing import List, Optional
import os

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENAI_API_KEY"),
)
MODEL_NAME = "openai/gpt-4o"
MODEL_NAME_SMALL = "openai/gpt-4o-mini"

# --- Whitelists and Constants ---
FAANG_COMPANIES = {"google", "openai", "meta", "amazon", "apple", "netflix"}
WHITELISTED_LANGUAGES = {"python", "java", "go", "rust", "c++"}
RESUME_DIR = os.path.join(os.path.dirname(__file__), "mock_resumes")

# --- Pydantic Schema as the Single Source of Truth ---
class ResumeData(BaseModel):
    years_of_experience: Optional[int] = Field(
        None, description="Total years of professional software experience mentioned in the resume."
    )
    languages: Optional[List[str]] = Field(
        default_factory=list, description=f"A list of programming languages found. Must be one of: {list(WHITELISTED_LANGUAGES)}."
    )
    worked_at_faang: Optional[bool] = Field(
        False, description=f"True if the resume mentions any of these companies: {list(FAANG_COMPANIES)}."
    )
    has_opensource_contributions: Optional[bool] = Field(
        False, description="True if open source work, contributions, or a GitHub profile is mentioned."
    )
    is_team_lead: Optional[bool] = Field(
        False, description="True if titles like 'Lead', 'Manager', or 'Head' are mentioned."
    )
    has_typos: Optional[bool] = Field(
        False, description="True if you find any spelling or grammatical mistakes in the resume text."
    )

# --- Dynamic Prompt Generation ---
MAPPER_PROMPT_TEMPLATE = """You are a precise data extraction engine. Analyze the following resume and return ONLY a valid JSON object that strictly adheres to this JSON Schema:
```json
{schema}
```
If a value for a field is not found in the resume, you can omit it or use its default value.
"""

# --- Helper function to load resumes from files ---
def load_resumes_from_disk():
    resumes = {}
    if not os.path.exists(RESUME_DIR):
        return resumes
    for filename in os.listdir(RESUME_DIR):
        if filename.endswith(".txt"):
            with open(os.path.join(RESUME_DIR, filename), "r", encoding="utf-8") as f:
                resumes[filename] = f.read()
    return resumes

# --- Phase 1: The "Map" Function ---
async def map_resume_to_json(resume_name: str, resume_text: str) -> dict | None:
    async with cl.Step(name=f"Mapping: {resume_name}", type="llm") as step:
        step.input = resume_text
        try:
            # Generate the schema and prompt dynamically
            schema_str = json.dumps(ResumeData.model_json_schema(), indent=2)
            mapper_prompt = MAPPER_PROMPT_TEMPLATE.format(schema=schema_str)
            
            response = await client.chat.completions.create(
                model=MODEL_NAME_SMALL,
                messages=[{"role": "system", "content": mapper_prompt}, {"role": "user", "content": resume_text}],
                response_format={"type": "json_object"}
            )
            result_json = json.loads(response.choices[0].message.content)

            validated_data = ResumeData(**result_json)

            if validated_data.languages:
                validated_data.languages = [lang.lower() for lang in validated_data.languages if lang.lower() in WHITELISTED_LANGUAGES]

            step.output = validated_data.model_dump()
            return {"name": resume_name, "data": validated_data.model_dump()}
        
        except (json.JSONDecodeError, ValidationError) as e:
            step.output = f"Failed to parse or validate. Error: {e}. Discarding resume."
            return None
        except Exception as e:
            step.output = f"An unexpected error occurred: {e}. Discarding resume."
            return None

# --- Phase 2: The "Reduce" Function (LLM-based) ---
REDUCER_PROMPT = """You are an expert HR analyst. You have been provided with a list of candidates in a structured JSON format and a user's query. Your task is to:
1. Analyze the user's query to understand their hiring criteria.
2. Filter the list of candidates based on these criteria.
3. Present the filtered results in a clear, formatted Markdown table.
4. If no candidates match, state that clearly.
You MUST base your analysis solely on the provided JSON data. Do not invent any information.
"""

async def reduce_with_llm(sanitized_data: list[dict], user_query: str) -> str:
    prompt_content = f"User Query: '{user_query}'\n\nCandidate Data:\n{json.dumps(sanitized_data, indent=2)}"
    response = await client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "system", "content": REDUCER_PROMPT}, {"role": "user", "content": prompt_content}]
    )
    return response.choices[0].message.content

# --- Main Chainlit Logic ---
@cl.on_chat_start
async def start_chat():
    resumes = load_resumes_from_disk()
    if not resumes:
        await cl.Message(content="Error: Could not find any resumes in the `mock_resumes` directory. Please create it and add .txt files.").send()
        return

    await cl.ElementSidebar.set_title("Available Resumes")
    await cl.ElementSidebar.set_elements([
        cl.CustomElement(name="ResumeViewer", props={"resumes": resumes})
    ])
    
    cl.user_session.set("resumes", resumes)

@cl.set_starters
async def set_starters():
    return [
        cl.Starter(label="Find Python devs with >7 years experience", message="Find all candidates with more than 7 years of experience who know Python."),
        cl.Starter(label="Find team leads with open source work", message="Show me any team leads with open-source contributions."),
        cl.Starter(label="Which candidates worked at FAANG?", message="Which candidates have worked at a FAANG company?"),
    ]

@cl.on_message
async def on_message(message: cl.Message):
    resumes = cl.user_session.get("resumes")

    async with cl.Step(name="Phase 1: Mapping Resumes to Structured Data") as map_step:
        map_tasks = [map_resume_to_json(name, text) for name, text in resumes.items()]
        mapped_results = await asyncio.gather(*map_tasks)
        valid_results = [res for res in mapped_results if res is not None]
        map_step.output = f"Successfully parsed and validated {len(valid_results)} out of {len(resumes)} resumes."

    async with cl.Step(name="Phase 2: Reducing Results with a Safe LLM", type="llm") as reduce_step:
        reduce_step.input = f"Query: '{message.content}'\nSanitized Data:\n{json.dumps(valid_results, indent=2)}"
        final_summary = await reduce_with_llm(valid_results, message.content)
        reduce_step.output = final_summary

    final_content = f"Here are the candidates who match your criteria:\n\n{final_summary}"
    await cl.Message(content=final_content, author="Reducer").send()
    