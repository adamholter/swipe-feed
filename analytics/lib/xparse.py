"""Extract tweet objects from X GraphQL JSON in document order."""
import json, re
def unwrap(r):
    if not isinstance(r,dict): return None
    if r.get('__typename')=='TweetWithVisibilityResults': r=r.get('tweet',{})
    if r.get('__typename') in ('TweetTombstone','TweetUnavailable'): return None
    return r if r.get('legacy') and r.get('rest_id') else None
def user_of(t):
    u=(t.get('core') or {}).get('user_results',{}).get('result',{}) or {}
    c=u.get('core') or {}; l=u.get('legacy') or {}
    return {'id':u.get('rest_id'),'handle':c.get('screen_name') or l.get('screen_name'),'name':c.get('name') or l.get('name'),
            'followers':l.get('followers_count') or (u.get('relationship_counts') or {}).get('followers'),'verified':u.get('is_blue_verified')}
def flat(t, entry=None):
    l=t['legacy']; nt=(t.get('note_tweet') or {}).get('note_tweet_results',{}).get('result',{})
    text=nt.get('text') or l.get('full_text','')
    media=[]
    for m in (l.get('extended_entities') or {}).get('media',[]) or []:
        vi=m.get('video_info') or {}
        vars_=[v for v in vi.get('variants',[]) if v.get('content_type')=='video/mp4']
        best=max(vars_,key=lambda v:v.get('bitrate',0))['url'] if vars_ else None
        media.append({'type':m.get('type'),'url':m.get('media_url_https'),'video':best,'duration_ms':vi.get('duration_millis'),
                      'w':(m.get('original_info') or {}).get('width'),'h':(m.get('original_info') or {}).get('height'),'alt':m.get('ext_alt_text'),'key':m.get('media_key')})
    q=unwrap((t.get('quoted_status_result') or {}).get('result'))
    card=t.get('card',{}).get('legacy',{}) if t.get('card') else {}
    return {'id':t['rest_id'],'created_at':l.get('created_at'),'text':text,'user':user_of(t),
        'reply_to_id':l.get('in_reply_to_status_id_str'),'reply_to_user':l.get('in_reply_to_screen_name'),'conversation_id':l.get('conversation_id_str'),
        'views':int((t.get('views') or {}).get('count') or 0),'likes':l.get('favorite_count'),'replies':l.get('reply_count'),'reposts':l.get('retweet_count'),
        'quotes':l.get('quote_count'),'bookmarks':l.get('bookmark_count'),'lang':l.get('lang'),'media':media,
        'quoted_id':q['rest_id'] if q else None,'is_retweet':bool(l.get('retweeted_status_result')),
        'urls':[u.get('expanded_url') for u in (l.get('entities') or {}).get('urls',[])],
        'mentions':[m.get('screen_name') for m in (l.get('entities') or {}).get('user_mentions',[])],
        'card':card.get('name'),'entry':entry,'source':t.get('source'),'edit_ids':(t.get('edit_control') or {}).get('edit_tweet_ids')}
def tweets(obj):
    out=[]
    def walk(o,entry=None):
        if isinstance(o,dict):
            e=o.get('entryId',entry)
            if 'tweet_results' in o:
                t=unwrap(o['tweet_results'].get('result'))
                if t:
                    out.append(flat(t,e))
                    q=unwrap((t.get('quoted_status_result') or {}).get('result'))
                    if q: out.append(dict(flat(q,e),is_quoted_copy=True))
                    rt=unwrap(((t.get('legacy') or {}).get('retweeted_status_result') or {}).get('result'))
                    if rt: out.append(dict(flat(rt,e),is_rt_copy=True))
            for k,v in o.items():
                if k!='tweet_results': walk(v,e)
        elif isinstance(o,list):
            for v in o: walk(v,entry)
    walk(obj); return out
def cursors(obj):
    return re.findall(r'"cursorType":\s*"(\w+)"',json.dumps(obj))
