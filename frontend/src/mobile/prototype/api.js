// The standalone copy defaults to Mock. Set ?api=http://127.0.0.1:8000 to connect.
const requestedApi = new URLSearchParams(location.search).get('api') ||
  (window !== parent ? new URLSearchParams(parent.location.search).get('api') : '');
const runtimeConfig = typeof mobileRuntimeConfig === 'undefined' ? null : mobileRuntimeConfig;
const connectionKey='willow-server-address';
const storedApi=localStorage.getItem(connectionKey)||'';
const live = Boolean(requestedApi||storedApi) || (runtimeConfig !== null && !runtimeConfig.useMock);
const apiBase = (requestedApi || storedApi || runtimeConfig?.apiBase || '').replace(/\/$/, '');
const deviceKey = () => state.deviceId ??= 'm4-' + Array.from(crypto.getRandomValues(new Uint32Array(4)), n=>n.toString(16)).join('-');
async function api(path, method='GET', body, binary=false) {
  const options = {method};
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers = {'Content-Type':'application/json'};
    options.body = JSON.stringify(body);
  }
  const response = await fetch(apiBase + '/api/v1' + path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const failure=Error(typeof error.detail === 'string' ? error.detail : path + ' 请求失败（' + response.status + '）');
    failure.status=response.status;throw failure;
  }
  return binary==='html' ? response.text() : binary ? response.blob() : response.json();
}
function profileView(p, missing=[]) {
  return {...p,
    diseases:p.diseases?.join('、') || (missing.includes('diseases')?'':'无既往病史'),
    medication_notes:p.on_medication===true?'有用药':p.on_medication===false?'目前未服药':'',
    is_smoking:p.is_smoking==null?'':p.is_smoking?'吸烟':'不吸烟',
    is_drinking:p.is_drinking==null?'':p.is_drinking?'饮酒':'不饮酒'};
}
function applySession(session, data) {
  const target=data.target_product_code||data.recommended_product_code;
  if(!session.product_code&&products.some(p=>p.product_code===target))session.product_code=target;
  session.serverProfile={...data.draft_profile,...session.ocrBaseline,...session.ocrAccepted};
  const view=profileView(session.serverProfile,data.missing_elements);
 session.profile={...session.profile,...view};
 if(session.draft){
   for(const [key,value] of Object.entries(view)){
     if(!(key in session.draft))session.draft[key]=value;
   }
 }
  session.serverMissing=data.missing_elements;
  session.score=data.completeness_score;
  session.ready=data.ready_to_confirm ?? (data.status==='READY_TO_CONFIRM'||data.missing_elements.length===0);
  if(data.messages) session.messages=data.messages;
}
const apiMaterialLabels = {outpatient_records:'门诊',inpatient_records:'住院',blood_and_lab:'血检/生化',imaging:'影像/心电',pathology:'病理'};
function caseView(data, previous={}) {
  const knowledge=data.knowledge_enrichment || {disease_cards:[],reversible_actions:[]};
  const cards=knowledge.disease_cards || [];
  const materials=[...new Set(cards.flatMap(card=>Object.entries(card.required_materials||{})
    .flatMap(([key,items])=>items.map(item=>(apiMaterialLabels[key]||key)+' · '+item))))];
  return {...previous,...data,profile:{...previous.profile,...profileView(data.customer_profile)},
    attachments:(data.uploaded_files||[]).map(file=>({id:'remote-'+file.file_id,name:file.file_name,mime_type:file.mime_type,status:'ready',size:0})),
    messages:previous.messages||[],assessment:{...data,materials,knowledge_enrichment:knowledge,
      missing_material_impact:cards.map(card=>card.missing_material_impact).filter(Boolean).join('；'),
      traffic_light:data.multi_product_matrix?.find(row=>row.product_code===data.product_code)?.traffic_light || 'YELLOW'}};
}

function ocrSuggestions(result){
  const patch=Object.fromEntries(Object.entries(result.extracted_profile_patch||{}).filter(([key,value])=>
    key!=='extra_lab_metrics'&&value!=null&&
    (typeof value!=='string'||value.trim()!=='')&&(!Array.isArray(value)||value.length>0)));
  const findings=(result.positive_findings||[]).filter(value=>typeof value==='string'&&value.trim());
  if(findings.length)patch.exam_findings=findings.join('、');
  return patch;
}

const clinicalFields=[
 ['systolic_bp','收缩压','integer'],['diastolic_bp','舒张压','integer'],
 ['disease_grade','疾病分级','integer'],['disease_severity','病情程度','text'],
 ['has_complication','并发症','boolean'],['tirads_grade','TI-RADS 分级','integer'],
 ['nodule_max_diameter_mm','结节最大径（mm）','number'],['fasting_glucose_mmol_l','空腹血糖（mmol/L）','number'],
 ['hbv_status','乙肝血清学','hbv'],['liver_function_normal','肝功能正常','boolean'],
 ['years_since_diagnosis','确诊年数','number'],
 ['is_pregnant','是否怀孕','boolean'],['pregnancy_complication','孕期并发症','boolean'],
 ['hobby','运动爱好','text'],['disability_grade','伤残等级','integer']
];
function clinicalValues(values){
 return Object.fromEntries(clinicalFields.filter(([name])=>name in values).map(([name,,type])=>{
   const value=values[name];
   return [name,value===''?null:type==='boolean'?value==='true':type==='number'||type==='integer'?Number(value):value];
 }));
}
async function readAgentCard(){
 try{return await api('/agent-cards/'+(state.cardSaved?deviceKey():'default'))}
 catch(err){if(err.status===404)return {...defaultCard,agent_name:'',organization:'',card_key:deviceKey()};throw err}
}
