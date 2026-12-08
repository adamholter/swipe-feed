"""Collect every top-level post by your handle seen in any capture since config "since". Writes data/universe.json (latest copy per id)."""
import json,glob,sys,os,email.utils
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)));from xparse import tweets
import config as CF
ME=CF.HANDLE.lower();SINCE=CF.C['since']
def ts(t): return email.utils.parsedate_to_datetime(t['created_at']).strftime('%Y-%m-%dT%H:%M:%SZ')
def main():
    os.chdir(CF.HOME);u={}
    files=[f for d in ['raw/popular','raw/profile1','raw/profile2','raw/search'] for f in glob.glob(d+'/**/*.json',recursive=True) if 'meta.json' not in f]
    files+=glob.glob('raw/live/*/profile/*.json')                # scheduled listings from lib/refresh.sh
    for d in glob.glob('raw/detail/*/'):                       # posts the listings missed, fetched by id: the first TweetDetail holds the root
        fs=sorted(glob.glob(d+'*TweetDetail*.json'))
        if fs: files.append(fs[0])
    quoted={}
    for f in sorted(files,key=os.path.getmtime):
        try: j=json.load(open(f))
        except Exception: continue
        for t in tweets(j):
            if t.get('is_quoted_copy'): quoted[t['id']]=t; continue
            if (t['user']['handle'] or '').lower()!=ME or t.get('is_rt_copy') or t['is_retweet']: continue
            if t['reply_to_user'] and t['reply_to_user'].lower()!=ME: continue
            t['ts']=ts(t)
            if t['ts']<SINCE: continue
            t['thread_child']=bool(t['reply_to_id'])
            u[t['id']]=t
    for t in u.values():
        if t['quoted_id'] and t['quoted_id'] in quoted:
            q=quoted[t['quoted_id']];t['quoted']={k:q[k] for k in ('id','text','user','views','likes','media','created_at')}
    os.makedirs('data',exist_ok=True);json.dump(u,open('data/universe.json.tmp','w'));os.replace('data/universe.json.tmp','data/universe.json')
    print(len(u),'posts',min(t['ts'] for t in u.values()) if u else '-')
if __name__=='__main__': main()
