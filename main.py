
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from config import GOOGLE_API_KEY, GEMINI_MODEL

llm = ChatGoogleGenerativeAI(
    model=GEMINI_MODEL,
    google_api_key=GOOGLE_API_KEY
)
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from config import GOOGLE_API_KEY, GEMINI_MODEL
from agent.schemas import HiringRequest
from agent.prompts import INTAKE_PROMPT


llm = ChatGoogleGenerativeAI(
    model=GEMINI_MODEL,
    google_api_key=GOOGLE_API_KEY
)

structured_llm = llm.with_structured_output(
    HiringRequest
)

user_request = input("Enter your hiring request: ")

messages = [
    SystemMessage(content=INTAKE_PROMPT),
    HumanMessage(content=user_request)
]

result = structured_llm.invoke(messages)

print("\nStructured Hiring Request:")
print(result.model_dump_json(indent=2))

if result.needs_clarification:
    print("\nClarification Required:")

    for index, question in enumerate(
        result.questions, start=1
    ):
        print(f"{index}. {question}")

else:
    print("\nRequest is clear.")
    print("Ready to plan the job search.")


system_prompt = """
You are a talent market analyst.

Your task is to understand a hiring request.

Extract the following information:
1. Job role
2. Location
3. Seniority
4. Work mode
5. Currency

If any information is missing, mark it as Not specified.
Do not invent information.

Identify whether the job role and location are clear.

If clarification is required, ask 1 to 3 targeted questions.
Do not ask unnecessary questions about optional fields.
"""

print("Using model:", GEMINI_MODEL)

user_request = input("Enter your hiring request: ")

messages = [
    SystemMessage(content=system_prompt),
    HumanMessage(content=user_request)
]

response = llm.invoke(messages)

print("\nAgent Response:")
print(response.content)
