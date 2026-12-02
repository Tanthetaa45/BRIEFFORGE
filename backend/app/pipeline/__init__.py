"""
WHAT THIS FILE IS FOR
  The pipeline stages, one file per stage, each a plain function over models.py objects:
  extract -> email_parser -> locator -> ripple -> conflicts -> assemble -> verify.

WHERE IT SITS IN THE WORKFLOW
  graph.py calls one function per node from these modules.

ON THE FRONTEND
  Each stage feeds one part of the Check / Review screens (see each file's header).
"""
