"""Raw TCP and NTRIP v2 fixed-mountpoint clients. HTTP framing uses the standard library."""
import asyncio
import base64
import http.client
import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

def endpoint(value):
    u=urlsplit(value if '://' in value else 'tcp://'+value)
    port=u.port or {'https':443,'http':80,'ntrip':2101}.get(u.scheme)
    if u.scheme not in ('https','http','tcp','ntrip') or not u.hostname or not port or u.username is not None or u.password is not None or u.query or u.fragment:
        raise ValueError('expected host:port or NTRIP v2 http(s)://host:port/mountpoint')
    if (u.scheme=='tcp' and u.path) or (u.scheme!='tcp' and u.path in ('','/')):
        raise ValueError('check TCP address or NTRIP mountpoint')
    return u.scheme,u.hostname,port,u.path
class HttpReader:
    def __init__(self,response):
        self.response=response
        self.buf=bytearray()
    async def readexactly(self,n):
        while len(self.buf)<n:
            data=await asyncio.to_thread(self.response.read1,4096)
            if not data:raise EOFError('NTRIP stream ended')
            self.buf.extend(data)
        data=bytes(self.buf[:n]);del self.buf[:n]
        return data
@asynccontextmanager
async def connection(addr,role):
    scheme,host,port,path=addr
    if scheme in ('tcp','ntrip'):
        reader,writer=await asyncio.wait_for(asyncio.open_connection(host,port),10)
        try:
            if scheme=='ntrip':
                request=f'GET {path} HTTP/1.0\r\nHost: {host}:{port}\r\nUser-Agent: NTRIP HK-RTK/1.0\r\n\r\n'
                writer.write(request.encode('ascii'));await writer.drain()
                status=await asyncio.wait_for(reader.readline(),10)
                if status.rstrip()!=b'ICY 200 OK':raise OSError('NTRIP v1 mountpoint did not return ICY 200 OK')
            yield reader
        finally:
            writer.close()
            try:await writer.wait_closed()
            except OSError:pass
        return
    factory=http.client.HTTPSConnection if scheme=='https' else http.client.HTTPConnection
    client=factory(host,port,timeout=12)
    try:
        def open_stream():
            headers={'Ntrip-Version':'Ntrip/2.0','User-Agent':'NTRIP HK-RTK/1.0','Accept':'*/*'}
            prefix=('HK_ROVER','HK_BASE')[role]
            user=os.environ.get(prefix+'_USER');password=os.environ.get(prefix+'_PASSWORD')
            if user is not None or password is not None:
                if user is None or password is None:raise ValueError('incomplete NTRIP credentials for '+prefix)
                headers['Authorization']='Basic '+base64.b64encode((user+':'+password).encode()).decode()
            client.request('GET',path,headers=headers)
            response=client.getresponse()
            if response.status!=200 or 'sourcetable' in response.getheader('Content-Type','').lower():
                raise OSError('NTRIP mountpoint unavailable, HTTP '+str(response.status))
            return response
        response=await asyncio.to_thread(open_stream)
        yield HttpReader(response)
    finally:client.close()

