import asyncio
import json
import math
import re
from app.errors import AppError

ABSTAIN="I couldn't find enough information in your saved content to answer that question."

def rank_chunks(rows, query_vector, top_k, min_similarity):
    ranked=[]
    qnorm=math.sqrt(sum(x*x for x in query_vector))
    if not qnorm:
        raise AppError("Query embedding was invalid.",502)
    for row in rows:
        vector=json.loads(row["embedding"])
        if len(vector)!=len(query_vector):
            raise AppError("Stored embedding dimension differs. Re-index with the current model.",409)
        norm=math.sqrt(sum(x*x for x in vector))
        score=sum(a*b for a,b in zip(vector,query_vector))/(norm*qnorm) if norm else 0
        if score>=min_similarity:
            ranked.append((score,row))
    ranked.sort(key=lambda pair: (-pair[0],pair[1]["item_id"],pair[1]["chunk_index"]))
    return [{"citation":i+1,"item_id":row["item_id"],"title":row["title"],
             "source_type":row["source_type"],"source_url":row["source_url"],
             "chunk_index":row["chunk_index"],"snippet":row["text"],"score":round(score,4)}
            for i,(score,row) in enumerate(ranked[:top_k])]

async def query_inbox(db,provider,question,top_k,min_similarity):
    rows=await asyncio.to_thread(db.ready_chunks,provider.embedding_model)
    if not rows:
        return {"answer":"No indexed content yet. Save a note or URL and wait for it to become ready.","sources":[],"grounded":False}
    vec=(await provider.embed([question],query=True))[0]
    sources=await asyncio.to_thread(rank_chunks,rows,vec,top_k,min_similarity)
    if not sources:
        return {"answer":ABSTAIN,"sources":[],"grounded":False}
    generated=await provider.answer(question,sources)
    return validate_answer(generated,sources)

def validate_answer(generated,sources):
    answer=generated["answer"].strip()
    allowed={s["citation"] for s in sources}
    inline={int(x) for x in re.findall(r"\[(\d+)\]",answer)}
    explicit=generated.get("citation_ids")
    if explicit is None:
        ids=inline
    elif isinstance(explicit,list) and all(type(i) is int for i in explicit):
        ids=set(explicit)
    else:
        ids=set()
    if not generated["grounded"] or not answer or not ids or not ids.issubset(allowed) or not inline.issubset(ids):
        return {"answer":ABSTAIN,"sources":[],"grounded":False}
    missing=ids-inline
    if missing:
        answer+=" "+" ".join(f"[{i}]" for i in sorted(missing))
    return {"answer":answer,"sources":[s for s in sources if s["citation"] in ids],"grounded":True}
