import {generateKeyPairSync} from 'node:crypto';
import {inspect} from 'node:util';
import {BrowserUse, OAuthClientCredentials} from '../sdk/browser-use-node/dist/v4.js';
const {privateKey}=generateKeyPairSync('ec',{namedCurve:'P-256'});
let issued=0, release, arrived;
const gate=new Promise(resolve=>release=resolve);
const started=new Promise(resolve=>arrived=resolve);
const sent=[];
globalThis.fetch=async(input,init)=>{
 const path=new URL(input).pathname;
 if(path==='/oauth/token')return Response.json({access_token:`local-token-${++issued}`,expires_in:900});
 sent.push([path,init.headers.Authorization]);
 if(path.endsWith('/slow')){arrived();await gate;}
 return Response.json({}, {status:path.endsWith('/slow')||path.endsWith('/fast')?401:200});
};
const auth=new OAuthClientCredentials({clientId:'local-test',privateKey:privateKey.export({format:'pem',type:'pkcs8'}),issuer:'https://auth.example.com'});
const client=new BrowserUse({auth});
const slow=client.browsers.get('slow').catch(e=>e);
await started;
await client.browsers.get('fast').catch(e=>e);
await client.browsers.get('current');
if(issued!==2)throw Error('expected second token');
console.log('TypeScript inspect exposes cached token:',inspect(client,{depth:null,showHidden:true}).includes('local-token-2'));
release();await slow;
await client.browsers.get('after');
console.log('TypeScript issued tokens:',issued);
console.log('TypeScript sent requests:',sent);
if(issued!==3)throw Error('expected race');
