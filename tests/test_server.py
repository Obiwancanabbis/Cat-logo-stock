import io, json, os, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
H={'X-Bodega':'1'}
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(server,'DB_PATH',str(tmp_path/'test.sqlite3'))
    monkeypatch.setattr(server,'SECURE',False)
    monkeypatch.setenv('ADMIN_PASSWORD','admin-test-123')
    monkeypatch.delenv('GOOGLE_SHEET_ID',raising=False)
    with TestClient(server.app) as c:
        assert c.post('/api/login',json={'username':'admin','password':'admin-test-123'},headers=H).status_code==200
        yield c

def setup(c):
    assert c.post('/api/admin/catalog',json={'csv':'sku,descripcion\n00123,Pastilla\nABC-1,Filtro'},headers=H).status_code==200
    return c.post('/api/admin/zones',json={'name':'Zona A','rows':3,'cols':4},headers=H).json()['id']
def op(z,**kw):
    return dict(op_id=str(uuid4()),record_id=str(uuid4()),action='create',zone=z,cell='A1',sku='00123',quantity=5,method='ocr',captured_at=datetime.now(timezone.utc).isoformat(),**kw)
def send(c,b):return c.post('/api/operations',json=b,headers=H)

def test_idempotency_and_totals(client):
    z=setup(client);b=op(z)
    assert send(client,b).status_code==200
    assert send(client,b).status_code==200
    b2=op(z);b2['cell']='C4';b2['quantity']=3
    assert send(client,b2).status_code==200
    with server.db() as con:
        t=server.export_tables(con)
        assert t['Resumen_SKU'][1]==['00123','validado',8]
        assert len(t['Registros'])==3
        assert len(t['Resumen_Ubicacion'])==3
    b['quantity']=99
    assert send(client,b).status_code==409

def test_concurrent_retry_and_independent_counts(client):
    z=setup(client);b=op(z)
    with ThreadPoolExecutor(max_workers=5) as p:
        statuses=list(p.map(lambda _:send(client,b).status_code,range(5)))
        assert statuses==[200]*5
        assert list(p.map(lambda _:send(client,op(z)).status_code,range(5)))==[200]*5
    assert sum(r['quantity'] for r in client.get('/api/bootstrap').json()['records'])==30

def test_optimistic_conflict_delete_audit(client):
    z=setup(client);b=op(z);r=send(client,b).json()
    edit={'op_id':str(uuid4()),'record_id':r['id'],'action':'update','version':1,'quantity':8,'reason':'Reconteo','captured_at':b['captured_at']}
    assert send(client,edit).status_code==200
    assert send(client,edit).status_code==200
    edit['op_id']=str(uuid4());edit['quantity']=10
    assert send(client,edit).status_code==409
    edit.update(op_id=str(uuid4()),action='delete',version=2)
    assert send(client,edit).status_code==200
    with server.db() as con:
        assert len(server.export_tables(con)['Resumen_SKU'])==1
        assert con.execute('SELECT deleted,version FROM records').fetchone()[:]==(1,3)
        assert con.execute("SELECT COUNT(*) FROM audit WHERE action IN ('create','update','delete')").fetchone()[0]==3

def test_unknown_and_catalog_revalidation(client):
    z=setup(client);b=op(z);b['sku']='UNKNOWN'
    assert send(client,b).status_code==422
    b['unknown_confirmed']=True
    r=send(client,b).json();assert r['method']=='manual' and r['validation']=='pendiente'
    client.post('/api/admin/catalog',json={'csv':'sku,descripcion\nUNKNOWN,Producto nuevo'},headers=H)
    r=client.get('/api/bootstrap').json()['records'][0]
    assert r['validation']=='validado' and r['version']==2
    # Reenvío del original tras incorporar el maestro no suma otra vez.
    assert send(client,b).status_code==200
    assert len(client.get('/api/bootstrap').json()['records'])==1

def test_authorization_and_assignment(client):
    z=setup(client)
    client.post('/api/admin/users',json={'id':'pepe','name':'Pepe','password':'clave12345'},headers=H)
    r=send(client,op(z)).json()
    with TestClient(server.app) as worker:
        worker.post('/api/login',json={'username':'pepe','password':'clave12345'},headers=H)
        assert worker.post('/api/admin/zones',json={'name':'Hack'},headers=H).status_code==403
        assert send(worker,op(z)).status_code==403
        client.put('/api/admin/zones/'+z+'/workers',json={'workers':['pepe']},headers=H)
        assert send(worker,op(z)).status_code==200
        b={'op_id':str(uuid4()),'record_id':r['id'],'action':'delete','version':1,'reason':'No autorizado','captured_at':datetime.now(timezone.utc).isoformat()}
        assert send(worker,b).status_code==403
        assert worker.get('/api/export.xlsx').status_code==403

def test_invalid_cell_quantity_and_import_atomic(client):
    z=setup(client);b=op(z);b['cell']='Z99';assert send(client,b).status_code==422
    b['cell']='A1';b['quantity']=0;assert send(client,b).status_code==422
    b['quantity']=1.4;assert send(client,b).status_code==422
    response=client.post('/api/admin/catalog',json={'csv':'sku,descripcion\nNEW,Primero\nNEW,Segundo'},headers=H)
    assert response.status_code==422
    assert not any(p['sku']=='NEW' for p in client.get('/api/bootstrap').json()['products'])

def test_excel_text_and_safe_sheets_payload(client):
    from openpyxl import load_workbook
    z=setup(client);b=op(z);b['notes']='=HYPERLINK("https://example.com")';send(client,b)
    response=client.get('/api/export.xlsx');assert response.status_code==200
    w=load_workbook(io.BytesIO(response.content))
    assert w['Registros']['E2'].value=='00123' and w['Registros']['E2'].data_type=='s'
    assert w['Registros']['J2'].data_type=='s'
    with server.db() as c: tables=server.export_tables(c)
    reqs=server.google_requests(tables,{})
    assert len(reqs)==8
    value=reqs[1]['updateCells']['rows'][1]['values'][9]['userEnteredValue']
    assert 'stringValue' in value and 'formulaValue' not in value
    assert reqs[1]['updateCells']['range']=={'sheetId':1}

def test_login_rate_limit_and_csrf(client):
    assert client.post('/api/logout',json={}).status_code==403
    for i in range(10):
        assert client.post('/api/login',json={'username':'bad','password':'no'},headers=H).status_code==401
    assert client.post('/api/login',json={'username':'bad','password':'no'},headers=H).status_code==429

def test_sheet_snapshot_retry_and_changes_during_export(client,monkeypatch):
    from google.oauth2 import service_account
    import google.auth.transport.requests
    z=setup(client);send(client,op(z));calls=[]
    monkeypatch.setenv('GOOGLE_SHEET_ID','test-sheet')
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS','test-credentials')
    monkeypatch.setattr(service_account.Credentials,'from_service_account_file',lambda *a,**k:object())
    class Result:
        def raise_for_status(self):pass
        def json(self):return {'sheets':[]}
    class Session:
        def __init__(self,creds):pass
        def get(self,*a,**kw):return Result()
        def post(self,*a,**kw):
            calls.append(kw['json'])
            if len(calls)==1: raise TimeoutError('Respuesta perdida')
            if len(calls)==2:
                with server.db(True) as c:server.bump(c)
            return Result()
        def close(self):pass
    monkeypatch.setattr(google.auth.transport.requests,'AuthorizedSession',Session)
    with pytest.raises(TimeoutError):server.sync_once()
    with server.db() as c:assert c.execute('SELECT synced FROM meta').fetchone()[0]==-1
    server.sync_once()
    assert calls[0]==calls[1] # reescribir snapshot, jamás append
    with server.db() as c:
        m=c.execute('SELECT * FROM meta').fetchone();assert m['generation']>m['synced']
    server.sync_once()
    with server.db() as c:
        m=c.execute('SELECT * FROM meta').fetchone();assert m['generation']==m['synced']
    server.sync_once();assert len(calls)==3

def test_empty_csv_and_timezone_required(client):
    assert client.post('/api/admin/catalog',json={'csv':''},headers=H).status_code==422
    z=setup(client);b=op(z);b['captured_at']='2026-12-17T09:00:00'
    assert send(client,b).status_code==422
