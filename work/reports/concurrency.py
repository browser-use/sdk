import asyncio
import httpx
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from browser_use_sdk.v4 import OAuthClientCredentials

key = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())

async def main():
    auth = OAuthClientCredentials('local-test', key, issuer='https://auth.example.com')
    issued = 0
    arrived, release = asyncio.Event(), asyncio.Event()
    sent = []
    async def handler(request):
        nonlocal issued
        if request.url.path == '/oauth/token':
            issued += 1
            return httpx.Response(200, json={'access_token': f'local-token-{issued}', 'expires_in':900})
        sent.append((request.url.path, request.headers['Authorization']))
        if request.url.path == '/slow':
            arrived.set()
            await release.wait()
        return httpx.Response(401 if request.url.path in ['/slow', '/fast'] else 200, json={})
    async with httpx.AsyncClient(auth=auth,transport=httpx.MockTransport(handler)) as client:
        slow = asyncio.create_task(client.get('https://api.example.com/slow'))
        await arrived.wait()
        assert (await client.get('https://api.example.com/fast')).status_code == 401
        await client.get('https://api.example.com/current')
        assert issued == 2
        print('Python vars(auth) exposes cached token:', 'local-token-2' in repr(vars(auth)))
        release.set()
        assert (await slow).status_code == 401
        await client.get('https://api.example.com/after')
    print('Python issued tokens:', issued)
    print('Python sent requests:', sent)
    assert issued == 3
asyncio.run(main())
