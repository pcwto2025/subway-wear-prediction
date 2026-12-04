import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { Workbook, SpreadsheetFile, FileBlob } from '@oai/artifact-tool';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const packageDir = process.env.MMMSL_PACKAGE_DIR || path.resolve(scriptDir, '..');
const outputDir = process.env.MMMSL_EXCEL_OUTPUT_DIR || path.join(packageDir, 'templates');
const fixturePath = path.join(packageDir, 'fixtures/simulated_measurements.csv');
const manifest=JSON.parse(await fs.readFile(path.join(packageDir,'fixtures/simulation_manifest.json'),'utf8'));
const control=JSON.parse(await fs.readFile(path.join(packageDir,'config/control_profile.json'),'utf8'));
assert.equal(manifest.data_kind,'SIMULATED');assert.equal(control.parameter_status,'UNVERIFIED');
await fs.mkdir(outputDir, {recursive:true});
const headers = ['record_id','batch_id','inspection_id','formation_id','train_id','car_id','axle_no','side','wheelset_id','wheel_id','segment_id','odometer_epoch_id','measured_at','cumulative_mileage_km','diameter_mm','flange_thickness_mm','measurement_phase','data_kind','quality_status','profile_code','source_ref','inspector','notes'];
function parseCsv(text) {
  const rows=[]; let row=[], cell='', quote=false;
  for(let i=0;i<text.length;i++) {const c=text[i]; if(c==='"'){if(quote&&text[i+1]==='"'){cell+='"';i++;} else quote=!quote;} else if(c===','&&!quote){row.push(cell);cell='';} else if((c==='\n'||c==='\r')&&!quote){if(c==='\r'&&text[i+1]==='\n')i++;row.push(cell);if(row.some(x=>x!==''))rows.push(row);row=[];cell='';} else cell+=c;}
  if(cell!==''||row.length){row.push(cell);rows.push(row);} return rows;
}
const csv = parseCsv((await fs.readFile(fixturePath,'utf8')).replace(/^\ufeff/,''));
assert.deepEqual(csv[0],headers,'Fixture header must match import contract');
const records=csv.slice(1).map((values,i)=>({row:i+2,values,data:Object.fromEntries(headers.map((h,j)=>[h,values[j]??'']))}));
assert.equal(records.length,192,'Expected two complete 96-wheel snapshots');
assert.ok(records.every(x=>x.data.data_kind==='SIMULATED'),'Examples must be simulated');
const byWheel=new Map();for(const r of records){if(!byWheel.has(r.data.wheel_id))byWheel.set(r.data.wheel_id,[]);byWheel.get(r.data.wheel_id).push(r);}
const pairs=[...byWheel].sort((a,b)=>a[0].localeCompare(b[0])).map(([id,rs])=>{rs.sort((a,b)=>new Date(a.data.measured_at)-new Date(b.data.measured_at));assert.equal(rs.length,2);return {id,prev:rs[0],curr:rs[1]};});
assert.equal(pairs.length,96);
const latestInspection=pairs[0].curr.data.inspection_id;
assert.ok(pairs.every(p=>p.curr.data.inspection_id===latestInspection));

const wb=Workbook.create();
const imp=wb.worksheets.add('Import');
const sim=wb.worksheets.add('Simulation');
const param=wb.worksheets.add('Parameters');
const ex=wb.worksheets.add('SIM_Example');
const fields=wb.worksheets.add('Fields');
const guide=wb.worksheets.add('START.HERE');
const font='Helvetica Neue', ink='#233B50', light='#DCE7EE', neutral='#F2F2F2', amber='#FFF4D2';
const col=(n)=>{let s='';for(n++;n;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;};
function base(sh,range){sh.showGridLines=false;sh.getRange(range).format={font:{name:font,size:10,color:'#1F2937'},verticalAlignment:'center',rowHeight:14};}
function title(sh,text,lastCol){sh.getRange(`B2:${lastCol}2`).format.borders={bottom:{style:'thin',color:light}};sh.getRange('B2').values=[[text]];sh.getRange('B2').format.font={name:font,size:14,color:ink};sh.getRange(`B2:${lastCol}2`).format.rowHeight=22;sh.getRange('B3').values=[[sh.name]];sh.getRange(`A1:A${sh.name==='Simulation'?139:50}`).format.columnWidth=2.83203125;}
function head(sh,range){sh.getRange(range).format={fill:neutral,font:{name:font,size:10,bold:true,color:ink},horizontalAlignment:'center',verticalAlignment:'center',wrapText:true};}
function section(sh,row,text,last='L'){sh.getRange(`A${row}`).values=[['x']];sh.getRange(`A${row}`).format.font.color='#BCC7D0';sh.getRange(`B${row}:${last}${row}`).format={fill:light,font:{name:font,size:10,bold:true,color:ink}};sh.getRange(`B${row}`).values=[[text]];}
function badStatus(sh,range){sh.getRange(range).conditionalFormats.add('containsText',{text:'FAIL',format:{fill:'#FDE9E7',font:{color:'#A61B1B',bold:true}}});sh.getRange(range).conditionalFormats.add('containsText',{text:'BELOW',format:{fill:'#FDE9E7',font:{color:'#A61B1B',bold:true}}});sh.getRange(range).conditionalFormats.add('containsText',{text:'INVALID',format:{fill:'#FDE9E7',font:{color:'#A61B1B',bold:true}}});sh.getRange(range).conditionalFormats.add('containsText',{text:'BLOCKED',format:{fill:'#FDE9E7',font:{color:'#A61B1B',bold:true}}});sh.getRange(range).conditionalFormats.add('containsText',{text:'REQUIRED',format:{fill:amber,font:{color:'#8A5714',bold:true}}});}

for(const sh of [imp,ex]){
  const maxRow=sh===imp?501:records.length+1;
  base(sh,`A1:W${maxRow}`);sh.getRange('A1:W1').values=[headers];head(sh,'A1:W1');sh.getRange('A1:W1').format.rowHeight=32;
  for(let c=0;c<23;c++){sh.getRange(`${col(c)}1:${col(c)}${maxRow}`).format.columnWidth=[0,1,2,3,4,5,8,9,10,11].includes(c)?25:c===12?29:c===22?52:c===20?38:20;}
  sh.getRange(`A2:W${maxRow}`).setNumberFormat('@');
  if(sh===imp) sh.getRange(`A2:W${maxRow}`).format.fill=amber;
  sh.freezePanes.freezeRows(1);sh.freezePanes.freezeColumns(6);
  sh.tables.add(`A1:W${maxRow}`,true,sh===imp?'ImportMeasurements':'SimulationMeasurements');
  const enums={H:['L','R'],Q:['BASELINE','IN_SERVICE','PRE_REPROFILE'],R:['SIMULATED','OBSERVED'],S:['ACCEPTED','QUARANTINED']};
  for(const [c,values] of Object.entries(enums))sh.getRange(`${c}2:${c}${maxRow}`).dataValidation={rule:{type:'list',values},ignoreBlanks:true,errorAlert:{show:true,style:'stop',message:'请使用规定的枚举值。'}};
  for(const c of ['G','N','O','P']){const test=c==='N'?`${c}2<0`:`${c}2<=0`;sh.getRange(`${c}2:${c}${maxRow}`).conditionalFormats.addCustom(`=AND($A2<>"",IFERROR(OR(${c}2="",VALUE(${test.split(/[<>]/)[0]})${c==='N'?'<0':'<=0'}${c==='G'?`,MOD(VALUE(${c}2),1)<>0`:''}),TRUE))`,{fill:'#FDE9E7',font:{color:'#A61B1B'}});}
}
ex.getRange(`A2:W${records.length+1}`).values=records.map(r=>r.values);
imp.tabColor='#00778B';ex.tabColor='#B8C5CB';

base(param,'A1:G28');title(param,'控制参数与适用条件 | Control parameters','G');
param.getRange('B5').values=[['项目输入待核实；本表参数仅驱动模拟公式，未证明工程适用。']];
param.getRange('B5:G5').format.font={name:font,size:10,color:'#8A5714'};
param.getRange('B7:G7').values=[['参数','值','单位','比较边界','适用条件','来源／状态']];head(param,'B7:G7');
param.getRange('B8:G17').values=[
 ['最小轮径',Number(control.diameter_min_mm),'mm','D < 770 低于限值','用最小单轮实测值；恰好 770 单列边界状态','用户历史项目输入；维修规程待核'],
 ['轮缘厚度下限',Number(control.flange_min_mm),'mm','F < 23 低于限值','恰好 23 为边界，不自动解释为可继续运行','用户历史项目输入；维修规程待核'],
 ['S1 厚度控制目标',Number(control.s1_control_mm),'mm','F ≥ 24 达到目标','仍先检查每只轮径与轮缘硬限值','用户历史项目输入；策略适用条件待核'],
 ['S2 右轮平均目标',Number(control.s2_right_mean_mm),'mm','右轮均值 > 28','完整编组、同次检查、所有单轮硬限值先满足','用户历史项目输入；策略适用条件待核'],
 ['模拟编组右轮数量',48,'只','实际 = 48','本次 SIM 编组为 12 辆，每辆 4 轴','仅模拟编组设定，不替代实际编组清单'],
 ['模拟编组总轮数量',96,'只','实际 = 96','左右轮均应完整；侧别按固定车体参考方向','仅模拟编组设定，不替代实际编组清单'],
 ['磨耗率换算里程',10000,'km','差值／里程差 × 10000','同一实物单轮、同一 segment 与里程基准','单位换算定义'],
 ['S1 固定切削量',null,'mm','未采用固定值','9 mm 仅历史假设；需每轮实测及镟修可行性','未验证，不参与公式'],
 ['S2 固定切削量',null,'mm','未采用固定值','27 mm 仅历史假设；不得直接扣减轮径','未验证，不参与公式'],
 ['S2 固定周期',null,'km','未采用固定值','约 16000 km 为历史假设；不能直接给剩余寿命','未验证，不参与公式']
];
param.getRange('C8:C14').format.fill=amber;param.getRange('C8:C14').setNumberFormat('0');param.getRange('B8:G17').format.wrapText=true;
for(const [c,w]of Object.entries({B:29,C:13,D:10,E:34,F:66,G:54}))param.getRange(`${c}1:${c}28`).format.columnWidth=w;
param.getRange('B8:G17').format.rowHeight=14;param.getRange('B19').values=[['轮径下降量是直径变化，不是径向切深。镟修后必须新建 segment，首点使用 BASELINE。']];param.getRange('B21').values=[['本模板不把 wear_value、车辆当前里程、随机置信度或平均轮径转换为单轮历史测量。']];
param.tabColor='#B3D3DA';

base(sim,'A1:T140');title(sim,'单轮磨耗与策略模拟核验 | Simulation','T');sim.getRange('B5').values=[['全部数据为 SIMULATED。TARGET_MET 仅表示所列算术条件满足，不构成运用放行、镟修或更换结论。']];
section(sim,7,'整列快照与最小单轮控制','L');
sim.getRange('B8').values=[['检查批次']];sim.getRange('C8').values=[[latestInspection]];
const labels={'B9':'预期全轮数','E9':'有效全轮数','B10':'预期右轮数','E10':'有效右轮数','B11':'最小单轮轮径 (mm)','E11':'最小轮缘厚度 (mm)','B12':'右轮平均厚度 (mm)','E12':'SIMULATED 轮数','B13':'S2 算术条件','E13':'S1 最弱单轮条件','B14':'可计算区间数','E14':'来源分段检查'};
for(const [a,v]of Object.entries(labels))sim.getRange(a).values=[[v]];
const first=43,last=138,rr=`${first}:${last}`;
sim.getRange('C9').formulas=[['=Parameters!C13']];sim.getRange('C10').formulas=[['=Parameters!C12']];
sim.getRange('F9').formulas=[[`=COUNTIFS(R${first}:R${last},$C$8,J${first}:J${last},"ACCEPTED",S${first}:S${last},"SIMULATED",T${first}:T${last},"VALID")`]];
sim.getRange('F10').formulas=[[`=COUNTIFS(R${first}:R${last},$C$8,J${first}:J${last},"ACCEPTED",S${first}:S${last},"SIMULATED",T${first}:T${last},"VALID",C${first}:C${last},"R")`]];
sim.getRange('C11').formulas=[[`=IF(F9<>C9,"INPUT_REQUIRED",MIN(E${first}:E${last}))`]];
sim.getRange('F11').formulas=[[`=IF(F9<>C9,"INPUT_REQUIRED",MIN(G${first}:G${last}))`]];
sim.getRange('C12').formulas=[[`=IF(F10<>C10,"INPUT_REQUIRED",AVERAGEIFS(G${first}:G${last},C${first}:C${last},"R",J${first}:J${last},"ACCEPTED"))`]];
sim.getRange('F12').formulas=[[`=COUNTIFS(S${first}:S${last},"SIMULATED")`]];
sim.getRange('C13').formulas=[['=IF(OR(F9<>C9,F10<>C10,F12<>C9),"INCOMPLETE_OR_INVALID",IF(OR(C11<Parameters!C8,F11<Parameters!C9),"HARD_LIMIT_FAIL",IF(OR(C11=Parameters!C8,F11=Parameters!C9),"BLOCKED_AT_LIMIT_REVIEW",IF(C12>Parameters!C11,"S2_TARGET_MET","S2_TARGET_NOT_MET"))))']];
sim.getRange('F13').formulas=[['=IF(F9<>C9,"INPUT_REQUIRED",IF(OR(C11<Parameters!C8,F11<Parameters!C9),"HARD_LIMIT_FAIL",IF(OR(C11=Parameters!C8,F11=Parameters!C9),"BLOCKED_AT_LIMIT_REVIEW",IF(F11>=Parameters!C10,"S1_TARGET_MET","BELOW_S1_TARGET"))))']];
sim.getRange('C14').formulas=[[`=COUNTIFS(K${first}:K${last},"ELIGIBLE")`]];
sim.getRange('F14').formulas=[['=IF(C14=C9,"ALL_INTERVALS_ELIGIBLE","INVALID_INTERVAL_EXISTS")']];
sim.getRange('C9:C14').format.horizontalAlignment='right';sim.getRange('F9:F14').format.horizontalAlignment='right';sim.getRange('C11:C12').setNumberFormat('0.000');sim.getRange('F11').setNumberFormat('0.000');badStatus(sim,'C9:F14');

section(sim,17,'控制阈值边界：保留精度后比较','L');
sim.getRange('B19:G19').values=[['测试','轮径 mm','轮缘 mm','轮径状态','轮缘状态','S1 目标']];head(sim,'B19:G19');
const bounds=[['SIM-BOUND-770-23',770,23],['SIM-BOUND-769999',769.999,24],['SIM-BOUND-22999',770.001,22.999],['SIM-BOUND-24',770,24],['SIM-BOUND-23999',800,23.999],['SIM-BOUND-24001',800,24.001]];
for(let i=0;i<bounds.length;i++){const r=20+i;sim.getRange(`B${r}:D${r}`).values=[bounds[i]];sim.getRange(`E${r}`).formulas=[[`=IF(C${r}<Parameters!$C$8,"BELOW_LIMIT",IF(C${r}=Parameters!$C$8,"AT_LIMIT","ABOVE_LIMIT"))`]];sim.getRange(`F${r}`).formulas=[[`=IF(D${r}<Parameters!$C$9,"BELOW_LIMIT",IF(D${r}=Parameters!$C$9,"AT_LIMIT","ABOVE_LIMIT"))`]];sim.getRange(`G${r}`).formulas=[[`=IF(OR(C${r}<Parameters!$C$8,D${r}<Parameters!$C$9),"HARD_LIMIT_FAIL",IF(OR(C${r}=Parameters!$C$8,D${r}=Parameters!$C$9),"BLOCKED_AT_LIMIT_REVIEW",IF(D${r}>=Parameters!$C$10,"S1_TARGET_MET","BELOW_S1_TARGET")))`]];}
sim.getRange('I19:K19').values=[['S2 均值边界','右轮均值 mm','仅目标比较']];head(sim,'I19:K19');
for(const [i,v] of [28,28.001,27.999].entries()){const r=20+i;sim.getRange(`I${r}:J${r}`).values=[[`SIM-S2-${i+1}`,v]];sim.getRange(`K${r}`).formulas=[[`=IF(J${r}>Parameters!$C$11,"TARGET_ONLY_MET","TARGET_ONLY_NOT_MET")`]];}
sim.getRange('I24').values=[['均值边界不替代整列覆盖与单轮硬限值检查。']];sim.getRange('C20:D25').setNumberFormat('0.000');sim.getRange('J20:J22').setNumberFormat('0.000');sim.getRange('C20:D25').format.fill=amber;sim.getRange('J20:J22').format.fill=amber;badStatus(sim,'E20:G25');

section(sim,27,'区间磨耗率边界测试，单位 mm / 10000 km','L');
sim.getRange('B29:L29').values=[['测试','起点 km','终点 km','起点 D','终点 D','起点 F','终点 F','同一 segment','区间状态','轮径率','轮缘率']];head(sim,'B29:L29');
const rateCases=[['SIM-RATE-BASE',200000,210000,800,798.8,30.5,29.5,true],['SIM-RATE-ZERO-KM',200000,200000,800,798.8,30.5,29.5,true],['SIM-RATE-REVERSE-KM',210000,200000,800,798.8,30.5,29.5,true],['SIM-RATE-D-INCREASE',200000,210000,800,801,30.5,29.5,true],['SIM-RATE-F-INCREASE',200000,210000,800,798.8,30.5,31,true],['SIM-RATE-NEW-SEGMENT',200000,210000,800,798.8,30.5,29.5,false],['SIM-RATE-NO-LOSS',200000,210000,800,800,30.5,30.5,true],['SIM-RATE-MISSING-KM',200000,null,800,798.8,30.5,29.5,true]];
for(let i=0;i<rateCases.length;i++){const r=30+i;sim.getRange(`B${r}:I${r}`).values=[rateCases[i]];sim.getRange(`J${r}`).formulas=[[`=IF(COUNT(C${r}:H${r})<>6,"INPUT_REQUIRED",IF(OR(D${r}<=C${r},F${r}>E${r},H${r}>G${r},NOT(I${r})),"INVALID_INTERVAL","ELIGIBLE"))`]];sim.getRange(`K${r}`).formulas=[[`=IF(J${r}="ELIGIBLE",(E${r}-F${r})/(D${r}-C${r})*Parameters!$C$14,"n.a.")`]];sim.getRange(`L${r}`).formulas=[[`=IF(J${r}="ELIGIBLE",(G${r}-H${r})/(D${r}-C${r})*Parameters!$C$14,"n.a.")`]];}
sim.getRange('C30:I37').format.fill=amber;sim.getRange('K30:L37').setNumberFormat('0.000');badStatus(sim,'J30:J37');
sim.getRange('B39').values=[['下方按 wheel_id 配对。镟修、换轮或里程基准变化后，不跨 segment / epoch 计算磨耗率。']];
sim.getRange('B42:T42').values=[['wheel_id','side','D start mm','D end mm','F start mm','F end mm','km start','km end','quality','interval','delta km','D rate','F rate','D status','F status','S1 target','inspection_id','data_kind','snapshot row']];head(sim,'B42:T42');
for(let i=0;i<pairs.length;i++){
 const r=first+i,a=pairs[i].prev.row,b=pairs[i].curr.row;
 const val=(c,n)=>`IF(SIM_Example!${c}${n}="","",VALUE(SIM_Example!${c}${n}))`;
 sim.getRange(`B${r}:J${r}`).formulas=[[`=SIM_Example!J${b}`,`=SIM_Example!H${b}`,`=${val('O',a)}`,`=${val('O',b)}`,`=${val('P',a)}`,`=${val('P',b)}`,`=${val('N',a)}`,`=${val('N',b)}`,`=SIM_Example!S${b}`]];
 const mismatch=['J','K','L','H','D','E','F','G','R','T'].map(c=>`SIM_Example!${c}${a}<>SIM_Example!${c}${b}`).join(',');
 sim.getRange(`K${r}`).formulas=[[`=IF(COUNT(D${r}:I${r})<>6,"INPUT_REQUIRED",IF(OR(${mismatch},SIM_Example!S${a}<>"ACCEPTED",J${r}<>"ACCEPTED",SIM_Example!R${a}<>"SIMULATED",SIM_Example!Q${b}="BASELINE",I${r}<=H${r},E${r}>D${r},G${r}>F${r}),"INVALID_INTERVAL","ELIGIBLE"))`]];
 sim.getRange(`L${r}`).formulas=[[`=IF(OR(H${r}="",I${r}=""),"n.a.",I${r}-H${r})`]];
 sim.getRange(`M${r}`).formulas=[[`=IF(K${r}="ELIGIBLE",(D${r}-E${r})/L${r}*Parameters!$C$14,"n.a.")`]];
 sim.getRange(`N${r}`).formulas=[[`=IF(K${r}="ELIGIBLE",(F${r}-G${r})/L${r}*Parameters!$C$14,"n.a.")`]];
 sim.getRange(`O${r}`).formulas=[[`=IF(E${r}="","INPUT_REQUIRED",IF(E${r}<Parameters!$C$8,"BELOW_LIMIT",IF(E${r}=Parameters!$C$8,"AT_LIMIT","ABOVE_LIMIT")))`]];
 sim.getRange(`P${r}`).formulas=[[`=IF(G${r}="","INPUT_REQUIRED",IF(G${r}<Parameters!$C$9,"BELOW_LIMIT",IF(G${r}=Parameters!$C$9,"AT_LIMIT","ABOVE_LIMIT")))`]];
 sim.getRange(`Q${r}`).formulas=[[`=IF(OR(E${r}="",G${r}=""),"INPUT_REQUIRED",IF(OR(E${r}<Parameters!$C$8,G${r}<Parameters!$C$9),"HARD_LIMIT_FAIL",IF(OR(E${r}=Parameters!$C$8,G${r}=Parameters!$C$9),"BLOCKED_AT_LIMIT_REVIEW",IF(G${r}>=Parameters!$C$10,"S1_TARGET_MET","BELOW_S1_TARGET"))))`]];
 sim.getRange(`R${r}:S${r}`).formulas=[[`=SIM_Example!C${b}`,`=SIM_Example!R${b}`]];
 sim.getRange(`T${r}`).formulas=[[`=IF(AND(COUNT(E${r},G${r},I${r})=3,E${r}>0,G${r}>0,I${r}>=0,COUNTIFS($B$${first}:$B$${last},B${r})=1,J${r}="ACCEPTED",S${r}="SIMULATED",OR(C${r}="L",C${r}="R")),"VALID","INVALID")`]];
}
sim.getRange(`D${first}:G${last}`).setNumberFormat('0.000');sim.getRange(`H${first}:I${last}`).setNumberFormat('#,##0.000');sim.getRange(`M${first}:N${last}`).setNumberFormat('0.000');sim.getRange(`D${first}:T${last}`).format.horizontalAlignment='right';badStatus(sim,`K${first}:T${last}`);
for(const [c,w]of Object.entries({B:34,C:16,D:16,E:31,F:31,G:29,H:18,I:28,J:28,K:31,L:20,M:20,N:20,O:24,P:24,Q:26,R:31,S:19,T:23}))sim.getRange(`${c}1:${c}140`).format.columnWidth=w;
sim.getRange('B19:L19').format.rowHeight=14;sim.getRange('B29:L29').format.rowHeight=14;sim.getRange('B42:T42').format.rowHeight=14;sim.getRange('B30:L37').format.rowHeight=14;sim.getRange('K30:L37').format.horizontalAlignment='right';sim.getRange('B43:T138').format.rowHeight=14;sim.freezePanes.freezeRows(3);sim.freezePanes.freezeColumns(3);sim.tabColor=ink;

const descriptions=[
 ['record_id','测量记录唯一编号','ASCII text','必填','记录级唯一；SIMULATED 以 SIM- 开头'],
 ['batch_id','导入批次编号','ASCII text','必填','可追溯导入来源；SIMULATED 以 SIM- 开头'],
 ['inspection_id','同次检查编号','ASCII text','必填','完整快照边界；同次检查所有轮共用编号'],
 ['formation_id','编组版本编号','ASCII text','必填','固定成员清单；换编后另建版本'],
 ['train_id','列车编号','ASCII text','必填','SIMULATED 以 SIM- 开头，不使用真实列车编号'],
 ['car_id','车辆编号','ASCII text','必填','与编组成员关系一致；不从车序推断实物身份'],
 ['axle_no','本车轴位','integer text','必填','正整数；按已确认编号规则填写'],
 ['side','固定参考侧别','enum','必填','L / R；以固定车体参考方向定义，不随行车方向改变'],
 ['wheelset_id','实物轮对编号','ASCII text','必填','左右轮共用；不得只用安装轮位代替实物身份'],
 ['wheel_id','实物单轮编号','ASCII text','必填','跨测量保持；换轮后必须换 ID'],
 ['segment_id','连续磨耗段编号','ASCII text','必填','同轮镟修后新建段；不跨镟修计算磨耗率'],
 ['odometer_epoch_id','累计里程基准段','ASCII text','必填','表计清零、换表或不可连续的里程另建基准段'],
 ['measured_at','测量时间','ISO8601 text','必填','必须带时区，例如 2026-09-01T08:00:00+03:00'],
 ['cumulative_mileage_km','测量当时累计里程','decimal text','必填','km，有限且 ≥ 0；不能以车辆当前里程补历史缺值'],
 ['diameter_mm','单轮轮径','decimal text','必填','mm，有限正值；保留原始精度，比较前禁止四舍五入'],
 ['flange_thickness_mm','单轮轮缘厚度','decimal text','必填','mm，有限正值；与轮径分别记录，不能由 wear_value 推导'],
 ['measurement_phase','测量阶段','enum','必填','BASELINE / IN_SERVICE / PRE_REPROFILE；镟修后新段首点 BASELINE'],
 ['data_kind','数据属性','enum','必填','SIMULATED / OBSERVED；不得混用于同一模型拟合'],
 ['quality_status','数据质量状态','enum','必填','ACCEPTED / QUARANTINED；隔离记录不参与预测'],
 ['profile_code','轮廓版本','ASCII text','必填','填写经确认轮廓/版本；不得臆定已恢复某轮廓'],
 ['source_ref','来源引用','text','必填','测量原表、记录号或受控来源；模拟数据注明 fixture'],
 ['inspector','测量／录入人','text','可选','与现有人员权限机制衔接前不虚构人员 ID'],
 ['notes','备注','text','可选','保留原始异常与核实说明；不在此填公式']
];
base(fields,'A1:F32');title(fields,'导入字段与填写规则 | Import fields','F');fields.getRange('B5').values=[['Import 仅允许 23 列，字段名与顺序不可改。前 21 项必填，inspector 与 notes 可空。']];fields.getRange('B7:F7').values=[['machine field','中文说明','类型','要求','填写规则']];head(fields,'B7:F7');fields.getRange('B8:F30').values=descriptions;
for(const[c,w]of Object.entries({B:31,C:24,D:22,E:10,F:105}))fields.getRange(`${c}1:${c}32`).format.columnWidth=w;fields.getRange('B8:F30').format.rowHeight=14;fields.getRange('B8:F30').format.wrapText=true;fields.freezePanes.freezeRows(7);fields.freezePanes.freezeColumns(2);

base(guide,'A1:E28');title(guide,'Start here | For your agent (and you)','E');guide.getRange('B5:E5').values=[['步骤','操作','影响范围','完成检查']];head(guide,'B5:E5');guide.getRange('B6:E13').values=[
 ['1','在 Import 第 2 行起录入每只轮每次测量。保留第 1 行英文列名。','Import','无合并单元格、说明行、单位行或 Excel 公式'],
 ['2','选择 SIMULATED 或 OBSERVED。模拟记录相关 ID 均以 SIM- 开头。','data_kind 与身份字段','数据属性明确；模拟和实测分别导入与分析'],
 ['3','测量当时累计里程、轮径和轮缘厚度分别填写。数值按原始十进制文本保留。','N / O / P 列','0 只允许用于里程；正负号、小数和原始精度经导入器复核'],
 ['4','先确认完整编组、固定左右参考方向、实物轮 ID 和连续段。','formation / wheel / segment / epoch','镟修、换轮、表计基准变化不会跨段计算'],
 ['5','若要试用，复制 SIM_Example 数据行到 Import。主 Import 本身没有预置样例。','192 条模拟记录','两期各 96 只轮，12 车 × 4 轴 × 左右；均标记 SIMULATED'],
 ['6','用随包离线导入器执行校验。Excel 下拉与颜色只能辅助录入。','包内 Python 校验与测试','所有必填项、唯一性、关系、格式、时间和范围通过后才可接纳'],
 ['7','查看 Simulation 的区间公式、最小轮径和 S1 / S2 算术条件。','固定 SIM fixture 的公式核验','轮径率 1.2、轮缘率 1.0 mm / 10000 km；右轮均值 29.5 mm'],
 ['8','正式参数需对应车型、轮廓、测量条件和受控文件版本。','Parameters','770 / 23 / 24 / 28 mm 目前为用户项目输入；9 / 27 mm 和约 16000 km 未采用']
];guide.getRange('B6:E13').format.wrapText=true;guide.getRange('B6:E13').format.rowHeight=14;
for(const[c,w]of Object.entries({B:10,C:105,D:48,E:100}))guide.getRange(`${c}1:${c}28`).format.columnWidth=w;
guide.getRange('B16').values=[['工作簿范围']];guide.getRange('C16').values=[['Import 是唯一导入表。Simulation 仅核验固定模拟数据；改动源表顺序或规模后需重建工作簿。']];guide.getRange('B18').values=[['公式限制']];guide.getRange('C18').values=[['Excel 使用浮点计算，仅展示逻辑；数据库及 Python Decimal 对未四舍五入的十进制值作最终边界比较。']];guide.getRange('B20').values=[['工程结论']];guide.getRange('C20').values=[['本轮未接入实测历史、生产数据库或经批准控制文件。模拟结果不用于运行放行、镟修切深或更换日期。']];guide.tabColor='#7F929D';

wb.recalculate();
const assertions=[];
function equalCell(sh,addr,expected,tol=0){const value=sh.getRange(addr).values[0][0];if(typeof expected==='number')assert.ok(Math.abs(Number(value)-expected)<=tol,`${sh.name}!${addr}: ${value} != ${expected}`);else assert.equal(value,expected,`${sh.name}!${addr}`);assertions.push({cell:`${sh.name}!${addr}`,actual:value,expected,tolerance:tol});}
equalCell(sim,'C9',96);equalCell(sim,'F9',96);equalCell(sim,'F10',48);equalCell(sim,'C11',798.8,1e-9);equalCell(sim,'F11',29.5);equalCell(sim,'C12',29.5);equalCell(sim,'C13','S2_TARGET_MET');equalCell(sim,'F13','S1_TARGET_MET');equalCell(sim,'C14',96);
equalCell(sim,'K30',1.2,1e-9);equalCell(sim,'L30',1,1e-9);equalCell(sim,'J31','INVALID_INTERVAL');equalCell(sim,'J32','INVALID_INTERVAL');equalCell(sim,'J33','INVALID_INTERVAL');equalCell(sim,'J34','INVALID_INTERVAL');equalCell(sim,'J35','INVALID_INTERVAL');equalCell(sim,'K36',0);equalCell(sim,'L36',0);equalCell(sim,'J37','INPUT_REQUIRED');equalCell(sim,'K37','n.a.');
equalCell(sim,'E20','AT_LIMIT');equalCell(sim,'F20','AT_LIMIT');equalCell(sim,'E21','BELOW_LIMIT');equalCell(sim,'F22','BELOW_LIMIT');equalCell(sim,'G23','BLOCKED_AT_LIMIT_REVIEW');equalCell(sim,'G20','BLOCKED_AT_LIMIT_REVIEW');equalCell(sim,'G24','BELOW_S1_TARGET');equalCell(sim,'K20','TARGET_ONLY_NOT_MET');equalCell(sim,'K21','TARGET_ONLY_MET');
// Recalculation checks change the editable source, inspect its dependants, then restore.
const originalRateEnd=sim.getRange('D30').values[0][0];sim.getRange('D30').values=[[220000]];wb.recalculate();equalCell(sim,'K30',0.6,1e-9);equalCell(sim,'L30',0.5,1e-9);equalCell(sim,'C11',798.8,1e-9);sim.getRange('D30').values=[[null]];wb.recalculate();equalCell(sim,'J30','INPUT_REQUIRED');equalCell(sim,'K30','n.a.');sim.getRange('D30').values=[[200000]];wb.recalculate();equalCell(sim,'J30','INVALID_INTERVAL');sim.getRange('D30').values=[[originalRateEnd]];
const originalS2=param.getRange('C11').values[0][0];param.getRange('C11').values=[[29.5]];wb.recalculate();equalCell(sim,'C13','S2_TARGET_NOT_MET');param.getRange('C11').values=[[originalS2]];
const qrow=pairs[0].curr.row;ex.getRange(`S${qrow}`).values=[['QUARANTINED']];wb.recalculate();equalCell(sim,'F9',95);equalCell(sim,'C13','INCOMPLETE_OR_INVALID');ex.getRange(`S${qrow}`).values=[['ACCEPTED']];
const originalDiameter=ex.getRange(`O${qrow}`).values[0][0],originalFlange=ex.getRange(`P${qrow}`).values[0][0];ex.getRange(`O${qrow}`).values=[['770']];wb.recalculate();equalCell(sim,'C13','BLOCKED_AT_LIMIT_REVIEW');equalCell(sim,'F13','BLOCKED_AT_LIMIT_REVIEW');ex.getRange(`O${qrow}`).values=[[originalDiameter]];ex.getRange(`P${qrow}`).values=[['23']];wb.recalculate();equalCell(sim,'C13','BLOCKED_AT_LIMIT_REVIEW');equalCell(sim,'F13','BLOCKED_AT_LIMIT_REVIEW');ex.getRange(`P${qrow}`).values=[[originalFlange]];
const priorRow=pairs[0].prev.row,priorMileage=ex.getRange(`N${priorRow}`).values[0][0];ex.getRange(`N${priorRow}`).values=[[null]];wb.recalculate();equalCell(sim,`K${first}`,'INPUT_REQUIRED');equalCell(sim,`M${first}`,'n.a.');equalCell(sim,'C13','S2_TARGET_MET');ex.getRange(`N${priorRow}`).values=[[priorMileage]];
wb.recalculate();equalCell(sim,'C13','S2_TARGET_MET');equalCell(sim,'K30',1.2,1e-9);
const err=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:100},summary:'Formula error scan'});
await fs.writeFile(path.join(outputDir,'formula_error_scan.ndjson'),err.ndjson);
const inspection=await wb.inspect({kind:'table',range:'Simulation!B8:F14',include:'values,formulas',tableMaxRows:7,tableMaxCols:5,maxChars:5000});
await fs.writeFile(path.join(outputDir,'simulation_inspection.ndjson'),inspection.ndjson);
const previews=[['Import','A1:J8','import_preview.png'],['Simulation','B1:L25','simulation_preview.png'],['Simulation','B27:L37','rate_tests_preview.png'],['Simulation','B42:N48','detail_preview.png'],['Parameters','B1:G21','parameters_preview.png'],['SIM_Example','A1:J7','example_preview.png'],['Fields','B1:F30','fields_preview.png'],['START.HERE','B1:E20','instructions_preview.png']];
for(const[sheetName,range,name]of previews){const blob=await wb.render({sheetName,range,scale:1.25,format:'png'});await fs.writeFile(path.join(outputDir,name),new Uint8Array(await blob.arrayBuffer()));}
wb.worksheets.setActiveWorksheet(imp.name);
const file=await SpreadsheetFile.exportXlsx(wb);const xlsxPath=path.join(outputDir,'MMMSL_Single_Wheel_Import_Template.xlsx');await file.save(xlsxPath);
// Reopen the saved workbook in the same supported engine and verify key formulas survived export.
const reopened=await SpreadsheetFile.importXlsx(await FileBlob.load(xlsxPath));reopened.recalculate();const savedSim=reopened.worksheets.getItem('Simulation');equalCell(savedSim,'C13','S2_TARGET_MET');equalCell(savedSim,'K30',1.2,1e-9);equalCell(savedSim,'E21','BELOW_LIMIT');equalCell(savedSim,'K20','TARGET_ONLY_NOT_MET');
await fs.writeFile(path.join(outputDir,'excel_validation.json'),JSON.stringify({status:'passed',engine:'@oai/artifact-tool',nativeExcelOpened:false,sourceFixture:fixturePath,records:records.length,wheels:pairs.length,headers,assertions,notes:['Excel desktop recalculation not exercised.','Source decimals stay text in Import/SIM_Example; formulas explicitly convert values for illustration.','Strict final numerical comparison is delegated to Python Decimal and PostgreSQL NUMERIC.']},null,2));
console.log(JSON.stringify({xlsxPath,assertions:assertions.length,rows:records.length,latestInspection,outputDir}));
