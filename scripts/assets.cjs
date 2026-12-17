const fs = require('fs'), path = require('path');
const out = path.join(__dirname, '../web/vendor');
fs.mkdirSync(out, {recursive:true});
fs.copyFileSync(require.resolve('tesseract.js/dist/tesseract.min.js'), out+'/tesseract.min.js');
fs.copyFileSync(require.resolve('tesseract.js/dist/worker.min.js'), out+'/worker.min.js');
const core = path.dirname(require.resolve('tesseract.js-core'));
fs.cpSync(core, out+'/core', {recursive:true});
const data = path.dirname(require.resolve('@tesseract.js-data/eng/package.json'));
fs.copyFileSync(data+'/4.0.0_best_int/eng.traineddata.gz',out+'/eng.traineddata.gz');
function walk(dir){return fs.readdirSync(dir,{withFileTypes:true}).flatMap(e=>e.isDirectory()?walk(dir+'/'+e.name):[dir+'/'+e.name]);}
fs.writeFileSync(path.join(__dirname,'../web/ocr-assets.json'), JSON.stringify(walk(out).map(p=>'/vendor/'+path.relative(out,p))));
console.log('OCR local listo.');
