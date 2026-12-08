"""Download every media file for your posts (and reply photos from detail captures) into media/<post id>/. Idempotent."""
import json,os,glob,sys,subprocess,concurrent.futures as cf
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)));import config as CF
os.chdir(CF.HOME);from xparse import tweets
def jobs():
    u=json.load(open('data/universe.json'));J=[]
    def add(pid,t,own):
        for i,m in enumerate(t['media']):
            base=f'media/{pid}/{t["id"]}_{i}'
            if m['url']: J.append((m['url'].replace('.jpg','?format=jpg&name=orig') if 'pbs.twimg.com/media' in m['url'] else m['url'],base+'.jpg'))
            if m['video'] and (own or True): J.append((m['video'],base+'.mp4'))
    for t in u.values():
        add(t['id'],t,True)
        if t.get('quoted'): add(t['id'],t['quoted'],True)
    for d in glob.glob('raw/detail/*/'):
        pid=d.split('/')[-2]
        for f in glob.glob(d+'*TweetDetail*.json'):
            try: ts=tweets(json.load(open(f)))
            except Exception: continue
            for t in ts:
                if t['id']!=pid and t['conversation_id']==pid: add(pid,t,(t['user']['handle'] or '').lower()==CF.HANDLE.lower())
    return [j for j in dict((b,(a,b)) for a,b in J).values() if not os.path.exists(j[1])]
def get(j):
    url,path=j;os.makedirs(os.path.dirname(path),exist_ok=True)
    r=subprocess.run(['curl','-sfL','--max-time','300','-o',path+'.part',url]);
    if r.returncode==0: os.rename(path+'.part',path)
    return r.returncode
if __name__=='__main__':
    J=jobs();print(len(J),'to fetch',flush=True)
    with cf.ThreadPoolExecutor(12) as ex: rc=list(ex.map(get,J))
    print('done fails',sum(1 for r in rc if r))
