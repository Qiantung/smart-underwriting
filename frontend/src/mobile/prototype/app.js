const $=s=>document.querySelector(s),main=$('main'),dialog=$('dialog');
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={shield:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5z M8 12l3 3 5-6',heart:'M3 9C2 3 9 2 12 7c4-6 11-3 9 3-1 4-6 8-9 11-4-3-8-7-9-12z M3 12h5l2-3 3 6 2-3h6',cross:'M3 7h18v14H3z M8 7V4h8v3 M12 10v8 M8 14h8',umbrella:'M2 12a10 10 0 0 1 20 0q-3-2-5 0-3-2-5 0-3-2-5 0-3-2-5 0z M12 12v7q0 4 4 2',home:'M2 11l10-8 10 8 M5 10v11h5v-7h4v7h5V10',chat:'M21 11a9 8 0 0 1-14 7l-5 2 2-5a9 8 0 1 1 17-4z M8 11h1m3 0h1m3 0h1',person:'M7 8a5 5 0 1 1 10 0 5 5 0 1 1-10 0z M3 22q0-8 9-8t9 8z',leaf:'M3 21Q2 3 21 3q0 17-15 15z M4 20L17 7',back:'M15 4l-8 8 8 8',next:'M9 5l7 7-7 7',camera:'M2 7h5l2-3h6l2 3h5v13H2z M8 13a4 4 0 1 1 8 0 4 4 0 1 1-8 0z',image:'M3 3h18v18H3z M4 17l6-6 4 4 3-3 4 5 M15 8h1',file:'M5 2h9l5 5v15H5z M14 2v6h5 M8 13h8m-8 4h6'};
function ic(name){return '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[name]+'"/></svg>'}
function btn(label,act,cls='soft',arg=''){return '<button type="button" class="'+cls+'" data-act="'+act+'" data-arg="'+esc(arg)+'">'+label+'</button>'}
function asset(name){return 'ASSET/'+name}
function readState(){try{return JSON.parse(localStorage.getItem('willow-mobile-v1'))||{}}catch{return {}}}
const state=live?readLiveState():readState();
function readLiveState(){try{return JSON.parse(localStorage.getItem("willow-live:"+apiBase))||{}}catch{return {}}}
state.cases??=[];state.card??={...defaultCard};state.sessions??=[];
for(const rec of state.sessions){delete rec.ocrLoading;delete rec.submitting}
for(const rec of state.cases)for(const file of rec.supplement_files||[])if(file.status==='loading')file.status='failed';
for(const rec of state.sessions)for(const f of rec.attachments)if(f.status==='loading')f.status='failed';
let current=null,record=null,page='home',category='',historyTab='完整对话',fromReport='result',editedCard,noticeTimer;
let uploadOrigin=null,resultOrigin='mine';
function persist(){try{localStorage.setItem(live?'willow-live:'+apiBase:'willow-mobile-v1',JSON.stringify(state))}catch{notice('设备空间不足，本次修改仅在当前窗口保留。')}}
function notice(msg){$('#notice').textContent=msg;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('#notice').textContent='',3400)}
function banner(title,sub=''){return '<div class="banner"><strong>'+title+'</strong><small>'+esc(sub)+'</small></div>'}
function displayedMessage(message){
 if(message.role!=='assistant')return message.content;
 const payload=message.structured_payload;
 if(payload?.type==='welcome'||/^您好测试用户A/.test(message.content)){
   return message.content.replace(/^您好[^，。！!]*[，。！!]?/,'尊敬的用户您好！');
 }
 const questions=Array.isArray(payload?.questions)?payload.questions.filter(item=>typeof item==='string'&&item.trim()):[];
 return questions.length>1?questions.map((question,index)=>(index+1)+'. '+question).join('\n'):questions[0]||message.content;
}
function bubbles(messages){return messages.map(m=>'<div class="bubble '+(m.role==='user'?'me':'')+'"><i class="avatar">'+ic(m.role==='user'?'person':'leaf')+'</i><span>'+esc(displayedMessage(m))+'</span></div>').join('')}
const scrollPositions=new Map();function scrollKey(){return [page,record?.case_id,current?.session_id,historyTab].join('|')}
function go(p){scrollPositions.set(scrollKey(),main.scrollTop);clearPreview();if(p!=='upload')uploadOrigin=null;if(dialog.open)dialog.close();page=p;render();main.scrollTop=scrollPositions.get(scrollKey())||0}
async function newChat(code){
 if(live){
   const data=await api('/ai/sessions','POST',{entry_mode:code?'PRODUCT_FIRST':'CHAT_FIRST',target_product_code:code||null,client_device_id:deviceKey()});
   current={...mobileServices.chat.create(code),session_id:data.session_id};applySession(current,data);
   state.sessions.unshift(current);persist();go('chat');return;
 }
current=mobileServices.chat.create(code);state.sessions.unshift(current);mobileServices.chat.append(current,'assistant','尊敬的用户您好！'+(code?fields[0][3]:'您想了解哪类保障？'));persist();go('chat')}
async function resume(){current=state.sessions.find(s=>!s.case_id);if(current){if(live)applySession(current,await api('/ai/sessions/'+current.session_id));go('chat')}else await newChat('')}
async function chooseProduct(p){if(live){await liveReply("我选择"+p.product_name,p.product_code);return}delete current.blocked;current.product_code=p.product_code;mobileServices.chat.append(current,'user','我想了解'+p.product_name);const age=(current.draft||current.profile).age;
 if(age&&!ageAllowed(p,normalize('age',age)))current.blocked=age;
 mobileServices.chat.append(current,'assistant',missing(current)[0]?.[3]||'资料已收齐，请核对此产品的准入条件与档案。');persist();render()}
function rangeLabel(value,unit){const label=String(value??'').trim();return esc(!label||label.endsWith(unit.slice(-1))?label:label+' '+unit)}
function home(){const categories=[...new Map(products.map(product=>[product.product_category,product])).values()];return '<section class="hero"><img src="'+asset('willow.webp')+'" alt="柳荫下的江南水岸与小屋"><h1>为家人了解投保可能</h1>'+btn('一键智能咨询　›','new','cream')+'</section><div class="pad"><div class="cats">'+categories.map(p=>'<button data-act="category" data-arg="'+p.product_category+'" aria-pressed="'+(category===p.product_category)+'">'+ic(p.icon)+p.product_category+'</button>').join('')+'</div><h2>'+(category||'精选产品')+'</h2>'+products.filter(p=>!category||category===p.product_category).map(p=>btn('<img src="'+asset(p.image+'.webp')+'" alt=""><span><strong>'+p.product_name+'</strong><br><small><i class="tag">投保年龄</i>'+rangeLabel(p.age,'周岁')+'<br><i class="tag">职业范围</i>'+rangeLabel(p.occupation,'类')+'</small></span><i class="end">'+ic('next')+'</i>','product','product',p.product_code)).join('')+'</div>'}
const confirmOptions={gender:['男性','女性'],is_smoking:['不吸烟','吸烟'],is_drinking:['不饮酒','饮酒']};
function formFields(session){
 const profile=session.draft||session.profile;
 const identity=[['customer_name','投保人／被保人姓名','测试用户A','text'],['customer_phone','联系电话','13800000001','tel']].map(([key,label,placeholder,type])=>
   '<label class="field">'+label+'<input name="'+key+'" type="'+type+'" maxlength="40" placeholder="选填" value="'+esc(profile[key]===placeholder?'':profile[key])+'"></label>').join('');
 return identity+fields.map(([key,label])=>{
   const value=key==='gender'?({男:'男性',女:'女性'})[profile[key]]||profile[key]:profile[key];
   const options=confirmOptions[key];
   const required=live?'':'required';
   const control=options?'<select name="'+key+'" '+required+'><option value="">待确认</option>'+options.map(item=>'<option '+(item===value?'selected':'')+'>'+item+'</option>').join('')+'</select>':
     '<input maxlength="160" '+required+' name="'+key+'" value="'+esc(value)+'">';
   return '<label class="field">'+label+control+'</label>';
 }).join('');
}
function clinicalControls(session){
 if(!live)return '';
 const profile={...session.serverProfile,...session.ocrAccepted,...session.draft};
 return '<details class="card"><summary>疾病指标与意外险扩展档案</summary>'+clinicalFields.map(([key,label,type])=>{
   const value=profile[key];
   const options=type==='boolean'?[['','待确认'],['true','是'],['false','否']]:
     type==='hbv'?[['','待确认'],['small_three_positive','小三阳'],['big_three_positive','大三阳']]:null;
   const control=options?'<select name="'+key+'">'+options.map(([v,l])=>'<option value="'+v+'" '+(v===String(value??'')?'selected':'')+'>'+l+'</option>').join('')+'</select>':
     '<input name="'+key+'" type="'+(type==='text'?'text':'number')+'" '+(type==='number'?'step="any"':'')+' value="'+esc(value)+'">';
   return '<label class="field">'+label+control+'</label>';
 }).join('')+'</details>';
}
function assessmentStatus(r){
 if(!live||!r.decision_stage)return '';
 const labels={AUTO_APPROVED:'系统评估完成',PENDING_REVIEW:'待人工复核',CONFIRMED:'人工已确认',OVERRIDDEN:'人工已改判'};
 const stage=r.decision_stage==='STAGE_1_ELIGIBILITY'?'投保准入未通过':'核保评估';
 return '<p>评估阶段 · '+stage+'</p><p>复核状态 · '+esc(labels[r.review_status]||r.review_status||'待查询')+'</p>'+
 (r.review_status==='OVERRIDDEN'&&r.initial_conclusion?'<p>初审结论 · '+esc(r.initial_conclusion)+'</p>':'')+
 (r.work_order_no&&r.work_order_no!=='-'?'<p>工单号 · '+esc(r.work_order_no)+'</p>':'');
}
function extraFields(s){
 const f=s.draft||s.profile,cls=f.occupation_class??(live?'':occupationClass(f.occupation_name));
 return '<label class="field">职业类别<select name="occupation_class">'+['','1','2','3','4','5','6'].map(v=>'<option value="'+v+'" '+(v===String(cls)?'selected':'')+'>'+(v?v+' 类':'待核实')+'</option>').join('')+'</select></label>'+

 '<label class="field">缺少的资料<input name="missing_document" maxlength="120" value="'+esc(f.missing_document)+'" placeholder="如复查超声报告"></label>'
}
function reviewWarnings(form){
 const box=form.querySelector('[role=status]');
 box.textContent=live?(current.serverMissing||[]).join('、'):confirmationIssues(Object.fromEntries(new FormData(form)),productOf(current)).join(' ');
 if(!form.elements.occupation_class.value)box.textContent+=' 职业类别待核实，可保存并进入待核验流程。';box.hidden=!box.textContent
}
function optionsForEntry(s){
 const choices=products.map(p=>btn(esc(p.product_name),'choose','outline',p.product_code)).join('');
 if(s.recommended)return btn('确认推荐产品 · '+products.find(p=>p.product_code===s.recommended).product_name,'choose','primary full',s.recommended)+'<div class="actions">'+choices+'</div>';
 return btn('还没想好，帮我了解险种','guide','outline full')+'<div class="actions">'+choices+'</div>'
}
function progress(s){const miss=missing(s);if(live)return '<section class="card"><strong>采集完整度 ' +esc(s.score??0)+'%</strong><p>'+esc(s.serverMissing?.join("、")||"等待核对")+'</p></section>';return '<section class="card"><strong>基础问题已答　'+(fields.length-miss.length)+'/'+fields.length+'</strong><progress class="meter" max="'+fields.length+'" value="'+(fields.length-miss.length)+'"></progress><small>'+(miss.length?'待补 · '+miss.map(x=>x[1]).join('、'):'已收齐，请逐项核对')+'</small></section>'}
function chat(){const s=current,miss=missing(s),f=miss[0];
 if(!live&&s.blocked)return banner('产品年龄限制',productOf(s).product_name)+'<div class="pad card"><h2>当前年龄超出投保范围</h2><p>本产品要求 '+productOf(s).age+' 周岁，填写值为 '+esc(s.blocked)+' 周岁。</p>'+btn('重新选择产品','reselect','primary')+btn('修改年龄','fixage','outline')+'</div>';
 return banner('智能咨询',productOf(s)?.product_name||'按咨询意向选择产品')+'<div class="pad">'+progress(s)+bubbles(s.messages)+
 (!s.product_code?optionsForEntry(s):live&&!s.ready?btn('重选产品','reselect','outline'):'')+
 (s.product_code&&(live?s.ready:!miss.length)?'<form id="confirm" class="card"><h2>确认投保信息</h2>'+formFields(s)+extraFields(s)+clinicalControls(s)+'<label class="field">复查资料<select name="follow_up">'+['待核实','无需补充','缺复查资料','已提供待核验'].map(v=>'<option '+(v===(s.draft||s.profile).follow_up?'selected':'')+'>'+v+'</option>').join('')+'</select></label><p role="status" class="hint" hidden></p>'+btn('重选产品','reselect','outline')+'<button class="primary full">确认并预核保</button><details><summary>课程演示</summary>'+btn('模拟下一次评估失败','failonce','outline')+'</details></form>':'')+
 btn(ic('camera')+'　添加体检报告'+(s.attachments.length?'（'+s.attachments.length+'）':''),'upload','outline full')+
 (!live&&f&&s.product_code?'<div class="actions">'+(healthKeys.includes(f[0])?['无','有','不确定'].map(v=>btn(v,'quick','soft',v)).join(''):btn('示例回答 · '+esc(f[2]),'quick','soft',f[2]))+'</div><details class="card"><summary>课程演示</summary>'+btn('无异常示例','fill','outline','normal')+btn('缺复查资料示例','fill','outline','missing')+'</details>':'')+
 (((live?!s.ready:miss.length)||!s.product_code)?'<form id="answer" class="compose"><input aria-label="咨询回答" maxlength="200" placeholder="输入你的回答…" autocomplete="off" required><button class="primary">发送</button></form>':'')+'</div>'}
async function liveReply(content,choice){
 const session=current;
 if(session.sending)return;
 session.sending=true;
 try{
   const data=await api('/ai/sessions/'+session.session_id+'/messages','POST',{content,target_product_code:choice||session.product_code||null});
   if(choice)session.product_code=choice;
   session.recommended=products.some(p=>p.product_code===data.recommended_product_code)?data.recommended_product_code:null;
   applySession(session,data);
   session.messages.push({role:'user',content},data.reply_message);
   persist();if(current===session&&page==='chat'){render();main.scrollTop=main.scrollHeight}
 }finally{delete session.sending}
}
async function reply(value){if(live){if(value.trim())await liveReply(value.trim());return}
const s=current,t=value.trim();if(!t)return;
 if(!s.product_code){
 mobileServices.chat.append(s,'user',t);
 const guide=mobileServices.chat.guide(t);s.recommended=guide.code;mobileServices.chat.append(s,'assistant',guide.text);
 persist();render();main.scrollTop=main.scrollHeight;return
 }
 const f=missing(s)[0];if(!f)return;const val=normalize(f[0],t),err=inputError(f[0],val);mobileServices.chat.append(s,'user',t);
 if(healthKeys.includes(f[0])&&affirmOnly(val)){mobileServices.chat.append(s,'assistant',detailPrompts[f[0]])}else if(err)mobileServices.chat.append(s,'assistant',err+' '+f[3]);else if(f[0]==='age'&&!ageAllowed(productOf(s),val)){s.profile.age=val;s.blocked=val}else{s.profile[f[0]]=val;if(s.draft)s.draft[f[0]]=val;mobileServices.chat.append(s,'assistant',missing(s)[0]?.[3]||'资料已收齐，请核对下方档案。')}
 persist();render();main.scrollTop=main.scrollHeight
}
function picker(label,type,accept,capture=''){if(page==='upload'&&type!=='file'&&nativeBridge())return btn(ic(type)+label,'native-photo','pick',type);return '<label class="pick" tabindex="0">'+ic(type)+label+'<input hidden type="file" data-file="'+type+'" accept="'+accept+'" '+capture+'></label>'}
function fileList(s){const files=[...s.attachments,...mobileServices.supplements.list(s)];return files.length?files.map(f=>'<div class="file">'+ic('file')+'<div><strong>'+esc(f.name)+'</strong><br><small>'+esc(f.status==='ready'?(f.supplement?(live?'已保存本机 · 尚未提交':mobileServices.supplements.status())+' · '+(f.material||'待关联缺项'):'文件已添加 · '+(f.remoteFileId||f.id.startsWith('remote-')?'原件可查看':'待解析')+' · '+Math.ceil(f.size/1024)+' KB'):f.status==='loading'?'正在读取…':f.error||'读取失败')+'</small></div>'+ (f.status==='ready'?btn('查看','openfile','soft end',f.id):f.status==='failed'&&page==='upload'?btn('重选','retry','outline end',f.id):'')+(page==='upload'&&f.status!=='loading'&&(!uploadOrigin||f.supplement)?btn('移除','removefile','outline',f.id):'')+'</div>').join(''):'<p class="muted">尚未添加影像。</p>'}
function supplementEntry(s){
 return s.assessment?.materials?.length?btn(live?'补充资料（仅保存本机）':'为本案补充资料','supplement','outline full'):''
}
function materialBox(r){
 return '<h3>建议补充资料</h3><ul>'+materialLines(r).map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>'+(r.missing_material_impact?'<p>'+esc(r.missing_material_impact)+'</p>':'')
}
function upload(){
 const supplement=!!uploadOrigin,s=supplement?record:current;
 return banner(supplement?'为本案补充资料':'添加体检报告',supplement?'案件 '+s.case_id:'照片、相册图片或 PDF 文件')+
 '<div class="pad">'+(supplement?'<section class="card">'+materialBox(s.assessment)+'<label class="field">本次对应缺项<select id="material-target">'+s.assessment.materials.map(t=>'<option>'+esc(t)+'</option>').join('')+'</select></label></section><p class="hint">补件保存在当前浏览器并关联本案，尚未提交服务端。原报告和复核状态保持原样。</p>':'')+
 '<h2>选择上传方式</h2><div class="picker">'+picker('拍照上传','camera','image/*','capture="environment"')+picker('从相册选择','image','image/*','multiple')+picker('上传 PDF','file','application/pdf','multiple')+'</div><h2>本次咨询的文件</h2>'+fileList(s)+
 (supplement?'':(live?'<p class="muted">请核对识别结果后再选择回填。</p>':'<p class="muted">自行添加的文件仅保存原件。下方示例使用内置体检摘录。</p>')+ocrPanel(s))+
 btn(supplement?'返回本案':'返回咨询','backchat','primary full')+'</div>'
}
const ocrFields=[['height_cm','身高（cm）'],['weight_kg','体重（kg）'],['exam_findings','本次体检异常']];
function ocrLabel(key){
 const labels={customer_name:'姓名',customer_phone:'手机号',age:'年龄',gender:'性别',bmi:'BMI',systolic_bp:'收缩压（mmHg）',diastolic_bp:'舒张压（mmHg）',diseases:'阳性异常／疾病',on_medication:'是否用药',occupation_class:'职业类别',occupation_name:'职业',is_smoking:'是否吸烟',is_drinking:'是否饮酒'};
 return labels[key]||[...ocrFields,...clinicalFields].find(row=>row[0]===key)?.[1]||key;
}
function ocrPanel(s){
 if(!s.ocr&&live)return '';
 if(!s.ocr)return btn('使用示例体检摘录','ocr','outline full');
 const data=s.ocr.result,previous={...s.profile,...s.draft};
 if(s.ocr.confirmed)return '<section class="card"><h3>识别结果 · 客户已确认</h3><p>'+esc(s.ocr.confirmed)+'</p></section>';
 const suggested=ocrSuggestions(data);
 const choices=live?Object.keys(suggested).map(key=>[key,ocrLabel(key)]):ocrFields;
 if(live&&!choices.length)return '<section class="card"><h3>原件已上传 · 无可回填字段</h3><small>'+esc(data.file_name)+'</small><p>'+esc(data.raw_summary)+'</p></section>';
 return '<form class="card" id="ocrform"><h3>解析结果 · 待客户核对</h3><small>'+esc(data.file_name)+'</small><p>'+esc(data.raw_summary)+'</p>'+
 choices.map(([key,label])=>'<section><label class="check"><input type="checkbox" name="use_'+key+'" '+((previous[key]??s.serverProfile?.[key])!=null&&(previous[key]??s.serverProfile?.[key])!==''?'':'checked')+'>回填'+label+'</label><label class="field">识别值<input name="'+key+'" maxlength="160" value="'+esc(suggested[key])+'"></label><small>档案现值：'+esc(previous[key]??s.serverProfile?.[key]??'尚未填写')+'</small></section>').join('')+
 '<button class="primary full">确认选中项并回填</button></form>'
}
async function addOcrSample(){
 if(current.ocrLoading)return;current.ocrLoading=true;
 const s=current,canvas=document.createElement('canvas');canvas.width=560;canvas.height=225;
 const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,560,225);ctx.fillStyle='#104f3e';ctx.font='24px sans-serif';
 ['体检摘录（课程示例）','身高 168 cm　体重 69 kg','超声提示脂肪肝','检查日期及复查资料待核对'].forEach((v,i)=>ctx.fillText(v,20,44+i*45));
 const blob=await new Promise(ok=>canvas.toBlob(ok));
 const entry=await attach(new File([blob],'体检摘录（演示）.png',{type:'image/png'}),null,s,false);
 delete s.ocrLoading;if(entry.status==='ready'){s.ocr={result:mobileServices.ocr.sample(entry.id)};persist();if(current===s&&page==='upload')render()}
}
const database=new Promise((ok,fail)=>{const r=indexedDB.open('willow-mobile-files',1);r.onupgradeneeded=()=>r.result.createObjectStore('files');r.onsuccess=()=>ok(r.result);r.onerror=()=>fail(r.error)});database.catch(()=>{});
async function storeFile(id,file){const db=await database;await new Promise((ok,fail)=>{const tx=db.transaction('files','readwrite');tx.objectStore('files').put(file,id);tx.oncomplete=ok;tx.onerror=tx.onabort=()=>fail(tx.error)})}
async function getFile(id){const db=await database;return new Promise((ok,fail)=>{const r=db.transaction('files').objectStore('files').get(id);r.onsuccess=()=>ok(r.result);r.onerror=()=>fail(r.error)})}
async function attach(file,oldId,s=uploadOrigin?record:current,supplement=!!uploadOrigin){const entries=supplement?mobileServices.supplements.list(s):s.attachments;const item=oldId?entries.find(x=>x.id===oldId):{id:s.session_id+'-'+Date.now()+'-'+Math.random().toString(36).slice(2,8)};
 Object.assign(item,{name:file.name,size:file.size,status:'loading'});if(!oldId){if(supplement){item.supplement=true;item.material=$('#material-target')?.value;mobileServices.supplements.add(s,item)}else s.attachments.push(item)}persist();render();
 try{if(!file.size||file.size>20*1024*1024||!(/^(image\/(png|jpeg|webp|gif|heic|heif)|application\/pdf)$/i.test(file.type)||(!file.type&&/\.(pdf|png|jpe?g|webp|gif|heic|heif)$/i.test(file.name))))throw Error('请选择 20 MB 以内的图片或 PDF');
 await mobileServices.files.put(item.id,file);
 if(live&&!supplement){
   const body=new FormData();body.append('file',file);body.append('session_id',s.session_id);
   const data=await api('/ocr/medical-report','POST',body);
   item.remoteFileId=data.file_id;
   s.ocrBaseline??={};
   for(const [key,value] of Object.entries(ocrSuggestions(data))){
     if(key!=='exam_findings'&&!(key in s.ocrBaseline))s.ocrBaseline[key]=s.serverProfile?.[key]??null;
   }
   s.ocr={result:data};
 }
 item.status='ready';if(!supplement){mobileServices.chat.append(s,'user','已添加体检资料：'+file.name);mobileServices.chat.append(s,'assistant','已添加到本次咨询。'+(live?'请核对识别结果。':'示例资料由你选择并核对。')+'')}
 }catch(e){item.status='failed';item.error=e.message||'保存失败，请重选'}persist();if(page==='upload'||page==='chat')render();return item
}
async function openFile(id){const f=id.startsWith('remote-')?new File([await api('/files/'+id.slice(7),'GET',undefined,true)],(record?.attachments.find(x=>x.id===id)||current?.attachments.find(x=>x.id===id))?.name||'体检报告',{type:(record?.attachments.find(x=>x.id===id)||current?.attachments.find(x=>x.id===id))?.mime_type||''}):await mobileServices.files.get(id);if(!f){notice('当前浏览器中未找到原件');return}
 const url=URL.createObjectURL(f);modal('上传原件','<p>'+esc(f.name)+'</p>'+(/^image\/(png|jpeg|webp|gif)$/.test(f.type)?'<img style="width:100%" alt="上传影像" src="'+url+'">':/pdf/i.test(f.type+f.name)?'<object type="application/pdf" style="width:100%;height:44vh" data="'+url+'"><p>可下载后在设备中查看。</p></object>':'')+'<a class="outline" href="'+url+'" download="'+esc(f.name)+'">保存原件</a>');dialog.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true})}
function matrix(rows){return '<div class="matrix">'+rows.map(p=>'<div class="metric '+p.traffic_light+'">'+ic(products.find(x=>x.product_code===p.product_code)?.icon||'shield')+'<b>'+p.product_category+'</b><span>'+p.conclusion+'</span></div>').join('')+'</div>'}
function results(){
 const s=record,p=productOf(s),r=s.assessment,k=r.knowledge_enrichment;
 const list=items=>'<ul>'+items.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>';
 return '<div class="pad"><div class="product"><img src="'+asset(p.image+'.webp')+'" alt=""><div><strong>'+esc(p.product_name)+'</strong><p class="muted">案件 '+s.case_id+' · '+esc(s.profile.age)+' 周岁</p><b class="tag '+r.traffic_light+'">'+esc(r.conclusion)+'</b>'+assessmentStatus(r)+terms(r).map(t=>'<p>'+esc(t)+'</p>').join('')+'</div></div><div class="bubble"><i class="avatar">'+ic('leaf')+'</i><span>'+esc(k.overall_jargon_translation)+'</span></div><section class="card"><h3>评估依据</h3>'+r.hit_rules.map(rule=>'<p>'+esc(rule.rule_code)+' · '+esc(rule.hit_elements_text)+'</p>').join('')+'</section>'+
 (k.reversible_actions.length?'<div class="card"><h3>改善与复评建议</h3>'+list(k.reversible_actions)+'</div>':'')+
 '<h2>同病多险种评估</h2>'+matrix(r.multi_product_matrix)+k.disease_cards.map(c=>'<details class="card" open><summary>疾病科普 · '+esc(c.disease_name)+'</summary><p>'+esc(c.plain_explanation)+'</p>'+c.authoritative_sources.map(a=>'<a target="_blank" rel="noopener" href="'+esc(a.url)+'">'+esc(a.source_name)+'</a> · '+esc(a.last_updated)).join('')+'</details>').join('')+
 (r.materials.length?'<section class="card">'+materialBox(r)+supplementEntry(s)+'</section>':'')+'<div class="actions">'+btn('预览标准报告','report','outline')+btn('生成整合咨询文档','export','primary')+'</div><small>'+esc(live&&s.case_id!==complexExample.case_id?(r.disclaimer||''):demoNotice)+'</small></div>'
}
function caseRow(s){const p=productOf(s);return btn('<img alt="" src="'+asset((p?.image||'lake')+'.webp')+'"><span><b>'+esc(p?.product_name||'智能咨询')+'</b><br><small>'+new Date(s.created_at).toLocaleDateString('zh-CN')+'　'+(s.case_id?'#'+s.case_id+' · '+esc(s.conclusion||s.assessment?.conclusion||'旧版记录'):'待完善')+'</small></span><i class="end">'+ic('next')+'</i>',s.case_id?'record':'draft','product',s.case_id??s.session_id)}
const historyPage={items:[],page:0,total:0,loading:false,error:'',opening:null};
async function loadHistory(reset=false){
 if(historyPage.loading)return;
 if(reset)Object.assign(historyPage,{items:[],page:0,total:0});
 historyPage.loading=true;historyPage.error='';render();
 try{
   const list=await api('/cases?client_device_id='+encodeURIComponent(deviceKey())+'&page='+(historyPage.page+1));
   historyPage.items.push(...list.items);
   historyPage.page=list.page;historyPage.total=list.total;
 }catch(err){historyPage.error=err.message}
 finally{historyPage.loading=false;if(page==='mine')render()}
}
async function openCase(id){
 const saved=mobileServices.history.get(state,id);
 if(!live){if(saved){record=saved;historyTab='完整对话';go('detail')}return}
 if(historyPage.opening)return;
 historyPage.opening=id;render();
 try{
   const data=await api('/cases/'+encodeURIComponent(id));
   if(page!=='mine')return;
   const opened=caseView(data,saved);
   const savedIndex=state.cases.findIndex(item=>String(item.case_id)===id);
   if(savedIndex<0)state.cases.push(opened);else state.cases[savedIndex]=opened;
   persist();record=opened;historyTab='完整对话';go('detail');
   if(data.session_id!=null){
     try{opened.messages=(await api('/ai/sessions/'+data.session_id)).messages||[]}
     catch(err){if(page==='detail'&&record===opened)notice('对话加载失败：'+err.message)}
     if(page==='detail'&&record===opened)render();
   }
 }finally{historyPage.opening=null;if(page==='mine')render()}
}
function mine(){
 const cases=live?historyPage.items:mobileServices.history.list(state);
 const rows=[...state.sessions.filter(s=>!s.case_id),...cases];
 const status=historyPage.loading?'<p role="status">正在加载案件列表…</p>'
   :historyPage.error?'<p role="alert">'+esc(historyPage.error)+'</p>'+btn('重试','history-more')
   :historyPage.opening?'<p role="status">正在打开案件…</p>'
   :live&&historyPage.items.length<historyPage.total?btn('加载更多','history-more'):'';
 return banner('我的咨询','历史咨询与代理人服务')+'<div class="pad"><h2>历史咨询记录</h2>'+rows.map(caseRow).join('')+(status||(!rows.length?'<p>暂无咨询记录</p>':''))+
 '<h2>代理人服务</h2>'+btn(ic('person')+'　销售人员电子名片　›','card','outline full')+
 '<details class="card"><summary>连接设置（服务器地址）</summary><form id="connectionform"><label class="field">后端地址<input name="server" type="url" placeholder="http://192.168.1.10:8000" value="'+esc(storedApi)+'"></label><p>留空使用构建配置。地址栏的 api 参数优先。</p><button class="primary">保存并重连</button></form></details></div>';
}
function extraHistory(s){return '<p>职业类别 · '+esc(s.profile.occupation_class||'待核实')+'</p><p>体检异常 · '+esc(s.profile.exam_findings||'未填写')+'</p><p>资料说明 · '+esc(s.profile.missing_document||'未填写')+'</p>'}
function detail(){const s=record;return banner(productOf(s).product_name,'案件 '+s.case_id)+'<div class="pad"><div class="tabs">'+['完整对话','上传影像','核保报告'].map(t=>btn(t,'tab',historyTab===t?'active':'',t)).join('')+'</div>'+(historyTab==='完整对话'?bubbles(s.messages)+'<section class="card"><h3>最终确认档案</h3>'+fields.map(([k,l])=>'<p>'+l+' · '+esc(s.profile[k])+'</p>').join('')+extraHistory(s)+'<p>复查资料 · '+esc(followUp(s.profile))+'</p></section>':historyTab==='上传影像'?fileList(s):!s.assessment?'<p>旧版记录未保存评估快照。可新建咨询验证本版报告。</p>':'<div class="card"><h3>'+esc(s.assessment.conclusion)+'</h3>'+assessmentStatus(s.assessment)+btn('预览及下载标准报告','report','outline full')+btn('查看结论与整合导出','result','primary full')+'</div>')+supplementEntry(s)+'</div>'}
function cardError(card){
 for(const [key,label] of cardFields.slice(0,4))if(!card[key]?.trim())return '请在电子名片中补全'+label;
 return /^[+0-9() -]{6,25}$/.test(card.phone)&&card.phone.replace(/\D/g,'').length>=6?'':'请核对联系电话'
}
function qrHTML(card){return card.wechat_qr_url?'<img class="qr" src="'+esc(card.wechat_qr_url)+'" alt="代理人微信二维码">':''}
function agent(){return '<div class="pad"><div class="agent"><div class="row">'+ic('shield')+'<div><h3>'+esc(editedCard.agent_name||'我的电子名片')+'</h3><span>'+esc(editedCard.phone)+'</span><div class="muted">'+esc(editedCard.organization)+'</div></div></div></div><form id="cardform"><h2>名片信息</h2>'+cardFields.map(([k,l])=>'<label class="field">'+l+'<input name="'+k+'" maxlength="70" '+(k!=='wechat_id'?'required':'')+' value="'+esc(editedCard[k])+'"></label>').join('')+'<div class="row">微信二维码　'+qrHTML(editedCard)+picker('选择图片','image','image/png,image/jpeg,image/webp')+'</div>'+(editedCard.wechat_qr_url?btn('移除二维码','clearqr','soft'):'')+'<button class="primary full">保存名片</button></form></div>'}
function modal(title,body){dialog.innerHTML='<div class="row"><h2>'+title+'</h2>'+btn('关闭','close','soft end')+'</div>'+body;if(!dialog.open)dialog.showModal()}
let artifact=null,previewVersion=0;
function clearPreview(){previewVersion++;if(artifact)URL.revokeObjectURL(artifact.url);artifact=null;$('#export-preview')?.replaceChildren()}
async function prepareArtifact(target,options,format){
 clearPreview();const version=previewVersion;
 target.textContent='正在生成成品…';
 const file=live&&!record.demo&&record.case_id!==complexExample.case_id
  ? {blob:await (options
    ? api('/reports/cases/'+record.case_id+'/integrated','POST',{...options,format,agent_card_key:state.cardSaved?(state.card.card_key||deviceKey()):'default'},true)
    : api('/reports/cases/'+record.case_id+'/standard.pdf?download=false','GET',undefined,true)),
    name:(options?'整合咨询文档':'标准预核保报告')+'-'+record.case_id+'.'+format}
  : await mobileServices.reports.build(record,options,mobileServices.cards.get(state),format);
 if(version!==previewVersion||!target.isConnected)return;
 const expected=format==='pdf'?'application/pdf':'image/png';
 if(!file.blob.size||file.blob.type!==expected)throw Error('服务端返回的文件类型与所选格式不一致');
 artifact={...file,url:URL.createObjectURL(file.blob)};
 const preview=document.createElement(format==='pdf'?'p':'img');
 if(format==='pdf'&&file.canvas){preview.replaceChildren(file.canvas);file.canvas.style.width='100%'}
 else if(format==='pdf')preview.textContent='PDF 已生成，可打开、下载或转发。';
 else {preview.src=artifact.url;preview.alt='整合咨询长图成品'}
 preview.style.width='100%';
 const link=document.createElement('a');link.href=artifact.url;link.target='_blank';link.rel='noopener';link.textContent='打开实际文件';
 target.replaceChildren(preview,link);
 if(options)target.insertAdjacentHTML('beforeend','<div class="actions">'+btn('下载此成品','save','primary')+btn('转发此成品','share','outline')+'</div>')
}
function exportSheet(){clearPreview();modal('生成整合咨询文档','<form id="options">'+sections.filter(([k])=>(k!=='include_medical_science'||record.assessment.knowledge_enrichment.disease_cards.length)&&(k!=='include_material_checklist'||record.assessment.materials.length)).map(([k,l])=>'<label class="check"><input name="'+k+'" type="checkbox" '+(k!=='attach_agent_card'?'checked':'')+'>'+l+'</label>').join('')+'<p id="card-summary" class="hint" hidden></p><label class="field">文档格式<select name="format"><option value="pdf">PDF 文档</option><option value="png">高清长图 PNG</option></select></label><div class="actions">'+btn('生成成品预览','previewExport','primary')+'</div><div id="export-preview" aria-live="polite"></div></form>')}
async function previewExport(){
 const f=$('#options'),options=Object.fromEntries(sections.map(([k])=>[k,!!f.elements[k]?.checked]));
 if(!sections.some(([k])=>k!=='attach_agent_card'&&options[k])){notice('请至少选择一项正文');return}
 if(options.attach_agent_card&&cardError(state.card)){notice(cardError(state.card));return}
 const target=$('#export-preview');
 try{await prepareArtifact(target,options,f.elements.format.value)}
 catch(err){if(target.isConnected)target.textContent=err.message}
}
function liveReport(item){return live&&!item.demo&&item.case_id!==complexExample.case_id}
async function previewStandard(target,item){
 if(!liveReport(item))return prepareArtifact(target,null,'pdf');
 const html=await api('/reports/cases/'+item.case_id+'/standard.pdf?format=html','GET',undefined,'html');
 if(!target.isConnected)return;
 const preview=document.createElement('iframe');
 preview.title='标准报告网页预览';
 preview.setAttribute('sandbox','');
 preview.style.cssText='width:100%;height:62vh;border:0';
 preview.srcdoc=html;
 target.replaceChildren(preview);
}
async function exportDoc(action){
 let item=artifact;
 if(!item&&action==='save'&&page==='report'&&liveReport(record)){
   const id=record.case_id;
   const blob=await api('/reports/cases/'+id+'/standard.pdf?download=true','GET',undefined,true);
   if(blob.type!=='application/pdf'||!blob.size)throw Error('服务端没有返回有效 PDF');
   if(page!=='report'||record.case_id!==id)return;
   item={blob,name:'标准预核保报告-'+id+'.pdf'};
 }
 if(!item){notice('请先等待成品预览完成');return}
 if(action==='share'){
 if(nativeBridge())return nativeBridge().shareFile(item.blob,item.name);
 const file=new File([item.blob],item.name,{type:item.blob.type});
 if(!navigator.share||!navigator.canShare?.({files:[file]})){notice('当前浏览器不支持文件分享，可点击下载此成品。');return}
 try{await navigator.share({files:[file],title:item.name})}catch(e){notice(e.name==='AbortError'?'已取消分享':'分享失败，可下载后转发。')}return
 }
 await downloadFile(item.blob,item.name)
}
dialog.addEventListener('close',()=>{if(!dialog.open&&page!=='report')clearPreview()});
const titles={home:'瑞泰人寿 ｜ 预核保',chat:'瑞泰人寿 ｜ 预核保',upload:'添加体检报告',result:'预核保结果',report:'标准报告预览',mine:'我的',detail:'咨询详情',agent:'我的电子名片'};
function render(){
 $('header').className=page==='home'?'home':'';$('header').innerHTML=(page==='home'?'<img src="'+asset('leaf.webp')+'" alt="">':btn(ic('back'),'back',''))+titles[page];
 const active=page==='home'?'home':['mine','detail','agent'].includes(page)?'mine':'consult';
 $('nav').innerHTML=[['home','首页','home'],['consult','咨询','chat'],['mine','我的','person']].map(([a,l,i])=>btn(ic(i)+l,a,a===active?'active':'')).join('');
 const screens={home,chat,upload,result:results,mine,detail,agent,report:()=>'<div class="pad"><div id="preview" class="loading">正在生成报告…</div>'+btn('下载 PDF 到设备','save','primary full')+'</div>'};main.innerHTML=screens[page]();if($('#confirm'))reviewWarnings($('#confirm'));
 if(page==='report'){const target=$('#preview');previewStandard(target,record).catch(()=>{target.textContent='报告生成失败，请返回后重试。'})}
}
function back(){if(page==='upload'){action('backchat');return}go(({chat:'home',upload:'chat',result:resultOrigin,report:fromReport,mine:'home',detail:'mine',agent:'mine'})[page]||'home')}
async function action(a,v){
 if(a==='home'||a==='mine'){go(a);if(live&&a==='mine')await loadHistory(true)}
 else if(a==='history-more')await loadHistory();
 else if(a==='back'){back();if(live&&page==='mine'&&!historyPage.page)await loadHistory()}else if(a==='close')dialog.close();else if(a==='consult')await resume();
 else if(a==='category'){category=category===v?'':v;render()}
 else if(a==='product'){const p=products.find(x=>x.product_code===v);modal(p.product_name,'<p>投保年龄 '+rangeLabel(p.age,'周岁')+'　职业范围 '+rangeLabel(p.occupation,'类')+'</p>'+btn('咨询这款产品','new','primary full',v))}
 else if(a==='new')await newChat(v);
 else if(a==='choose')await chooseProduct(products.find(p=>p.product_code===v));
 else if(a==='guide' )await reply('还没想好，帮我了解险种');
 else if(a==='reselect'){current.product_code='';delete current.blocked;delete current.recommended;persist();go('chat')}
 else if(a==='complex'){record=structuredClone(complexExample);resultOrigin='mine';go('result')}
 else if(a==='ocr')await addOcrSample();
 else if(a==='native-photo'){
   const supplementary=!!uploadOrigin,owner=supplementary?record:current;
   try{
     const file=await nativeBridge().pickPhoto(v==='camera');
     if(page==='upload'&&(supplementary?record:current)===owner)await attach(file,null,owner,supplementary);
   }catch(err){if(!/cancel/i.test(err.message))throw err}
 }
 else if(a==='supplement'&&record.assessment.materials.length){uploadOrigin=page;go('upload')}
 else if(a==='failonce'){current.simulateFailure=true;notice('下一次评估将模拟失败，可重试')}else if(a==='quick' )await reply(v);
 else if(a==='fixage'){delete current.blocked;delete current.profile.age;if(current.draft)delete current.draft.age;persist();render()}
 else if(a==='fill'){current.demo=true;current.profile.follow_up=v==='normal'?'无需补充':'缺复查资料';for(const [k,,sample] of missing(current)){const val=v==='normal'&&k==='diseases'?'无既往病史':v==='normal'&&k==='exam_findings'?'无异常':sample;mobileServices.chat.append(current,'user',val);current.profile[k]=val;const next=missing(current)[0];if(next)mobileServices.chat.append(current,'assistant',next[3])}mobileServices.chat.append(current,'assistant','已填入示例资料，请核对并修改。');persist();render();$('#confirm')?.scrollIntoView()}
 else if(a==='upload'){current.chatScroll=main.scrollTop;go('upload')}else if(a==='backchat'){if(uploadOrigin){go(uploadOrigin);return}go('chat');main.scrollTop=current.chatScroll||0}
 else if(a==='retry'){const supplement=!!uploadOrigin,owner=supplement?record:current;const input=document.createElement('input');input.type='file';input.accept='image/*,application/pdf';input.onchange=()=>{if(input.files[0])attach(input.files[0],v,owner,supplement)};input.click()}
 else if(a==='removefile'){
 const owner=uploadOrigin?record:current,entries=uploadOrigin?mobileServices.supplements.list(owner):owner.attachments;
 const index=entries.findIndex(x=>x.id===v);if(index<0)return;
 const db=await database;await new Promise((ok,fail)=>{const tx=db.transaction('files','readwrite');tx.objectStore('files').delete(v);tx.oncomplete=ok;tx.onerror=()=>fail(tx.error)});
 const [entry]=entries.splice(index,1);if(owner.ocr&&(String(owner.ocr.result.file_id)===v||owner.ocr.result.file_id===entry.remoteFileId))delete owner.ocr;persist();render()
 }
 else if(a==='openfile')await openFile(v);
 else if(a==='report'){fromReport=page;go('report')}else if(a==='result'){resultOrigin=page;go('result')}
 else if(a==='previewExport')await previewExport();else if(a==='export'){if(live&&record.case_id!==complexExample.case_id)state.card=await readAgentCard();exportSheet()}else if(a==='save'||a==='share')await exportDoc(a);
 else if(a==='record')await openCase(v);
 else if(a==='draft'){
   const draft=state.sessions.find(s=>!s.case_id&&String(s.session_id)===v);
   if(!draft)return;
   if(live)applySession(draft,await api('/ai/sessions/'+draft.session_id));
   current=draft;go('chat');
 }
 else if(a==='tab'){historyTab=v;render()}else if(a==='card'){editedCard=live?await readAgentCard():mobileServices.cards.get(state);if(live)state.card={...editedCard};go('agent')}
 else if(a==='clearqr'){editedCard.wechat_qr_url='';render()}
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-act]');if(b)action(b.dataset.act,b.dataset.arg).catch(err=>notice(err.message||'操作失败，请重试'))});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.classList.contains('pick'))e.target.querySelector('input').click()});
document.addEventListener('input',e=>{if(e.target.form?.id==='confirm'){const form=e.target.form;if(!live&&e.target.name==='occupation_name')form.elements.occupation_class.value=occupationClass(e.target.value);current.draft=Object.fromEntries(new FormData(form));reviewWarnings(form);persist()}if(e.target.form?.id==='cardform'&&e.target.name)editedCard[e.target.name]=e.target.value});
function liveDialogueEdits(session,values){
 const base=session.profile;
 const labels=[...fields,...clinicalFields,['occupation_class','职业类别']];
 const changes=labels.filter(([key])=>key in values&&String(base[key]??'')!==values[key])
   .map(([key,label])=>label+'：'+(values[key]||'待确认'));
 return changes.length?'客户确认档案时更正：'+changes.join('、')+'。':'';
}
document.addEventListener('submit',async e=>{
 e.preventDefault();const f=e.target;
 if(f.id==='connectionform'){
   try{
     const entered=f.elements.server.value.trim();
     if(entered){
       const url=new URL(entered);
       if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.search||url.hash||url.pathname!=='/')throw Error('请输入后端根地址，例如 http://192.168.1.10:8000');
       localStorage.setItem(connectionKey,url.origin);
     }else localStorage.removeItem(connectionKey);
     if(window===parent)location.reload();else parent.location.reload();
   }catch(err){notice(err.message)}
   return;
 }
if(f.id==='answer'){await reply(f.querySelector('input').value).catch(err=>notice(err.message));return}
 if(f.id==='ocrform'){
 const data=new FormData(f),patch={};
 for(const [key,label] of (live?[...data.keys()].filter(key=>key.startsWith("use_")).map(key=>[key.slice(4),key.slice(4)]):ocrFields)){if(!data.has('use_'+key))continue;
 const value=normalize(key,data.get(key)),err=inputError(key,value);if(err){notice(label+'：'+err);return}patch[key]=value}
 if(!Object.keys(patch).length){notice('请选择要回填的字段');return}
 if(live){
 current.ocrAccepted??={};
 for(const [key,value] of Object.entries(patch)){
   const original=current.ocr.result.extracted_profile_patch[key];
   if(key==='exam_findings')continue;
   current.ocrAccepted[key]=Array.isArray(original)?value.split(/[、,，]/).map(v=>v.trim()).filter(Boolean):typeof original==='number'?Number(value):typeof original==='boolean'?value==='true':value;
 }
 }
 Object.assign(current.profile,patch);if(current.draft)Object.assign(current.draft,patch);
 current.ocr.confirmed=Object.entries(patch).map(([key,value])=>(ocrLabel(key))+' '+value).join('、');
 mobileServices.chat.append(current,'user',(live?'已核对识别结果：':'已核对示例识别结果：')+current.ocr.confirmed);persist();render();return
 }
 if(f.id==='confirm'){if(current.case_id||current.submitting||f.dataset.busy)return;const values=Object.fromEntries(new FormData(f));for(const [key,value] of Object.entries(values)){values[key]=normalize(key,value);const err=fields.some(([k])=>k===key)&&(!live||values[key])?inputError(key,values[key]):'';if(err){notice(err);f.elements[key].focus();return}}
 const session=current;
 const issues=live?[]:confirmationIssues(values,productOf(session));if(issues.length){reviewWarnings(f);f.querySelector('[role=status]').scrollIntoView();return}
 if(!live&&!ageAllowed(productOf(session),values.age)){session.blocked=values.age;persist();render();return}
 if(session.attachments.some(a=>a.status==='loading')){notice('请等待附件添加完成');return}
 current.submitting=true;f.dataset.busy='1';const submit=f.querySelector('button[type=submit],button:not([type])');submit.disabled=true;submit.textContent='正在评估…';const snapshot=structuredClone(session);snapshot.collected_profile={...session.profile};snapshot.profile={...values,follow_up:followUp(values)};delete snapshot.draft;
 snapshot.profile.on_medication=medicationStatus(values.medication_notes);
 snapshot.customer_profile={customer_name:values.customer_name||null,customer_phone:values.customer_phone||null,age:values.age?Number(values.age):null,gender:values.gender==='女'?'女性':values.gender==='男'?'男性':values.gender||null,occupation_name:values.occupation_name,occupation_class:values.occupation_class?Number(values.occupation_class):null,height_cm:values.height_cm?Number(values.height_cm):null,weight_kg:values.weight_kg?Number(values.weight_kg):null,on_medication:snapshot.profile.on_medication,diseases:!values.diseases||noHistory(values.diseases)?[]:values.diseases.split(/[、,，]/).filter(Boolean)};
 snapshot.health_states=Object.fromEntries(healthKeys.map(k=>[k,healthState(k,values[k])]));delete snapshot.submitting;snapshot.customer_profile.bmi=values.height_cm&&values.weight_kg?Number((Number(values.weight_kg)/(Number(values.height_cm)/100)**2).toFixed(1)):null;
 snapshot.dialogue_summary=dialogueSummary(snapshot);
 try{
 if(live){
   const yesNo=(value,positive,negative)=>value===positive?true:value===negative?false:null;
   const profile={...session.serverProfile,...snapshot.customer_profile,
     is_smoking:yesNo(values.is_smoking,'吸烟','不吸烟'),is_drinking:yesNo(values.is_drinking,'饮酒','不饮酒')};
   if(values.diseases===session.profile.diseases)profile.diseases=session.serverProfile.diseases;
   if(values.medication_notes===session.profile.medication_notes)profile.on_medication=session.ocrAccepted?.on_medication??session.serverProfile.on_medication;
   for(const [key,value] of Object.entries(session.ocrBaseline||{})){
     if(!(key in snapshot.customer_profile))profile[key]=value;
   }
   for(const [key,value] of Object.entries(session.ocrAccepted||{})){
     if(!(key in snapshot.customer_profile))profile[key]=value;
   }
   Object.assign(profile,clinicalValues(values));
   const data=await api('/underwriting/evaluate','POST',{product_code:session.product_code,session_id:session.session_id,client_device_id:deviceKey(),customer_profile:profile,dialogue_summary:liveDialogueEdits(session,values),persist_case:true,include_multi_product_matrix:true});
   Object.assign(snapshot,caseView(data,snapshot));
   try{data.knowledge_enrichment=await api('/knowledge/enrich','POST',{case_id:data.case_id});Object.assign(snapshot,caseView(data,snapshot))}
   catch(err){notice('案件已生成，知识服务暂不可用：'+err.message)}
 }else{snapshot.assessment=await mobileServices.evaluation.evaluate(snapshot);snapshot.case_id=session.session_id;}

 mobileServices.chat.append(snapshot,'user','已逐项核对并确认档案。');mobileServices.chat.append(snapshot,'assistant',(live?'预核保已完成：':'演示预核保已完成：')+snapshot.assessment.conclusion);
 resultOrigin='mine';record=snapshot;mobileServices.history.save(state,session,snapshot);persist();go('result')
 }catch(err){notice('评估未完成，档案草稿已保留。'+(live?err.message:'请重试。'))}finally{delete session.submitting;delete session.simulateFailure;submit.disabled=false;submit.textContent='确认并预核保';delete f.dataset.busy;persist()}}

 if(f.id==='cardform'){const err=cardError(editedCard);if(err){notice(err);return}try{mobileServices.cards.save(state,live?await api('/agent-cards/'+deviceKey(),'PUT',editedCard):editedCard)}catch(err){notice(err.message);return}if(live)state.cardSaved=true;persist();go('mine');notice('电子名片已保存')}
});
document.addEventListener('change',async e=>{const input=e.target;if(input.form?.id==='options')clearPreview();if(input.name==='attach_agent_card'){const box=$('#card-summary');box.hidden=!input.checked;box.textContent=state.card.agent_name+' · '+(state.card.phone||'尚未填写电话')+(cardError(state.card)?'。请先到「我的」完善并保存名片。':'');return}if(!input.dataset.file)return;const files=[...input.files];if(!files.length)return;
 if(page==='agent'){try{if(files[0].size>10*1024*1024)throw Error();const url=URL.createObjectURL(files[0]);let img;try{img=await loadImage(url)}finally{URL.revokeObjectURL(url)}const c=document.createElement('canvas');const scale=Math.min(1,512/Math.max(img.width,img.height));c.width=Math.max(1,Math.round(img.width*scale));c.height=Math.max(1,Math.round(img.height*scale));c.getContext('2d').drawImage(img,0,0,c.width,c.height);editedCard.wechat_qr_url=c.toDataURL('image/png');render()}catch{notice('请选择 10 MB 以内可读取的二维码图片。')}}
 else {const supplement=!!uploadOrigin,owner=supplement?record:current;for(const file of files)await attach(file,null,owner,supplement)}
});
if(live){
 products.splice(0);
 api('/products?active_only=true').then(({items})=>{
   products.push(...items.map(p=>({...p,age:p.age_range_label,occupation:p.occupation_range_label,
     icon:({寿险:'shield',健康险:'heart',重疾险:'cross',意外险:'umbrella'})[p.product_category]||'shield',image:'lake'})));
   render();
 }).catch(err=>{render();notice(err.message)});
}else render();
