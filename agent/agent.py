import json
from google import genai
from google.genai import types
from agent.tools.loki import query_loki, get_request_rate
from agent.tools.kubernetes import get_current_replicas, scale_deployment

MODEL = "gemini-2.5-flash"

# ── Tool schemas ─────────────────────────────────────────────────
TOOLS = types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name="query_loki",
        description="Execute a LogQL query and return recent log lines. Use this to inspect error patterns, latency warnings, or any structured log data.",
        parameters=types.Schema(
            type="OBJECT",
            properties={
                "logql":   types.Schema(type="STRING", description="The LogQL query string"),
                "minutes": types.Schema(type="INTEGER", description="Look-back window in minutes (default 5)"),
            },
            required=["logql"],
        ),
    ),
    types.FunctionDeclaration(
        name="get_request_rate",
        description="Return HTTP request rate per minute grouped by status code over the last N minutes.",
        parameters=types.Schema(
            type="OBJECT",
            properties={
                "namespace": types.Schema(type="STRING", description="Kubernetes namespace (default: onlab)"),
                "minutes":   types.Schema(type="INTEGER", description="Look-back window"),
            },
        ),
    ),
    types.FunctionDeclaration(
        name="get_current_replicas",
        description="Return current and desired replica counts for a deployment.",
        parameters=types.Schema(
            type="OBJECT",
            properties={
                "deployment": types.Schema(type="STRING", description="Deployment name"),
                "namespace":  types.Schema(type="STRING", description="Kubernetes namespace"),
            },
            required=["deployment"],
        ),
    ),
    types.FunctionDeclaration(
        name="scale_deployment",
        description="Scale a Kubernetes deployment to the specified number of replicas. Only call this after analysing logs and being confident about the recommendation.",
        parameters=types.Schema(
            type="OBJECT",
            properties={
                "deployment": types.Schema(type="STRING"),
                "replicas":   types.Schema(type="INTEGER", description="Target replica count (1–10)"),
                "namespace":  types.Schema(type="STRING"),
            },
            required=["deployment", "replicas"],
        ),
    ),
])

TOOL_HANDLERS = {
    "query_loki":          lambda a: query_loki(**a),
    "get_request_rate":    lambda a: get_request_rate(**a),
    "get_current_replicas": lambda a: get_current_replicas(**a),
    "scale_deployment":    lambda a: scale_deployment(**a),
}

SYSTEM_PROMPT = """You are a Kubernetes scaling agent. Your job is to:
1. Query Loki for application logs and traffic patterns.
2. Analyse error rates, request volume, and latency trends.
3. Compare against current replica count.
4. Decide whether to scale up, scale down, or hold.
5. Apply the scaling decision using scale_deployment.

Always query logs before making a scaling decision.
Keep replicas between 1 and 10.
If error rate > 5% of requests, prefer scaling up.
If request rate has been low for 5+ minutes, consider scaling down.
"""

def run_scaling_agent(deployment: str = "onlab-app"):
    client_ai = genai.Client()         # reads GEMINI_API_KEY from env
    
    prompt = (
        f"Analyse the current state of the '{deployment}' deployment "
        "and make a scaling decision based on Loki logs from the last 5 minutes."
    )
    
    messages = [types.Content(role="user", parts=[types.Part(text=prompt)])]
    
    # Agentic loop
    while True:
        response = client_ai.models.generate_content(
            model=MODEL,
            contents=messages,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=[TOOLS],
                temperature=0,
            ),
        )
        
        candidate = response.candidates[0]
        messages.append(types.Content(role="model", parts=candidate.content.parts))
        
        # Check if any function calls were requested
        function_calls = [p for p in candidate.content.parts if p.function_call]
        if not function_calls:
            # Model finished — print final text
            text_parts = [p.text for p in candidate.content.parts if p.text]
            print("\n=== Agent Decision ===")
            print("\n".join(text_parts))
            break
        
        # Execute all requested tools
        tool_results = []
        for part in function_calls:
            fc = part.function_call
            print(f"[tool] calling {fc.name}({dict(fc.args)})")
            result = TOOL_HANDLERS[fc.name](dict(fc.args))
            print(f"[tool] result: {result}")
            tool_results.append(
                types.Part(function_response=types.FunctionResponse(
                    name=fc.name,
                    response={"result": result},
                ))
            )
        
        messages.append(types.Content(role="user", parts=tool_results))


if __name__ == "__main__":
    run_scaling_agent()
