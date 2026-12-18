function loadImage(url){return new Promise((ok,fail)=>{const im=new Image();im.onload=()=>ok(im);im.onerror=fail;im.src=url})}
function dialogueSummary(s){
 if(s.dialogue_summary)return s.dialogue_summary;
 let question='咨询意向';const answers=[];
 for(const m of s.messages){if(m.role==='assistant')question=m.content;else if(m.role==='user')answers.push('问：'+question+'　答：'+m.content)}
 const edits=[...fields,['follow_up','复查资料'],['missing_document','缺件名称'],['occupation_class','职业类别']].filter(([key])=>s.collected_profile && String(s.collected_profile[key]??'')!==String(s.profile[key]??''));
 const changes=edits.map(([key,label])=>label+'由“'+(s.collected_profile[key]||'未填写')+'”核对为“'+s.profile[key]+'”');
 return (answers.length?'咨询中客户依次说明：'+answers.join('、')+'。':'暂无原始问答。')+(changes.length?'确认时修改：'+changes.join('；')+'。':'')
}
function reportRows(s,options,card){
 const p=productOf(s), f=s.profile,r=s.assessment,k=r.knowledge_enrichment, standard=!options;
 const rows=[['meta',p.product_name+'  ·  '+p.product_code],['meta','案件 '+s.case_id+'　｜　'+new Date(s.created_at).toLocaleDateString('zh-CN')]];
 if(standard){
 rows.push(['h','一、最终确认档案'],...fields.map(([key,label])=>['row',label+'　'+f[key]]),['row','BMI　'+(Number(f.weight_kg)/(Number(f.height_cm)/100)**2).toFixed(1)],['row','复查资料　'+followUp(f)]);
 rows.push(['row','职业类别　'+(f.occupation_class||'待核实')],...(f.exam_findings?[['row','本次体检异常　'+f.exam_findings]]:[]),['h','二、问答摘要'],['p',dialogueSummary(s)]);
 rows.push(['h','三、支持资料'],['p',s.attachments.filter(x=>x.status==='ready').map(x=>x.name).join('、')||'本案未附影像。'])
 }
 if(standard||options.include_conclusion){
 rows.push(['h','评估依据与结论'],...r.hit_rules.map(rule=>['p',rule.rule_code+'　'+rule.hit_elements_text]),...r.risk_highlights.map(h=>['row','风险提示　'+h.label]),['row','参考结论　'+r.conclusion],...terms(r).map(t=>['p',t]),['p',k.overall_jargon_translation],...k.reversible_actions.map(t=>['p',t]))
 }
 if(!standard&&options.include_medical_science)for(const c of k.disease_cards){rows.push(['h','疾病科普 · '+c.disease_name],['p',c.plain_explanation]);for(const a of c.authoritative_sources)rows.push(['meta',a.source_name+'　'+a.last_updated],['p',a.url])}
 if((standard||options.include_material_checklist)&&r.materials.length)rows.push(['h','建议补充资料'],...materialLines(r).map(t=>['p',t]),...(r.missing_material_impact?[['p',r.missing_material_impact]]:[]));
 if(standard&&!r.materials.length)rows.push(['row','补件要求　无']);
 if(!standard){
 if(options.attach_agent_card)rows.push(['h','销售人员电子名片'],...cardFields.filter(([k])=>card[k]).map(([k,l])=>['row',l+'　'+card[k]]),...(card.wechat_qr_url?[['qr',card.wechat_qr_url]]:[]))
 }
 return [...rows,['meta',demoNotice]]
}
async function reportCanvas(s,options,card){
 const width=980,margin=65,canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
 const layout=[];let y=150;
 for(const [kind,value] of reportRows(s,options,card)){
 if(kind==='qr'){layout.push({kind,y,img:await loadImage(value)});y+=170;continue}
 const size={meta:21,h:30,p:25,row:24}[kind],font=(kind==='h'?'bold ':'')+size+'px "Microsoft YaHei",sans-serif';ctx.font=font;
 y+=kind==='h'?22:8;let line='';
 for(const char of String(value)){if(ctx.measureText(line+char).width>width-2*margin){layout.push({kind,y,line,font});y+=size*1.5;line=''}line+=char}
 if(line){layout.push({kind,y,line,font});y+=size*1.5}
 }
 canvas.width=width;canvas.height=Math.ceil(y+55);ctx.fillStyle='#fffef9';ctx.fillRect(0,0,width,canvas.height);
 ctx.fillStyle='#104f3e';ctx.fillRect(0,0,width,108);ctx.fillStyle='#fff';ctx.font='bold 39px serif';ctx.fillText(options?'整合预核保咨询文档':'瑞泰人寿预核保报告',margin,70);
 for(const item of layout){if(item.kind==='qr'){ctx.drawImage(item.img,margin,item.y,145,145);continue}
 ctx.font=item.font;ctx.fillStyle=item.kind==='h'?'#126449':item.kind==='meta'?'#597064':'#22392e';ctx.fillText(item.line,margin,item.y)}
 canvas.safeCuts=layout.map(item=>Math.floor(item.kind==='qr'?item.y-2:item.y-parseInt(item.font.replace('bold ',''))-4));
 return canvas
}
// Each PDF page is a JPEG XObject. Split only in blank rows to preserve Chinese text and QR codes.
function pdfBlob(canvas){
 const encoder=new TextEncoder(),parts=[],positions=[0];let len=0;
 function push(v){const b=typeof v==='string'?encoder.encode(v):v;parts.push(b);len+=b.length}
 function obj(n,body){positions[n]=len;push(n+' 0 obj\n');push(body);push('\nendobj\n')}
 const slices=[],w=canvas.width,ctx=canvas.getContext('2d');let top=0;
 while(top<canvas.height){let end=Math.min(canvas.height,top+Math.floor(w*1.414)-50);
 if(end<canvas.height){const cut=canvas.safeCuts.filter(y=>y>top&&y<=end).pop();if(!cut)throw Error('无法安全分页');end=cut}
 const page=document.createElement('canvas');page.width=w;page.height=end-top;page.getContext('2d').drawImage(canvas,0,top,w,end-top,0,0,w,end-top);
 slices.push({h:end-top,data:Uint8Array.from(atob(page.toDataURL('image/jpeg',.94).split(',')[1]),c=>c.charCodeAt(0))});top=end}
 push('%PDF-1.4\n');obj(1,'<< /Type /Catalog /Pages 2 0 R >>');obj(2,'<< /Type /Pages /Count '+slices.length+' /Kids ['+slices.map((_,i)=>(3+i*3)+' 0 R').join(' ')+'] >>');
 slices.forEach(({h,data},i)=>{const n=3+i*3,ph=h*595/w;
 obj(n,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im '+(n+2)+' 0 R >> >> /Contents '+(n+1)+' 0 R >>');
 const stream='q 595 0 0 '+ph+' 0 '+(842-ph)+' cm /Im Do Q';obj(n+1,'<< /Length '+stream.length+' >>\nstream\n'+stream+'\nendstream');
 positions[n+2]=len;push((n+2)+' 0 obj\n<< /Type /XObject /Subtype /Image /Width '+w+' /Height '+h+' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '+data.length+' >>\nstream\n');push(data);push('\nendstream\nendobj\n')});
 const xref=len;push('xref\n0 '+positions.length+'\n0000000000 65535 f \n');positions.slice(1).forEach(pos=>push(String(pos).padStart(10,'0')+' 00000 n \n'));push('trailer\n<< /Size '+positions.length+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF');return new Blob(parts,{type:'application/pdf'})
}
function nativeBridge(){const bridge=window.parent?.__WILLOW_NATIVE__;return bridge?.isNative?bridge:null}
async function downloadFile(blob,name){const bridge=nativeBridge();if(bridge)return bridge.shareFile(blob,name);const a=document.createElement('a'),url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}

