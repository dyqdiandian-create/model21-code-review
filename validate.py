#!/usr/bin/env python3
"""wdd: review JSON validator. No network."""
import json,re,sys
def check(t):
 t=re.sub(r"^```(?:json)?\s*|\s*```$","",t.strip()); o=json.loads(t[t.find("{"):t.rfind("}")+1])
 bugs=o.get("bugs",[]); return {"keys":sorted(o.keys()),"bugs":len(bugs),"low_confidence":[b for b in bugs if b.get("confidence",1)<0.8],"pass":set(o)=={"bugs","tests","summary"}}
if __name__=="__main__": print(json.dumps(check(sys.stdin.read()),ensure_ascii=False,indent=2))
