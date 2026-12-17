"""Bodega Clara: servidor único, SQLite WAL y exportación recuperable a Sheets."""
import csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, threading, time
from contextlib import contextmanager, asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, AwareDatetime

ROOT = Path(__file__).parent
DB_PATH = os.getenv('DB_PATH', str(ROOT/'data/bodega.sqlite3'))
SECURE = os.getenv('COOKIE_SECURE', 'true').lower() == 'true'
SYNC_STATUS = {'state':'sin configurar','last_success':None,'error':None}
STOP = threading.Event()

def now(): return datetime.now(timezone.utc).isoformat()
def fail(code, text): raise HTTPException(code, text)
@contextmanager
def db(write=False):
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    try:
        con.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield con
        con.commit()
    except BaseException:
        con.rollback(); raise
    finally: con.close()

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
def verify(password, encoded): return hmac.compare_digest(password_hash(password, encoded.split(':')[0]), encoded)
def dicts(cur): return [dict(r) for r in cur]
def bump(c): c.execute('UPDATE meta SET generation=generation+1 WHERE id=1')
def audit(c, user, action, target, before, after):
    c.execute('INSERT INTO audit(at,actor,action,target,before_json,after_json) VALUES(?,?,?,?,?,?)',
              (now(),user,action,target,json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
    bump(c)

def initialize():
    Path(DB_PATH).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB_PATH)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),expires REAL);
    CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY,count INTEGER,until REAL);
    CREATE TABLE IF NOT EXISTS products(sku TEXT PRIMARY KEY,description TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS zones(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,description TEXT,rows INTEGER,cols INTEGER);
    CREATE TABLE IF NOT EXISTS assignments(zone TEXT REFERENCES zones(id),user_id TEXT REFERENCES users(id),PRIMARY KEY(zone,user_id));
    CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,created_at TEXT,received_at TEXT,user_id TEXT REFERENCES users(id),zone TEXT REFERENCES zones(id),cell TEXT,sku TEXT,description TEXT,quantity INTEGER CHECK(quantity>0),method TEXT,validation TEXT,notes TEXT,version INTEGER DEFAULT 1,deleted INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY,user_id TEXT,payload TEXT,result TEXT);
    CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT,actor TEXT,action TEXT,target TEXT,before_json TEXT,after_json TEXT);
    CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY,generation INTEGER,synced INTEGER);
    INSERT OR IGNORE INTO meta VALUES(1,0,-1);
    CREATE TABLE IF NOT EXISTS sync_info(id INTEGER PRIMARY KEY,last_success TEXT);
    INSERT OR IGNORE INTO sync_info VALUES(1,NULL);
    CREATE INDEX IF NOT EXISTS records_location ON records(zone,cell);
    ''')
    if c.execute('SELECT COUNT(*) FROM users').fetchone()[0]==0:
        password=os.getenv('ADMIN_PASSWORD','')
        if len(password)<8: raise RuntimeError('Define ADMIN_PASSWORD con al menos 8 caracteres antes de iniciar.')
        c.execute('INSERT INTO users VALUES(?,?,?,?,1)',(os.getenv('ADMIN_USER','admin'),'Administrador',password_hash(password),'admin'))
    c.commit(); c.close()

def current_user(request: Request):
    token=request.cookies.get('session','')
    with db() as c:
        row=c.execute('SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1',
                      (hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
    if not row: fail(401,'Inicia sesión con conexión para sincronizar. Tus pendientes permanecen en este teléfono.')
    return dict(row)
def admin(user=Depends(current_user)):
    if user['role']!='admin': fail(403,'Solo administración.')
    return user

def allowed(c,user,zone):
    if user['role']!='admin' and not c.execute('SELECT 1 FROM assignments WHERE zone=? AND user_id=?',(zone,user['id'])).fetchone():
        fail(403,'Área no asignada. Pide al encargado que revise la asignación; el ingreso queda pendiente.')
def location(c,user,zone,cell):
    z=c.execute('SELECT * FROM zones WHERE id=?',(zone,)).fetchone()
    if not z: fail(422,'Área inexistente.')
    allowed(c,user,zone)
    cells={f'{chr(65+r)}{col+1}' for r in range(z['rows']) for col in range(z['cols'])}
    if cell not in cells: fail(422,'Celda inexistente.')

@asynccontextmanager
async def lifespan(app):
    initialize(); STOP.clear()
    t=threading.Thread(target=sync_loop,daemon=True); t.start()
    yield
    STOP.set(); t.join(timeout=2)
app=FastAPI(title='Bodega Clara',lifespan=lifespan)

@app.middleware('http')
async def security(request,call_next):
    if request.method not in ('GET','HEAD','OPTIONS') and request.headers.get('x-bodega')!='1':
        return Response('Petición no permitida',403)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; img-src 'self' blob: data:; connect-src 'self' blob:; style-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    if request.url.path.startswith('/api') or request.url.path=='/sw.js': response.headers['Cache-Control']='no-store'
    return response

class Login(BaseModel):
    username: str=Field(max_length=80)
    password: str=Field(max_length=200)
@app.post('/api/login')
def login(body:Login,request:Request,response:Response):
    key=(request.client.host if request.client else '')+'|'+body.username.lower()
    with db(True) as c:
        a=c.execute('SELECT * FROM attempts WHERE key=?',(key,)).fetchone()
        if a and a['until']>time.time() and a['count']>=10: fail(429,'Demasiados intentos. Espera 15 minutos.')
        u=c.execute('SELECT * FROM users WHERE id=? AND active=1',(body.username.lower().strip(),)).fetchone()
        good=u and verify(body.password,u['password'])
        if not good:
            count=a['count']+1 if a and a['until']>time.time() else 1
            c.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)',(key,count,time.time()+900))
        else:
            c.execute('DELETE FROM attempts WHERE key=?',(key,))
            c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
            token=secrets.token_urlsafe(32)
            c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['id'],time.time()+7*86400))
    if not good: fail(401,'Usuario o clave incorrectos.')
    response.set_cookie('session',token,httponly=True,secure=SECURE,samesite='strict',max_age=7*86400,path='/')
    return {k:u[k] for k in ('id','name','role')}
@app.post('/api/logout')
def logout(request:Request,response:Response):
    with db(True) as c: c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(request.cookies.get('session','').encode()).hexdigest(),))
    response.delete_cookie('session'); return {'ok':True}

@app.get('/api/bootstrap')
def bootstrap(user=Depends(current_user)):
    with db() as c:
        zones=dicts(c.execute('SELECT * FROM zones ORDER BY name'))
        for z in zones: z['workers']=[r[0] for r in c.execute('SELECT user_id FROM assignments WHERE zone=?',(z['id'],))]
        records=dicts(c.execute('SELECT r.*,u.name worker,z.name zone_name FROM records r JOIN users u ON u.id=r.user_id JOIN zones z ON z.id=r.zone ORDER BY r.received_at DESC'))
        return {'user':user,'products':dicts(c.execute('SELECT * FROM products ORDER BY sku')),'zones':zones,'records':records,
                'users':dicts(c.execute('SELECT id,name,role,active FROM users ORDER BY name')) if user['role']=='admin' else [],
                'sync':{**SYNC_STATUS,**dict(c.execute('SELECT * FROM meta').fetchone()),'last_success':c.execute('SELECT last_success FROM sync_info WHERE id=1').fetchone()[0]},'server_time':now()}

class UserBody(BaseModel):
    id: str=Field(pattern=r'^[a-z0-9_.-]{2,40}$')
    name: str=Field(min_length=1,max_length=80)
    password: str=Field(min_length=8,max_length=200)
    role: Literal['worker','admin']='worker'
@app.post('/api/admin/users')
def create_user(b:UserBody,user=Depends(admin)):
    with db(True) as c:
        if c.execute('SELECT 1 FROM users WHERE id=?',(b.id,)).fetchone(): fail(409,'Usuario ya existe.')
        c.execute('INSERT INTO users VALUES(?,?,?,?,1)',(b.id,b.name,password_hash(b.password),b.role))
        audit(c,user['id'],'usuario creado',b.id,None,{'name':b.name,'role':b.role})
    return {'ok':True}
class UserEdit(BaseModel):
    active: bool=True
    password: str=Field(default='',max_length=200)
@app.patch('/api/admin/users/{uid}')
def edit_user(uid:str,b:UserEdit,user=Depends(admin)):
    if b.password and len(b.password)<8: fail(422,'Clave de al menos 8 caracteres.')
    if uid==user['id'] and not b.active: fail(422,'No puedes desactivarte.')
    with db(True) as c:
        if not c.execute('SELECT 1 FROM users WHERE id=?',(uid,)).fetchone(): fail(404,'Usuario inexistente.')
        c.execute('UPDATE users SET active=? WHERE id=?',(int(b.active),uid))
        if b.password: c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(b.password),uid))
        c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
        audit(c,user['id'],'usuario actualizado',uid,None,{'active':b.active,'password_reset':bool(b.password)})
    return {'ok':True}
class ZoneBody(BaseModel):
    name: str=Field(min_length=1,max_length=80)
    description: str=Field(default='',max_length=300)
    rows: int=Field(default=1,ge=1,le=26)
    cols: int=Field(default=1,ge=1,le=30)
    workers: list[str]=Field(default_factory=list,max_length=30)
@app.post('/api/admin/zones')
def create_zone(b:ZoneBody,user=Depends(admin)):
    zid=secrets.token_hex(8)
    with db(True) as c:
        if c.execute('SELECT 1 FROM zones WHERE name=?',(b.name,)).fetchone(): fail(409,'Nombre de área ya existe.')
        for uid in b.workers:
            if not c.execute('SELECT 1 FROM users WHERE id=? AND active=1',(uid,)).fetchone(): fail(422,'Trabajador inexistente o inactivo.')
        c.execute('INSERT INTO zones VALUES(?,?,?,?,?)',(zid,b.name,b.description,b.rows,b.cols))
        c.executemany('INSERT INTO assignments VALUES(?,?)',[(zid,w) for w in set(b.workers)])
        audit(c,user['id'],'área creada',zid,None,b.model_dump())
    return {'id':zid}
class Assign(BaseModel):
    workers:list[str]=Field(max_length=30)
@app.put('/api/admin/zones/{zid}/workers')
def assign(zid:str,b:Assign,user=Depends(admin)):
    with db(True) as c:
        if not c.execute('SELECT 1 FROM zones WHERE id=?',(zid,)).fetchone(): fail(404,'Área inexistente.')
        for uid in b.workers:
            if not c.execute('SELECT 1 FROM users WHERE id=? AND active=1',(uid,)).fetchone(): fail(422,'Usuario inexistente o inactivo.')
        old=[r[0] for r in c.execute('SELECT user_id FROM assignments WHERE zone=?',(zid,))]
        c.execute('DELETE FROM assignments WHERE zone=?',(zid,))
        c.executemany('INSERT INTO assignments VALUES(?,?)',[(zid,w) for w in set(b.workers)])
        audit(c,user['id'],'asignación',zid,old,b.workers)
    return {'ok':True}

class Catalog(BaseModel):
    csv: str=Field(max_length=8_000_000)
@app.post('/api/admin/catalog')
def catalog(b:Catalog,user=Depends(admin)):
    sample=b.csv.lstrip('\ufeff')
    if not sample.strip(): fail(422,'Archivo vacío.')
    delimiter=';' if sample.splitlines()[0].count(';')>sample.splitlines()[0].count(',') else ','
    reader=csv.DictReader(io.StringIO(sample),delimiter=delimiter)
    if reader.fieldnames!=['sku','descripcion']: fail(422,'Encabezados exactos: sku,descripcion (en ese orden).')
    rows=[]; seen=set()
    for line,r in enumerate(reader,2):
        sku=(r.get('sku') or '').strip().upper(); desc=(r.get('descripcion') or '').strip()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._/\-]{0,79}',sku) or not desc or len(desc)>300 or None in r: fail(422,f'Fila {line}: SKU o descripción inválidos.')
        if sku in seen: fail(422,f'SKU repetido en archivo: {sku}. No se importó nada.')
        seen.add(sku); rows.append((sku,desc))
        if len(rows)>50000: fail(422,'Máximo 50.000 productos por archivo.')
    if not rows: fail(422,'Archivo vacío.')
    with db(True) as c:
        c.executemany('INSERT INTO products VALUES(?,?) ON CONFLICT(sku) DO UPDATE SET description=excluded.description',rows)
        # Revalidar registros desconocidos una vez que llega el maestro; conservar trazabilidad.
        pending=dicts(c.execute("SELECT * FROM records WHERE validation='pendiente'"))
        for r in pending:
            p=c.execute('SELECT description FROM products WHERE sku=?',(r['sku'],)).fetchone()
            if p:
                c.execute("UPDATE records SET validation='validado',description=?,version=version+1 WHERE id=?",(p[0],r['id']))
                audit(c,user['id'],'validación por maestro',r['id'],r,dict(c.execute('SELECT * FROM records WHERE id=?',(r['id'],)).fetchone()))
        audit(c,user['id'],'maestro importado','products',None,{'rows':len(rows)})
    return {'count':len(rows)}

class Operation(BaseModel):
    op_id: UUID
    record_id: UUID
    action: Literal['create','update','delete']
    version: int=Field(default=0,ge=0)
    zone: str=Field(default='',max_length=80)
    cell: str=Field(default='',max_length=10)
    sku: str=Field(default='',max_length=80)
    quantity: int=Field(default=1,ge=1,le=10000000)
    method: Literal['manual','ocr']='manual'
    notes: str=Field(default='',max_length=500)
    reason: str=Field(default='',max_length=300)
    captured_at: AwareDatetime
    unknown_confirmed: bool=False

@app.post('/api/operations')
def operation(b:Operation,user=Depends(current_user)):
    oid=str(b.op_id); rid=str(b.record_id); payload=b.model_dump_json()
    with db(True) as c:
        previous=c.execute('SELECT * FROM operations WHERE id=?',(oid,)).fetchone()
        if previous:
            if previous['user_id']!=user['id'] or previous['payload']!=payload: fail(409,'Identificador reutilizado para otra operación.')
            return json.loads(previous['result'])
        old=c.execute('SELECT * FROM records WHERE id=?',(rid,)).fetchone()
        if b.action=='create':
            if old: fail(409,'Registro ya existe con otro identificador de operación.')
            location(c,user,b.zone,b.cell)
            sku=b.sku.strip().upper()
            if not re.fullmatch(r'[A-Z0-9][A-Z0-9._/\-]{0,79}',sku): fail(422,'SKU inválido.')
            product=c.execute('SELECT * FROM products WHERE sku=?',(sku,)).fetchone()
            if not product and not b.unknown_confirmed: fail(422,'SKU no encontrado. Confirma ingreso manual pendiente de validación.')
            method=b.method if product else 'manual'
            c.execute('INSERT INTO records(id,created_at,received_at,user_id,zone,cell,sku,description,quantity,method,validation,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (rid,b.captured_at.astimezone(timezone.utc).isoformat(),now(),user['id'],b.zone,b.cell,sku,product['description'] if product else 'Sin maestro',b.quantity,method,'validado' if product else 'pendiente',b.notes))
        else:
            if not old: fail(404,'Registro inexistente.')
            if old['user_id']!=user['id'] and user['role']!='admin': fail(403,'Solo puedes corregir tus registros.')
            allowed(c,user,old['zone'])
            if old['version']!=b.version or old['deleted']: fail(409,'El registro cambió. Actualiza y revisa antes de corregir.')
            if not b.reason.strip(): fail(422,'Escribe el motivo del cambio.')
            if b.action=='delete': c.execute('UPDATE records SET deleted=1,version=version+1 WHERE id=?',(rid,))
            else: c.execute('UPDATE records SET quantity=?,notes=?,version=version+1 WHERE id=?',(b.quantity,b.notes,rid))
        result=dict(c.execute('SELECT * FROM records WHERE id=?',(rid,)).fetchone())
        audit(c,user['id'],b.action,rid,dict(old) if old else None,{'record':result,'reason':b.reason,'op_id':oid})
        c.execute('INSERT INTO operations VALUES(?,?,?,?)',(oid,user['id'],payload,json.dumps(result)))
    return result

@app.get('/api/admin/audit')
def get_audit(user=Depends(admin)):
    with db() as c: return dicts(c.execute('SELECT * FROM audit ORDER BY seq DESC LIMIT 500'))

def export_tables(c):
    records=dicts(c.execute('SELECT r.*,u.name worker,z.name zone_name FROM records r JOIN users u ON u.id=r.user_id JOIN zones z ON z.id=r.zone ORDER BY r.received_at,r.id'))
    headers=['Fecha y hora UTC','Trabajador','Zona','Celda','SKU','Descripción','Cantidad','Método','Estado de validación','Observaciones','ID','Versión','Eliminado','Recepción UTC']
    data=[[r[k] for k in ('created_at','worker','zone_name','cell','sku','description','quantity','method','validation','notes','id','version','deleted','received_at')] for r in records]
    total={}; loc={}
    for r in records:
        if r['deleted']: continue
        key=(r['sku'],r['validation']); total[key]=total.get(key,0)+r['quantity']
        key=(r['sku'],r['zone_name'],r['cell'],r['validation']); loc[key]=loc.get(key,0)+r['quantity']
    audits=dicts(c.execute('SELECT * FROM audit ORDER BY seq'))
    return {'Registros':[headers]+data,'Resumen_SKU':[['SKU','Validación','Cantidad']]+[[*k,v] for k,v in sorted(total.items())],
            'Resumen_Ubicacion':[['SKU','Zona','Celda','Validación','Cantidad']]+[[*k,v] for k,v in sorted(loc.items())],
            'Auditoria':[['Secuencia','Fecha UTC','Usuario','Acción','ID','Antes','Después']]+[list(r.values()) for r in audits]}
@app.get('/api/export.xlsx')
def export_xlsx(user=Depends(admin)):
    from openpyxl import Workbook
    with db() as c: tables=export_tables(c)
    wb=Workbook(); wb.remove(wb.active)
    for name,rows in tables.items():
        ws=wb.create_sheet(name)
        for row in rows:
            ws.append(row)
            # Impide ejecución de fórmulas y conserva ceros iniciales en SKU.
            for cell in ws[ws.max_row]:
                if isinstance(cell.value,str): cell.data_type='s'
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for col in ws.columns: ws.column_dimensions[col[0].column_letter].width=24
    stream=io.BytesIO(); wb.save(stream); stream.seek(0)
    return StreamingResponse(stream,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="Bodega_stock.xlsx"'})

def google_requests(tables,existing):
    """Reemplazo atómico de hojas dedicadas; un reintento no agrega duplicados."""
    requests=[]; used={s['sheetId'] for s in existing.values()}
    for name,rows in tables.items():
        nrows=max(len(rows),100); ncols=max(len(rows[0]),10)
        if name in existing:
            prop=existing[name]; sid=prop['sheetId']; grid=prop['gridProperties']
            requests.append({'updateSheetProperties':{'properties':{'sheetId':sid,'gridProperties':{'rowCount':max(nrows,grid['rowCount']),'columnCount':max(ncols,grid['columnCount'])}},'fields':'gridProperties.rowCount,gridProperties.columnCount'}})
        else:
            sid=1
            while sid in used: sid+=1
            used.add(sid)
            requests.append({'addSheet':{'properties':{'sheetId':sid,'title':name,'gridProperties':{'rowCount':nrows,'columnCount':ncols}}}})
        requests.append({'updateCells':{'range':{'sheetId':sid},'rows':[{'values':[{'userEnteredValue':{'numberValue':v} if isinstance(v,(int,float)) else {'stringValue':str(v)}} for v in row]} for row in rows],'fields':'userEnteredValue'}})
    return requests

def sync_once():
    spreadsheet=os.getenv('GOOGLE_SHEET_ID'); credentials=os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
    if not spreadsheet or not credentials: return
    with db() as c:
        meta=dict(c.execute('SELECT * FROM meta').fetchone())
        if meta['generation']==meta['synced']:
            SYNC_STATUS.update(state='sincronizado',error=None)
            return
        tables=export_tables(c)
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    creds=service_account.Credentials.from_service_account_file(credentials,scopes=['https://www.googleapis.com/auth/spreadsheets'])
    session=AuthorizedSession(creds)
    try:
        base=f'https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet}'
        r=session.get(base,params={'fields':'sheets.properties'},timeout=30); r.raise_for_status()
        existing={s['properties']['title']:s['properties'] for s in r.json()['sheets']}
        r=session.post(base+':batchUpdate',json={'requests':google_requests(tables,existing)},timeout=60); r.raise_for_status()
        sent_at=now()
        with db(True) as c:
            c.execute('UPDATE meta SET synced=? WHERE id=1',(meta['generation'],))
            c.execute('UPDATE sync_info SET last_success=? WHERE id=1',(sent_at,))
        SYNC_STATUS.update(state='sincronizado',last_success=sent_at,error=None)
    finally: session.close()

def sync_loop():
    configured=bool(os.getenv('GOOGLE_SHEET_ID') and os.getenv('GOOGLE_APPLICATION_CREDENTIALS'))
    if not configured: return
    SYNC_STATUS['state']='pendiente'
    delay=15
    while not STOP.is_set():
        try:
            sync_once(); delay=15
        except Exception as e:
            # No exponer credenciales ni respuestas de Google a trabajadores.
            SYNC_STATUS.update(state='error, reintento automático',error=type(e).__name__)
            delay=min(delay*2,300)
        STOP.wait(delay)

app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='web')
