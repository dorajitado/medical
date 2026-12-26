/** Optional entry of reviewer-supplied counts; the app never certifies the
 * reviewer, source annotation or clinical acceptance from these form fields. */
import { useState } from 'react';
import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Checkbox, FormControlLabel, Stack, TextField, Typography } from '@mui/material';
import { ExpandMore } from '@mui/icons-material';
import { request } from './api';
const kinds={nodule:'결절',pleural_effusion:'흉수',pericardial_effusion:'심낭삼출'};
const labels={tp:'정답과 연결된 제안 TP',fp:'정답에 없는 제안 FP',fn:'모델이 놓친 정답 FN'};

export default function ExpertEvaluationForm({study,split,patientGroup,onSaved}:{study:string;split:string;patientGroup:string;onSaved:()=>void}){
  const [reviewer,setReviewer]=useState(''),[source,setSource]=useState(''),[hash,setHash]=useState('');
  const [counts,setCounts]=useState<Record<string,string>>({}),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const entered=Object.values(counts).some(value=>value.trim()!=='');
  async function save(){
    setBusy(true);setError('');
    try{
      const parsed:Record<string,Record<string,number>>={};
      for(const kind of Object.keys(kinds)){
        const values=Object.keys(labels).map(field=>counts[`${kind}/${field}`]?.trim()||'');
        if(values.every(value=>value===''))continue;
        if(values.some(value=>value===''||!/^\d+$/.test(value)||Number(value)>1_000_000))throw new Error('평가한 종류는 TP/FP/FN을 모두 0 이상의 정수로 입력해 주세요. 미평가 종류는 비워 둡니다.');
        parsed[kind]=Object.fromEntries(Object.keys(labels).map((field,index)=>[field,Number(values[index])]));
      }
      await request(`studies/${study}/evaluation-cases`,undefined,{split,reference_source:source,reviewer,payload:{expert_reviewed:true,patient_group:patientGroup,reference_sha256:hash.toLowerCase(),counts:parsed,note:'사용자가 등록한 검토자/정답/계수. 앱의 진료 적용 승인 아님.'}},'POST');
      setConfirmed(false);onSaved();
    }catch(e){setError(e instanceof Error?e.message:'평가 계수 저장 실패');}
    finally{setBusy(false);}
  }
  return <Accordion><AccordionSummary expandIcon={<ExpandMore/>}><Typography>전문 검토 정답·계수 등록 (자료 확보 후)</Typography></AccordionSummary><AccordionDetails><Stack spacing={1.5}>
    <Alert severity="warning">검토자가 확정한 정답과 계수만 입력합니다. 입력했다고 앱이 전문가 자격·정답 정확도나 진료 적용을 인증하지 않습니다. 자료가 없으면 준비 사례만 등록하세요.</Alert>
    <TextField label="평가 검토자 식별" value={reviewer} onChange={e=>{setReviewer(e.target.value);setConfirmed(false);}} inputProps={{maxLength:1000}}/>
    <TextField label="정답 자료 출처·판정 기준" multiline value={source} onChange={e=>{setSource(e.target.value);setConfirmed(false);}}/>
    <TextField label="정답 파일 SHA-256" value={hash} onChange={e=>{setHash(e.target.value);setConfirmed(false);}} helperText="실제 정답 파일의 64자리 해시. 정답 파일 자체를 자동 생성/인증하지 않습니다."/>
    <Typography variant="caption">위 화면의 분할과 비식별 환자 그룹을 사용합니다. 미평가 종류를 0으로 채우지 마세요.</Typography>
    {Object.entries(kinds).map(([kind,title])=><Box key={kind}><Typography fontWeight={700}>{title}</Typography><Stack direction={{xs:'column',md:'row'}} gap={1}>{Object.entries(labels).map(([field,label])=><TextField key={field} size="small" type="number" label={`${title} ${label}`} value={counts[`${kind}/${field}`]??''} inputProps={{min:0,max:1000000,step:1}} onChange={e=>{setCounts(old=>({...old,[`${kind}/${field}`]:e.target.value}));setConfirmed(false);}}/>)}</Stack></Box>)}
    <FormControlLabel control={<Checkbox checked={confirmed} onChange={(_,value)=>setConfirmed(value)}/>} label="검토자가 확인한 정답 출처·계수와 선택 검사/환자 그룹이 맞음을 확인했습니다"/>
    {error&&<Alert severity="error">{error}</Alert>}
    <Button variant="contained" disabled={busy||!study||!patientGroup.trim()||!reviewer.trim()||!source.trim()||!/^[0-9a-f]{64}$/i.test(hash)||!entered||!confirmed} onClick={save}>검토자 제공 평가 계수 저장</Button>
  </Stack></AccordionDetails></Accordion>;
}
