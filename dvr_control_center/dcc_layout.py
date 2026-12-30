import json, threading, os
class Layout:
    def __init__(self,names,path):
        self.names=dict(names); self.path=path; self.lock=threading.RLock()
    def validate(self,rows):
        if not isinstance(rows,list) or len(rows)!=len(self.names): raise ValueError('Kanäle')
        out=[]
        for r in rows:
            ch=r['channel']; name=r['name']
            if type(ch) is not int or ch not in self.names or not isinstance(name,str) or not 1<=len(name.strip())<=80: raise ValueError('Kamera')
            out.append(dict(channel=ch,name=name.strip()))
        if len({r['channel'] for r in out})!=len(out): raise ValueError('Doppelt')
        return out
    def read(self):
        with self.lock:
            try: return self.validate(json.loads(self.path.read_text()))
            except (OSError,ValueError,TypeError,KeyError): return [dict(channel=k,name=v) for k,v in self.names.items()]
    def save(self,rows):
        with self.lock:
            rows=self.validate(rows); tmp=self.path.with_suffix('.tmp'); tmp.write_text(json.dumps(rows,ensure_ascii=False)); os.replace(tmp,self.path); return rows
