import os,threading,time
# Q1 mutable default
def build_filters(tags,filters=[]):
    filters.extend(tags); return filters
print("Q1",build_filters(['a']),build_filters(['b']),"BUG" if build_filters([]) else "")
# Q3 path traversal
BASE_DIR='/srv/files'
def resolve_download(f): return os.path.join(BASE_DIR,f)
print("Q3",resolve_download('../../etc/passwd'),resolve_download('/etc/passwd'))
# Q4 race
_stock={'sku-1':5}
def buy(sku):
    if _stock.get(sku,0)>0:
        time.sleep(0.01); _stock[sku]-=1; return True
    return False
res=[]; ts=[threading.Thread(target=lambda:res.append(buy('sku-1'))) for _ in range(20)]
[t.start() for t in ts]; [t.join() for t in ts]
print("Q4 success",sum(res),"stock",_stock['sku-1'])
# Q5 rounding
print("Q5",round(2.675,2),round(1.005,2),"(expected 2.68/1.01)")
# Q3 extra claim check: safe_ext null byte
def safe_ext(f): return os.path.splitext(f)[1].lower() in {'.pdf','.png'}
try: print("Q3-extra safe_ext null:",safe_ext('evil.pdf\x00.exe'))
except Exception as e: print("Q3-extra raises",type(e).__name__,e)
