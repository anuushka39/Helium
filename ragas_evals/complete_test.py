import json, pandas as pd
d = json.load(open("eval_fixed.json", encoding="utf-8"))
S = pd.DataFrame(d["samples"])
M = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
S["rank"] = S["retrieval"].apply(lambda r: r.get("rank"))
S["greeting"] = S["response"].str.lstrip().str.lower().str.startswith("hello")

print(S.groupby("url").agg(n=("user_input", "size"), greeting=("greeting", "sum"),
                           **{m: (m, "mean") for m in M}).round(2).to_string())

am = S[S["url"].str.contains("geeksforgeeks")]
print("\nAmazon evidence ranks:", sorted(am["rank"].fillna(99).astype(int).tolist()))

print("\n--- Amazon: evidence NOT in top 4 ---")
for _, r in am[am["rank"].fillna(99) > 4].iterrows():
    print("Q:", r["user_input"], "\nA:", r["response"][:300], "\nREF:", r["reference"], "\n")

print("--- Amazon: faithfulness < 0.5 ---")
for _, r in am[am["faithfulness"] < 0.5].iterrows():
    print(f"[rank={r['rank']} faith={r['faithfulness']:.2f}] Q:", r["user_input"],
          "\nA:", r["response"][:300], "\nREF:", r["reference"], "\n")

print("--- rag_failures ---")
print(len(d["rag_failures"]), "failures on", {f["url"] for f in d["rag_failures"]})
for f in d["rag_failures"][:3]:
    print(f["error"])


# python complete_test.py
#                                                                                   n  greeting  faithfulness  answer_relevancy  context_precision  context_recall
# url                                                                                                                                                             
# https://testingurl.dev/ai/corpus/articles/1                                       3         0          0.83              0.93               0.67             1.0
# https://testingurl.dev/ai/corpus/articles/2                                      10         0          0.80              0.60               0.90             1.0
# https://www.geeksforgeeks.org/interview-experiences/amazon-interview-questions/  10         0          0.55              0.93               0.65             0.6

# Amazon evidence ranks: [1, 1, 1, 1, 2, 2, 2, 2, 3, 7]

# --- Amazon: evidence NOT in top 4 ---
# Q: How is compile-time polymorphism achieved? 
# A: Compile-time polymorphism is achieved through method overloading, which occurs within the same class where methods have the same name but different parameters. 
# REF: Through function or operator overloading. 

# --- Amazon: faithfulness < 0.5 ---
# [rank=2 faith=0.00] Q: Which algorithm is most efficient for detecting a cycle in a linked list? 
# A: The most efficient way to detect a cycle in a linked list is Floyd's Cycle Detection Algorithm (Tortoise and Hare Algorithm). 
# REF: Floyd's Cycle Detection Algorithm (Tortoise and Hare Algorithm). 

# [rank=7 faith=0.00] Q: How is compile-time polymorphism achieved? 
# A: Compile-time polymorphism is achieved through method overloading, which occurs within the same class where methods have the same name but different parameters. 
# REF: Through function or operator overloading. 

# [rank=3 faith=0.00] Q: What are the two main types of scaling mentioned in system design? 
# A: The two main types of scaling mentioned are:

# * **Horizontal Scaling:** Adds more servers to the system (also known as scale-out). It provides better fault tolerance and availability, and is suitable for large-scale distributed applications.
# * **Vertical Scaling:** Upgrades the existing server, such 
# REF: Horizontal scaling and vertical scaling. 

# [rank=2 faith=0.00] Q: What data structures can be combined to implement an LRU Cache efficiently? 
# A: An LRU (Least Recently Used) Cache can be efficiently implemented using a Hash Map and a Doubly Linked List. 
# REF: A Hash Map and a Doubly Linked List. 

# --- rag_failures ---
# 7 failures on {'https://testingurl.dev/ai/corpus/articles/1'}
# GoogleRateLimitError: Error calling model 'gemini-3.5-flash-lite' (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and billing detail
# GoogleRateLimitError: Error calling model 'gemini-3.5-flash-lite' (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and billing detail
# GoogleRateLimitError: Error calling model 'gemini-3.5-flash-lite' (RESOURCE_EXHAUSTED): 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota, please check your plan and billing detail
# (.venv) PS C:\Users\DeLL\Desktop\Anu_Projects\helium> 