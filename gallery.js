'use strict';
const get = id => document.getElementById(id);
const projects = [
  ['03','إدارة المرتجعات','Smart Returns','FastAPI · SQLite · RTL',
   'مراجعة طلبات الإرجاع بالعربي والإنجليزي. قارن أثر تغيير السياسة قبل اعتماد القرار، وشوف الحالات اللي محتاجة مراجعة بشرية.',
   'ست حالات افتراضية. عند حفظ قرار قديم بيطلب النظام تحديث الحالة، وبعد الإغلاق بيمنع أي تعديل على القرار.',
   'python -m uvicorn app.server:app --host 127.0.0.1 --port 8010','SETUP.md','التشغيل'],
  ['05','مزامنة البيانات والأدلة','Data Sync · First Dollar','API · Python · JSON',
   'تجميع صفحات من مصدر تجريبي مع الاحتفاظ بآخر ملف سليم لو فشلت المزامنة.',
   'وفي مثال مطابقة الفرص، المشروع 09 بيغطي أربع مهارات من خمس. مفيش دليل على تنفيذ Salesforce، فبيظهر متطلب ناقص للمراجعة.',
   'python -B sync_pipeline.py','example-result.json','نتيجة التجربة'],
  ['06','توجيه الطلبات','CRM Webhook Router','Python · SQLite · Webhook',
   'لو خدمة العملاء غير متاحة، يفضل الطلب محفوظ في قائمة الانتظار. تكرار نفس الطلب مش بيبدأ محاولة جديدة من الصفر.',
   'المثال بيحاكي خطأ 503. بعد عودة الخدمة وإعادة المحاولة مرة واحدة، اتسجل إيصال واحد بس.',
   'python -B demo.py','example-result.json','سجل التجربة'],
  ['07','تقييم العملاء المحتملين','Lead Review Queue','Rules · SQLite · n8n',
   'تقييم الاستفسارات بناءً على الميزانية والخدمة والموعد ونطاق البريد، مع توضيح أسباب كل درجة للمراجع.',
   'التقييم بقواعد محددة. القرار النهائي بشري، ومعاينة التنبيه محلية من غير إرسال رسائل.',
   'python -B demo.py','example-result.json','تفاصيل الدرجات'],
  ['08','معالجة المعاملات','API Ingestion Pipeline','Python · CSV · n8n',
   'مقارنة تحديثات المعاملات حسب وقت الحدث ومصدره. التقرير بيفصل العملات وبيوضح إيه اللي اتغير بعد كل استيراد.',
   'القيمة الإجمالية بتجمع مبالغ السجلات الافتراضية بكل حالاتها، بما فيها المرتجعات. إعادة نفس الدفعة لم تغيّر أي صف.',
   'python -B demo.py','sample_output.csv','ملف CSV'],
  ['09','ربط ووردبريس بالـCRM','WordPress to CRM','CF7 · n8n · FastAPI',
   'من نموذج التواصل إلى سجل العميل. تسليم نسخة للجدول التجريبي له خطوة مستقلة، عشان تعطل الجدول ما يضيّعش الطلب.',
   'اللقطة لجدول SQLite محلي فيه ثلاثة طلبات وصلت وطلب لسه في الانتظار. التكامل الكامل مع الخدمات محتاج اختبار منفصل.',
   'python -B -m pytest -q tests','TESTING.md','خطة الاختبار'],
  ['10','استقبال النماذج','Form Intake','HTTP · n8n · SQLite',
   'النظام بيفرّق بين طلب جديد، وطلب متكرر، وطلب اتغير محتواه بنفس المفتاح. تأكيد الاستلام مرتبط بإيصال مطابق.',
   'في المحاكاة، نفس الطلب رجع بنجاح من غير إضافة سجل جديد. تعديل المحتوى بنفس المفتاح رجّع تعارض.',
   'python -B demo.py','example-result.json','نتيجة التجربة'],
  ['11','تتبّع إيصال التسليم','CRM Replay Study','CRM · Python · SQLite',
   'ماذا يحدث لو الطلب اتحفظ لكن الرد ما وصلش؟ اختار سيناريو وقارن حالة المرسل بعدد السجلات قبل إعادة المحاولة.',
   'كل سيناريو بيبدأ بقاعدة فارغة وبيستخدم الكود المحلي من المشروع 09. الجدول تجريبي، والنتائج مسجلة من تشغيل فعلي للمحاكاة.',
   'python -B replay.py','receipts.json','أدلة الحالات']
];
const totals = Object.values(evidence);
for (const language of ['python','node']) {
  get(language==='python'?'py':'node').textContent = totals.reduce((sum,p)=>sum+p.tests[language],0);
}
function make(tag, parent, value, cls) {
  const node=document.createElement(tag);
  if (value !== undefined) node.textContent=value;
  if (cls) node.className=cls;
  parent.append(node);
  return node;
}
function link(parent,label,url) {
  const a=make('a',parent,label,'chip');
  a.href=url;
}
function normalize(text) {
  return text.toLowerCase().replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-1632))
    .replace(/[أإآ]/g,'ا').replace(/[ـً-ْ]/g,'').trim();
}
function filter() {
  const input=normalize(get('query').value);
  let count=0;
  for (const [id,title,en,stack] of projects) {
    const row=get('p'+id);
    const match=/^\d+$/.test(input) ? id===input.padStart(2,'0') : normalize([title,en,stack].join(' ')).includes(input);
    row.hidden=!match;
    if (match) count++;
  }
  get('found').textContent=count+' / '+projects.length;
  get('empty').hidden=count>0;
}
function options(parent, values, show, first=0) {
  const items=make('div',parent,undefined,'tabs');
  const buttons=values.map((name,i)=>{
    const button=make('button',items,name,'tab');
    button.onclick=()=>{
      buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)));
      show(i);
    };
    return button;
  });
  buttons[first].click();
}
function shots(parent,id,folder) {
  const variants=id==='03' ? [['عربي','arabic-1440'],['English','overview-1440'],['موبايل عربي','arabic-390'],['Mobile','overview-390']]
    : [['كمبيوتر','delivery-1440'],['موبايل','delivery-390']];
  const bar=make('div',parent,undefined,'preview-nav');
  const a=make('a',parent,undefined,'shot');
  const img=make('img',a);
  options(bar,variants.map(x=>x[0]),i=>{
    const [label,slug]=variants[i];
    a.href=folder+'/evidence/'+slug+'.png';
    img.src=a.href;
    img.alt=get('title').textContent+' · '+label;
    img.className=slug.endsWith('390')?'mobile':'';
  },matchMedia('(max-width:600px)').matches ? (id==='03'?2:1) : 0);
  make('span',bar,'اضغط على الصورة لتكبيرها');
}
function cards(parent,items) {
  const data=make('div',parent,undefined,'data');
  for(const [label,value] of items) {
    const tile=make('div',data);
    make('span',tile,label);
    make('b',tile,value).dir='ltr';
  }
}
function results(parent,id,ex) {
  if(id==='11') {
    const bar=make('div',parent);
    const content=make('div',parent);
    content.setAttribute('aria-live','polite');
    const why=['الرد المطابق أكّد الحفظ من أول محاولة.','الخدمة كانت غير متاحة، فقبل إعادة المحاولة ماكانش فيه أي سجل.',
      'الحفظ تم قبل انقطاع الاتصال. تكرار الإرسال بنفس الرقم رجّع الإيصال الأصلي.','الرد كان لطلب مختلف، فالمُرسل استنى تأكيد مطابق للطلب.'];
    options(bar,['تسليم مباشر','توقف الخدمة','فقدان الرد','إيصال مختلف'], i=>{
      const r=ex[i];
      content.replaceChildren();
      make('p',content,why[i],'story');
      cards(content,[['أول حالة',r.initial],['صفوف قبل الإعادة',r.before_retry],['المحاولات',r.attempts],
        ['سجلات العميل',r.rows],['صفوف الجدول',r.sheet_rows],['آخر حالة',r.status]]);
    },2);
    return;
  }
  make('p',parent,'نتيجة التشغيل على العينة المرفقة','caption');
  if(id==='05') cards(parent,[['المدخلات',ex.records_seen],['المحفوظة',ex.records_written],['المكررة',ex.duplicates_skipped],['المرفوضة',ex.invalid_records]]);
  if(id==='06') cards(parent,[['أول محاولة',ex.first==='BUFFERED_IN_DLQ'?'503':'—'],['إعادة المحاولة',ex.retries],['إيصالات التسليم',ex.receipts]]);
  if(id==='07') cards(parent,[['الطلب الأول',ex.decisions[0].score+' / 100'],['الطلب الثالث',ex.decisions[2].score+' / 100'],['بانتظار القرار',ex.pending],['المستبعدة',ex.decisions.filter(x=>x.status.startsWith('REJECTED')).length]]);
  if(id==='08') cards(parent,[['معاملات',ex.new],['المبلغ بالدولار',ex.totals.USD],['تكرارات',ex.duplicates],['تغييرات عند الإعادة',ex.replay_writes]]);
  if(id==='10') cards(parent,[['أول استلام',ex.first],['تعارض المحتوى',ex.conflict],['السجلات النهائية',ex.committed]]);
}
function select(id) {
  const p=projects.find(row=>row[0]===id)||projects[0];
  const [number,title,name,tech,about,note,cmd,file,label]=p;
  for(const row of get('list').children) {
    if(row.id==='p'+number) row.setAttribute('aria-current','page');
    else row.removeAttribute('aria-current');
  }
  const {folder,tests,example}=evidence[number];
  get('title').textContent=title;
  get('ref').textContent=number+' / '+name;
  get('tests').textContent=tests.python+' Python'+(tests.node?' · '+tests.node+' Node':'');
  get('about').textContent=about;
  get('note').textContent=note;
  get('cmd').textContent=cmd;
  get('feedback').textContent='';
  const links=get('actions');
  links.replaceChildren();
  link(links,'دليل المشروع ↖',folder+'/README.md');
  link(links,label,folder+'/'+file);
  if (number==='05') link(links,'مطابقة الفرصة',folder+'/brief-result.json');
  link(links,'ملفات المشروع',folder+'/');
  const panel=get('result');
  panel.replaceChildren();
  if (number==='03'||number==='09') shots(panel,number,folder);
  else results(panel,number,example);
}
function go(id) {
  if(location.hash!=='#'+id) history.pushState(null,'','#'+id);
  select(id);
  if(matchMedia('(max-width:850px)').matches) {
    get('detail').focus({preventScroll:true});
    get('detail').scrollIntoView({block:'start'});
  }
}
for(const [id,title,en] of projects) {
  const row=make('button',get('list'),undefined,'item');
  row.id='p'+id;
  make('i',row,id);
  const text=make('span',row);
  make('b',text,title);
  make('small',text,en);
  row.onclick=()=>go(id);
}
get('query').oninput=filter;
get('query').onkeydown=event=>{
  if(event.key==='Enter') get('list').querySelector('.item:not([hidden])')?.click();
};
get('reset').onclick=()=>{get('query').value='';filter();get('query').focus();};
get('copy').onclick=async()=>{
  const text=get('cmd');
  try {
    await navigator.clipboard.writeText(text.textContent);
    get('feedback').textContent='تم نسخ الأمر.';
  } catch {
    const range=document.createRange();
    range.selectNodeContents(text);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    get('feedback').textContent='الأمر متحدد، انسخه من قائمة المتصفح.';
  }
};
window.onhashchange=()=>{if(location.hash!=='#detail') select(location.hash.slice(1));};
select(location.hash.slice(1));
filter();
