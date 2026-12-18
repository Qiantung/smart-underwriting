const mockProducts = [
  {product_code:'LIFE-004',product_name:'定期寿险家庭版',product_category:'寿险',age:'18–60',occupation:'1–4',image:'lake',icon:'shield'},
  {product_code:'HEALTH-001',product_name:'安心健康保2024',product_category:'健康险',age:'18–65',occupation:'1–4',image:'hills',icon:'heart'},
  {product_code:'CI-001',product_name:'守护重疾保终身版',product_category:'重疾险',age:'18–55',occupation:'1–4',image:'hills',icon:'cross'},
  {product_code:'ACC-001',product_name:'出行意外保综合计划',product_category:'意外险',age:'18–65',occupation:'1–4',image:'lake',icon:'umbrella'}
];
const fields = [
 ['age','年龄','32','请问被保险人今年多少周岁？'],
 ['gender','性别','女','请填写被保险人的性别。'],
 ['occupation_name','职业','办公室文员','平时主要从事什么工作？'],
 ['height_cm','身高（cm）','168','身高是多少厘米？'],
 ['weight_kg','体重（kg）','62','目前体重是多少公斤？'],
 ['is_smoking','吸烟情况','不吸烟','平时有吸烟习惯吗？'],
 ['is_drinking','饮酒情况','不饮酒','平时有饮酒习惯吗？'],
 ['diseases','既往病史','曾提示脂肪肝','以前有过哪些疾病？没有或不确定也可以直接说明。'],
 ['medication_notes','用药情况','目前未服药','目前是否服药？如有，请记录药名和用法。'],
 ['exam_findings','本次体检异常','超声提示脂肪肝','本次体检有没有异常发现？']
];
const cardFields=[['agent_name','姓名'],['phone','联系电话'],['license_no','执业证号'],['organization','所属机构'],['wechat_id','微信号']];
const defaultCard={agent_name:'林顾问',phone:'',license_no:'',organization:'瑞泰人寿',wechat_id:'',wechat_qr_url:''};
const source={name:'默沙东诊疗手册大众版',date:'2025-08-04',url:'https://www.msdmanuals.cn/home/liver-and-gallbladder-disorders/manifestations-of-liver-disease/steatotic-liver-disease'};
const science='脂肪肝指脂肪在肝细胞内蓄积。咨询时可结合超声描述、肝功能结果及随访记录说明情况。';
const materials=['近期肝脏超声报告（含检查日期及分级）','近期肝功能检查单','历次体检或门诊随访记录'];
const advice='整理前后两次检查结果和医生的随访意见，待资料齐全后申请复评。是否调整承保条件以正式核保意见为准。';
const sections=[['include_conclusion','预核保参考结论'],['include_medical_science','疾病科普'],['include_material_checklist','建议补充资料'],['attach_agent_card','附加销售人员电子名片']];
const endpoint = {
 products:'/api/v1/products',sessions:'/api/v1/ai/sessions',messages:id=>'/api/v1/ai/sessions/'+id+'/messages',
 ocr:'/api/v1/ocr/medical-report',evaluate:'/api/v1/underwriting/evaluate',matrix:'/api/v1/underwriting/evaluate-matrix',
 knowledge:'/api/v1/knowledge/enrich',cases:'/api/v1/cases',card:key=>'/api/v1/agent-cards/'+key,
 standard:id=>'/api/v1/reports/cases/'+id+'/standard.pdf',integrated:id=>'/api/v1/reports/cases/'+id+'/integrated'
};
const demoNotice='课程 Mock 示例，仅供演示。最终承保结论以保险公司正式核保意见为准。';
function productOf(record){
 return products.find(p=>p.product_code===record.product_code)||
   (record.product_code?{product_name:record.product_name||record.product_code,image:'lake',icon:'shield'}:undefined)
}
function makeSession(code){return {session_id:Date.now(),product_code:code||'',messages:[],profile:{},attachments:[],case_id:null,created_at:new Date().toISOString()}}
function say(s,role,content){s.messages.push({role,content})}
function missing(s){return fields.filter(([key])=>!String(s.profile[key]??'').trim())}
function inputError(key,value){
 if(!String(value).trim())return '请先填写这一项。';
 const ranges={age:[0,120],height_cm:[30,250],weight_kg:[1,350]};
 if(ranges[key]){const [lo,hi]=ranges[key];if(!Number.isFinite(Number(value))||Number(value)<lo||Number(value)>hi||(key==='age'&&!Number.isInteger(Number(value))))return '请填写 '+lo+' 至 '+hi+' 之间的有效数值。'}
 return ''
}

function normalize(key,value){
 const units={age:'(?:周岁|岁)?',height_cm:'(?:厘米|公分|cm)?',weight_kg:'(?:公斤|千克|kg)?'};
 const text=String(value??'').normalize('NFKC').trim();
 if(healthKeys.includes(key)){
   if(/^(不清楚|不知道|不确定|记不清|待核实)$/.test(text))return '不确定';
   if(key==='exam_findings'&&noHistory(text))return '无异常';
 }
 if(key==='diseases' && noHistory(text))return '无既往病史';
 if(key==='medication_notes' && /^(没有|无|否|无用药|未服药|目前未服药)[。！!]?$/u.test(text))return '目前未服药';
 if(!units[key])return text;
 const m=text.match(new RegExp('^([0-9]+(?:[.][0-9]+)?) *'+units[key]+'$','i'));
 return m?String(Number(m[1])):text
}
function ageAllowed(product,age){
 const [low,high]=product.age.split('–').map(Number);
 return Number(age)>=low && Number(age)<=high
}
function noHistory(text){return /^(没有|无|否|无异常|无既往病史|无病史|无疾病|无既往史|没有既往病史|未见异常|无明显异常)[。.!！]?$/.test(text.trim())}
function followUp(profile){return profile.follow_up||'待核实'}
// This provider can be replaced by an async adapter to evaluate + case snapshot.
// The two traceable teaching rules below do not implement the group's rule engine.
function mockAssessment(session){
 const f=session.profile, normal=noHistory(f.diseases);
 const missingReview=followUp(f)==='缺复查资料';
 const knownFatty=/^(曾提示|轻度)?脂肪肝$/.test(f.diseases)||f.exam_findings==='超声提示脂肪肝';
 const clean=normal && healthState('exam_findings',f.exam_findings)==='无' && followUp(f)==='无需补充' && Number(f.occupation_class)>0 && Number(f.occupation_class)<=4 && /^(目前未服药|无|未服药|无用药)$/.test(f.medication_notes);
 const rule=clean?'DEMO-N01':missingReview?'DEMO-R02':'DEMO-REV';
 const reason=clean?'档案记录无既往病史、无用药，符合无异常演示样例。':missingReview?'档案记录“'+f.diseases+'”，复查资料状态为“缺复查资料”。':'当前输入超出两组演示规则，需进一步核对。';
 const list=missingReview?(f.missing_document?[f.missing_document]:knownFatty?materials.slice(0,2):['与已填异常有关的近期复查报告']):[];
 const matrix=products.map(p=>{
 const eligible=ageAllowed(p,f.age);
 const conclusion=!eligible?'超出产品年龄范围':clean?'标准体承保':missingReview&&p.product_category==='意外险'?'转人工复核':missingReview?'延期评估':'待人工复核';
 return {product_code:p.product_code,product_category:p.product_category,conclusion,traffic_light:!eligible?'RED':clean?'GREEN':'YELLOW'}
 });
 const selected=matrix.find(p=>p.product_code===session.product_code);
 const groups={};
 for(const text of list){const key=/病理/.test(text)?'pathology':/超声|影像|CT|MRI/i.test(text)?'imaging':/肝功能|血检|血常规/.test(text)?'blood_and_lab':/住院/.test(text)?'inpatient_records':/门诊/.test(text)?'outpatient_records':'unclassified';(groups[key]??=[]).push(text)}
 return {review_status:!clean?'PENDING_REVIEW':'AUTO_APPROVED',need_manual_review:!clean,material_groups:groups,missing_material_impact:missingReview?'本案资料尚不足以完成本次演示评估。':'',conclusion:selected.conclusion,traffic_light:selected.traffic_light,hit_rules:[{rule_code:rule,hit_elements_text:reason}],risk_highlights:[{label:missingReview?'复查依据不足':clean?'未见示例异常项':'待核实',detail:reason}],multi_product_matrix:matrix,knowledge_enrichment:{overall_jargon_translation:clean?'本演示案件按标准条件评估。':selected.conclusion==='延期评估'?'资料暂时不足，补齐后可申请复评。':'需要核保人员进一步核对。',reversible_actions:missingReview?[advice]:[],disease_cards:knownFatty?[{disease_name:'脂肪肝',plain_explanation:science,authoritative_sources:[{source_name:source.name,last_updated:source.date,url:source.url}]}]:[]},materials:list}
}
const assessmentService={evaluate:async session=>mockAssessment(session)};

const materialLabels={outpatient_records:'门诊',inpatient_records:'住院',blood_and_lab:'血检',imaging:'影像',pathology:'病理',unclassified:'待分类'};
function occupationClass(name){
 const explicit=String(name||'').normalize('NFKC').match(/([1-6])\s*类/);
 if(explicit)return explicit[1];
 return ['办公室文员','软件工程师'].includes(name)?'1':''
}
function confirmationIssues(profile,product){
 const issues=[];
 const inferred=occupationClass(profile.occupation_name);
 const value=Number(profile.occupation_class);
 const [low,high]=product.occupation.split('–').map(Number);
 if(value&&(value<low||value>high||inferred&&Number(inferred)!==value)||!value&&inferred&&Number(inferred)>high){
   issues.push('请核对职业名称与类别。本产品适用 '+product.occupation+' 类，可修改资料或重选产品。')
 }
 if(noHistory(profile.diseases||'')&&profile.follow_up==='缺复查资料'&&!profile.missing_document?.trim()){
   issues.push('已保留“无既往病史”和“缺复查资料”。请确认缺的是哪份资料。')
 }
 if(profile.follow_up==='无需补充'&&profile.missing_document?.trim())issues.push('已有缺件名称。请清除缺件名称，或将复查资料改为「缺复查资料」。');
 for(const key of healthKeys)if(affirmOnly(profile[key]))issues.push(detailPrompts[key]);
 return issues
}
function medicationStatus(value){
 if(normalize('medication_notes',value)==='目前未服药')return false;
 if(!value||value==='不确定')return null;
 return true
}
function materialLines(r){
 if(!r.material_groups)return r.materials||[];
 return Object.entries(materialLabels).flatMap(([key,label])=>(r.material_groups[key]||[]).map(t=>label+' · '+t))
}
function terms(r){
 const lines=[];
 if(r.extra_rate!=null)lines.push('加费比例 '+r.extra_rate+'%');
 if(r.exclusion_part&&r.exclusion_part!=='-')lines.push('除外部位／责任 '+r.exclusion_part);
 if(r.review_status==='PENDING_REVIEW')lines.push('待人工复核');
 return lines.concat(r.manual_review_reasons||[])
}
// Interface boundary for member B's OcrExtractResponse. The only local input is the bundled demonstration sheet.
const ocrService={sample(fileId){return {file_id:fileId,file_name:'体检摘录（演示）.png',merged_session_profile:null,extracted_profile_patch:{height_cm:168,weight_kg:69},positive_findings:['超声提示脂肪肝'],raw_summary:'身高 168 cm、体重 69 kg。超声提示脂肪肝。待核对检查日期及复查资料。'}}};
// No submission endpoint is defined in the frozen contract. Keep additions apart from the assessed snapshot.
const caseSupplementService={
 // Optional integration hooks once the team defines the reassessment contract.
 submitForReview:null, queryReviewStatus:null,
 list(s){return s.supplement_files||[]},
 add(s,item){(s.supplement_files??=[]).push(item)},
 status(){return '已添加到本案 · 待核验（演示）'}
};

// Read-only demonstration of the repository case snapshot 03 (personal identifiers omitted).
const complexExample={
  "session_id": "DEMO-181",
  "case_id": "DEMO-181",
  "product_code": "HEALTH-001",
  "profile": {
    "age": 35,
    "gender": "男性",
    "occupation_name": "软件工程师",
    "occupation_class": 1,
    "height_cm": 180.5,
    "weight_kg": 94.5,
    "is_smoking": "不吸烟",
    "is_drinking": "不饮酒",
    "diseases": "脂肪肝、胰腺回声增强、QRS时限增宽、屈光不正",
    "medication_notes": "目前未服药",
    "follow_up": "待核实"
  },
  "created_at": "2026-12-10T15:36:40",
  "attachments": [],
  "messages": [],
  "dialogue_summary": "客户35岁男性（1类办公室职业），上传爱康国宾《体检报告.pdf》识别出：身高180.5cm、体重94.5kg（BMI 29.0）、血压133/81mmHg、肝功能ALT 36 U/L（正常）、肌酐86 μmol/L（正常），超声提示轻至中度脂肪肝及胰腺回声增强，心电图提示窦性心律伴QRS时限增宽。经多轮追问确认客户不吸烟、不饮酒、目前未服药、无心悸胸痛症状及糖尿病史。",
  "assessment": {
    "conclusion": "加费承保+除外责任",
    "extra_rate": 15,
    "exclusion_part": "脂肪肝及其并发症",
    "review_status": "PENDING_REVIEW",
    "manual_review_reasons": [
      "客户存在当前险种规则库未直接覆盖的体检阳性异常项：胰腺回声增强、QRS时限增宽，按风控合规要求推送人工核保师复核。"
    ],
    "multi_product_matrix": [
      {
        "product_code": "LIFE-004",
        "product_name": "定期寿险家庭版",
        "product_category": "寿险",
        "decision_stage": "STAGE_2_UNDERWRITING",
        "conclusion": "标准体承保",
        "traffic_light": "GREEN",
        "extra_rate": null,
        "exclusion_part": "-",
        "defer_months": null,
        "hit_rule_codes": [],
        "need_manual_review": true,
        "summary_tip": "标准体预判（建议人工复核胰腺回声增强与QRS增宽）"
      },
      {
        "product_code": "HEALTH-001",
        "product_name": "安心健康保2024",
        "product_category": "健康险",
        "decision_stage": "STAGE_2_UNDERWRITING",
        "conclusion": "加费承保+除外责任",
        "traffic_light": "YELLOW",
        "extra_rate": 15,
        "exclusion_part": "脂肪肝及其并发症",
        "defer_months": null,
        "hit_rule_codes": [
          "UW-CC-007",
          "UW-CC-010"
        ],
        "need_manual_review": true,
        "summary_tip": "加费15% + 除外脂肪肝及其并发症"
      },
      {
        "product_code": "CI-001",
        "product_name": "守护重疾保终身版",
        "product_category": "重疾险",
        "decision_stage": "STAGE_2_UNDERWRITING",
        "conclusion": "标准体承保",
        "traffic_light": "GREEN",
        "extra_rate": null,
        "exclusion_part": "-",
        "defer_months": null,
        "hit_rule_codes": [],
        "need_manual_review": true,
        "summary_tip": "标准体预判（BMI 29.0 临界低于重疾险 30 拒保线）"
      },
      {
        "product_code": "ACC-001",
        "product_name": "出行意外保综合计划",
        "product_category": "意外险",
        "decision_stage": "STAGE_2_UNDERWRITING",
        "conclusion": "标准体承保",
        "traffic_light": "GREEN",
        "extra_rate": null,
        "exclusion_part": "-",
        "defer_months": null,
        "hit_rule_codes": [],
        "need_manual_review": false,
        "summary_tip": "修正 UW-CC-023 后：1类职业且无意外高危因素，标准体承保"
      }
    ],
    "knowledge_enrichment": {
      "overall_jargon_translation": "“加费承保（15%）+ 除外责任（脂肪肝及其并发症）”的意思是：您的保单依然可以正常生效保障绝大多数大病和住院医疗！其中因为 BMI 29.0 偏胖导致整体代谢风险略高，保费比标准人群上浮 15%；同时仅对‘脂肪肝及其直接引发的并发症’住院费用免除赔付，其他与脂肪肝无关的意外、感染、恶性肿瘤或心脑血管治疗依然正常按合同理赔。",
      "reversible_actions": [
        "【减重降 BMI 取消 15% 加费】您身高 180.5cm，只要通过低糖低脂饮食+每周 150 分钟有氧运动，将体重从 94.5kg 安全减至 87.5kg 以下（BMI < 27.0），即可退出健康险 UW-CC-007 加费区间！",
        "【逆转轻度脂肪肝解除除外】减重 5%~10% 并严格忌酒 3~6 个月后复查肝脏彩超与肝功能，若脂肪肝消退且转氨酶持续正常，可提交复查报告申请取消除外责任、恢复标准体承保。"
      ],
      "disease_cards": [
        {
          "disease_id": "DIS_015",
          "disease_name": "脂肪肝",
          "plain_explanation": "脂肪肝是指甘油三酯等脂质在肝细胞内过度蓄积所引起的肝脏病变，常见于超重肥胖、高脂高糖饮食或缺乏运动人群。早期单纯性轻至中度脂肪肝无明显症状且完全可逆，但长期放任可能进展为脂肪性肝炎或肝纤维化。",
          "underwriting_focus": "超声分级（轻/中/重度）、是否酒精性或合并转氨酶升高（NASH）、血糖血脂与BMI指标。",
          "jargon_translation": "健康险对轻度脂肪肝通常先除外脂肪肝及其并发症治疗责任，其余疾病正常保障。",
          "reversible_advice": "严格控糖减重 5%-10% 并坚持有氧运动 3-6 个月后复查肝脏B超与肝功正常，可申请复议标体。",
          "required_materials": {
            "outpatient_records": [
              "近1年体检总检报告或消化科门诊随访记录"
            ],
            "inpatient_records": [],
            "blood_and_lab": [
              "近期肝功能全套（ALT、AST、GGT、胆红素）",
              "血脂四项及空腹血糖"
            ],
            "imaging": [
              "近期肝脏B超报告（明确脂肪肝分级及门静脉情况）"
            ],
            "pathology": []
          },
          "missing_material_impact": "缺少肝功能生化报告将无法排除脂肪性肝炎（NASH），可能导致结论从除外降级为延期或拒保。",
          "authoritative_sources": [
            {
              "source_name": "默沙东诊疗手册大众版",
              "article_title": "脂肪性肝病 - 肝脏及胆囊疾病",
              "url": "https://www.msdmanuals.cn/home/liver-and-gallbladder-disorders/manifestations-of-liver-disease/steatotic-liver-disease",
              "last_updated": "2025-08-04"
            }
          ]
        }
      ]
    },
    "hit_rules": [
      {
        "rule_code": "UW-CC-007",
        "legacy_rule_id": "RULE-007",
        "rule_name": "BMI偏高加费承保规则",
        "rule_type": "核保规则",
        "risk_group": "metric:bmi",
        "priority": 10,
        "conclusion": "加费承保",
        "extra_rate": 15,
        "exclusion_part": null,
        "defer_months": null,
        "rule_description": "BMI在27到32中之间，加费承保，加费比例15%。",
        "hit_elements_text": "BMI=29.0",
        "hit_evidences": [
          {
            "field": "bmi",
            "field_cn": "BMI",
            "op": "gte",
            "threshold": 27,
            "actual_value": 29.0,
            "display_text": "BMI=29.0 (≥27)"
          },
          {
            "field": "bmi",
            "field_cn": "BMI",
            "op": "lte",
            "threshold": 32,
            "actual_value": 29.0,
            "display_text": "BMI=29.0 (≤32)"
          }
        ],
        "is_group_winner": true,
        "overridden_by_rule_code": null
      },
      {
        "rule_code": "UW-CC-010",
        "legacy_rule_id": "RULE-010",
        "rule_name": "脂肪肝轻度除外责任规则",
        "rule_type": "核保规则",
        "risk_group": "disease:脂肪肝",
        "priority": 22,
        "conclusion": "除外责任",
        "extra_rate": null,
        "exclusion_part": "脂肪肝及其并发症",
        "defer_months": null,
        "rule_description": "脂肪肝轻度除外责任",
        "hit_elements_text": "疾病=脂肪肝，病情程度=轻度",
        "hit_evidences": [
          {
            "field": "diseases",
            "field_cn": "疾病",
            "op": "has",
            "threshold": "脂肪肝",
            "actual_value": [
              "脂肪肝"
            ],
            "display_text": "疾病=脂肪肝"
          },
          {
            "field": "disease_severity",
            "field_cn": "病情程度",
            "op": "eq",
            "threshold": "轻度",
            "actual_value": "轻度",
            "display_text": "病情程度=轻度"
          }
        ],
        "is_group_winner": true,
        "overridden_by_rule_code": null
      }
    ],
    "risk_highlights": [
      {
        "label": "BMI 29.0（肥胖）",
        "level": "YELLOW",
        "detail": "落入健康险 [27, 32] 区间触发 15% 加费；临界低于重疾险 BMI≥30 拒保阈值。"
      },
      {
        "label": "轻至中度脂肪肝（肝功 ALT 36 正常）",
        "level": "YELLOW",
        "detail": "健康险对脂肪肝及其并发症作除外责任处理；寿险与重疾险可正常承保。"
      },
      {
        "label": "胰腺回声增强 & 心电图 QRS 时限增宽",
        "level": "RED",
        "detail": "规则库无直接自动放行条目，已触发工单 WO-20261210-0181 转人工核保师结合专科复查确认。"
      },
      {
        "label": "血压 133/81 mmHg & 血尿常规正常",
        "level": "GREEN",
        "detail": "各项基础生化及尿常规阴性，无明显靶器官损害迹象。"
      }
    ],
    "material_groups": {
      "outpatient_records": [
        "近1年体检总检报告或消化科门诊随访记录"
      ],
      "inpatient_records": [],
      "blood_and_lab": [
        "近期肝功能全套（ALT、AST、GGT、胆红素）",
        "血脂四项及空腹血糖"
      ],
      "imaging": [
        "近期肝脏B超报告（明确脂肪肝分级及门静脉情况）"
      ],
      "pathology": []
    },
    "materials": [
      "近1年体检总检报告或消化科门诊随访记录",
      "近期肝功能全套（ALT、AST、GGT、胆红素）",
      "血脂四项及空腹血糖",
      "近期肝脏B超报告（明确脂肪肝分级及门静脉情况）"
    ],
    "missing_material_impact": "缺少肝功能生化报告将无法排除脂肪性肝炎（NASH），可能导致结论从除外降级为延期或拒保。",
    "traffic_light": "YELLOW"
  }
};

const healthKeys=['diseases','medication_notes','exam_findings'];
const detailPrompts={diseases:'请补充疾病名称，记不清可填写不确定。',medication_notes:'请补充药名，记不清可填写不确定。',exam_findings:'请补充体检异常项，记不清可填写不确定。'};
function affirmOnly(v){return /^(有|有的|是|有病史|有用药|有异常|有服药)[。！!]?$/u.test(String(v??'').trim())}
function healthState(key,v){
 const t=normalize(key,v);
 if(!t)return '未填写';
 if(t==='不确定')return t;
 return ['无异常','目前未服药','无既往病史'].includes(t)?'无':'有'
}
const mockServices={
 products:{list:()=>({items:mockProducts,total:mockProducts.length})},
 chat:{create:makeSession,append:say,guide(t){
 const matches=mockProducts.filter(p=>t.includes(p.product_category)||t.includes(p.product_name));
 return matches.length===1?{code:matches[0].product_code,text:'Mock 产品引导：你提到了'+matches[0].product_category+'，请确认产品或另选。'}:
 {code:null,text:'Mock 产品引导：可以先按保障用途选择。寿险侧重家庭经济责任，健康险侧重医疗保障，重疾险关注约定疾病，意外险关注意外伤害。你更想了解哪一种？'}
 }},
 history:{list:state=>state.cases.filter(s=>s.case_id!==complexExample.case_id),get:(state,id)=>state.cases.find(s=>String(s.case_id)===String(id)),save(state,session,snapshot){
 if(!state.cases.some(c=>c.case_id===snapshot.case_id))state.cases.unshift(snapshot);
 state.sessions=state.sessions.filter(s=>s!==session)
 }},
 evaluation:{async evaluate(s){await new Promise(ok=>setTimeout(ok,180));if(s.simulateFailure)throw Error('模拟评估失败');return mockAssessment(s)}},
 ocr:ocrService,supplements:caseSupplementService,files:{put:(...args)=>storeFile(...args),get:id=>getFile(id)},
 cards:{get:s=>({...s.card}),save:(s,card)=>{s.card={...card}}},
 reports:{async build(record,options,card,format){
 const canvas=await reportCanvas(record,options,card);
 const blob=format==='pdf'?pdfBlob(canvas):await new Promise(ok=>canvas.toBlob(ok,'image/png'));
 if(!blob)throw Error('文件生成失败，请重试');
 return {canvas,blob,name:(options?'整合咨询文档':'标准预核保报告')+'-'+record.case_id+'.'+format}
 }}
};
// The host may supply a contract-to-view adapter. There is no automatic network fallback.
const mobileServices=window.WILLOW_M4?.mode==='service'?window.WILLOW_M4.adapter:mockServices;
if(!mobileServices)throw Error('请提供已核对契约的 M4 服务适配器');
const products=mobileServices.products.list().items;
