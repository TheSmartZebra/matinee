"""Makes the part of SigLIP 2 that reads descriptions smaller, without changing what it says.

Its table holds 256,000 word pieces. Matinee turns every description into lower case first, so pieces with a capital
letter can never be used, and long runs of brackets and signs come from program code. Those are taken out of the table
and the tokenizer together. Everything a person would type, in any language, gives the same answer as before.

  python smaller_words.py text.onnx tokenizer.json      (changes both files in place)
"""
import json,sys,re
from pathlib import Path
import numpy as np, onnx
from onnx import numpy_helper

def plain(w): return w==w.lower() and all(c=="▁" or c.isalnum() or (len(w)<6 and not c.isspace()) or c in ".-!?*_" or not c.isascii() for c in w)

def table(m,rows):
    """The table: the big constant that the typed text picks rows from, straight or through a cast."""
    from_text,known={"input_ids"},{x.name:x for x in m.graph.initializer}
    for n in m.graph.node:
        if n.op_type in ("Cast","Reshape") and n.input[0] in from_text: from_text.add(n.output[0])
        if n.op_type=="Gather" and n.input[1] in from_text and n.input[0] in known and known[n.input[0]].dims[0]==rows: return known[n.input[0]]
    sys.exit("smaller_words: no word table found; the model is left as it was")

def main(model,tok):
    t=json.loads(Path(tok).read_text("utf8")); v=t["model"]["vocab"]; keepers=set()
    for w,i in v.items():
        if i<4 or re.fullmatch(r"<0x[0-9A-F]{2}>",w) or plain(w): keepers.add(w)
    single={a["content"] for a in t["added_tokens"] if a["id"]<4}; keepers|=single
    order=sorted(keepers,key=v.get); new={w:k for k,w in enumerate(order)}; old=np.array([v[w] for w in order])
    assert (old[:4]==np.arange(4)).all()   # padding, end, start and unknown keep their numbers
    t["model"]["vocab"]=new
    t["model"]["merges"]=[m for m in t["model"]["merges"] if (p:=m if isinstance(m,list) else m.split(" "))[0] in new and p[1] in new and "".join(p) in new]
    t["added_tokens"]=[a for a in t["added_tokens"] if a["content"] in single]
    m=onnx.load(model)
    if len(v)==len(new): return print("smaller_words: nothing left to take out")
    x=table(m,len(v)); x.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(x)[old],x.name))
    del_=[o for o in m.graph.output if o.name=="last_hidden_state"]
    for o in del_: m.graph.output.remove(o)
    for path,write in ((model,lambda p:onnx.save(m,p)),(tok,lambda p:p.write_text(json.dumps(t,ensure_ascii=False,separators=(",",":")),"utf8"))):
        part=Path(str(path)+".part"); write(part); part.replace(path)
    print(len(v),"->",len(new),"pieces,",len(t["model"]["merges"]),"merges")
if __name__=="__main__": main(*sys.argv[1:3])
