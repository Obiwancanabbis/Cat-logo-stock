const {defineConfig}=require('@playwright/test');
const os=require('os'),path=require('path'),crypto=require('crypto');
module.exports=defineConfig({testDir:'tests/browser',timeout:120000,workers:1,use:{baseURL:'http://127.0.0.1:8001',viewport:{width:390,height:844}},webServer:{command:'python -m uvicorn server:app --host 127.0.0.1 --port 8001',url:'http://127.0.0.1:8001',reuseExistingServer:false,env:{ADMIN_PASSWORD:'browser-test-123',COOKIE_SECURE:'false',GOOGLE_SHEET_ID:'',DB_PATH:path.join(os.tmpdir(),'bodega-browser-'+crypto.randomUUID()+'.sqlite3')}}});
