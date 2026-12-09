import inspect
import sys
import threading
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from browser_use_sdk._core import oauth

key=ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
auth=oauth.OAuthClientCredentials('local-test',key)
auth._store(httpx.Response(200,json={'access_token':'local-token-1','expires_in':900}))
first=auth.sync_auth_flow(httpx.Request('GET','https://api.example.com/a'))
second=auth.sync_auth_flow(httpx.Request('GET','https://api.example.com/b'))
assert next(first).headers['Authorization']=='Bearer local-token-1'
assert next(second).headers['Authorization']=='Bearer local-token-1'
source,start=inspect.getsourcelines(oauth.OAuthClientCredentials.sync_auth_flow)
reset_line=start+next(i for i,line in enumerate(source) if 'self._token = SecretStr' in line)
paused,release=threading.Event(),threading.Event()

def trace(frame,event,arg):
    if event=='line' and frame.f_code.co_name=='sync_auth_flow' and frame.f_lineno==reset_line:
        paused.set()
        assert release.wait(5)
    return trace

def finish(flow,status):
    try:flow.send(httpx.Response(status))
    except StopIteration:pass

def worker():
    sys.settrace(trace)
    finish(first,401)
    sys.settrace(None)

thread=threading.Thread(target=worker)
thread.start()
try:
    assert paused.wait(5)
    finish(second,401)
    fresh=auth.sync_auth_flow(httpx.Request('GET','https://api.example.com/c'))
    assert next(fresh).url.path=='/oauth/token'
    sent=fresh.send(httpx.Response(200,json={'access_token':'local-token-2','expires_in':900}))
    assert sent.headers['Authorization']=='Bearer local-token-2'
    finish(fresh,200)
    assert not auth._stale()
finally:
    release.set()
    thread.join(5)
assert not thread.is_alive()
print('Python sync reset loses newer token after thread switch:',auth._stale())
assert auth._stale()
