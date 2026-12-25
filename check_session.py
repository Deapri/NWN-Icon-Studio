"""Local integration smoke test. No browser, game files or Internet needed."""
import http.client
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import limits as L


def check():
    process=subprocess.Popen([sys.executable,'-E','-s','-B','-u','icon_studio.py','--launcher'],
                             cwd=Path(__file__).resolve().parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    with process:
        try:
            url=urlsplit(process.stdout.readline().decode('ascii').strip())
            assert url.hostname=='127.0.0.1' and url.fragment
            origin='http://'+url.netloc
            def request(path,code,body=None,*,key=url.fragment,site=origin):
                connection=http.client.HTTPConnection(url.hostname,url.port,timeout=6)
                try:
                    headers={'Origin':site,'X-Studio':key} if body is not None else {}
                    connection.request('GET' if body is None else 'POST',path,body=body,headers=headers)
                    response=connection.getresponse()
                    assert response.status==code,(path,response.status)
                    assert url.fragment not in str(response.headers)
                    payload=response.read().decode('utf8')
                    assert url.fragment not in payload
                    return payload
                finally:
                    connection.close()

            page=request('/',200)
            nonce=re.search(r'<script nonce="([^"]+)"',page)[1]
            assert nonce!='PAGE_NONCE'
            request('/manual.html',200)
            request('/limits.py',404)
            request('/init',403,b'{}',key='')
            request('/init',403,b'{}',key=nonce)
            request('/init',403,b'{}',site='http://localhost')
            initial=json.loads(request('/init',200,b'{}'))
            assert initial['desktop'] and initial['limits']==L.editor_limits()
            request('/find',413,b' '* (L.SEARCH_BYTES+1))
            request('/progress',200,b'{}')
            request('/stop',200,b'{}')
            # Exercise the compact browser response, not just the full report.
            from test_studio import MODEL
            with tempfile.TemporaryDirectory() as temp:
                root=Path(temp)
                (root/'sample.mdl').write_bytes(MODEL)
                scan=json.loads(request('/scan',200,json.dumps(dict(paths=[temp],output=temp))))
                listing=dict(version=scan['version'],output=temp,colourList='96\n27\n104')
                saved=json.loads(request('/save-list',200,json.dumps(listing)))
                csv=root/saved['path']
                assert csv.parent==root/'colour-lists' and csv.read_text()==listing['colourList']
                job=dict(models=['sample'],settings={})
                data=dict(version=scan['version'],jobs=[job],output=temp)
                response=json.loads(request('/export',200,json.dumps(data)))
                assert response['whiteFallbacks']==1
                assert 'inputs' not in response['results'][0]
                report=json.loads((root/response['path']/'report.json').read_text(encoding='utf8'))
                assert report['results'][0]['missingTextures']==['cloth']
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                raise
    assert process.returncode==0
    print('Local launch, private key, origin, request size, controls, export warning and shutdown passed.')


if __name__=='__main__':
    check()
