"""Does the local judge give sane Faithfulness on cases with known answers?"""
from ragas.metrics.collections import Faithfulness
from app.core.config import ST_LLM
import json
Q = "How do the two pointers move when detecting a cycle in a linked list?"
CTX = ("To detect a cycle in a linked list, use two pointers. The slow pointer moves one node per step "
       "and the fast pointer moves two nodes per step. If the two pointers ever meet, the list has a cycle. "
       "If the fast pointer reaches the end of the list, there is no cycle.")
FILLER = [
    "Load balancers spread incoming requests across several servers so no single machine is overloaded. " * 9,
    "A database index speeds up reads by keeping a sorted copy of selected columns, at the cost of slower writes. " * 8,
    "A message queue lets one service hand work to another without waiting for it to finish. " * 10,
]
GOOD = ("The slow pointer moves one node at a time and the fast pointer moves two nodes at a time. "
        "If they meet, there is a cycle.")
BAD = "The list is copied into a hash set and then sorted, which takes O(n log n) time."

cases = {
    "A supported, short context   (expect high)": ([CTX], GOOD),
    "B fabricated answer          (expect ~0)":   ([CTX], BAD),
    "C supported, 4 chunks ~3k ch (expect high)": ([CTX] + FILLER, GOOD),
}
metric = Faithfulness(llm=ST_LLM)
results = {}
for name, (ctxs, resp) in cases.items():
    score = metric.score(user_input=Q, response=resp, retrieved_contexts=ctxs).value
    results[name] = score
    print(name, "->", score)
with open("faithfulness_test.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=4)