// Explicit real-series transport/render timing, not diagnostic evaluation.
// Remote requests are blocked before dispatch; only numeric metrics are saved.
import {test,expect} from '@playwright/test';
import fs from 'node:fs';
test('retained local CT viewer cold open, wheel response and MPR profile',async({page,context})=>{
  const criteria={cold_open_seconds:60,wheel_p95_seconds:1.5,mpr_seconds:90,samples:5,scope:'one existing 512-series local copy; not a population or accuracy claim'};
  fs.writeFileSync('data/qa-day-finish/viewer-criteria.json',JSON.stringify(criteria,null,2));
  let blockedExternal=0;
  await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.protocol.startsWith('http')&&!['127.0.0.1','localhost'].includes(url.hostname)){blockedExternal++;return route.abort();}
    return route.continue();
  });
  await page.goto('/#viewer');
  const open=page.getByRole('button',{name:'영상 열기',exact:true});await expect(open).toBeEnabled();
  const started=performance.now();await open.click();
  const frame=page.frameLocator('iframe[title="OHIF CT 영상 뷰어"]');
  await expect(frame.locator('canvas').first()).toBeVisible({timeout:90000});
  await page.locator('iframe[title="OHIF CT 영상 뷰어"]').scrollIntoViewIfNeeded();
  if(await frame.getByText('Skip all',{exact:true}).isVisible())await frame.getByText('Skip all',{exact:true}).click({timeout:5000});
  if(await frame.getByText('Confirm and hide',{exact:true}).isVisible())await frame.getByText('Confirm and hide',{exact:true}).click({timeout:5000});
  const index=async()=>((await frame.locator('body').innerText()).match(/I:\d+ \((\d+)\/\d+\)/)?.[1]||'');
  await expect.poll(index,{timeout:30000}).not.toBe('');
  const cold=(performance.now()-started)/1000;
  await page.locator('iframe[title="OHIF CT 영상 뷰어"]').scrollIntoViewIfNeeded();
  await frame.locator('canvas').first().hover();
  const wheel:number[]=[];
  for(let i=0;i<criteria.samples;i++){
    const before=await index();const tick=performance.now();await page.mouse.wheel(0,120);
    await expect.poll(index,{timeout:10000,intervals:[25,50,100]}).not.toBe(before);
    wheel.push((performance.now()-tick)/1000);
  }
  const mprStart=performance.now();
  await frame.getByRole('button',{name:'Change layout'}).click();
  await frame.getByText('MPR',{exact:true}).click();
  await expect(frame.locator('canvas:visible')).toHaveCount(3,{timeout:90000});
  await expect(frame.locator('[data-cy="Crosshairs-btn"]')).toBeEnabled();
  const mpr=(performance.now()-mprStart)/1000;
  const sorted=[...wheel].sort((a,b)=>a-b);const p95=sorted[Math.ceil(.95*sorted.length)-1];
  const value={criteria,cold_open_seconds:cold,wheel_seconds:wheel,wheel_p95_seconds:p95,mpr_seconds:mpr,blocked_external_requests:blockedExternal,
    passed:cold<=criteria.cold_open_seconds&&p95<=criteria.wheel_p95_seconds&&mpr<=criteria.mpr_seconds,clinical_accuracy:'not_evaluated'};
  fs.writeFileSync('data/qa-day-finish/viewer-performance.json',JSON.stringify(value,null,2));
  expect(value.passed).toBe(true);
});
