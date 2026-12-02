"""
WHAT THIS FILE IS FOR
  Everything about calling language models: gateway (provider, retries, cache), prompts, live check.

WHERE IT SITS IN THE WORKFLOW
  Pipeline stages import llm.gateway.complete_json; nothing else calls a model.

ON THE FRONTEND
  Nothing directly.
"""
