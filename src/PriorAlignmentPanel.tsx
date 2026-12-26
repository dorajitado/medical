/** Actual source-bound prior-image resampling, followed by explicit review.
 * No browser image transform is used to infer measurements or lesion identity. */
import { useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Checkbox, FormControlLabel, LinearProgress, Slider, Stack, TextField, Typography } from '@mui/material';
import { request } from './api';
type D=Record<string,any>;

function Plane({plane,kind,opacity,width,level}:{plane:D;kind:'current'|'prior'|'overlay';opacity:number;width:number;level:number}){
  const ref=useRef<HTMLCanvasElement>(null);
  useEffect(()=>{
    const canvas=ref.current;if(!canvas)return;
    canvas.width=plane.width;canvas.height=plane.height;
    const ctx=canvas.getContext('2d');if(!ctx)return;
    const image=ctx.createImageData(plane.width,plane.height);
    const gray=(hu:number)=>Math.max(0,Math.min(255,Math.round((hu-level+width/2)/width*255)));
    for(let i=0;i<plane.current_hu.length;i++){
      let value=gray(plane.current_hu[i]);
      if(kind==='prior')value=gray(plane.prior_hu[i]);
      if(kind==='overlay')value=Math.round((1-opacity)*value+opacity*gray(plane.prior_hu[i]));
      const outside=kind!=='current'&&!plane.prior_valid[i];
      image.data.set(outside?[40,52,66,255]:[value,value,value,255],4*i);
    }
    ctx.putImageData(image,0,0);
  },[plane,kind,opacity,width,level]);
  return <canvas ref={ref} aria-label={kind==='current'?'현재 CT 원본 단면':kind==='prior'?'강체 정합을 적용한 이전 CT 단면':'현재·이전 CT 겹침 단면'} style={{display:'block',width:'100%',height:'auto',aspectRatio:`${plane.width*plane.spacing_xy[0]} / ${plane.height*plane.spacing_xy[1]}`,background:'#182432'}}/>;
}

export default function PriorAlignmentPanel({version,onSaved}:{version:D;onSaved:(value:D)=>void}){
  const initial=version.payload.links[0]?.current.representative_index_xyz?.[2] ?? null;
  const [z,setZ]=useState<number|null>(initial),[position,setPosition]=useState<number|null>(initial),[depth,setDepth]=useState(0);
  const [plane,setPlane]=useState<D|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[retry,setRetry]=useState(0);
  const [opacity,setOpacity]=useState(.5),[width,setWidth]=useState(1500),[level,setLevel]=useState(-600);
  const [reviewed,setReviewed]=useState<number[]>(version.payload.alignment_review?.reviewed_slices || []),[confirmed,setConfirmed]=useState(false),[note,setNote]=useState(version.payload.alignment_review?.note || ''),[saving,setSaving]=useState(false);
  const alive=useRef(true);useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  useEffect(()=>{
    const control=new AbortController();setLoading(true);setPlane(null);setError('');
    request<D>(`longitudinal/${version.id}/preview${z===null?'':`?z=${z}`}`,control.signal).then(value=>{
      if(control.signal.aborted)return;setPlane(value);setDepth(value.depth);setPosition(value.z);setLoading(false);
    }).catch(e=>{if(!control.signal.aborted){setError(e.message);setLoading(false);}});
    return()=>control.abort();
  },[version.id,z,retry]);
  async function save(){
    setSaving(true);setError('');
    try{
      const value=await request<D>(`longitudinal/${version.id}/confirm-alignment`,undefined,{confirmed,note,reviewed_slices:reviewed},'POST');
      if(alive.current)onSaved(value);
    }catch(e){if(alive.current)setError(e instanceof Error?e.message:'정합 확인 저장 실패');}
    finally{if(alive.current)setSaving(false);}
  }
  return <Stack spacing={1.5}>
    <Typography variant="h6" component="h3">이전 CT 영상 정합 확인</Typography>
    <Alert severity="info">저장한 기준점의 강체 변환을 이전 CT에 적용합니다. 호흡·변형 보정이나 자동 동일 병변 판정은 제공하지 않습니다. 영상 겹침을 확인한 뒤에만 변화 계산을 저장하세요.</Alert>
    {loading&&<LinearProgress aria-label="이전 CT 정합 단면 불러오는 중"/>}
    {error&&<Alert severity="error" action={<Button onClick={()=>setRetry(v=>v+1)}>단면 재조회</Button>}>{error}</Alert>}
    {!!depth&&<><Typography>현재 원본 절편 {plane?plane.z+1:'불러오는 중'} / {depth}</Typography><Slider min={0} max={Math.max(0,depth-1)} step={1} value={position??0} onChange={(_,v)=>setPosition(Number(v))} onChangeCommitted={(_,v)=>setZ(Number(v))} disabled={saving||depth<2} aria-label="정합 확인할 현재 CT 절편"/></>}
    {plane&&<>
      <Stack direction="row" gap={1} flexWrap="wrap"><Button onClick={()=>{setWidth(1500);setLevel(-600);}}>폐창</Button><Button onClick={()=>{setWidth(400);setLevel(40);}}>연조직창</Button></Stack>
      <Typography variant="caption">현재 절편에서 이전 CT가 겹치는 픽셀 {(plane.overlap_fraction*100).toFixed(1)}% · 어두운 파란 영역은 이전 촬영 범위 밖이며 정상/공기 판정이 아닙니다.</Typography>
      <Box sx={{display:'grid',gridTemplateColumns:{xs:'1fr',md:'repeat(3,minmax(0,1fr))'},gap:1}}>
        {(['current','prior','overlay'] as const).map(kind=><Box key={kind} sx={{minWidth:0}}><Typography variant="subtitle2">{kind==='current'?'현재 CT':kind==='prior'?'정합 적용 이전 CT':'겹쳐 보기'}</Typography><Plane plane={plane} kind={kind} opacity={opacity} width={width} level={level}/></Box>)}
      </Box>
      <Typography variant="caption">겹침에서 이전 영상 비율 {Math.round(opacity*100)}%</Typography><Slider min={0} max={1} step={.05} value={opacity} onChange={(_,v)=>setOpacity(Number(v))} aria-label="정합 겹침 이전 영상 비율"/>
      <Typography variant="caption" sx={{overflowWrap:'anywhere'}}>현재 실행 {plane.current_run} · 이전 실행 {plane.prior_run} · 원본 입력 지문 {plane.source_hashes.current.slice(0,12)} / {plane.source_hashes.prior.slice(0,12)}</Typography>
      <Button disabled={saving||plane.overlap_fraction<=0||reviewed.includes(plane.z)||reviewed.length>=20} onClick={()=>{setReviewed(old=>[...old,plane.z]);setConfirmed(false);}}>이 단면을 정합 검토 목록에 추가</Button>
    </>}
    <Typography variant="body2">확인한 원본 절편: {reviewed.length?reviewed.map(v=>v+1).sort((a,b)=>a-b).join(', '):'아직 없음'}</Typography>
    <FormControlLabel control={<Checkbox checked={confirmed} onChange={(_,value)=>setConfirmed(value)} disabled={saving||!reviewed.length}/>} label="추가한 단면의 영상 겹침과 동일 병변 연결을 직접 확인했습니다"/>
    <TextField label="영상 정합 검토 근거" multiline value={note} onChange={e=>{setNote(e.target.value);setConfirmed(false);}} inputProps={{maxLength:2000}}/>
    <Button variant="contained" disabled={saving||loading||!!error||!confirmed||!note.trim()||!reviewed.length} onClick={save}>영상 정합 확인·변화 계산을 새 버전으로 저장</Button>
  </Stack>;
}
